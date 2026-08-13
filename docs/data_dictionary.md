# RADIUM data dictionary

The SQL schema is authoritative. CSV files use plural filenames and add
`feature_concept_name` as a readable vocabulary lookup; that convenience column
is not duplicated in the normalized `rt_feature` table.

## `rt_occurrence`

| Field | Meaning |
| --- | --- |
| `rt_occurrence_id` | Stable pseudonymous primary key derived from SOP Instance UID and a site-specific salt |
| `person_id` | Pseudonymous link intended to resolve to OMOP `PERSON` during site ETL |
| `visit_occurrence_id` | Pseudonymous treatment/study context intended to resolve to OMOP `VISIT_OCCURRENCE` |
| `rt_concept_id` | Verified OMOP standard event concept, or `0` when none is assigned |
| `rt_start_datetime`, `rt_end_datetime` | Best available study, series, or content date/time in this reference extractor |
| `rt_type_concept_id` | Provenance/type concept; `0` in the reference extractor |
| `rt_source_concept_id` | Non-standard RADIUM concept for the source modality/object class |
| `rt_source_value` | Original DICOM modality value |
| `source_object_uid` | Source SOP Instance UID for traceability and duplicate detection |
| `source_file` | Relative input or ZIP-member token; never an absolute host path |

## `rt_feature`

| Field | Meaning |
| --- | --- |
| `rt_feature_id` | Stable pseudonymous feature primary key |
| `rt_occurrence_id` | Foreign key to the source object's `rt_occurrence` row |
| `feature_concept_id` | Verified OMOP standard feature concept, or `0` |
| `value_as_string` | Source value serialized without changing its lexical meaning |
| `value_as_number` | Numeric projection when the source value can be represented as a number |
| `value_as_concept_id` | Verified OMOP standard concept for a categorical value, when assigned |
| `unit_concept_id` | Verified OMOP standard unit concept, or `0` when a local source unit exists |
| `feature_source_concept_id` | Non-standard RADIUM concept identifying the extracted feature |
| `unit_source_concept_id` | Non-standard RADIUM source-unit concept, when applicable |
| `feature_date`, `feature_datetime` | Best available source date/time for temporal analysis |
| `feature_type_concept_id` | Feature provenance/type concept; `0` in the reference extractor |
| `rt_source_value` | DICOM keyword or sequence path from which the value was read |
| `source_file` | Relative provenance token matching the parent occurrence |

## Processing reports

`processing_report.csv` has one row per logical input, including each ZIP
member. `status` is `processed`, `failed`, or `excluded`; `reason` records a
machine-readable failure explanation; `read_mode` distinguishes DICOM Part 10
objects from recognizable raw DICOM datasets; and `mapping_status` identifies
modalities that were retained under the explicit unknown-modality concept.
