"""Generate deterministic DICOM fixtures for RADIUM edge-case validation."""

from __future__ import annotations

import argparse
import json
import shutil
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import ExplicitVRLittleEndian


UID_ROOT = "1.2.826.0.1.3680043.10.54321"
SOP_CLASSES = {
    "RTPLAN": "1.2.840.10008.5.1.4.1.1.481.5",
    "RTDOSE": "1.2.840.10008.5.1.4.1.1.481.2",
    "RTSTRUCT": "1.2.840.10008.5.1.4.1.1.481.3",
    "RTIMAGE": "1.2.840.10008.5.1.4.1.1.481.1",
    "CT": "1.2.840.10008.5.1.4.1.1.2",
    "MR": "1.2.840.10008.5.1.4.1.1.4",
    "US": "1.2.840.10008.5.1.4.1.1.6.1",
}


def new_dataset(modality: str, index: int, *, include_sop_uid: bool = True) -> FileDataset:
    sop_instance_uid = f"{UID_ROOT}.{index}"
    file_meta = FileMetaDataset()
    file_meta.FileMetaInformationVersion = b"\x00\x01"
    file_meta.MediaStorageSOPClassUID = SOP_CLASSES[modality]
    file_meta.MediaStorageSOPInstanceUID = sop_instance_uid
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    file_meta.ImplementationClassUID = f"{UID_ROOT}.999"

    ds = FileDataset(None, {}, file_meta=file_meta, preamble=b"\0" * 128)
    ds.SOPClassUID = SOP_CLASSES[modality]
    if include_sop_uid:
        ds.SOPInstanceUID = sop_instance_uid
    ds.Modality = modality
    ds.PatientID = "SYNTHETIC-PATIENT"
    ds.StudyInstanceUID = f"{UID_ROOT}.100"
    ds.SeriesInstanceUID = f"{UID_ROOT}.200.{index}"
    ds.StudyDate = "20260115"
    ds.StudyTime = "101112"
    ds.SeriesNumber = index
    ds.Manufacturer = "RADIUM synthetic fixture"
    return ds


def save_dataset(ds: FileDataset, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    ds.save_as(destination, write_like_original=False)


def dataset_bytes(ds: FileDataset) -> bytes:
    buffer = BytesIO()
    ds.save_as(buffer, write_like_original=False)
    return buffer.getvalue()


def rtplan(index: int) -> FileDataset:
    ds = new_dataset("RTPLAN", index)
    ds.RTPlanLabel = "SYNTH_PLAN"
    ds.RTPlanName = "Synthetic validation plan"
    ds.RTPlanDate = "20260115"
    ds.RTPlanTime = "101112"
    ds.PlanIntent = "CURATIVE"
    ds.RTPlanGeometry = "PATIENT"

    referenced_beam = Dataset()
    referenced_beam.ReferencedBeamNumber = 1
    referenced_beam.BeamMeterset = "217.5"
    fraction_group = Dataset()
    fraction_group.FractionGroupNumber = 1
    fraction_group.NumberOfFractionsPlanned = 30
    fraction_group.NumberOfBeams = 1
    fraction_group.NumberOfBrachyApplicationSetups = 0
    fraction_group.ReferencedBeamSequence = Sequence([referenced_beam])
    ds.FractionGroupSequence = Sequence([fraction_group])

    cp0 = Dataset()
    cp0.GantryAngle = "0"
    cp0.BeamLimitingDeviceAngle = "10"
    cp0.PatientSupportAngle = "0"
    cp1 = Dataset()
    cp1.GantryAngle = "180"
    cp1.BeamLimitingDeviceAngle = "20"
    cp1.PatientSupportAngle = "0"
    beam = Dataset()
    beam.BeamNumber = 1
    beam.BeamName = "SYNTH_BEAM"
    beam.RadiationType = "PHOTON"
    beam.BeamType = "DYNAMIC"
    beam.TreatmentMachineName = "SYNTH_LINAC"
    beam.PrimaryDosimeterUnit = "MU"
    beam.NumberOfControlPoints = 2
    beam.ControlPointSequence = Sequence([cp0, cp1])
    ds.BeamSequence = Sequence([beam])
    return ds


def rtdose(index: int) -> FileDataset:
    ds = new_dataset("RTDOSE", index)
    ds.DoseType = "PHYSICAL"
    ds.DoseSummationType = "PLAN"
    ds.DoseGridScaling = "0.001"
    ds.DoseUnits = "GY"
    ds.GridFrameOffsetVector = ["0", "2.5", "5.0"]
    return ds


def rtstruct(index: int) -> FileDataset:
    ds = new_dataset("RTSTRUCT", index)
    ds.StructureSetLabel = "SYNTH_STRUCT"
    ds.StructureSetDate = "20260115"
    ds.StructureSetTime = "101112"

    roi = Dataset()
    roi.ROINumber = 1
    roi.ROIName = "Parotid_L"
    roi.ROIDescription = "Synthetic left parotid"
    roi.ROIGenerationAlgorithm = "MANUAL"
    ds.StructureSetROISequence = Sequence([roi])

    observation = Dataset()
    observation.ReferencedROINumber = 1
    observation.ROIObservationLabel = "Parotid_L"
    observation.RTROIInterpretedType = "ORGAN"
    ds.RTROIObservationsSequence = Sequence([observation])

    contour_item = Dataset()
    contour_item.NumberOfContourPoints = 4
    roi_contour = Dataset()
    roi_contour.ReferencedROINumber = 1
    roi_contour.ROIDisplayColor = [255, 128, 0]
    roi_contour.ContourSequence = Sequence([contour_item])
    ds.ROIContourSequence = Sequence([roi_contour])
    return ds


def rtimage(index: int) -> FileDataset:
    ds = new_dataset("RTIMAGE", index)
    ds.ImageType = ["ORIGINAL", "PRIMARY", "PORTAL"]
    ds.RTImagePlane = "NORMAL"
    ds.RTImagePosition = ["-100.0", "-120.0"]
    ds.ImagePlanePixelSpacing = ["0.4", "0.4"]
    ds.GantryAngle = "90"
    ds.PatientSupportAngle = "0"
    ds.TableTopVerticalPosition = "12.5"
    ds.RadiationMachineSAD = "1000"
    ds.RTImageSID = "1500"
    return ds


def image(modality: str, index: int) -> FileDataset:
    ds = new_dataset(modality, index)
    ds.ImageType = ["ORIGINAL", "PRIMARY"]
    ds.PixelSpacing = ["0.8", "0.8"]
    ds.SliceThickness = "2.0"
    ds.ImagePositionPatient = ["0", "0", "-20"]
    ds.ImageOrientationPatient = ["1", "0", "0", "0", "1", "0"]
    ds.PatientPosition = "HFS"
    return ds


def generate(output_dir: Path) -> dict[str, object]:
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)

    save_dataset(rtplan(1), output_dir / "01_rtplan.dcm")
    save_dataset(rtdose(2), output_dir / "02_rtdose_missing_optional.dcm")
    save_dataset(rtstruct(3), output_dir / "03_rtstruct.dcm")
    save_dataset(rtimage(4), output_dir / "04_rtimage.dcm")
    save_dataset(image("US", 5), output_dir / "05_unknown_modality.dcm")

    missing_uid = new_dataset("CT", 6, include_sop_uid=False)
    save_dataset(missing_uid, output_dir / "06_missing_sop_uid.dcm")
    (output_dir / "07_corrupted.dcm").write_bytes(b"not a DICOM Part 10 file\n")

    duplicate_a = image("CT", 8)
    save_dataset(duplicate_a, output_dir / "08_duplicate_a.dcm")
    save_dataset(duplicate_a, output_dir / "09_duplicate_b.dcm")
    save_dataset(image("MR", 10), output_dir / "10_extensionless")

    zip_ct = image("CT", 11)
    zip_mr = image("MR", 12)
    with ZipFile(output_dir / "11_multi_member.zip", "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("valid/ct.dcm", dataset_bytes(zip_ct))
        archive.writestr("valid/mr.dcm", dataset_bytes(zip_mr))
        archive.writestr("invalid/corrupted.dcm", b"invalid DICOM content")

    expectations = {
        "description": "Deterministic synthetic fixtures; no patient data.",
        "candidate_files": 11,
        "logical_inputs": 13,
        "expected_processed": 9,
        "expected_failed": 4,
        "expected_modalities": {
            "CT": 2,
            "MR": 2,
            "RTDOSE": 1,
            "RTIMAGE": 1,
            "RTPLAN": 1,
            "RTSTRUCT": 1,
            "US": 1,
        },
        "expected_failure_reasons": [
            "duplicate_SOPInstanceUID",
            "missing_required_SOPInstanceUID",
            "File is missing DICOM File Meta Information header",
        ],
        "known_beam_meterset": 217.5,
    }
    (output_dir / "expectations.json").write_text(
        json.dumps(expectations, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return expectations


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).parent / "fixtures" / "generated",
    )
    args = parser.parse_args()
    expectations = generate(args.output_dir)
    print(json.dumps(expectations, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
