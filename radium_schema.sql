-- RADIUM reference schema, version 0.2.1.
--
-- RADIUM is a downstream research extension to the OMOP CDM. The two standard
-- concept columns contain verified OMOP standard concepts when available and 0
-- otherwise. RADIUM's non-standard extension concepts are stored in the
-- corresponding source_concept_id columns; original DICOM keywords or modality
-- values are retained in source-value columns.
--
-- Target: OMOP CDM v5.4 naming conventions. No constraint to a CDM table is
-- declared here.
-- * person_id and visit_occurrence_id: in a site deployment these are the
--   integer keys of the local OMOP PERSON and VISIT_OCCURRENCE tables. The
--   extractor writes salted-hash placeholders that need BIGINT and do not fit
--   the CDM integer type.
-- * rt_source_value and rt_source_path are TEXT: DICOM keywords and nested
--   paths can exceed the varchar(50) used for CDM *_source_value columns.
-- * rt_source_path: item-indexed location of the value, with 1-based item
--   positions in DICOM order (BeamSequence[2].ControlPointSequence[5].GantryAngle);
--   the plain keyword for top-level attributes. Rows from one item share a prefix.

CREATE TABLE IF NOT EXISTS rt_occurrence (
    rt_occurrence_id BIGINT PRIMARY KEY,
    person_id BIGINT NOT NULL,
    visit_occurrence_id BIGINT,
    rt_concept_id INTEGER NOT NULL DEFAULT 0,
    rt_start_datetime TIMESTAMP,
    rt_end_datetime TIMESTAMP,
    rt_type_concept_id INTEGER NOT NULL DEFAULT 0,
    rt_source_concept_id BIGINT NOT NULL,
    rt_source_value TEXT NOT NULL,
    source_object_uid TEXT NOT NULL,
    source_file TEXT NOT NULL,
    CONSTRAINT uq_rt_occurrence_source_object UNIQUE (source_object_uid)
);

CREATE INDEX IF NOT EXISTS idx_rt_occurrence_person
    ON rt_occurrence (person_id);
CREATE INDEX IF NOT EXISTS idx_rt_occurrence_visit
    ON rt_occurrence (visit_occurrence_id);
CREATE INDEX IF NOT EXISTS idx_rt_occurrence_source_concept
    ON rt_occurrence (rt_source_concept_id);

CREATE TABLE IF NOT EXISTS rt_feature (
    rt_feature_id BIGINT PRIMARY KEY,
    rt_occurrence_id BIGINT NOT NULL REFERENCES rt_occurrence (rt_occurrence_id),
    feature_concept_id INTEGER NOT NULL DEFAULT 0,
    value_as_string TEXT,
    value_as_number DOUBLE PRECISION,
    value_as_concept_id INTEGER,
    unit_concept_id INTEGER,
    feature_source_concept_id BIGINT NOT NULL,
    unit_source_concept_id BIGINT,
    feature_date DATE,
    feature_datetime TIMESTAMP,
    feature_type_concept_id INTEGER NOT NULL DEFAULT 0,
    rt_source_value TEXT,
    rt_source_path TEXT,
    source_file TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rt_feature_occurrence
    ON rt_feature (rt_occurrence_id);
CREATE INDEX IF NOT EXISTS idx_rt_feature_source_concept
    ON rt_feature (feature_source_concept_id);
CREATE INDEX IF NOT EXISTS idx_rt_feature_value_num
    ON rt_feature (value_as_number);

-- feature_concept_name appears in the CSV export for readability. It is an
-- export convenience resolved from the vocabulary and is intentionally not
-- duplicated in this normalized relational table.
