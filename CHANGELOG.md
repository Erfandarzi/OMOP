# Changelog

## 0.2.1 - 2026-12-08

- New nullable `rt_feature.rt_source_path`: item-indexed location of every value,
  also used to key `rt_feature_id`. Feature identifiers differ from 0.2.0.
- Export ReferencedBeamNumber (new concept `REFERENCED_BEAM_NUMBER`) and the
  ReferencedROINumber of ROI observations and ROI contour items.
- Beam meterset is kept for every fraction group instead of the last one.
- DVH dose statistics take their source unit from the DVH item's DoseUnits.
- Feature identifiers stay unique when one ROI has several observations.
- `domain_id` and `concept_class_id` fit the OMOP CDM v5.4 20-character limit.
- The reference oracle matches on the item-indexed path; harness reports counts
  and proportions without confidence intervals.
- The dose-outcome example selects a named ROI and is executed in validation.
- Fixed a TypeError in `tag_analyze.py`.

## 0.2.0-r2 - 2026-08-12

- Added a reproducible validation suite using 121 pinned public DICOM objects
  and 13 deterministic synthetic logical inputs.
- Added an independent field-level oracle, exact confidence intervals,
  three-run output hashing, integrity checks, and five-run performance results.
- Process every ZIP member and report unreadable, missing, duplicate, excluded,
  and unknown inputs rather than silently skipping them.
- Corrected beam meterset extraction to use
  `FractionGroupSequence.ReferencedBeamSequence.BeamMeterset`.
- Removed the shared identifier-hash salt and limited provenance to relative
  source tokens.
- Aligned the SQL, CSV, and manuscript schemas and adopted non-standard RADIUM
  source concepts above 2,000,000,000.
- Replaced legacy institutional example CSVs with deterministic synthetic data.

## 0.1.0 - 2026-04-27

- Initial reference extractor, schema, vocabulary snapshot, and query examples.
