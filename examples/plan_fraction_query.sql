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
   AND f_intent.feature_concept_name = 'PLAN_INTENT'
JOIN rt_feature AS f_fx
    ON o.rt_occurrence_id = f_fx.rt_occurrence_id
   AND f_fx.feature_concept_name = 'NUMBER_OF_FRACTIONS_PLANNED'
WHERE o.rt_source_value = 'RTPLAN'
  AND f_fx.value_as_number > 25;
