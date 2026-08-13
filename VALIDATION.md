# RADIUM Validation Report

## Overall assessment: Ready to share with stated limitations

The reference extractor processed all **121 public
DICOM objects** and **9 of 13 synthetic logical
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
| Supported field values matched | 4031/4031 (100.00%; exact 95% CI 99.91%-100.00%) |
| Unexpected/incorrect feature values | 0 |
| Expected failures classified | 4/4 |
| Orphan features | 0 |
| Duplicate occurrence IDs / feature IDs | 0 / 0 |
| Deterministic reruns | 3/3 |
| Plan-fraction example query | 1 expected row; intent CURATIVE, 30 fractions |
| Median end-to-end runtime | 0.858 s over 5 runs |
| Median throughput | 156.1 logical inputs/s |
| Median peak RSS | 101.4 MiB |

Exact 95% Clopper-Pearson intervals are reported for proportions. No inferential
hypothesis tests or significance threshold were used because this is a
descriptive software-feasibility validation.

## Integrity and reproducibility

The validator independently read source tags and nested sequences with pydicom
and compared them with exported rows. It did not call the extractor's feature
mapping functions. Categorical and text values required exact equality; numeric
values used an absolute tolerance of `1e-06`. Three runs produced
the same canonical hashes for occurrence and feature outputs.

## Required limitations

- The public corpus is curated, not a probability sample of clinical practice,
  and does not establish multi-institutional deployment or universal vendor
  coverage.
- RTIMAGE is represented by a conformant synthetic fixture, not a clinical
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

- Python 3.12.10
- pydicom 3.0.2
- pandas 3.0.5
- Platform: macOS-14.2.1-arm64-arm-64bit
- Memory: 16.0 GiB
