"""Fetch immutable public DICOM fixtures and write a checksum manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import urllib.request
from dataclasses import dataclass
from pathlib import Path


PYDICOM_REVISION = "0e98c4aeecce7c3ae537e3fbe9133d3fbc005796"
DICOMPYLER_REVISION = "0d5729d7a2412e1c3f1e4cb4f6b07f7407eb8b06"
DOSEMETRICS_REVISION = "839ceab7ba71766265fd6a637fe799341bb0364f"


@dataclass(frozen=True)
class FixtureSource:
    name: str
    repository: str
    revision: str
    license: str
    files: tuple[str, ...]
    url_template: str


SOURCES = (
    FixtureSource(
        name="pydicom",
        repository="https://github.com/pydicom/pydicom",
        revision=PYDICOM_REVISION,
        license="MIT (repository license; see upstream notices)",
        files=(
            "src/pydicom/data/test_files/rtplan.dcm",
            "src/pydicom/data/test_files/rtdose.dcm",
            "src/pydicom/data/test_files/rtstruct.dcm",
        ),
        url_template="https://raw.githubusercontent.com/pydicom/pydicom/{revision}/{path}",
    ),
    FixtureSource(
        name="dicompyler-core",
        repository="https://github.com/dicompyler/dicompyler-core",
        revision=DICOMPYLER_REVISION,
        license="BSD-3-Clause",
        files=(
            "tests/testdata/example_data/ct.0.dcm",
            "tests/testdata/example_data/rtdose.dcm",
            "tests/testdata/example_data/rtplan.dcm",
            "tests/testdata/example_data/rtss.dcm",
        ),
        url_template="https://raw.githubusercontent.com/dicompyler/dicompyler-core/{revision}/{path}",
    ),
    FixtureSource(
        name="dosemetrics-data",
        repository="https://huggingface.co/datasets/contouraid/dosemetrics-data",
        revision=DOSEMETRICS_REVISION,
        license="CC-BY-NC-ND-4.0",
        files=tuple(
            [f"dicom/CT/1-{index:03d}.dcm" for index in range(1, 108)]
            + [f"dicom/RTDOSE/RD_{index}.dcm" for index in range(1, 4)]
            + [f"dicom/RTPLAN/RP_{index}.dcm" for index in range(1, 4)]
            + ["dicom/RTSTRUCT/RS_1.dcm"]
        ),
        url_template=(
            "https://huggingface.co/datasets/contouraid/dosemetrics-data/resolve/"
            "{revision}/{path}?download=true"
        ),
    ),
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "RADIUM-validation/0.2.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        destination.write_bytes(response.read())


def fetch(output_dir: Path, manifest_path: Path, *, refresh: bool = False) -> dict[str, object]:
    source_records: list[dict[str, object]] = []
    total_files = 0
    total_bytes = 0
    for source in SOURCES:
        file_records: list[dict[str, object]] = []
        for relative_source_path in source.files:
            short_path = relative_source_path
            for prefix in ("src/pydicom/data/test_files/", "tests/testdata/example_data/", "dicom/"):
                if short_path.startswith(prefix):
                    short_path = short_path[len(prefix) :]
                    break
            destination = output_dir / source.name / short_path
            url = source.url_template.format(
                revision=source.revision, path=relative_source_path
            )
            if refresh or not destination.exists():
                print(f"Downloading {source.name}/{short_path}")
                download(url, destination)
            record = {
                "path": destination.relative_to(output_dir.parent.parent).as_posix(),
                "upstream_path": relative_source_path,
                "url": url,
                "bytes": destination.stat().st_size,
                "sha256": sha256(destination),
            }
            file_records.append(record)
            total_files += 1
            total_bytes += destination.stat().st_size
        source_records.append(
            {
                "name": source.name,
                "repository": source.repository,
                "revision": source.revision,
                "license": source.license,
                "redistribution": "not committed; downloaded from the cited upstream revision",
                "files": file_records,
            }
        )
    manifest: dict[str, object] = {
        "manifest_version": "1.0",
        "as_of_date": "2026-08-12",
        "total_files": total_files,
        "total_bytes": total_bytes,
        "sources": source_records,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).parent / "fixtures" / "downloaded",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path(__file__).parent / "fixture_manifest.json",
    )
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    manifest = fetch(args.output_dir, args.manifest, refresh=args.refresh)
    print(
        f"Verified {manifest['total_files']} public fixtures "
        f"({manifest['total_bytes']} bytes)"
    )


if __name__ == "__main__":
    main()
