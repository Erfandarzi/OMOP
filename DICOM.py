"""RADIUM DICOM-RT extraction reference implementation.

This script maps exported DICOM and DICOM-RT objects into two flat tables that
mirror the RADIUM manuscript:

* rt_occurrence: one row per radiotherapy-related DICOM object or event
* rt_feature: extracted object attributes linked to each occurrence

The implementation is intentionally conservative. It preserves source values,
uses versioned non-standard extension concepts, and emits CSV and JSON artifacts
suitable for validation or loading into a relational database. It is a reference
implementation, not a production clinical ETL system.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import time
import warnings
from collections import Counter
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable, Iterator
from zipfile import ZipFile

import pandas as pd

warnings.filterwarnings(
    "ignore",
    message="A download failure occurred while attempting to retrieve.*",
    category=UserWarning,
    module="pydicom.data.data_manager",
)

import pydicom


LOGGER = logging.getLogger("radium")
VOCABULARY_VERSION = "RADIUM-0.2.0"
CUSTOM_CONCEPT_START = 2_000_000_001


_LEGACY_CONCEPT_IDS: dict[str, int] = {
    # DICOM modalities and occurrence classes
    "RTPLAN": 1000,
    "RTDOSE": 1001,
    "RTSTRUCT": 1002,
    "RTIMAGE": 1003,
    "CT": 1004,
    "MR": 1005,
    "RTRECORD": 1006,
    "REG": 1007,
    "SR": 1008,
    "XA": 1009,
    "OT": 1010,
    "UNKNOWN_MODALITY": 1011,
    # Units and general concepts
    "GY": 1100,
    "CGY": 1101,
    "MM": 1102,
    "CM3": 1103,
    "FRACTION": 1104,
    "DEGREE": 1105,
    "MU": 1106,
    "KVP": 1107,
    # RT Plan
    "PLAN_LABEL": 1200,
    "PLAN_NAME": 1201,
    "PLAN_DESCRIPTION": 1202,
    "PLAN_DATE": 1203,
    "PLAN_TIME": 1204,
    "PLAN_INTENT": 1205,
    "PLAN_GEOMETRY": 1206,
    "PRESCRIPTION_DESCRIPTION": 1207,
    "NUMBER_OF_FRACTIONS_PLANNED": 1208,
    "FRACTION_GROUP_NUMBER": 1209,
    "NUMBER_OF_BEAMS": 1210,
    "NUMBER_OF_BRACHY_APPLICATION_SETUPS": 1211,
    "BEAM_NUMBER": 1212,
    "BEAM_NAME": 1213,
    "BEAM_DESCRIPTION": 1214,
    "RADIATION_TYPE": 1215,
    "BEAM_TYPE": 1216,
    "TREATMENT_MACHINE": 1217,
    "PRIMARY_DOSIMETER_UNIT": 1218,
    "BEAM_MU": 1219,
    "NUMBER_OF_CONTROL_POINTS": 1220,
    "CONTROL_POINT_GANTRY_ANGLE": 1221,
    "CONTROL_POINT_COLLIMATOR_ANGLE": 1222,
    "CONTROL_POINT_COUCH_ANGLE": 1223,
    # RT Dose
    "DOSE_TYPE": 1300,
    "DOSE_SUMMATION_TYPE": 1301,
    "DOSE_GRID_SCALING": 1302,
    "DOSE_UNITS": 1303,
    "GRID_FRAME_OFFSET_VECTOR_LENGTH": 1304,
    "DVH_TYPE": 1305,
    "DVH_DOSE_UNITS": 1306,
    "DVH_VOLUME_UNITS": 1307,
    "DVH_MINIMUM_DOSE": 1308,
    "DVH_MAXIMUM_DOSE": 1309,
    "DVH_MEAN_DOSE": 1310,
    "REFERENCED_ROI_NUMBER": 1311,
    # RT Structure Set
    "STRUCTURE_SET_LABEL": 1400,
    "STRUCTURE_SET_NAME": 1401,
    "STRUCTURE_SET_DESCRIPTION": 1402,
    "STRUCTURE_SET_DATE": 1403,
    "STRUCTURE_SET_TIME": 1404,
    "ROI_NUMBER": 1405,
    "ROI_NAME": 1406,
    "ROI_DESCRIPTION": 1407,
    "ROI_GENERATION_ALGORITHM": 1408,
    "ROI_INTERPRETED_TYPE": 1409,
    "ROI_OBSERVATION_LABEL": 1410,
    "ROI_CONTOUR_COUNT": 1411,
    "ROI_CONTOUR_POINT_COUNT": 1412,
    "ROI_DISPLAY_COLOR": 1413,
    # Image and geometry
    "IMAGE_TYPE": 1500,
    "PIXEL_SPACING": 1501,
    "SLICE_THICKNESS": 1502,
    "IMAGE_POSITION_PATIENT": 1503,
    "IMAGE_ORIENTATION_PATIENT": 1504,
    "PATIENT_POSITION": 1505,
    "RT_IMAGE_PLANE": 1506,
    "RT_IMAGE_POSITION": 1507,
    "IMAGE_PLANE_PIXEL_SPACING": 1508,
    "GANTRY_ANGLE": 1509,
    "PATIENT_SUPPORT_ANGLE": 1510,
    "TABLE_TOP_VERTICAL_POSITION": 1511,
    "TABLE_TOP_LONGITUDINAL_POSITION": 1512,
    "TABLE_TOP_LATERAL_POSITION": 1513,
    "TABLE_TOP_PITCH_ANGLE": 1514,
    "TABLE_TOP_ROLL_ANGLE": 1515,
    "SAD": 1516,
    "SID": 1517,
    # Patient, study, series, equipment metadata
    "PATIENT_SEX": 1600,
    "PATIENT_AGE": 1601,
    "PATIENT_SIZE": 1602,
    "PATIENT_WEIGHT": 1603,
    "STUDY_INSTANCE_UID": 1604,
    "STUDY_DATE": 1605,
    "STUDY_TIME": 1606,
    "STUDY_DESCRIPTION": 1607,
    "SERIES_INSTANCE_UID": 1608,
    "SERIES_NUMBER": 1609,
    "SERIES_DESCRIPTION": 1610,
    "MANUFACTURER": 1611,
    "MANUFACTURER_MODEL_NAME": 1612,
    "SOFTWARE_VERSIONS": 1613,
    "INSTITUTION_NAME": 1614,
    "INSTITUTIONAL_DEPARTMENT_NAME": 1615,
    "REFERRING_PHYSICIAN_NAME": 1616,
    "OPERATORS_NAME": 1617,
    "APPROVAL_STATUS": 1618,
    "REVIEW_DATE": 1619,
    "REVIEW_TIME": 1620,
    "REVIEWER_NAME": 1621,
}

# OHDSI reserves identifiers above 2 billion for locally created concepts.
# RADIUM concepts are deliberately non-standard extensions until they complete
# external vocabulary governance; source values are retained for auditability.
CONCEPT_IDS: dict[str, int] = {
    concept_name: CUSTOM_CONCEPT_START + index
    for index, (concept_name, _) in enumerate(
        sorted(_LEGACY_CONCEPT_IDS.items(), key=lambda item: item[1])
    )
}
SUPPORTED_MODALITIES = {
    "RTPLAN",
    "RTDOSE",
    "RTSTRUCT",
    "RTIMAGE",
    "CT",
    "MR",
    "RTRECORD",
    "REG",
    "SR",
    "XA",
    "OT",
}


RT_OCCURRENCE_COLUMNS = [
    "rt_occurrence_id",
    "person_id",
    "visit_occurrence_id",
    "rt_concept_id",
    "rt_start_datetime",
    "rt_end_datetime",
    "rt_type_concept_id",
    "rt_source_concept_id",
    "rt_source_value",
    "source_object_uid",
    "source_file",
]


RT_FEATURE_COLUMNS = [
    "rt_feature_id",
    "rt_occurrence_id",
    "feature_concept_id",
    "feature_concept_name",
    "value_as_string",
    "value_as_number",
    "value_as_concept_id",
    "unit_concept_id",
    "feature_source_concept_id",
    "unit_source_concept_id",
    "feature_date",
    "feature_datetime",
    "feature_type_concept_id",
    "rt_source_value",
    "source_file",
]


CONCEPT_COLUMNS = [
    "concept_id",
    "concept_name",
    "domain_id",
    "vocabulary_id",
    "concept_class_id",
    "standard_concept",
    "concept_code",
    "valid_start_date",
    "valid_end_date",
    "invalid_reason",
    "vocabulary_version",
]

PROCESSING_REPORT_COLUMNS = [
    "source_file",
    "status",
    "reason",
    "read_mode",
    "mapping_status",
    "modality",
    "sop_instance_uid",
    "occurrence_rows",
    "feature_rows",
    "elapsed_ms",
]


@dataclass(frozen=True)
class ExtractionContext:
    source_file: str
    hash_salt: str


def stable_id(*parts: Any, salt: str) -> int:
    """Generate a stable positive integer ID from source identifiers."""
    payload = "|".join("" if part is None else str(part) for part in parts)
    digest = hashlib.sha256(f"{salt}|{payload}".encode("utf-8")).hexdigest()
    return int(digest[:15], 16)


def stringify(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(stringify(item) or "" for item in value) + "]"
    if hasattr(value, "__iter__") and not isinstance(value, (str, dict)):
        try:
            return "[" + ", ".join(stringify(item) or "" for item in list(value)) + "]"
        except TypeError:
            pass
    return str(value)


def numeric_value(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return numeric_value(value[0]) if value else None
    if hasattr(value, "__iter__") and not isinstance(value, (str, bytes, dict)):
        try:
            values = list(value)
            return numeric_value(values[0]) if values else None
        except TypeError:
            pass
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def get_value(ds: pydicom.Dataset, keyword: str, default: Any = None) -> Any:
    return getattr(ds, keyword, default)


def format_dicom_date(value: Any) -> str | None:
    raw = stringify(value)
    if not raw or len(raw) < 8 or not raw[:8].isdigit():
        return raw
    return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"


def format_dicom_time(value: Any) -> str | None:
    raw = stringify(value)
    if not raw:
        return None
    compact = raw.replace(":", "")
    whole, separator, fraction = compact.partition(".")
    if not whole.isdigit():
        return raw
    padded = whole.ljust(6, "0")
    formatted = f"{padded[:2]}:{padded[2:4]}:{padded[4:6]}"
    return f"{formatted}.{fraction}" if separator else formatted


def dicom_datetime(ds: pydicom.Dataset) -> str | None:
    date = get_value(ds, "StudyDate") or get_value(ds, "SeriesDate") or get_value(ds, "ContentDate")
    time = get_value(ds, "StudyTime") or get_value(ds, "SeriesTime") or get_value(ds, "ContentTime")
    if not date:
        return None
    formatted_date = format_dicom_date(date)
    formatted_time = format_dicom_time(time)
    if not formatted_time:
        return formatted_date
    timezone_offset = stringify(get_value(ds, "TimezoneOffsetFromUTC"))
    timezone_suffix = ""
    if timezone_offset and len(timezone_offset) == 5 and timezone_offset[0] in "+-":
        timezone_suffix = f"{timezone_offset[:3]}:{timezone_offset[3:]}"
    return f"{formatted_date}T{formatted_time}{timezone_suffix}"


def dicom_date(ds: pydicom.Dataset) -> str | None:
    value = get_value(ds, "StudyDate") or get_value(ds, "SeriesDate") or get_value(ds, "ContentDate")
    return format_dicom_date(value)


def read_dicom_stream(stream: Any, *, stop_before_pixels: bool = True) -> pydicom.Dataset:
    """Read Part 10 or a recognizable raw DICOM dataset.

    A forced read is accepted only when core DICOM identity attributes are
    present, preventing arbitrary files from being treated as DICOM objects.
    """
    try:
        dataset = pydicom.dcmread(stream, force=False, stop_before_pixels=stop_before_pixels)
        dataset.__dict__["_radium_read_mode"] = "part10"
        return dataset
    except Exception as strict_error:
        if hasattr(stream, "seek"):
            stream.seek(0)
        dataset = pydicom.dcmread(stream, force=True, stop_before_pixels=stop_before_pixels)
        recognizable = sum(
            hasattr(dataset, keyword)
            for keyword in ("SOPClassUID", "SOPInstanceUID", "Modality")
        )
        if recognizable < 2:
            raise strict_error
        dataset.__dict__["_radium_read_mode"] = "raw_dataset"
        return dataset


def iter_dicom_inputs(
    path: Path,
    *,
    source_root: Path,
    stop_before_pixels: bool = True,
) -> Iterator[tuple[str, pydicom.Dataset | None, Exception | None]]:
    """Yield every readable member represented by a candidate path.

    ZIP member names are normalized to POSIX-style relative provenance tokens.
    The caller records individual member failures rather than losing the archive.
    """
    relative_path = path.resolve().relative_to(source_root.resolve()).as_posix()
    if path.suffix.lower() != ".zip":
        try:
            yield relative_path, read_dicom_stream(
                path, stop_before_pixels=stop_before_pixels
            ), None
        except Exception as exc:
            yield relative_path, None, exc
        return

    with ZipFile(path, "r") as archive:
        members = sorted(member for member in archive.namelist() if not member.endswith("/"))
        if not members:
            raise ValueError("empty_zip_archive")
        for member in members:
            source_token = f"{relative_path}!{Path(member).as_posix()}"
            try:
                payload = archive.read(member)
                yield (
                    source_token,
                    read_dicom_stream(BytesIO(payload), stop_before_pixels=stop_before_pixels),
                    None,
                )
            except Exception as exc:
                yield source_token, None, exc


def iter_candidate_files(input_dir: Path, *, recursive: bool) -> Iterable[Path]:
    paths = input_dir.rglob("*") if recursive else input_dir.iterdir()
    for path in paths:
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix in {"", ".dcm", ".dicom", ".ima", ".zip"}:
            yield path


def occurrence_from_dataset(ds: pydicom.Dataset, context: ExtractionContext) -> dict[str, Any]:
    sop_instance_uid = get_value(ds, "SOPInstanceUID", context.source_file)
    patient_id = get_value(ds, "PatientID", "unknown_patient")
    visit_key = (
        patient_id,
        get_value(ds, "StudyInstanceUID"),
        get_value(ds, "StudyDate"),
    )
    modality = get_value(ds, "Modality", "UNKNOWN_MODALITY")

    return {
        "rt_occurrence_id": stable_id(sop_instance_uid, salt=context.hash_salt),
        "person_id": stable_id(patient_id, salt=context.hash_salt),
        "visit_occurrence_id": stable_id(*visit_key, salt=context.hash_salt),
        "rt_concept_id": 0,
        "rt_start_datetime": dicom_datetime(ds),
        "rt_end_datetime": dicom_datetime(ds),
        "rt_type_concept_id": 0,
        "rt_source_concept_id": CONCEPT_IDS.get(
            modality, CONCEPT_IDS["UNKNOWN_MODALITY"]
        ),
        "rt_source_value": modality,
        "source_object_uid": stringify(get_value(ds, "SOPInstanceUID")),
        "source_file": context.source_file,
    }


def feature_row(
    ds: pydicom.Dataset,
    context: ExtractionContext,
    concept_name: str,
    value: Any,
    *,
    occurrence_id: int,
    row_key: Any = None,
    unit_concept_name: str | None = None,
    value_as_concept_id: int | None = None,
    source_value: str | None = None,
) -> dict[str, Any]:
    concept_id = CONCEPT_IDS[concept_name]
    unit_concept_id = CONCEPT_IDS.get(unit_concept_name) if unit_concept_name else None
    return {
        "rt_feature_id": stable_id(
            occurrence_id,
            concept_name,
            row_key if row_key is not None else stringify(value),
            salt=context.hash_salt,
        ),
        "rt_occurrence_id": occurrence_id,
        "feature_concept_id": 0,
        "feature_concept_name": concept_name,
        "value_as_string": stringify(value),
        "value_as_number": numeric_value(value),
        "value_as_concept_id": value_as_concept_id,
        "unit_concept_id": 0 if unit_concept_id is not None else None,
        "feature_source_concept_id": concept_id,
        "unit_source_concept_id": unit_concept_id,
        "feature_date": dicom_date(ds),
        "feature_datetime": dicom_datetime(ds),
        "feature_type_concept_id": 0,
        "rt_source_value": source_value,
        "source_file": context.source_file,
    }


def add_dataset_attributes(
    features: list[dict[str, Any]],
    ds: pydicom.Dataset,
    context: ExtractionContext,
    occurrence_id: int,
    attributes: Iterable[tuple[str, str, str | None]],
) -> None:
    for keyword, concept_name, unit in attributes:
        if hasattr(ds, keyword):
            features.append(
                feature_row(
                    ds,
                    context,
                    concept_name,
                    get_value(ds, keyword),
                    occurrence_id=occurrence_id,
                    row_key=keyword,
                    unit_concept_name=unit,
                    source_value=keyword,
                )
            )


def extract_common_metadata(
    ds: pydicom.Dataset,
    context: ExtractionContext,
    occurrence_id: int,
) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    add_dataset_attributes(
        features,
        ds,
        context,
        occurrence_id,
        [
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
        ],
    )
    return features


def extract_rt_plan(
    ds: pydicom.Dataset,
    context: ExtractionContext,
    occurrence_id: int,
) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    add_dataset_attributes(
        features,
        ds,
        context,
        occurrence_id,
        [
            ("RTPlanLabel", "PLAN_LABEL", None),
            ("RTPlanName", "PLAN_NAME", None),
            ("RTPlanDescription", "PLAN_DESCRIPTION", None),
            ("RTPlanDate", "PLAN_DATE", None),
            ("RTPlanTime", "PLAN_TIME", None),
            ("PlanIntent", "PLAN_INTENT", None),
            ("RTPlanGeometry", "PLAN_GEOMETRY", None),
            ("PrescriptionDescription", "PRESCRIPTION_DESCRIPTION", None),
        ],
    )

    beam_metersets: dict[str, Any] = {}
    for group_index, group in enumerate(get_value(ds, "FractionGroupSequence", []) or []):
        for keyword, concept_name, unit in [
            ("FractionGroupNumber", "FRACTION_GROUP_NUMBER", None),
            ("NumberOfFractionsPlanned", "NUMBER_OF_FRACTIONS_PLANNED", "FRACTION"),
            ("NumberOfBeams", "NUMBER_OF_BEAMS", None),
            ("NumberOfBrachyApplicationSetups", "NUMBER_OF_BRACHY_APPLICATION_SETUPS", None),
        ]:
            if hasattr(group, keyword):
                features.append(
                    feature_row(
                        ds,
                        context,
                        concept_name,
                        get_value(group, keyword),
                        occurrence_id=occurrence_id,
                        row_key=f"FractionGroupSequence[{group_index}].{keyword}",
                        unit_concept_name=unit,
                        source_value=keyword,
                    )
                )
        for referenced_beam in get_value(group, "ReferencedBeamSequence", []) or []:
            referenced_number = stringify(get_value(referenced_beam, "ReferencedBeamNumber"))
            if referenced_number is not None and hasattr(referenced_beam, "BeamMeterset"):
                beam_metersets[referenced_number] = get_value(referenced_beam, "BeamMeterset")

    for beam_index, beam in enumerate(get_value(ds, "BeamSequence", []) or []):
        beam_number = get_value(beam, "BeamNumber", beam_index + 1)
        for keyword, concept_name, unit in [
            ("BeamNumber", "BEAM_NUMBER", None),
            ("BeamName", "BEAM_NAME", None),
            ("BeamDescription", "BEAM_DESCRIPTION", None),
            ("RadiationType", "RADIATION_TYPE", None),
            ("BeamType", "BEAM_TYPE", None),
            ("TreatmentMachineName", "TREATMENT_MACHINE", None),
            ("PrimaryDosimeterUnit", "PRIMARY_DOSIMETER_UNIT", None),
            ("NumberOfControlPoints", "NUMBER_OF_CONTROL_POINTS", None),
        ]:
            if hasattr(beam, keyword):
                features.append(
                    feature_row(
                        ds,
                        context,
                        concept_name,
                        get_value(beam, keyword),
                        occurrence_id=occurrence_id,
                        row_key=f"BeamSequence[{beam_number}].{keyword}",
                        unit_concept_name=unit,
                        source_value=keyword,
                    )
                )

        beam_meterset = beam_metersets.get(stringify(beam_number))
        if beam_meterset is not None:
            features.append(
                feature_row(
                    ds,
                    context,
                    "BEAM_MU",
                    beam_meterset,
                    occurrence_id=occurrence_id,
                    row_key=f"BeamSequence[{beam_number}].BeamMeterset",
                    unit_concept_name="MU",
                    source_value="FractionGroupSequence.ReferencedBeamSequence.BeamMeterset",
                )
            )

        for cp_index, cp in enumerate(get_value(beam, "ControlPointSequence", []) or []):
            for keyword, concept_name in [
                ("GantryAngle", "CONTROL_POINT_GANTRY_ANGLE"),
                ("BeamLimitingDeviceAngle", "CONTROL_POINT_COLLIMATOR_ANGLE"),
                ("PatientSupportAngle", "CONTROL_POINT_COUCH_ANGLE"),
            ]:
                if hasattr(cp, keyword):
                    features.append(
                        feature_row(
                            ds,
                            context,
                            concept_name,
                            get_value(cp, keyword),
                            occurrence_id=occurrence_id,
                            row_key=f"BeamSequence[{beam_number}].ControlPointSequence[{cp_index}].{keyword}",
                            unit_concept_name="DEGREE",
                            source_value=keyword,
                        )
                    )
    return features


def extract_rt_dose(
    ds: pydicom.Dataset,
    context: ExtractionContext,
    occurrence_id: int,
) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    add_dataset_attributes(
        features,
        ds,
        context,
        occurrence_id,
        [
            ("DoseType", "DOSE_TYPE", None),
            ("DoseSummationType", "DOSE_SUMMATION_TYPE", None),
            ("DoseGridScaling", "DOSE_GRID_SCALING", None),
            ("DoseUnits", "DOSE_UNITS", None),
        ],
    )

    if hasattr(ds, "GridFrameOffsetVector"):
        features.append(
            feature_row(
                ds,
                context,
                "GRID_FRAME_OFFSET_VECTOR_LENGTH",
                len(ds.GridFrameOffsetVector),
                occurrence_id=occurrence_id,
                row_key="GridFrameOffsetVector.length",
                source_value="GridFrameOffsetVector",
            )
        )

    for dvh_index, dvh in enumerate(get_value(ds, "DVHSequence", []) or []):
        referenced_roi_sequence = get_value(dvh, "DVHReferencedROISequence", []) or []
        roi_item = referenced_roi_sequence[0] if referenced_roi_sequence else None
        roi_ref = get_value(roi_item, "ReferencedROINumber") if roi_item else None
        for keyword, concept_name, unit in [
            ("DVHType", "DVH_TYPE", None),
            ("DoseUnits", "DVH_DOSE_UNITS", None),
            ("DVHVolumeUnits", "DVH_VOLUME_UNITS", None),
            ("DVHMinimumDose", "DVH_MINIMUM_DOSE", "GY"),
            ("DVHMaximumDose", "DVH_MAXIMUM_DOSE", "GY"),
            ("DVHMeanDose", "DVH_MEAN_DOSE", "GY"),
        ]:
            if hasattr(dvh, keyword):
                features.append(
                    feature_row(
                        ds,
                        context,
                        concept_name,
                        get_value(dvh, keyword),
                        occurrence_id=occurrence_id,
                        row_key=f"DVHSequence[{dvh_index}].ROI[{roi_ref}].{keyword}",
                        unit_concept_name=unit,
                        source_value=keyword,
                    )
                )
        if roi_ref is not None:
            features.append(
                feature_row(
                    ds,
                    context,
                    "REFERENCED_ROI_NUMBER",
                    roi_ref,
                    occurrence_id=occurrence_id,
                    row_key=f"DVHSequence[{dvh_index}].ReferencedROINumber",
                    source_value="ReferencedROINumber",
                )
            )
    return features


def extract_rt_struct(
    ds: pydicom.Dataset,
    context: ExtractionContext,
    occurrence_id: int,
) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    add_dataset_attributes(
        features,
        ds,
        context,
        occurrence_id,
        [
            ("StructureSetLabel", "STRUCTURE_SET_LABEL", None),
            ("StructureSetName", "STRUCTURE_SET_NAME", None),
            ("StructureSetDescription", "STRUCTURE_SET_DESCRIPTION", None),
            ("StructureSetDate", "STRUCTURE_SET_DATE", None),
            ("StructureSetTime", "STRUCTURE_SET_TIME", None),
        ],
    )

    for roi in get_value(ds, "StructureSetROISequence", []) or []:
        roi_number = get_value(roi, "ROINumber")
        for keyword, concept_name in [
            ("ROINumber", "ROI_NUMBER"),
            ("ROIName", "ROI_NAME"),
            ("ROIDescription", "ROI_DESCRIPTION"),
            ("ROIGenerationAlgorithm", "ROI_GENERATION_ALGORITHM"),
        ]:
            if hasattr(roi, keyword):
                features.append(
                    feature_row(
                        ds,
                        context,
                        concept_name,
                        get_value(roi, keyword),
                        occurrence_id=occurrence_id,
                        row_key=f"StructureSetROISequence[{roi_number}].{keyword}",
                        source_value=keyword,
                    )
                )

    for observation in get_value(ds, "RTROIObservationsSequence", []) or []:
        roi_number = get_value(observation, "ReferencedROINumber")
        for keyword, concept_name in [
            ("ROIObservationLabel", "ROI_OBSERVATION_LABEL"),
            ("RTROIInterpretedType", "ROI_INTERPRETED_TYPE"),
        ]:
            if hasattr(observation, keyword):
                features.append(
                    feature_row(
                        ds,
                        context,
                        concept_name,
                        get_value(observation, keyword),
                        occurrence_id=occurrence_id,
                        row_key=f"RTROIObservationsSequence[{roi_number}].{keyword}",
                        source_value=keyword,
                    )
                )

    for contour in get_value(ds, "ROIContourSequence", []) or []:
        roi_number = get_value(contour, "ReferencedROINumber")
        contour_sequence = get_value(contour, "ContourSequence", []) or []
        if hasattr(contour, "ROIDisplayColor"):
            features.append(
                feature_row(
                    ds,
                    context,
                    "ROI_DISPLAY_COLOR",
                    get_value(contour, "ROIDisplayColor"),
                    occurrence_id=occurrence_id,
                    row_key=f"ROIContourSequence[{roi_number}].ROIDisplayColor",
                    source_value="ROIDisplayColor",
                )
            )
        features.append(
            feature_row(
                ds,
                context,
                "ROI_CONTOUR_COUNT",
                len(contour_sequence),
                occurrence_id=occurrence_id,
                row_key=f"ROIContourSequence[{roi_number}].ContourSequence.length",
                source_value="ContourSequence",
            )
        )
        point_count = 0
        for item in contour_sequence:
            point_count += int(get_value(item, "NumberOfContourPoints", 0) or 0)
        features.append(
            feature_row(
                ds,
                context,
                "ROI_CONTOUR_POINT_COUNT",
                point_count,
                occurrence_id=occurrence_id,
                row_key=f"ROIContourSequence[{roi_number}].ContourPoints.total",
                source_value="NumberOfContourPoints",
            )
        )
    return features


def extract_image_or_setup(
    ds: pydicom.Dataset,
    context: ExtractionContext,
    occurrence_id: int,
) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    add_dataset_attributes(
        features,
        ds,
        context,
        occurrence_id,
        [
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
        ],
    )

    for exposure_index, exposure in enumerate(get_value(ds, "ExposureSequence", []) or []):
        if hasattr(exposure, "KVP"):
            features.append(
                feature_row(
                    ds,
                    context,
                    "KVP",
                    get_value(exposure, "KVP"),
                    occurrence_id=occurrence_id,
                    row_key=f"ExposureSequence[{exposure_index}].KVP",
                    unit_concept_name="KVP",
                    source_value="KVP",
                )
            )
    return features


def extract_features(
    ds: pydicom.Dataset,
    context: ExtractionContext,
    occurrence_id: int,
) -> list[dict[str, Any]]:
    modality = get_value(ds, "Modality", "UNKNOWN_MODALITY")
    features = extract_common_metadata(ds, context, occurrence_id)

    if modality == "RTPLAN":
        features.extend(extract_rt_plan(ds, context, occurrence_id))
    elif modality == "RTDOSE":
        features.extend(extract_rt_dose(ds, context, occurrence_id))
    elif modality == "RTSTRUCT":
        features.extend(extract_rt_struct(ds, context, occurrence_id))
    elif modality in {"CT", "MR", "RTIMAGE", "XA"}:
        features.extend(extract_image_or_setup(ds, context, occurrence_id))

    return features


def process_dicom_files(
    input_dir: Path,
    *,
    recursive: bool = False,
    include_unknown: bool = True,
    hash_salt: str,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Counter[str]]:
    occurrences: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []
    modality_counts: Counter[str] = Counter()
    processing_rows: list[dict[str, Any]] = []
    seen_sop_uids: set[str] = set()

    for path in sorted(iter_candidate_files(input_dir, recursive=recursive)):
        try:
            inputs = iter_dicom_inputs(path, source_root=input_dir)
        except Exception as exc:
            source_file = path.resolve().relative_to(input_dir.resolve()).as_posix()
            processing_rows.append(processing_report_row(source_file, "failed", exc))
            continue

        try:
            input_items = list(inputs)
        except Exception as exc:
            source_file = path.resolve().relative_to(input_dir.resolve()).as_posix()
            processing_rows.append(processing_report_row(source_file, "failed", exc))
            continue

        for source_file, ds, read_error in input_items:
            started = time.perf_counter()
            if read_error is not None or ds is None:
                processing_rows.append(
                    processing_report_row(
                        source_file,
                        "failed",
                        read_error or ValueError("unreadable_dicom"),
                        read_mode="unreadable",
                        elapsed_ms=(time.perf_counter() - started) * 1000,
                    )
                )
                continue
            modality = stringify(get_value(ds, "Modality")) or "UNKNOWN_MODALITY"
            sop_uid = stringify(get_value(ds, "SOPInstanceUID"))
            if not sop_uid:
                processing_rows.append(
                    processing_report_row(
                        source_file,
                        "failed",
                        ValueError("missing_required_SOPInstanceUID"),
                        read_mode=ds.__dict__.get("_radium_read_mode", "unknown"),
                        modality=modality,
                        elapsed_ms=(time.perf_counter() - started) * 1000,
                    )
                )
                continue
            if sop_uid in seen_sop_uids:
                processing_rows.append(
                    processing_report_row(
                        source_file,
                        "failed",
                        ValueError("duplicate_SOPInstanceUID"),
                        read_mode=ds.__dict__.get("_radium_read_mode", "unknown"),
                        modality=modality,
                        sop_instance_uid=sop_uid,
                        elapsed_ms=(time.perf_counter() - started) * 1000,
                    )
                )
                continue
            if not include_unknown and modality not in SUPPORTED_MODALITIES:
                processing_rows.append(
                    processing_report_row(
                        source_file,
                        "excluded",
                        ValueError("unsupported_modality"),
                        read_mode=ds.__dict__.get("_radium_read_mode", "unknown"),
                        mapping_status="unmapped",
                        modality=modality,
                        sop_instance_uid=sop_uid,
                        elapsed_ms=(time.perf_counter() - started) * 1000,
                    )
                )
                continue

            context = ExtractionContext(source_file=source_file, hash_salt=hash_salt)
            occurrence = occurrence_from_dataset(ds, context)
            occurrence_id = occurrence["rt_occurrence_id"]
            extracted_features = extract_features(ds, context, occurrence_id)

            occurrences.append(occurrence)
            features.extend(extracted_features)
            seen_sop_uids.add(sop_uid)
            modality_counts[modality] += 1
            processing_rows.append(
                processing_report_row(
                    source_file,
                    "processed",
                    read_mode=ds.__dict__.get("_radium_read_mode", "unknown"),
                    mapping_status=(
                        "mapped" if modality in SUPPORTED_MODALITIES else "unmapped"
                    ),
                    modality=modality,
                    sop_instance_uid=sop_uid,
                    occurrence_rows=1,
                    feature_rows=len(extracted_features),
                    elapsed_ms=(time.perf_counter() - started) * 1000,
                )
            )

    occurrences_df = pd.DataFrame(occurrences, columns=RT_OCCURRENCE_COLUMNS).sort_values(
        ["rt_occurrence_id"], ignore_index=True
    )
    features_df = pd.DataFrame(features, columns=RT_FEATURE_COLUMNS).sort_values(
        ["rt_occurrence_id", "rt_feature_id"], ignore_index=True
    )
    processing_df = pd.DataFrame(processing_rows, columns=PROCESSING_REPORT_COLUMNS).sort_values(
        ["source_file"], ignore_index=True
    )
    return occurrences_df, features_df, processing_df, modality_counts


def processing_report_row(
    source_file: str,
    status: str,
    error: Exception | None = None,
    *,
    read_mode: str | None = None,
    mapping_status: str | None = None,
    modality: str | None = None,
    sop_instance_uid: str | None = None,
    occurrence_rows: int = 0,
    feature_rows: int = 0,
    elapsed_ms: float | None = None,
) -> dict[str, Any]:
    reason = ""
    if error is not None:
        reason = str(error) or error.__class__.__name__
    return {
        "source_file": source_file,
        "status": status,
        "reason": reason,
        "read_mode": read_mode,
        "mapping_status": mapping_status,
        "modality": modality,
        "sop_instance_uid": sop_instance_uid,
        "occurrence_rows": occurrence_rows,
        "feature_rows": feature_rows,
        "elapsed_ms": round(elapsed_ms or 0.0, 6),
    }


def write_outputs(
    occurrences_df: pd.DataFrame,
    features_df: pd.DataFrame,
    output_dir: Path,
    *,
    include_concepts: bool = False,
    processing_df: pd.DataFrame | None = None,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    occurrences_df.to_csv(output_dir / "rt_occurrences.csv", index=False)
    features_df.to_csv(output_dir / "rt_features.csv", index=False)
    if processing_df is not None:
        processing_df.to_csv(output_dir / "processing_report.csv", index=False)
        summary = {
            "input_candidates": int(len(processing_df)),
            "processed": int((processing_df["status"] == "processed").sum()),
            "failed": int((processing_df["status"] == "failed").sum()),
            "excluded": int((processing_df["status"] == "excluded").sum()),
            "rt_occurrence_rows": int(len(occurrences_df)),
            "rt_feature_rows": int(len(features_df)),
        }
        (output_dir / "processing_summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    if include_concepts:
        concept_vocabulary_dataframe().to_csv(output_dir / "radium_concepts.csv", index=False)


def concept_domain(concept_name: str) -> str:
    if concept_name in {"RTPLAN", "RTDOSE", "RTSTRUCT", "RTIMAGE", "CT", "MR", "RTRECORD", "REG", "SR", "XA", "OT", "UNKNOWN_MODALITY"}:
        return "Radiotherapy occurrence"
    if concept_name in {"GY", "CGY", "MM", "CM3", "FRACTION", "DEGREE", "MU", "KVP"}:
        return "Unit"
    if concept_name.startswith("DVH") or concept_name.startswith("DOSE") or concept_name == "REFERENCED_ROI_NUMBER":
        return "Radiotherapy dose"
    if concept_name.startswith("ROI") or concept_name.startswith("STRUCTURE"):
        return "Radiotherapy structure"
    if concept_name.startswith("PLAN") or concept_name.startswith("BEAM") or concept_name.startswith("CONTROL_POINT") or concept_name.startswith("FRACTION"):
        return "Radiotherapy plan"
    if concept_name in {
        "PRESCRIPTION_DESCRIPTION",
        "NUMBER_OF_FRACTIONS_PLANNED",
        "NUMBER_OF_BEAMS",
        "NUMBER_OF_BRACHY_APPLICATION_SETUPS",
        "TREATMENT_MACHINE",
        "PRIMARY_DOSIMETER_UNIT",
    }:
        return "Radiotherapy plan"
    if concept_name.startswith("IMAGE") or concept_name in {"PATIENT_POSITION", "GANTRY_ANGLE", "SAD", "SID"}:
        return "Radiotherapy image"
    return "DICOM metadata"


def concept_vocabulary_dataframe() -> pd.DataFrame:
    rows = [
        {
            "concept_id": concept_id,
            "concept_name": concept_name,
            "domain_id": concept_domain(concept_name),
            "vocabulary_id": "RADIUM",
            "concept_class_id": "Non-standard extension",
            "standard_concept": "",
            "concept_code": concept_name,
            "valid_start_date": "2026-08-12",
            "valid_end_date": "2099-12-31",
            "invalid_reason": "",
            "vocabulary_version": VOCABULARY_VERSION,
        }
        for concept_name, concept_id in sorted(CONCEPT_IDS.items(), key=lambda item: item[1])
    ]
    return pd.DataFrame(rows, columns=CONCEPT_COLUMNS)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract DICOM-RT metadata into RADIUM rt_occurrence and rt_feature CSV tables.",
    )
    parser.add_argument("--version", action="version", version=VOCABULARY_VERSION)
    parser.add_argument(
        "input_dir",
        type=Path,
        help="Directory containing exported DICOM/DICOM-RT files.",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("."),
        help="Directory for rt_occurrences.csv and rt_features.csv. Defaults to the current directory.",
    )
    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Recursively scan subdirectories.",
    )
    parser.add_argument(
        "--exclude-unknown",
        action="store_true",
        help="Exclude modalities without an explicit local RADIUM concept ID.",
    )
    parser.add_argument(
        "--hash-salt",
        default=None,
        help="Required salt for stable pseudonymous identifiers. May also be supplied as RADIUM_HASH_SALT.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Print debug information for unreadable files.",
    )
    parser.add_argument(
        "--write-concepts",
        action="store_true",
        help="Also write radium_concepts.csv with the local reference vocabulary.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    hash_salt = args.hash_salt or os.environ.get("RADIUM_HASH_SALT")
    if not hash_salt:
        parser.error("--hash-salt or RADIUM_HASH_SALT is required; do not use a shared default salt")

    occurrences_df, features_df, processing_df, modality_counts = process_dicom_files(
        args.input_dir,
        recursive=args.recursive,
        include_unknown=not args.exclude_unknown,
        hash_salt=hash_salt,
    )
    write_outputs(
        occurrences_df,
        features_df,
        args.output_dir,
        include_concepts=args.write_concepts,
        processing_df=processing_df,
    )

    LOGGER.info("Wrote %s rt_occurrence rows", len(occurrences_df))
    LOGGER.info("Wrote %s rt_feature rows", len(features_df))
    LOGGER.info(
        "Inputs: processed=%s, failed=%s, excluded=%s",
        int((processing_df["status"] == "processed").sum()),
        int((processing_df["status"] == "failed").sum()),
        int((processing_df["status"] == "excluded").sum()),
    )
    if modality_counts:
        LOGGER.info(
            "Modalities: %s",
            ", ".join(f"{modality}={count}" for modality, count in sorted(modality_counts.items())),
        )


if __name__ == "__main__":
    main()
