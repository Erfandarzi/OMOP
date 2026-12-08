<p align="center">
  <img src="assets/radium_model.png" alt="RADIUM data model" width="360">
</p>

<h1 align="center">RADIUM</h1>

<p align="center">
  <b>Radiotherapy data normalized for OMOP-style research.</b><br>
  Parse exported DICOM-RT into auditable <code>rt_occurrence</code> and
  <code>rt_feature</code> tables.
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10 or newer"></a>
  <a href="https://www.dicomstandard.org/"><img src="https://img.shields.io/badge/DICOM--RT-RTPLAN%20%7C%20RTSTRUCT%20%7C%20RTDOSE%20%7C%20RTIMAGE-2B6CB0?style=for-the-badge" alt="DICOM-RT"></a>
  <a href="https://ohdsi.github.io/CommonDataModel/"><img src="https://img.shields.io/badge/OMOP-compatible-38A169?style=for-the-badge" alt="OMOP compatible"></a>
  <img src="https://img.shields.io/badge/status-validated%20reference%20implementation-F6AD55?style=for-the-badge" alt="Validated reference implementation">
</p>

## Scope

RADIUM is a proposed radiotherapy-specific extension pattern for the OMOP Common
Data Model (CDM). It transforms technical radiation-oncology exports into a
relational structure that can be linked to clinical outcomes for research,
quality assurance, cohort construction, and method development.

RADIUM is downstream-only. It does not replace DICOM-RT, a treatment planning
or management system, a picture archiving and communication system, or an
electronic health record. It does not write plans or structures back to a
clinical system. The current code is a transparent research reference, not
production clinical software.

## Install and run

```bash
git clone https://github.com/Erfandarzi/OMOP.git
cd OMOP
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

A site-specific secret salt is required; the tool intentionally has no shared
default. Hashing produces stable pseudonymous identifiers and is not complete
de-identification.

```bash
python DICOM.py /path/to/dicom-export \
  --recursive \
  --hash-salt "$RADIUM_SITE_SALT" \
  --output-dir output \
  --write-concepts
```

The command writes:

```text
output/
├── rt_occurrences.csv
├── rt_features.csv
├── radium_concepts.csv
├── processing_report.csv
└── processing_summary.json
```

The processing report classifies every logical input as processed, failed, or
excluded and records a reason for missing identifiers, unreadable content,
duplicate SOP Instance UIDs, and unsupported modalities. ZIP archives are
evaluated member by member. File provenance is stored as a relative token, not
an absolute host path.

## Extracted coverage

| Object | Examples captured |
| --- | --- |
| `RTPLAN` | plan label and intent, fraction groups, beams, referenced beam meterset, machine, and control-point angles |
| `RTSTRUCT` | ROI names and descriptions, interpreted type, display color, contour count, and contour-point count |
| `RTDOSE` | dose units, grid scaling, summation type, grid frames, and DVH values when present |
| `RTIMAGE`, `CT`, `MR`, `XA` | image type, spacing, orientation, position, and gantry/table geometry |
| Common metadata | study, series, equipment, approval status, source object UID, and relative provenance token; person-name attributes are not exported |

Each eligible SOP Instance creates one `rt_occurrence`; extracted attributes
create linked `rt_feature` rows. Optional DICOM attributes that are absent do
not create rows and are not treated as failures.

## OMOP-compatible concept handling

The normalized SQL schema separates standard and source concepts:

- `rt_concept_id`, `feature_concept_id`, and `unit_concept_id` contain verified
  OMOP standard concepts when available and `0` otherwise.
- RADIUM extension concepts use identifiers above 2,000,000,000, are explicitly
  non-standard, and reside in `*_source_concept_id` fields.
- Original modality values and DICOM keywords remain in source-value fields.
- `rt_feature.rt_source_path` gives the item-indexed location of each value, for
  example `BeamSequence[2].ControlPointSequence[5].GantryAngle`.
- `feature_concept_name` is included in CSV exports for readability; normalized
  database queries resolve the name through the concept table.

See [`radium_schema.sql`](radium_schema.sql) and
[`radium_concepts.csv`](radium_concepts.csv).

## Reproducible validation

RADIUM 0.2.1 was evaluated with 121 public objects from pinned pydicom,
dicompyler-core, and DoseMetrics revisions plus 13 synthetic logical inputs
(CT, MR, RTPLAN, RTSTRUCT, RTDOSE, RTIMAGE, and an ultrasound object, which is a
modality RADIUM does not map). A separately implemented reference oracle matched
**4,179/4,179 supported values** on concept, item-indexed path and value (3,560
non-empty, 619 present but empty), all **130/130 eligible occurrences** were
created, all four deliberately invalid inputs received the expected failure
classification, and three reruns produced identical hashes. These counts
describe this corpus. No protected institutional source data were used.

On an Apple M1 Pro (10 cores, 16 GB, macOS 27.0, Python 3.12.10), the median
end-to-end time over five runs was 1.0 s for 134 logical inputs (about 130
inputs/s; 98 MiB median peak RSS). These measurements describe this
metadata-only reference workload, not production database scalability.

Reproduce the analysis with:

```bash
python -m pip install -r requirements-validation.txt
python validation/fetch_public_fixtures.py
python validation/generate_synthetic_fixtures.py
python validation/run_validation.py
python validation/revision_audit.py
python validation/nested_coverage.py
```

Evidence and limitations are recorded in [`VALIDATION.md`](VALIDATION.md),
[`validation/fixture_manifest.json`](validation/fixture_manifest.json), and the
machine-readable validation results. Public source objects are downloaded from
their cited upstream revisions and are not redistributed here. The tracked row-
level CSV examples contain only deterministic synthetic data.

The fixture corpus is curated and is not a multi-institutional clinical
deployment. RTIMAGE coverage is synthetic, manufacturer diversity is limited,
and the suite does not validate clinical outcomes, pixel-dose recalculation,
treatment-system write-back, or regulatory-grade de-identification.

## Query examples

- [`examples/plan_fraction_query.sql`](examples/plan_fraction_query.sql) shows a
  plan-fraction quality-assurance query using governed source concepts.
- [`examples/dose_outcome_query.sql`](examples/dose_outcome_query.sql) selects
  the DVH mean dose of a named structure; the ROI selection is checked in the
  validation run. Its outcome join is illustrative, since the corpus contains no
  clinical outcomes.

## Repository map

```text
.
├── DICOM.py
├── radium_schema.sql
├── radium_concepts.csv
├── rt_occurrences.csv
├── rt_features.csv
├── tests/
├── validation/
├── examples/
├── docs/
└── tag_analyze.py
```

## Citation

```text
RADIUM: A Reproducible OMOP-Linked Representation of Selected Radiotherapy DICOM Metadata
```
