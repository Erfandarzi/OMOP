-- Illustrative dose-outcome analysis pattern (not an empirical validation result):
-- Link RADIUM dose features to OMOP clinical outcomes by person_id.
--
-- This example assumes CTCAE xerostomia has already been mapped into an OMOP
-- CONDITION_OCCURRENCE concept and that parotid mean dose is represented as a
-- RADIUM feature. Concept names should be replaced by governed concept IDs in a
-- production vocabulary release.

SELECT
    o.person_id,
    dose.value_as_number AS mean_parotid_dose_gy,
    outcome.condition_start_date,
    outcome.condition_concept_id
FROM rt_occurrence AS o
JOIN rt_feature AS dose
    ON o.rt_occurrence_id = dose.rt_occurrence_id
JOIN concept AS dose_concept
    ON dose.feature_source_concept_id = dose_concept.concept_id
   AND dose_concept.vocabulary_id = 'RADIUM'
   AND dose_concept.concept_code = 'DVH_MEAN_DOSE'
JOIN condition_occurrence AS outcome
    ON o.person_id = outcome.person_id
WHERE dose.value_as_number >= 26
  AND outcome.condition_concept_id = :ctcae_grade_2_xerostomia_concept_id;
