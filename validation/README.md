# RADIUM validation

The validation suite combines immutable public DICOM-RT examples with synthetic
edge cases. Public source objects are downloaded directly from pinned upstream
revisions and are not redistributed in this repository.

```bash
python validation/fetch_public_fixtures.py
python validation/generate_synthetic_fixtures.py
python validation/run_validation.py
python validation/revision_audit.py
python validation/nested_coverage.py
```

`fixture_manifest.json` records source URLs, revisions, licenses, byte counts,
and SHA-256 checksums. `validation_results.json`, `validation_results.csv`, and
`VALIDATION.md` contain aggregate results. No protected institutional source
data are used by this reproducible suite.
