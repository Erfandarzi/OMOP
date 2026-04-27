-- RADIUM proof-of-concept schema.
--
-- This schema documents the two radiotherapy extension tables used by the
-- reference extractor. It is intentionally small and OMOP-compatible: person_id
-- and visit_occurrence_id are expected to reference OMOP PERSON and
-- VISIT_OCCURRENCE tables in a full CDM deployment.

CREATE TABLE IF NOT EXISTS rt_occurrence (
    rt_occurrence_id BIGINT PRIMARY KEY,
    person_id BIGINT NOT NULL,
    visit_occurrence_id BIGINT,
    rt_concept_id INTEGER NOT NULL,
    rt_start_datetime TEXT,
    rt_end_datetime TEXT,
    rt_type_concept_id INTEGER DEFAULT 0,
    rt_source_value TEXT,
    source_file TEXT
);

CREATE INDEX IF NOT EXISTS idx_rt_occurrence_person
    ON rt_occurrence (person_id);

CREATE INDEX IF NOT EXISTS idx_rt_occurrence_visit
    ON rt_occurrence (visit_occurrence_id);

CREATE INDEX IF NOT EXISTS idx_rt_occurrence_concept
    ON rt_occurrence (rt_concept_id);

CREATE TABLE IF NOT EXISTS rt_feature (
    rt_feature_id BIGINT PRIMARY KEY,
    rt_occurrence_id BIGINT NOT NULL REFERENCES rt_occurrence (rt_occurrence_id),
    feature_concept_id INTEGER NOT NULL,
    feature_concept_name TEXT,
    value_as_string TEXT,
    value_as_number DOUBLE PRECISION,
    value_as_concept_id INTEGER,
    unit_concept_id INTEGER,
    feature_date TEXT,
    feature_datetime TEXT,
    feature_type_concept_id INTEGER DEFAULT 0,
    rt_source_value TEXT,
    source_file TEXT
);

CREATE INDEX IF NOT EXISTS idx_rt_feature_occurrence
    ON rt_feature (rt_occurrence_id);

CREATE INDEX IF NOT EXISTS idx_rt_feature_concept
    ON rt_feature (feature_concept_id);

CREATE INDEX IF NOT EXISTS idx_rt_feature_value_num
    ON rt_feature (value_as_number);
