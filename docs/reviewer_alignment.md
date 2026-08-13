# Reviewer Alignment

This repository supports the RADIUM manuscript revision by making the data model
concrete and inspectable.

| Reviewer concern | Repository artifact |
| --- | --- |
| Where does RADIUM fit in radiation oncology workflows? | README system-position diagram and downstream-only scope statement |
| Does RADIUM feed back into TPS/TMS systems? | README explicitly states data flow is downstream and unidirectional |
| What is the role relative to DICOM-RT? | `DICOM.py` parses exported DICOM-RT into `rt_occurrence` and `rt_feature` |
| Is there a concrete implementation? | CLI extractor, example CSV outputs, and `radium_schema.sql` |
| Is there a representative query? | `examples/plan_fraction_query.sql` and `examples/dose_outcome_query.sql` |
| How are vocabulary concepts represented? | `radium_concepts.csv` and `--write-concepts` extractor option |
| Which data and eligibility rules were used? | `validation/fixture_manifest.json` and `validation/README.md` |
| What quantitative validation was performed? | `VALIDATION.md` and machine-readable `validation_results` files |
| How are missing, failed, duplicated, or unknown objects handled? | `processing_report.csv`, synthetic edge cases, and automated tests |
| Are outputs reproducible? | Three-run canonical hashes and the GitHub Actions validation workflow |
| Is the implementation production clinical software? | README and script docstring identify it as a proof-of-concept reference implementation |

The repository intentionally excludes protected DICOM files and third-party
fixture binaries. The tracked CSVs are generated exclusively from synthetic
fixtures; public objects are fetched from pinned upstream revisions.
