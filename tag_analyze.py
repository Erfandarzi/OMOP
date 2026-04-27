"""Summarize DICOM tags available in an exported dataset.

This utility helps institutions inspect which public and private DICOM tags are
present before deciding which fields should be mapped into RADIUM concepts.
"""

from __future__ import annotations

import argparse
import warnings
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

warnings.filterwarnings(
    "ignore",
    message="A download failure occurred while attempting to retrieve.*",
    category=UserWarning,
    module="pydicom.data.data_manager",
)

import pydicom


def read_dicom_file(path: Path) -> pydicom.Dataset:
    if path.suffix.lower() == ".zip":
        with ZipFile(path, "r") as archive:
            for member in archive.namelist():
                if member.endswith("/"):
                    continue
                with archive.open(member) as dicom_file:
                    return pydicom.dcmread(dicom_file, force=True, stop_before_pixels=True)
        raise ValueError(f"No DICOM-like file found in archive: {path}")
    return pydicom.dcmread(path, force=True, stop_before_pixels=True)


def iter_candidate_files(input_dir: Path, recursive: bool):
    paths = input_dir.rglob("*") if recursive else input_dir.iterdir()
    for path in paths:
        if not path.is_file():
            continue
        if path.suffix.lower() in {"", ".dcm", ".dicom", ".ima", ".zip"}:
            yield path


def analyze_tags(input_dir: Path, recursive: bool = False) -> Counter:
    tag_summary: Counter = Counter()
    modality_summary: Counter = Counter()

    for path in iter_candidate_files(input_dir, recursive):
        try:
            dataset = read_dicom_file(path)
        except Exception:
            continue

        modality_summary[getattr(dataset, "Modality", "UNKNOWN")] += 1
        for element in dataset:
            tag_summary[element.tag] += 1

    print("Modality Summary")
    for modality, count in modality_summary.most_common():
        print(f"  {modality}: {count}")

    print("\nTag Summary")
    for tag, count in tag_summary.most_common():
        keyword = pydicom.datadict.keyword_for_tag(tag) or "Private/Unknown"
        print(f"  {tag}: {keyword} (occurs in {count} files)")

    return tag_summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize DICOM tags in a directory.")
    parser.add_argument("input_dir", type=Path, help="Directory containing DICOM files.")
    parser.add_argument("-r", "--recursive", action="store_true", help="Scan subdirectories.")
    args = parser.parse_args()
    analyze_tags(args.input_dir, args.recursive)


if __name__ == "__main__":
    main()
