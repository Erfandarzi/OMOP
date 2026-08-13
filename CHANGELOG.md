# Changelog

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
