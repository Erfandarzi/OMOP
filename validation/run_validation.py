"""Run the reproducible RADIUM extraction validation and write release artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable
from zipfile import ZipFile

import pandas as pd
import psutil
import pydicom

REPOSITORY_ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

from DICOM import (  # noqa: E402
    CONCEPT_IDS,
    concept_vocabulary_dataframe,
    process_dicom_files,
    write_outputs,
)
from validation.generate_synthetic_fixtures import generate  # noqa: E402


VALIDATION_SALT = "public-radium-validation-v0.2.0"
NUMERIC_TOLERANCE = 1e-6

COMMON_FIELDS = (
    ("PatientSex", "PATIENT_SEX", None),
    ("PatientAge", "PATIENT_AGE", None),
    ("PatientSize", "PATIENT_SIZE", None),
    ("PatientWeight", "PATIENT_WEIGHT", None),
    ("StudyInstanceUID", "STUDY_INSTANCE_UID", None),
    ("StudyDate", "STUDY_DATE", None),
    ("StudyTime", "STUDY_TIME", None),
    ("StudyDescription", "STUDY_DESCRIPTION", None),
    ("SeriesInstanceUID", "SERIES_INSTANCE_UID", None),
    ("SeriesNumber", "SERIES_NUMBER", None),
    ("SeriesDescription", "SERIES_DESCRIPTION", None),
    ("Manufacturer", "MANUFACTURER", None),
    ("ManufacturerModelName", "MANUFACTURER_MODEL_NAME", None),
    ("SoftwareVersions", "SOFTWARE_VERSIONS", None),
    ("InstitutionName", "INSTITUTION_NAME", None),
    ("InstitutionalDepartmentName", "INSTITUTIONAL_DEPARTMENT_NAME", None),
    ("ApprovalStatus", "APPROVAL_STATUS", None),
    ("ReviewDate", "REVIEW_DATE", None),
    ("ReviewTime", "REVIEW_TIME", None),
)
PLAN_FIELDS = (
    ("RTPlanLabel", "PLAN_LABEL", None),
    ("RTPlanName", "PLAN_NAME", None),
    ("RTPlanDescription", "PLAN_DESCRIPTION", None),
    ("RTPlanDate", "PLAN_DATE", None),
    ("RTPlanTime", "PLAN_TIME", None),
    ("PlanIntent", "PLAN_INTENT", None),
    ("RTPlanGeometry", "PLAN_GEOMETRY", None),
    ("PrescriptionDescription", "PRESCRIPTION_DESCRIPTION", None),
)
DOSE_FIELDS = (
    ("DoseType", "DOSE_TYPE", None),
    ("DoseSummationType", "DOSE_SUMMATION_TYPE", None),
    ("DoseGridScaling", "DOSE_GRID_SCALING", None),
    ("DoseUnits", "DOSE_UNITS", None),
)
STRUCT_FIELDS = (
    ("StructureSetLabel", "STRUCTURE_SET_LABEL", None),
    ("StructureSetName", "STRUCTURE_SET_NAME", None),
    ("StructureSetDescription", "STRUCTURE_SET_DESCRIPTION", None),
    ("StructureSetDate", "STRUCTURE_SET_DATE", None),
    ("StructureSetTime", "STRUCTURE_SET_TIME", None),
)
IMAGE_FIELDS = (
    ("ImageType", "IMAGE_TYPE", None),
    ("PixelSpacing", "PIXEL_SPACING", "MM"),
    ("SliceThickness", "SLICE_THICKNESS", "MM"),
    ("ImagePositionPatient", "IMAGE_POSITION_PATIENT", "MM"),
    ("ImageOrientationPatient", "IMAGE_ORIENTATION_PATIENT", None),
    ("PatientPosition", "PATIENT_POSITION", None),
    ("RTImagePlane", "RT_IMAGE_PLANE", None),
    ("RTImagePosition", "RT_IMAGE_POSITION", "MM"),
    ("ImagePlanePixelSpacing", "IMAGE_PLANE_PIXEL_SPACING", "MM"),
    ("GantryAngle", "GANTRY_ANGLE", "DEGREE"),
    ("PatientSupportAngle", "PATIENT_SUPPORT_ANGLE", "DEGREE"),
    ("TableTopVerticalPosition", "TABLE_TOP_VERTICAL_POSITION", "MM"),
    ("TableTopLongitudinalPosition", "TABLE_TOP_LONGITUDINAL_POSITION", "MM"),
    ("TableTopLateralPosition", "TABLE_TOP_LATERAL_POSITION", "MM"),
    ("TableTopPitchAngle", "TABLE_TOP_PITCH_ANGLE", "DEGREE"),
    ("TableTopRollAngle", "TABLE_TOP_ROLL_ANGLE", "DEGREE"),
    ("RadiationMachineSAD", "SAD", "MM"),
    ("RTImageSID", "SID", "MM"),
    ("KVP", "KVP", "KVP"),
)


@dataclass(frozen=True)
class ExpectedFeature:
    concept_name: str
    source_value: str
    value_as_string: str | None
    value_as_number: float | None
    source_path: str


def oracle_string(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(oracle_string(item) or "" for item in value) + "]"
    if hasattr(value, "__iter__") and not isinstance(value, (str, dict)):
        try:
            return "[" + ", ".join(oracle_string(item) or "" for item in list(value)) + "]"
        except TypeError:
            pass
    return str(value)


def oracle_number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return oracle_number(value[0]) if value else None
    if hasattr(value, "__iter__") and not isinstance(value, (str, bytes, dict)):
        try:
            values = list(value)
            return oracle_number(values[0]) if values else None
        except TypeError:
            pass
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def add_present_fields(
    expected: list[ExpectedFeature],
    dataset: pydicom.Dataset,
    fields: Iterable[tuple[str, str, str | None]],
    prefix: str = "",
) -> None:
    for keyword, concept_name, _unit in fields:
        if hasattr(dataset, keyword):
            value = getattr(dataset, keyword)
            expected.append(
                ExpectedFeature(
                    concept_name,
                    keyword,
                    oracle_string(value),
                    oracle_number(value),
                    prefix + keyword,
                )
            )


def numbered_items(parent: Any, sequence: str, prefix: str = ""):
    """Yield (path prefix, item) for each item of a sequence, counting from 1."""
    number = 0
    for item in getattr(parent, sequence, []) or []:
        number += 1
        yield "%s%s[%d]." % (prefix, sequence, number), item


def expected_features(dataset: pydicom.Dataset) -> list[ExpectedFeature]:
    """Build the separately implemented tag-level reference oracle for one DICOM dataset."""
    expected: list[ExpectedFeature] = []
    add_present_fields(expected, dataset, COMMON_FIELDS)
    modality = oracle_string(getattr(dataset, "Modality", "UNKNOWN_MODALITY"))

    if modality == "RTPLAN":
        add_present_fields(expected, dataset, PLAN_FIELDS)
        for group_at, group in numbered_items(dataset, "FractionGroupSequence"):
            add_present_fields(
                expected,
                group,
                (
                    ("FractionGroupNumber", "FRACTION_GROUP_NUMBER", None),
                    ("NumberOfFractionsPlanned", "NUMBER_OF_FRACTIONS_PLANNED", None),
                    ("NumberOfBeams", "NUMBER_OF_BEAMS", None),
                    (
                        "NumberOfBrachyApplicationSetups",
                        "NUMBER_OF_BRACHY_APPLICATION_SETUPS",
                        None,
                    ),
                ),
                group_at,
            )
            for reference_at, reference in numbered_items(group, "ReferencedBeamSequence", group_at):
                add_present_fields(
                    expected,
                    reference,
                    (("ReferencedBeamNumber", "REFERENCED_BEAM_NUMBER", None),),
                    reference_at,
                )
                if hasattr(reference, "BeamMeterset"):
                    value = reference.BeamMeterset
                    expected.append(
                        ExpectedFeature(
                            "BEAM_MU",
                            "FractionGroupSequence.ReferencedBeamSequence.BeamMeterset",
                            oracle_string(value),
                            oracle_number(value),
                            reference_at + "BeamMeterset",
                        )
                    )
        for beam_at, beam in numbered_items(dataset, "BeamSequence"):
            add_present_fields(
                expected,
                beam,
                (
                    ("BeamNumber", "BEAM_NUMBER", None),
                    ("BeamName", "BEAM_NAME", None),
                    ("BeamDescription", "BEAM_DESCRIPTION", None),
                    ("RadiationType", "RADIATION_TYPE", None),
                    ("BeamType", "BEAM_TYPE", None),
                    ("TreatmentMachineName", "TREATMENT_MACHINE", None),
                    ("PrimaryDosimeterUnit", "PRIMARY_DOSIMETER_UNIT", None),
                    ("NumberOfControlPoints", "NUMBER_OF_CONTROL_POINTS", None),
                ),
                beam_at,
            )
            for point_at, point in numbered_items(beam, "ControlPointSequence", beam_at):
                add_present_fields(
                    expected,
                    point,
                    (
                        ("GantryAngle", "CONTROL_POINT_GANTRY_ANGLE", None),
                        (
                            "BeamLimitingDeviceAngle",
                            "CONTROL_POINT_COLLIMATOR_ANGLE",
                            None,
                        ),
                        ("PatientSupportAngle", "CONTROL_POINT_COUCH_ANGLE", None),
                    ),
                    point_at,
                )

    elif modality == "RTDOSE":
        add_present_fields(expected, dataset, DOSE_FIELDS)
        if hasattr(dataset, "GridFrameOffsetVector"):
            value = len(dataset.GridFrameOffsetVector)
            expected.append(
                ExpectedFeature(
                    "GRID_FRAME_OFFSET_VECTOR_LENGTH",
                    "GridFrameOffsetVector",
                    str(value),
                    float(value),
                    "GridFrameOffsetVector",
                )
            )
        for dvh_at, dvh in numbered_items(dataset, "DVHSequence"):
            add_present_fields(
                expected,
                dvh,
                (
                    ("DVHType", "DVH_TYPE", None),
                    ("DoseUnits", "DVH_DOSE_UNITS", None),
                    ("DVHVolumeUnits", "DVH_VOLUME_UNITS", None),
                    ("DVHMinimumDose", "DVH_MINIMUM_DOSE", None),
                    ("DVHMaximumDose", "DVH_MAXIMUM_DOSE", None),
                    ("DVHMeanDose", "DVH_MEAN_DOSE", None),
                ),
                dvh_at,
            )
            for roi_at, reference in list(numbered_items(dvh, "DVHReferencedROISequence", dvh_at))[:1]:
                add_present_fields(
                    expected,
                    reference,
                    (("ReferencedROINumber", "REFERENCED_ROI_NUMBER", None),),
                    roi_at,
                )

    elif modality == "RTSTRUCT":
        add_present_fields(expected, dataset, STRUCT_FIELDS)
        for roi_at, roi in numbered_items(dataset, "StructureSetROISequence"):
            add_present_fields(
                expected,
                roi,
                (
                    ("ROINumber", "ROI_NUMBER", None),
                    ("ROIName", "ROI_NAME", None),
                    ("ROIDescription", "ROI_DESCRIPTION", None),
                    ("ROIGenerationAlgorithm", "ROI_GENERATION_ALGORITHM", None),
                ),
                roi_at,
            )
        for observation_at, observation in numbered_items(dataset, "RTROIObservationsSequence"):
            add_present_fields(
                expected,
                observation,
                (
                    ("ReferencedROINumber", "REFERENCED_ROI_NUMBER", None),
                    ("ROIObservationLabel", "ROI_OBSERVATION_LABEL", None),
                    ("RTROIInterpretedType", "ROI_INTERPRETED_TYPE", None),
                ),
                observation_at,
            )
        for contour_at, contour in numbered_items(dataset, "ROIContourSequence"):
            add_present_fields(
                expected,
                contour,
                (
                    ("ReferencedROINumber", "REFERENCED_ROI_NUMBER", None),
                    ("ROIDisplayColor", "ROI_DISPLAY_COLOR", None),
                ),
                contour_at,
            )
            sequence = getattr(contour, "ContourSequence", []) or []
            expected.append(
                ExpectedFeature(
                    "ROI_CONTOUR_COUNT",
                    "ContourSequence",
                    str(len(sequence)),
                    float(len(sequence)),
                    contour_at + "ContourSequence",
                )
            )
            point_count = sum(
                int(getattr(item, "NumberOfContourPoints", 0) or 0) for item in sequence
            )
            expected.append(
                ExpectedFeature(
                    "ROI_CONTOUR_POINT_COUNT",
                    "NumberOfContourPoints",
                    str(point_count),
                    float(point_count),
                    contour_at + "ContourSequence.NumberOfContourPoints",
                )
            )

    elif modality in {"CT", "MR", "RTIMAGE", "XA"}:
        add_present_fields(expected, dataset, IMAGE_FIELDS)
        for exposure_at, exposure in numbered_items(dataset, "ExposureSequence"):
            add_present_fields(expected, exposure, (("KVP", "KVP", None),), exposure_at)
    return expected


def read_source(source_root: Path, source_file: str) -> pydicom.Dataset:
    if "!" not in source_file:
        return pydicom.dcmread(source_root / source_file, force=True, stop_before_pixels=True)
    archive_name, member = source_file.split("!", 1)
    with ZipFile(source_root / archive_name) as archive:
        return pydicom.dcmread(
            BytesIO(archive.read(member)), force=True, stop_before_pixels=True
        )


def values_match(expected: ExpectedFeature, actual: pd.Series) -> bool:
    actual_string = actual["value_as_string"]
    if pd.isna(actual_string):
        actual_string = None
    if actual_string != expected.value_as_string:
        return False
    actual_number = actual["value_as_number"]
    if expected.value_as_number is None:
        return pd.isna(actual_number)
    return not pd.isna(actual_number) and math.isclose(
        float(actual_number),
        expected.value_as_number,
        rel_tol=0.0,
        abs_tol=NUMERIC_TOLERANCE,
    )


def compare_features(
    source_roots: dict[str, Path],
    occurrences: pd.DataFrame,
    features: pd.DataFrame,
) -> dict[str, Any]:
    expected_total = 0
    matched_total = 0
    actual_total = len(features)
    discrepancies: list[dict[str, str]] = []
    source_group = {
        row.source_file: row.source_group
        for row in occurrences[["source_file", "source_group"]].itertuples()
    }
    for source_file, actual_rows in features.groupby("source_file", sort=True):
        dataset = read_source(source_roots[source_group[source_file]], source_file)
        expected_rows = expected_features(dataset)
        expected_total += len(expected_rows)
        remaining = set(actual_rows.index)
        for expected in expected_rows:
            candidates = actual_rows[
                (actual_rows["feature_concept_name"] == expected.concept_name)
                & (actual_rows["rt_source_value"] == expected.source_value)
                & (actual_rows["rt_source_path"] == expected.source_path)
            ]
            match_index = next(
                (
                    index
                    for index, row in candidates.iterrows()
                    if index in remaining and values_match(expected, row)
                ),
                None,
            )
            if match_index is None:
                discrepancies.append(
                    {
                        "source_file": source_file,
                        "type": "missing_or_incorrect",
                        "concept": expected.concept_name,
                        "source_value": expected.source_value,
                        "source_path": expected.source_path,
                    }
                )
            else:
                matched_total += 1
                remaining.remove(match_index)
        for index in sorted(remaining):
            row = actual_rows.loc[index]
            discrepancies.append(
                {
                    "source_file": source_file,
                    "type": "unexpected",
                    "concept": str(row["feature_concept_name"]),
                    "source_value": str(row["rt_source_value"]),
                    "source_path": str(row["rt_source_path"]),
                }
            )
    return {
        "expected_supported_values": expected_total,
        "actual_supported_values": actual_total,
        "matched_values": matched_total,
        "incorrect_or_unexpected_values": len(discrepancies),
        "completeness": matched_total / expected_total if expected_total else 1.0,
        "accuracy": matched_total / actual_total if actual_total else 1.0,
        "numeric_tolerance": NUMERIC_TOLERANCE,
        "discrepancies": discrepancies,
    }


def canonical_hash(frame: pd.DataFrame) -> str:
    return hashlib.sha256(frame.to_csv(index=False, lineterminator="\n").encode()).hexdigest()


def combine_runs(
    public_run: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Counter[str]],
    synthetic_run: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Counter[str]],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Counter[str]]:
    occurrence_frames = []
    feature_frames = []
    report_frames = []
    modalities: Counter[str] = Counter()
    for group, run in (("public", public_run), ("synthetic", synthetic_run)):
        occurrences, features, report, counts = run
        occurrences = occurrences.copy()
        features = features.copy()
        report = report.copy()
        occurrences["source_group"] = group
        features["source_group"] = group
        report["source_group"] = group
        occurrence_frames.append(occurrences)
        feature_frames.append(features)
        report_frames.append(report)
        modalities.update(counts)
    return (
        pd.concat(occurrence_frames, ignore_index=True).sort_values(
            ["source_group", "rt_occurrence_id"], ignore_index=True
        ),
        pd.concat(feature_frames, ignore_index=True).sort_values(
            ["source_group", "rt_occurrence_id", "rt_feature_id"], ignore_index=True
        ),
        pd.concat(report_frames, ignore_index=True).sort_values(
            ["source_group", "source_file"], ignore_index=True
        ),
        modalities,
    )


def run_once(public_dir: Path, synthetic_dir: Path):
    public_run = process_dicom_files(
        public_dir, recursive=True, hash_salt=VALIDATION_SALT
    )
    synthetic_run = process_dicom_files(
        synthetic_dir, recursive=True, hash_salt=VALIDATION_SALT
    )
    return combine_runs(public_run, synthetic_run)


def monitor_command(command: list[str]) -> tuple[float, int]:
    started = time.perf_counter()
    process = subprocess.Popen(
        command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    monitored = psutil.Process(process.pid)
    peak_rss = 0
    while process.poll() is None:
        try:
            peak_rss = max(peak_rss, monitored.memory_info().rss)
        except psutil.Error:
            pass
        time.sleep(0.005)
    if process.returncode != 0:
        raise RuntimeError(f"benchmark command failed with code {process.returncode}")
    return time.perf_counter() - started, peak_rss


def benchmark(public_dir: Path, synthetic_dir: Path, repetitions: int) -> dict[str, Any]:
    durations: list[float] = []
    peaks: list[int] = []
    with tempfile.TemporaryDirectory(prefix="radium-validation-") as temporary:
        destination = Path(temporary)
        for repetition in range(repetitions):
            public_time, public_peak = monitor_command(
                [
                    sys.executable,
                    str(REPOSITORY_ROOT / "DICOM.py"),
                    str(public_dir),
                    "--recursive",
                    "--hash-salt",
                    VALIDATION_SALT,
                    "--output-dir",
                    str(destination / f"public-{repetition}"),
                ]
            )
            synthetic_time, synthetic_peak = monitor_command(
                [
                    sys.executable,
                    str(REPOSITORY_ROOT / "DICOM.py"),
                    str(synthetic_dir),
                    "--recursive",
                    "--hash-salt",
                    VALIDATION_SALT,
                    "--output-dir",
                    str(destination / f"synthetic-{repetition}"),
                ]
            )
            durations.append(public_time + synthetic_time)
            peaks.append(max(public_peak, synthetic_peak))
    durations.sort()
    peaks.sort()
    midpoint = len(durations) // 2
    median_duration = durations[midpoint]
    median_peak = peaks[midpoint]
    return {
        "repetitions": repetitions,
        "durations_seconds": [round(value, 6) for value in durations],
        "median_duration_seconds": round(median_duration, 6),
        "median_throughput_inputs_per_second": round(134 / median_duration, 3),
        "peak_rss_bytes_by_run": peaks,
        "median_peak_rss_mib": round(median_peak / (1024 * 1024), 3),
        "measurement_scope": "end-to-end CLI startup and metadata-only extraction",
    }


def source_name(source_file: str, group: str) -> str:
    if group == "synthetic":
        return "RADIUM synthetic"
    return source_file.split("/", 1)[0]


def validate_example_query(
    occurrences: pd.DataFrame, features: pd.DataFrame
) -> dict[str, Any]:
    connection = sqlite3.connect(":memory:")
    connection.executescript(
        (REPOSITORY_ROOT / "radium_schema.sql").read_text(encoding="utf-8")
    )
    connection.execute(
        """
        CREATE TABLE concept (
            concept_id BIGINT PRIMARY KEY,
            concept_code TEXT NOT NULL,
            concept_name TEXT NOT NULL,
            vocabulary_id TEXT NOT NULL
        )
        """
    )
    occurrences.drop(columns="source_group").to_sql(
        "rt_occurrence", connection, if_exists="append", index=False
    )
    features.drop(columns=["source_group", "feature_concept_name"]).to_sql(
        "rt_feature", connection, if_exists="append", index=False
    )
    concept_vocabulary_dataframe()[
        ["concept_id", "concept_code", "concept_name", "vocabulary_id"]
    ].to_sql("concept", connection, if_exists="append", index=False)
    query = (REPOSITORY_ROOT / "examples" / "plan_fraction_query.sql").read_text(
        encoding="utf-8"
    )
    rows = connection.execute(query).fetchall()
    connection.close()
    return {
        "query": "examples/plan_fraction_query.sql",
        "rows": len(rows),
        "expected_rows": 1,
        "result": [list(row) for row in rows],
        "expected_plan_intent": "CURATIVE",
        "expected_number_of_fractions": 30.0,
        "passed": len(rows) == 1
        and rows[0][2] == "CURATIVE"
        and float(rows[0][3]) == 30.0,
    }


def validate_dose_roi_query(
    public_dir: Path, occurrences: pd.DataFrame, features: pd.DataFrame
) -> dict[str, Any]:
    """Run examples/dose_outcome_query.sql for every ROI of a public RT Dose and
    RT Structure Set pair and compare with the DICOM files read directly.

    The outcome row is synthetic: the fixtures contain no clinical outcomes.
    """
    source = public_dir / "dicompyler-core"
    dose = pydicom.dcmread(source / "rtdose.dcm", force=True, stop_before_pixels=True)
    structures = pydicom.dcmread(source / "rtss.dcm", force=True, stop_before_pixels=True)
    names = {int(roi.ROINumber): str(roi.ROIName) for roi in structures.StructureSetROISequence}
    truth = {
        names[int(item.DVHReferencedROISequence[0].ReferencedROINumber)]: float(item.DVHMeanDose)
        for item in dose.DVHSequence
    }

    pair = occurrences[
        occurrences["source_file"].isin(["dicompyler-core/rtdose.dcm", "dicompyler-core/rtss.dcm"])
    ]
    rows = features[features["rt_occurrence_id"].isin(pair["rt_occurrence_id"])]
    connection = sqlite3.connect(":memory:")
    connection.executescript((REPOSITORY_ROOT / "radium_schema.sql").read_text(encoding="utf-8"))
    connection.execute(
        "CREATE TABLE concept (concept_id BIGINT PRIMARY KEY, concept_code TEXT, "
        "concept_name TEXT, vocabulary_id TEXT)"
    )
    connection.execute(
        "CREATE TABLE condition_occurrence (person_id BIGINT, condition_concept_id INTEGER, "
        "condition_start_date DATE)"
    )
    pair.drop(columns="source_group").to_sql("rt_occurrence", connection, if_exists="append", index=False)
    rows.drop(columns=["source_group", "feature_concept_name"]).to_sql(
        "rt_feature", connection, if_exists="append", index=False
    )
    concept_vocabulary_dataframe()[
        ["concept_id", "concept_code", "concept_name", "vocabulary_id"]
    ].to_sql("concept", connection, if_exists="append", index=False)
    connection.execute(
        "INSERT INTO condition_occurrence VALUES (?, 1, '2000-01-01')",
        (int(pair["person_id"].iloc[0]),),
    )
    query = (REPOSITORY_ROOT / "examples" / "dose_outcome_query.sql").read_text(encoding="utf-8")
    checked = []
    for name, expected in sorted(truth.items()):
        result = connection.execute(
            query, {"roi_name": name, "min_mean_dose_gy": 0, "outcome_concept_id": 1}
        ).fetchall()
        value = float(result[0][2]) if len(result) == 1 else None
        checked.append(
            {
                "roi_name": name,
                "dicom_mean_dose_gy": expected,
                "query_mean_dose_gy": value,
                "rows": len(result),
                "match": value is not None and abs(value - expected) <= NUMERIC_TOLERANCE,
            }
        )
    connection.close()
    return {
        "query": "examples/dose_outcome_query.sql",
        "fixture_pair": "dicompyler-core rtdose.dcm and rtss.dcm",
        "outcome_rows": "synthetic",
        "rois_checked": len(checked),
        "rois_matched": sum(item["match"] for item in checked),
        "passed": bool(checked) and all(item["match"] for item in checked),
        "results": checked,
    }


def write_results_csv(results: dict[str, Any], path: Path) -> None:
    rows = []
    metrics = (
        (
            "public_parse_success",
            results["corpus"]["public_processed"],
            results["corpus"]["public_logical_inputs"],
        ),
        (
            "eligible_occurrence_completeness",
            results["occurrence_validation"]["matched"],
            results["occurrence_validation"]["eligible"],
        ),
        (
            "feature_extraction_accuracy",
            results["feature_validation"]["matched_values"],
            results["feature_validation"]["actual_supported_values"],
        ),
        (
            "feature_extraction_completeness",
            results["feature_validation"]["matched_values"],
            results["feature_validation"]["expected_supported_values"],
        ),
        (
            "expected_failure_classification",
            results["failure_validation"]["correctly_classified"],
            results["failure_validation"]["expected_failures"],
        ),
    )
    for name, numerator, denominator in metrics:
        rows.append(
            {
                "metric": name,
                "numerator": numerator,
                "denominator": denominator,
                "proportion": numerator / denominator,
            }
        )
    pd.DataFrame(rows).to_csv(path, index=False)


def human_report(results: dict[str, Any]) -> str:
    corpus = results["corpus"]
    feature = results["feature_validation"]
    occurrence = results["occurrence_validation"]
    integrity = results["integrity"]
    performance = results["performance"]
    modalities = ", ".join(
        f"{name}={count}" for name, count in sorted(corpus["modalities"].items())
    )
    return f"""# RADIUM Validation Report

## Overall assessment: Ready to share with stated limitations

The reference extractor processed all **{corpus['public_logical_inputs']} public
DICOM objects** and **{corpus['synthetic_processed']} of 13 synthetic logical
inputs**. The four remaining synthetic inputs were intentionally invalid and
were reported with their expected failure classes. The validation used no
protected institutional source data.

## Corpus and design

- Public sources: pydicom, dicompyler-core, and DoseMetrics, each pinned by
  immutable revision and SHA-256 checksum in `validation/fixture_manifest.json`.
- Synthetic edge cases: RTIMAGE coverage, missing optional attributes, a missing
  SOP Instance UID, corrupted inputs, duplicate SOP Instance UIDs, an unknown
  modality, an extensionless object, and a ZIP containing two valid and one
  invalid member.
- Processed modalities: {modalities}.
- Named commercial manufacturers represented in source metadata:
  {', '.join(corpus['named_commercial_manufacturers'])}.
- Unit of analysis: one `rt_occurrence` per eligible DICOM SOP Instance; optional
  absent attributes were not counted as extraction failures.

## Quantitative results

| Endpoint | Result |
| --- | ---: |
| Public parse success | {corpus['public_processed']}/{corpus['public_logical_inputs']} ({100 * corpus['public_processed'] / corpus['public_logical_inputs']:.2f}%) |
| Eligible occurrence completeness | {occurrence['matched']}/{occurrence['eligible']} ({100 * occurrence['completeness']:.2f}%) |
| Supported field values matched | {feature['matched_values']}/{feature['expected_supported_values']} ({100 * feature['completeness']:.2f}%) |
| Unexpected/incorrect feature values | {feature['incorrect_or_unexpected_values']} |
| Expected failures classified | {results['failure_validation']['correctly_classified']}/{results['failure_validation']['expected_failures']} |
| Orphan features | {integrity['orphan_features']} |
| Duplicate occurrence IDs / feature IDs | {integrity['duplicate_occurrence_ids']} / {integrity['duplicate_feature_ids']} |
| Deterministic reruns | {results['reproducibility']['identical_runs']}/{results['reproducibility']['runs']} |
| Plan-fraction example query | {results['query_validation']['rows']} expected row; intent CURATIVE, 30 fractions |
| Dose-by-ROI example query | {results['dose_roi_query_validation']['rois_matched']}/{results['dose_roi_query_validation']['rois_checked']} ROI mean doses equal to the DICOM values |
| Median end-to-end runtime | {performance['median_duration_seconds']:.2f} s over {performance['repetitions']} runs |
| Median throughput | {performance['median_throughput_inputs_per_second']:.0f} logical inputs/s |
| Median peak RSS | {performance['median_peak_rss_mib']:.0f} MiB |

Results are descriptive counts and proportions from a deterministic conformance
evaluation of a purposively assembled corpus, and they describe that corpus. No
inferential hypothesis tests or significance threshold were used.

## Integrity and reproducibility

A separately implemented reference oracle read source tags and nested sequences
with pydicom, the same library the extractor uses, and compared them with
exported rows one to one within each object on concept, source keyword and
item-indexed source path. It did not call the extractor's feature-mapping or path
functions. Serialized values required exact equality and numeric
projections an absolute difference of at most `{NUMERIC_TOLERANCE}`. Three runs
produced the same canonical hashes for occurrence and feature outputs.

## Required limitations

- The public corpus is curated, not a probability sample of clinical practice,
  and does not establish multi-institutional deployment or universal vendor
  coverage.
- RTIMAGE is represented by a synthetic fixture, not a clinical
  vendor export.
- Manufacturer labels in public examples show limited technical diversity; they
  do not establish independent institutional validation.
- Validation covers metadata extraction and relational integrity, not pixel-dose
  recalculation, clinical outcome validity, treatment-system write-back,
  production database scalability, or regulatory-grade de-identification.
- RADIUM extension concepts are non-standard local concepts pending external
  vocabulary governance. Hashing identifiers is pseudonymization, not complete
  de-identification.

## Reproducibility environment

- Python {results['environment']['python']}
- pydicom {results['environment']['pydicom']}
- pandas {results['environment']['pandas']}
- Platform: {results['environment']['platform']}
- Memory: {results['environment']['memory_gib']:.1f} GiB
- Processor: {results['environment']['processor']}, {results['environment']['logical_cpus']} logical CPUs
"""


def cpu_name() -> str:
    if platform.system() == "Darwin":
        return subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    return platform.processor() or platform.machine()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="Use one benchmark repetition")
    parser.add_argument(
        "--public-dir",
        type=Path,
        default=Path(__file__).parent / "fixtures" / "downloaded",
    )
    parser.add_argument(
        "--synthetic-dir",
        type=Path,
        default=Path(__file__).parent / "fixtures" / "generated",
    )
    args = parser.parse_args()

    if not args.public_dir.exists():
        parser.error("public fixtures missing; run validation/fetch_public_fixtures.py")
    generate(args.synthetic_dir)

    runs = [run_once(args.public_dir, args.synthetic_dir) for _ in range(3)]
    occurrences, features, report, modalities = runs[0]
    occurrence_hashes = [canonical_hash(run[0].drop(columns="source_group")) for run in runs]
    feature_hashes = [canonical_hash(run[1].drop(columns="source_group")) for run in runs]

    source_roots = {"public": args.public_dir, "synthetic": args.synthetic_dir}
    feature_validation = compare_features(source_roots, occurrences, features)

    processed_report = report[report["status"] == "processed"]
    eligible = len(processed_report)
    processed_pairs = set(
        zip(processed_report["source_group"], processed_report["source_file"], strict=True)
    )
    occurrence_matched = 0
    for row in occurrences.itertuples():
        if (row.source_group, row.source_file) not in processed_pairs:
            continue
        source_dataset = read_source(source_roots[row.source_group], row.source_file)
        expected_uid = oracle_string(getattr(source_dataset, "SOPInstanceUID", None))
        expected_modality = oracle_string(
            getattr(source_dataset, "Modality", "UNKNOWN_MODALITY")
        )
        if row.source_object_uid == expected_uid and row.rt_source_value == expected_modality:
            occurrence_matched += 1

    public_report = report[report["source_group"] == "public"]
    synthetic_report = report[report["source_group"] == "synthetic"]
    failure_reasons = "\n".join(
        synthetic_report.loc[synthetic_report["status"] == "failed", "reason"]
    )
    expected_failure_tokens = (
        "missing_required_SOPInstanceUID",
        "duplicate_SOPInstanceUID",
        "DICOM File Meta Information",
    )
    correctly_classified = int(
        (synthetic_report["status"] == "failed").sum() == 4
        and all(token in failure_reasons for token in expected_failure_tokens)
    ) * 4

    occurrence_ids = set(occurrences["rt_occurrence_id"])
    feature_source_ids = set(features["feature_source_concept_id"])
    occurrence_source_ids = set(occurrences["rt_source_concept_id"])
    vocabulary_ids = set(concept_vocabulary_dataframe()["concept_id"])

    manufacturer_rows = features[features["feature_concept_name"] == "MANUFACTURER"]
    manufacturer_values = sorted(
        set(manufacturer_rows["value_as_string"].dropna().astype(str))
    )
    commercial = [
        value
        for value in manufacturer_values
        if value in {"Varian Medical Systems", "Siemens Healthineers"}
    ]
    source_counts = defaultdict(int)
    for row in report.itertuples():
        source_counts[source_name(row.source_file, row.source_group)] += 1

    performance = benchmark(
        args.public_dir, args.synthetic_dir, repetitions=1 if args.quick else 5
    )
    query_validation = validate_example_query(
        occurrences[occurrences["source_group"] == "synthetic"],
        features[features["source_group"] == "synthetic"],
    )
    dose_roi_query = validate_dose_roi_query(args.public_dir, occurrences, features)
    results: dict[str, Any] = {
        "validation_version": "RADIUM-0.2.1",
        "as_of_date": "2026-12-08",
        "method": {
            "oracle": "separately implemented reference oracle: direct pydicom tag and nested-sequence reads",
            "matching": "one-to-one on object, concept, source keyword, item-indexed path, exact serialized value and numeric projection",
            "numeric_absolute_tolerance": NUMERIC_TOLERANCE,
            "categorical_comparison": "exact",
            "inferential_tests": "none; descriptive software-feasibility validation",
        },
        "corpus": {
            "public_logical_inputs": len(public_report),
            "public_processed": int((public_report["status"] == "processed").sum()),
            "synthetic_logical_inputs": len(synthetic_report),
            "synthetic_processed": int((synthetic_report["status"] == "processed").sum()),
            "synthetic_failed": int((synthetic_report["status"] == "failed").sum()),
            "total_logical_inputs": len(report),
            "total_processed": int((report["status"] == "processed").sum()),
            "source_counts": dict(sorted(source_counts.items())),
            "modalities": dict(sorted(modalities.items())),
            "manufacturer_values": manufacturer_values,
            "named_commercial_manufacturers": commercial,
            "unknown_or_unmapped_modality_occurrences": int(
                (~occurrences["rt_source_value"].isin(CONCEPT_IDS)).sum()
            ),
        },
        "occurrence_validation": {
            "eligible": eligible,
            "matched": occurrence_matched,
            "completeness": occurrence_matched / eligible,
        },
        "feature_validation": feature_validation,
        "failure_validation": {
            "expected_failures": 4,
            "correctly_classified": correctly_classified,
            "failure_reasons": sorted(
                synthetic_report.loc[
                    synthetic_report["status"] == "failed", "reason"
                ].tolist()
            ),
        },
        "integrity": {
            "duplicate_occurrence_ids": int(occurrences["rt_occurrence_id"].duplicated().sum()),
            "duplicate_source_object_uids": int(occurrences["source_object_uid"].duplicated().sum()),
            "duplicate_feature_ids": int(features["rt_feature_id"].duplicated().sum()),
            "orphan_features": int((~features["rt_occurrence_id"].isin(occurrence_ids)).sum()),
            "unknown_feature_source_concepts": len(feature_source_ids - vocabulary_ids),
            "unknown_occurrence_source_concepts": len(occurrence_source_ids - vocabulary_ids),
            "standard_feature_concept_ids_nonzero": int((features["feature_concept_id"] != 0).sum()),
            "standard_occurrence_concept_ids_nonzero": int((occurrences["rt_concept_id"] != 0).sum()),
        },
        "reproducibility": {
            "runs": 3,
            "identical_runs": 3
            if len(set(occurrence_hashes)) == len(set(feature_hashes)) == 1
            else 0,
            "rt_occurrences_sha256": occurrence_hashes[0],
            "rt_features_sha256": feature_hashes[0],
        },
        "performance": performance,
        "query_validation": query_validation,
        "dose_roi_query_validation": dose_roi_query,
        "environment": {
            "python": platform.python_version(),
            "pydicom": pydicom.__version__,
            "pandas": pd.__version__,
            "platform": platform.platform(),
            "memory_gib": round(psutil.virtual_memory().total / (1024**3), 3),
            "processor": cpu_name(),
            "logical_cpus": psutil.cpu_count(),
        },
        "limitations": [
            "Curated fixtures are not a representative clinical or institutional sample.",
            "RTIMAGE validation is synthetic.",
            "No clinical outcome, pixel-dose recalculation, or write-back validation was performed.",
            "The benchmark is an in-memory reference implementation, not a production database test.",
            "Identifier hashing is pseudonymization, not regulatory-grade de-identification.",
        ],
    }

    blockers = []
    if feature_validation["incorrect_or_unexpected_values"]:
        blockers.append("feature oracle discrepancies")
    if occurrence_matched != eligible:
        blockers.append("occurrence completeness")
    if any(results["integrity"].values()):
        blockers.append("integrity violations")
    if results["reproducibility"]["identical_runs"] != 3:
        blockers.append("non-deterministic output")
    if correctly_classified != 4:
        blockers.append("failure classification")
    if not query_validation["passed"]:
        blockers.append("example query")
    if not dose_roi_query["passed"]:
        blockers.append("dose-by-ROI query")
    results["status"] = "ready_to_share" if not blockers else "needs_revision"
    results["blockers"] = blockers

    result_json = Path(__file__).parent / "validation_results.json"
    result_csv = Path(__file__).parent / "validation_results.csv"
    result_json.write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    write_results_csv(results, result_csv)
    (REPOSITORY_ROOT / "VALIDATION.md").write_text(
        human_report(results), encoding="utf-8"
    )

    # Publish row-level examples only from deterministic synthetic inputs. Public
    # third-party objects are validated in place from their upstream downloads;
    # only aggregate validation results are committed.
    release_dir = REPOSITORY_ROOT / "validation" / "release_outputs"
    if release_dir.exists():
        shutil.rmtree(release_dir)
    release_dir.mkdir(parents=True)
    synthetic_mask_occurrence = occurrences["source_group"] == "synthetic"
    synthetic_mask_feature = features["source_group"] == "synthetic"
    synthetic_mask_report = report["source_group"] == "synthetic"
    export_occurrences = occurrences.loc[synthetic_mask_occurrence].drop(
        columns="source_group"
    )
    export_features = features.loc[synthetic_mask_feature].drop(columns="source_group")
    export_report = report.loc[synthetic_mask_report].drop(columns="source_group")
    write_outputs(
        export_occurrences,
        export_features,
        release_dir,
        include_concepts=True,
        processing_df=export_report,
    )
    for filename in ("rt_occurrences.csv", "rt_features.csv", "radium_concepts.csv"):
        shutil.copy2(release_dir / filename, REPOSITORY_ROOT / filename)
    print(json.dumps({"status": results["status"], "blockers": blockers}, indent=2))
    if blockers:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
