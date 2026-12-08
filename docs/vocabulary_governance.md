# Vocabulary governance

RADIUM 0.2.1 provides a preliminary extension vocabulary, not an official OMOP
standard vocabulary. Its rules are:

1. Custom identifiers are above 2,000,000,000 and are marked non-standard.
2. Standard-concept fields remain `0` until a mapping has been reviewed against
   a released OMOP vocabulary; local concepts reside in source-concept fields.
3. Original DICOM modality values, keywords, and item-indexed source paths are retained.
4. A concept code is never silently reused for a different meaning. Additions,
   deprecations, or corrected definitions require a vocabulary-version change
   and changelog entry.
5. Proposed mappings should record the submitter, source standard and version,
   clinical definition, unit, examples, and reviewer decision.
6. A production deployment should maintain site-local mapping tables and run
   concept-existence and concept-label consistency checks during ETL.

The included snapshot demonstrates implementability. External OHDSI and
radiotherapy-community review remains necessary before describing any RADIUM
extension concept as governed or standard.
