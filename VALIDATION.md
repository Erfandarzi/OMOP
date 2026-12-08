# RADIUM Validation Report

## Summary

The reference extractor processed all **121 public
DICOM objects** and **9 of 13 synthetic logical
inputs**. The four remaining synthetic inputs were intentionally invalid and
were reported with their expected failure classes. The validation used no
protected institutional source data.

## Corpus and design

- Public sources: pydicom, dicompyler-core, and DoseMetrics, each pinned by
  immutable revision and SHA-256 checksum in `validation/fixture_manifest.json`.
- Synthetic edge cases: RTIMAGE coverage, missing optional attributes, a missing
  SOP Instance UID, corrupted inputs, duplicate SOP Instance UIDs, an
  unsupported-by-RADIUM modality (US), an extensionless object, and a ZIP containing two valid and one
  invalid member.
- Processed modalities: CT=110, MR=2, RTDOSE=6, RTIMAGE=1, RTPLAN=6, RTSTRUCT=4, US=1.
- Named commercial manufacturers represented in source metadata:
  Siemens Healthineers, Varian Medical Systems.
- Unit of analysis: one `rt_occurrence` per eligible DICOM SOP Instance; optional
  absent attributes were not counted as extraction failures.

## Quantitative results

| Endpoint | Result |
| --- | ---: |
| Public parse success | 121/121 (100.00%) |
| Eligible occurrence completeness | 130/130 (100.00%) |
| Supported field values matched | 4179/4179 (100.00%) |
| Unexpected/incorrect feature values | 0 |
| Expected failures classified | 4/4 |
| Orphan features | 0 |
| Duplicate occurrence IDs / feature IDs | 0 / 0 |
| Deterministic reruns | 3/3 |
| Plan-fraction example query | 1 expected row; intent CURATIVE, 30 fractions |
| Dose-by-ROI example query | 9/9 ROI mean doses equal to the DICOM values |
| Median end-to-end runtime | 1.0 s over 5 runs |
| Median throughput | about 130 logical inputs/s |
| Median peak RSS | about 98 MiB |

Results are descriptive counts and proportions from a deterministic conformance
evaluation of a purposively assembled corpus, and they describe that corpus. No
inferential hypothesis tests or significance threshold were used.

## Integrity and reproducibility

A separately implemented reference oracle read source tags and nested sequences
with pydicom, the same library the extractor uses, and compared them with
exported rows one to one within each object on concept, source keyword and
item-indexed source path. It did not call the extractor's feature-mapping or path
functions. Serialized values required exact equality and numeric
projections an absolute difference of at most `1e-06`. Three runs
produced the same canonical hashes for occurrence and feature outputs.

## Scope

The results describe the pinned public and synthetic corpus. The evaluation
covers metadata extraction and relational integrity. RADIUM extension concepts
are local non-standard concepts, and identifier hashing is pseudonymization.

## Reproducibility environment

- Python 3.12.10
- pydicom 3.0.2
- pandas 3.0.5
- Platform: macOS-27.0-arm64-arm-64bit
- Memory: 16.0 GiB
- Processor: Apple M1 Pro, 10 logical CPUs
