-- Dose to a named structure, linked to an OMOP outcome (RADIUM 0.2.1).
-- Parameters: :roi_name, :min_mean_dose_gy, :outcome_concept_id
--
-- How the join works:
--   1. rt_source_path ties DVHMeanDose to the referenced ROI number of the same
--      DVH item, and ROIName to ROINumber of the same structure-set item.
--   2. The RT Dose and RT Structure Set objects are paired by person_id and the
--      Study Instance UID feature. A study with several structure sets needs a
--      stricter pairing: 0.2.1 does not extract Referenced SOP Instance UIDs.
--   3. Only doses whose DVH item is in GY carry the GY source unit.
-- The outcome join is a pattern only: no clinical outcomes were evaluated.

WITH feature AS (
    SELECT f.rt_occurrence_id, f.rt_source_path, f.value_as_string,
           f.value_as_number, f.unit_source_concept_id, c.concept_code
    FROM rt_feature AS f
    JOIN concept AS c
      ON c.concept_id = f.feature_source_concept_id
     AND c.vocabulary_id = 'RADIUM'
),
roi_dose AS (
    SELECT o.person_id,
           roi_name.value_as_string AS roi_name,
           mean_dose.value_as_number AS mean_dose_gy
    FROM rt_occurrence AS o
    JOIN feature AS mean_dose
      ON mean_dose.rt_occurrence_id = o.rt_occurrence_id
     AND mean_dose.concept_code = 'DVH_MEAN_DOSE'
    JOIN concept AS unit
      ON unit.concept_id = mean_dose.unit_source_concept_id
     AND unit.concept_code = 'GY'
    JOIN feature AS dose_roi
      ON dose_roi.rt_occurrence_id = o.rt_occurrence_id
     AND dose_roi.concept_code = 'REFERENCED_ROI_NUMBER'
     AND dose_roi.rt_source_path = REPLACE(mean_dose.rt_source_path,
             'DVHMeanDose', 'DVHReferencedROISequence[1].ReferencedROINumber')
    JOIN feature AS dose_study
      ON dose_study.rt_occurrence_id = o.rt_occurrence_id
     AND dose_study.concept_code = 'STUDY_INSTANCE_UID'
    JOIN rt_occurrence AS s
      ON s.person_id = o.person_id
     AND s.rt_source_value = 'RTSTRUCT'
    JOIN feature AS struct_study
      ON struct_study.rt_occurrence_id = s.rt_occurrence_id
     AND struct_study.concept_code = 'STUDY_INSTANCE_UID'
     AND struct_study.value_as_string = dose_study.value_as_string
    JOIN feature AS roi_number
      ON roi_number.rt_occurrence_id = s.rt_occurrence_id
     AND roi_number.concept_code = 'ROI_NUMBER'
     AND roi_number.value_as_number = dose_roi.value_as_number
    JOIN feature AS roi_name
      ON roi_name.rt_occurrence_id = s.rt_occurrence_id
     AND roi_name.concept_code = 'ROI_NAME'
     AND roi_name.rt_source_path = REPLACE(roi_number.rt_source_path, 'ROINumber', 'ROIName')
    WHERE o.rt_source_value = 'RTDOSE'
)
SELECT d.person_id,
       d.roi_name,
       d.mean_dose_gy,
       outcome.condition_start_date,
       outcome.condition_concept_id
FROM roi_dose AS d
JOIN condition_occurrence AS outcome
  ON outcome.person_id = d.person_id
WHERE d.roi_name = :roi_name
  AND d.mean_dose_gy >= :min_mean_dose_gy
  AND outcome.condition_concept_id = :outcome_concept_id;
