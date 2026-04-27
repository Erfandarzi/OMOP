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
| Is the implementation production clinical software? | README and script docstring identify it as a proof-of-concept reference implementation |

The repository intentionally does not include protected DICOM files or the full
institutional pilot export. The tracked CSVs are output-structure examples.
