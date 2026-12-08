from __future__ import annotations

import subprocess
import sys
import sqlite3
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest
from pydicom.dataset import Dataset
from pydicom.sequence import Sequence

from DICOM import (
    CONCEPT_IDS,
    RT_FEATURE_COLUMNS,
    RT_OCCURRENCE_COLUMNS,
    ExtractionContext,
    concept_vocabulary_dataframe,
    extract_features,
    process_dicom_files,
    write_outputs,
)
from validation.generate_synthetic_fixtures import generate
from tag_analyze import analyze_tags
from validation.run_validation import expected_features


@pytest.fixture()
def synthetic_dir(tmp_path: Path) -> Path:
    destination = tmp_path / "fixtures"
    generate(destination)
    return destination


def extract(synthetic_dir: Path, *, include_unknown: bool = True):
    return process_dicom_files(
        synthetic_dir,
        recursive=True,
        include_unknown=include_unknown,
        hash_salt="unit-test-only",
    )


def test_expected_edge_case_counts_and_modalities(synthetic_dir: Path) -> None:
    occurrences, features, report, modalities = extract(synthetic_dir)
    assert len(occurrences) == 9
    assert len(features) == 131
    assert Counter(modalities) == {
        "CT": 2,
        "MR": 2,
        "RTDOSE": 1,
        "RTIMAGE": 1,
        "RTPLAN": 1,
        "RTSTRUCT": 1,
        "US": 1,
    }
    assert (report["status"] == "processed").sum() == 9
    assert (report["status"] == "failed").sum() == 4


def test_multi_member_zip_processes_valid_members_and_reports_invalid_member(
    synthetic_dir: Path,
) -> None:
    occurrences, _, report, _ = extract(synthetic_dir)
    zip_rows = report[report["source_file"].str.startswith("11_multi_member.zip!")]
    assert len(zip_rows) == 3
    assert (zip_rows["status"] == "processed").sum() == 2
    assert (zip_rows["status"] == "failed").sum() == 1
    assert occurrences["source_file"].str.startswith("11_multi_member.zip!").sum() == 2


def test_failures_are_explicit_and_duplicates_do_not_create_rows(synthetic_dir: Path) -> None:
    occurrences, _, report, _ = extract(synthetic_dir)
    reasons = "\n".join(report.loc[report["status"] == "failed", "reason"])
    assert "missing_required_SOPInstanceUID" in reasons
    assert "duplicate_SOPInstanceUID" in reasons
    assert "DICOM File Meta Information" in reasons
    assert occurrences["source_object_uid"].is_unique
    assert occurrences["rt_occurrence_id"].is_unique


def test_beam_meterset_uses_referenced_beam_sequence(synthetic_dir: Path) -> None:
    _, features, _, _ = extract(synthetic_dir)
    meterset = features[features["feature_concept_name"] == "BEAM_MU"]
    assert len(meterset) == 1
    assert meterset.iloc[0]["value_as_number"] == pytest.approx(217.5)
    assert "BeamMeterset" in meterset.iloc[0]["rt_source_value"]


def test_nonstandard_concept_governance_and_source_fields(synthetic_dir: Path) -> None:
    occurrences, features, _, _ = extract(synthetic_dir)
    concepts = concept_vocabulary_dataframe()
    assert concepts["concept_id"].min() > 2_000_000_000
    assert concepts["standard_concept"].fillna("").eq("").all()
    assert concepts["concept_id"].is_unique
    assert occurrences["rt_concept_id"].eq(0).all()
    assert occurrences["rt_source_concept_id"].isin(concepts["concept_id"]).all()
    assert features["feature_concept_id"].eq(0).all()
    assert features["feature_source_concept_id"].isin(concepts["concept_id"]).all()
    assert CONCEPT_IDS["UNKNOWN_MODALITY"] in set(
        occurrences.loc[occurrences["rt_source_value"] == "US", "rt_source_concept_id"]
    )


def test_output_schema_and_referential_integrity(synthetic_dir: Path, tmp_path: Path) -> None:
    occurrences, features, report, _ = extract(synthetic_dir)
    assert list(occurrences.columns) == RT_OCCURRENCE_COLUMNS
    assert list(features.columns) == RT_FEATURE_COLUMNS
    assert features["rt_feature_id"].is_unique
    assert set(features["rt_occurrence_id"]) <= set(occurrences["rt_occurrence_id"])
    assert not occurrences["source_file"].str.startswith("/").any()
    assert occurrences["rt_start_datetime"].str.match(
        r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$"
    ).all()
    assert features["feature_date"].eq("2026-01-15").all()

    output = tmp_path / "output"
    write_outputs(
        occurrences,
        features,
        output,
        include_concepts=True,
        processing_df=report,
    )
    assert {
        "processing_report.csv",
        "processing_summary.json",
        "radium_concepts.csv",
        "rt_features.csv",
        "rt_occurrences.csv",
    } <= {path.name for path in output.iterdir()}


def test_outputs_are_deterministic_for_same_salt(synthetic_dir: Path) -> None:
    first_occurrences, first_features, _, _ = extract(synthetic_dir)
    second_occurrences, second_features, _, _ = extract(synthetic_dir)
    pd.testing.assert_frame_equal(first_occurrences, second_occurrences)
    pd.testing.assert_frame_equal(first_features, second_features)


def test_excluding_unknown_records_a_reason(synthetic_dir: Path) -> None:
    occurrences, _, report, modalities = extract(synthetic_dir, include_unknown=False)
    assert len(occurrences) == 8
    assert "US" not in modalities
    excluded = report[report["status"] == "excluded"]
    assert len(excluded) == 1
    assert excluded.iloc[0]["reason"] == "unsupported_modality"
    assert excluded.iloc[0]["mapping_status"] == "unmapped"


def test_normalized_sql_schema_matches_export_contract() -> None:
    schema_path = Path(__file__).parents[1] / "radium_schema.sql"
    connection = sqlite3.connect(":memory:")
    connection.executescript(schema_path.read_text(encoding="utf-8"))
    occurrence_columns = {
        row[1] for row in connection.execute("PRAGMA table_info(rt_occurrence)")
    }
    feature_columns = {
        row[1] for row in connection.execute("PRAGMA table_info(rt_feature)")
    }
    assert occurrence_columns == set(RT_OCCURRENCE_COLUMNS)
    assert feature_columns == set(RT_FEATURE_COLUMNS) - {"feature_concept_name"}


def test_cli_rejects_missing_hash_salt(synthetic_dir: Path, tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "DICOM.py", str(synthetic_dir), "-o", str(tmp_path / "out")],
        cwd=Path(__file__).parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "--hash-salt or RADIUM_HASH_SALT is required" in result.stderr


# --- 0.2.1: item paths, DVH units, repeated observations, fraction groups ---


def item(**attributes) -> Dataset:
    dataset = Dataset()
    for keyword, value in attributes.items():
        setattr(dataset, keyword, value)
    return dataset


def rows_for(dataset: Dataset) -> pd.DataFrame:
    rows = pd.DataFrame(extract_features(dataset, ExtractionContext("memory", "unit-test-only"), 1))
    assert rows["rt_feature_id"].is_unique
    assert not rows.duplicated(["feature_concept_name", "rt_source_path"]).any()
    # The separately written oracle derives the same (concept, path, value) multiset.
    assert Counter(zip(rows["feature_concept_name"], rows["rt_source_path"], rows["value_as_string"])) == Counter(
        (e.concept_name, e.source_path, e.value_as_string) for e in expected_features(dataset)
    )
    return rows


def at(rows: pd.DataFrame, path: str) -> pd.Series:
    found = rows[rows["rt_source_path"] == path]
    assert len(found) == 1, path
    return found.iloc[0]


def test_identical_values_in_different_items_have_distinct_paths() -> None:
    beam = lambda number: item(
        BeamNumber=number,
        BeamName="ARC",
        ControlPointSequence=Sequence([item(GantryAngle="90"), item(GantryAngle="90")]),
    )
    rows = rows_for(item(Modality="RTPLAN", BeamSequence=Sequence([beam(7), beam(3)])))
    angles = rows[rows["feature_concept_name"] == "CONTROL_POINT_GANTRY_ANGLE"]
    assert sorted(angles["rt_source_path"]) == [
        f"BeamSequence[{b}].ControlPointSequence[{c}].GantryAngle" for b in (1, 2) for c in (1, 2)
    ]
    # Positions are DICOM item positions, not beam numbers.
    assert at(rows, "BeamSequence[1].BeamNumber")["value_as_number"] == 7
    assert at(rows, "BeamSequence[2].BeamName")["rt_source_value"] == "BeamName"


@pytest.mark.parametrize("units, expected_unit", [("GY", CONCEPT_IDS["GY"]), ("RELATIVE", None)])
def test_dvh_dose_unit_follows_item_dose_units(units, expected_unit) -> None:
    dvh = item(
        DoseUnits=units,
        DVHMeanDose="12.5",
        DVHReferencedROISequence=Sequence([item(ReferencedROINumber=4)]),
    )
    rows = rows_for(item(Modality="RTDOSE", DoseUnits="GY", DVHSequence=Sequence([dvh])))
    unit = at(rows, "DVHSequence[1].DVHMeanDose")["unit_source_concept_id"]
    assert (pd.isna(unit) if expected_unit is None else unit == expected_unit)
    assert at(rows, "DVHSequence[1].DoseUnits")["value_as_string"] == units
    assert at(rows, "DVHSequence[1].DVHReferencedROISequence[1].ReferencedROINumber")["value_as_number"] == 4


def test_two_observations_of_one_roi_get_unique_ids() -> None:
    observation = item(ReferencedROINumber=1, ROIObservationLabel="GTV", RTROIInterpretedType="GTV")
    rows = rows_for(
        item(Modality="RTSTRUCT", RTROIObservationsSequence=Sequence([observation, observation]))
    )
    types = rows[rows["feature_concept_name"] == "ROI_INTERPRETED_TYPE"]
    assert len(types) == 2 and types["rt_feature_id"].is_unique


def test_beam_meterset_is_kept_for_every_fraction_group() -> None:
    group = lambda number, meterset: item(
        FractionGroupNumber=number,
        ReferencedBeamSequence=Sequence([item(ReferencedBeamNumber=1, BeamMeterset=meterset)]),
    )
    rows = rows_for(
        item(
            Modality="RTPLAN",
            FractionGroupSequence=Sequence([group(1, "100"), group(2, "50")]),
            BeamSequence=Sequence([item(BeamNumber=1)]),
        )
    )
    for position, meterset in ((1, 100.0), (2, 50.0)):
        prefix = f"FractionGroupSequence[{position}].ReferencedBeamSequence[1]."
        assert at(rows, prefix + "BeamMeterset")["value_as_number"] == meterset
        assert at(rows, prefix + "ReferencedBeamNumber")["value_as_number"] == 1


def test_vocabulary_fits_cdm_v54_concept_columns() -> None:
    concepts = concept_vocabulary_dataframe()
    limits = {"concept_name": 255, "domain_id": 20, "vocabulary_id": 20, "concept_class_id": 20, "concept_code": 50}
    for column, limit in limits.items():
        assert concepts[column].str.len().max() <= limit, column
    assert concepts["concept_id"].is_unique and concepts["concept_id"].max() < 2**31
    # Identifiers released in 0.2.0 did not move.
    assert CONCEPT_IDS["REVIEWER_NAME"] == 2_000_000_110
    assert CONCEPT_IDS["REFERENCED_BEAM_NUMBER"] == 2_000_000_111


def test_tag_analyze_runs(synthetic_dir: Path) -> None:
    assert analyze_tags(synthetic_dir, recursive=True)
