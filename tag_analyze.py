"""Summarize DICOM tags available in an exported dataset.

This utility helps institutions inspect which public and private DICOM tags are
present before deciding which fields should be mapped into RADIUM concepts.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

import pydicom

from DICOM import iter_candidate_files, iter_dicom_inputs


def analyze_tags(input_dir: Path, recursive: bool = False) -> Counter:
    tag_summary: Counter = Counter()
    modality_summary: Counter = Counter()

    for path in iter_candidate_files(input_dir, recursive=recursive):
        try:
            inputs = list(iter_dicom_inputs(path, source_root=input_dir))
        except Exception:
            continue
        for _source_file, dataset, error in inputs:
            if error is not None or dataset is None:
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
