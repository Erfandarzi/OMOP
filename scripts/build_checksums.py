"""Build a deterministic checksum list for RADIUM release artifacts."""

from __future__ import annotations

import hashlib
from pathlib import Path


ROOT = Path(__file__).parents[1]
ARTIFACTS = (
    "DICOM.py",
    "radium_schema.sql",
    "radium_concepts.csv",
    "rt_occurrences.csv",
    "rt_features.csv",
    "VALIDATION.md",
    "validation/fixture_manifest.json",
    "validation/validation_results.csv",
    "validation/validation_results.json",
    "validation/release_outputs/processing_report.csv",
    "validation/release_outputs/processing_summary.json",
)


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def main() -> None:
    lines = [f"{digest(ROOT / name)}  {name}" for name in ARTIFACTS]
    (ROOT / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
