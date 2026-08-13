-- Representative RADIUM query:
-- Find RTPLAN records with more than 25 planned fractions and return plan intent.

SELECT
    o.rt_occurrence_id,
    o.person_id,
    f_intent.value_as_string AS plan_intent,
    f_fx.value_as_number AS number_of_fractions
FROM rt_occurrence AS o
JOIN rt_feature AS f_intent
    ON o.rt_occurrence_id = f_intent.rt_occurrence_id
JOIN concept AS c_intent
    ON f_intent.feature_source_concept_id = c_intent.concept_id
   AND c_intent.vocabulary_id = 'RADIUM'
   AND c_intent.concept_code = 'PLAN_INTENT'
JOIN rt_feature AS f_fx
    ON o.rt_occurrence_id = f_fx.rt_occurrence_id
JOIN concept AS c_fx
    ON f_fx.feature_source_concept_id = c_fx.concept_id
   AND c_fx.vocabulary_id = 'RADIUM'
   AND c_fx.concept_code = 'NUMBER_OF_FRACTIONS_PLANNED'
WHERE o.rt_source_value = 'RTPLAN'
  AND f_fx.value_as_number > 25;
