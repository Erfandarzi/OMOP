from __future__ import annotations

import subprocess
import sys
import sqlite3
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

from DICOM import (
    CONCEPT_IDS,
    RT_FEATURE_COLUMNS,
    RT_OCCURRENCE_COLUMNS,
    concept_vocabulary_dataframe,
    process_dicom_files,
    write_outputs,
)
from validation.generate_synthetic_fixtures import generate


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
    assert len(features) == 128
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
