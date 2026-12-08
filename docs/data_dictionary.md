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
| `rt_source_value` | DICOM keyword from which the value was read (a dotted sequence path for beam meterset) |
| `rt_source_path` | Item-indexed location of the value, 1-based item positions in DICOM order, for example `BeamSequence[2].ControlPointSequence[5].GantryAngle`; the plain keyword for top-level attributes. Rows from one sequence item share a prefix |
| `source_file` | Relative provenance token matching the parent occurrence |

## Processing reports

`processing_report.csv` has one row per logical input, including each ZIP
member. `status` is `processed`, `failed`, or `excluded`; `reason` records a
machine-readable failure explanation; `read_mode` distinguishes DICOM Part 10
objects from recognizable raw DICOM datasets; and `mapping_status` identifies
modalities that were retained under the explicit unknown-modality concept.

## Source attributes for `rt_occurrence`

| Field(s) | DICOM source |
| --- | --- |
| `rt_occurrence_id`, `source_object_uid` | SOPInstanceUID (the identifier is a salted hash) |
| `person_id` | PatientID (salted hash) |
| `visit_occurrence_id` | PatientID, StudyInstanceUID, StudyDate (salted hash) |
| `rt_source_value`, `rt_source_concept_id` | Modality |
| `rt_start_datetime`, `rt_end_datetime` | StudyDate/Time, else SeriesDate/Time or ContentDate/Time; TimezoneOffsetFromUTC |

## Linking values across sequences

| Link | Join on |
| --- | --- |
| ROI name to observation or contour summary | `ROI_NUMBER` value = `REFERENCED_ROI_NUMBER` value in the same occurrence |
| Beam to meterset | `BEAM_NUMBER` value = `REFERENCED_BEAM_NUMBER` value |
| DVH statistic to ROI | `REFERENCED_ROI_NUMBER` under the same `DVHSequence[n]` prefix |

## OMOP CDM v5.4 typing

`person_id` and `visit_occurrence_id` are integer keys taken from the site's OMOP
tables in a deployment; the extractor's salted hashes are BIGINT placeholders.
`rt_source_value` and `rt_source_path` are TEXT. Loading the RADIUM concepts into
the CDM vocabulary tables also requires registering the vocabulary, domain and
concept-class rows.
