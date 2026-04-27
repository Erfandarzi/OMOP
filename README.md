<div align="center">

# RADIUM

### Radiotherapy Data Integration into the OMOP Common Data Model

A proof-of-concept reference implementation for mapping DICOM-RT data into a radiotherapy-specific, OMOP-compatible research data model.

[![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![DICOM-RT](https://img.shields.io/badge/DICOM--RT-RTPLAN%20%7C%20RTSTRUCT%20%7C%20RTDOSE%20%7C%20RTIMAGE-2B6CB0?style=flat-square)](https://www.dicomstandard.org/)
[![OMOP CDM](https://img.shields.io/badge/OMOP%20CDM-compatible-38A169?style=flat-square)](https://ohdsi.github.io/CommonDataModel/)
[![Status](https://img.shields.io/badge/status-proof%20of%20concept-F6AD55?style=flat-square)](#project-status)

</div>

---

## Overview

**RADIUM** is a proposed radiotherapy-specific extension to the Observational Medical Outcomes Partnership Common Data Model (OMOP CDM). It is designed to organize radiation oncology technical data, including treatment plans, structure sets, dose objects, images, machine parameters, and delivery-related metadata, in a structure that can be queried alongside clinical outcomes.

This repository contains the public reference implementation used to demonstrate that exported DICOM-RT objects can be parsed and represented in the proposed RADIUM tables:

- `rt_occurrence`: one row per radiotherapy-related DICOM object or event
- `rt_feature`: detailed attributes linked to each radiotherapy occurrence

RADIUM is intended for **downstream research, quality assurance, dose-outcome analysis, and AI development**. It is not intended to replace treatment planning systems, treatment management systems, PACS, DICOM-RT, or clinical documentation platforms.

---

## Why This Exists

Radiation oncology data are rich but fragmented. A single treatment course may involve CT or MR simulation images, RTSTRUCT contours, RTPLAN beam and prescription metadata, RTDOSE grids, treatment verification images, clinical toxicity records, and longitudinal outcomes. DICOM-RT provides a standard exchange format for many technical objects, but it does not by itself provide an analytics-ready relational model that links treatment parameters with broader clinical data.

RADIUM addresses this downstream analytics gap by transforming exported radiotherapy data into an OMOP-compatible structure.

| Current challenge | RADIUM approach |
| --- | --- |
| Different institutions use different structure names | Preserve source values while mapping extracted features to standardized concepts |
| DICOM-RT objects are file-centric | Convert DICOM metadata into relational tables |
| Technical RT data are separated from clinical outcomes | Link radiotherapy rows to OMOP-style `person_id` and `visit_occurrence_id` |
| Multi-institutional analytics require manual reconciliation | Use shared table structures and concept IDs |
| AI and QA pipelines need consistent features | Export normalized `rt_occurrence` and `rt_feature` tables |

---

## System Position

RADIUM sits downstream of clinical systems. Data flow is intentionally one-way: clinical systems export data, the ETL layer maps the data, and RADIUM supports analytics.

```mermaid
flowchart LR
    subgraph Clinical[Upstream clinical systems]
        TPS[Treatment planning systems<br/>Eclipse, RayStation]
        TMS[Treatment management systems<br/>ARIA, Mosaiq]
        EHR[EHR and outcomes systems]
        PACS[PACS / imaging archives]
    end

    subgraph Export[Export layer]
        DICOM[DICOM-RT<br/>RTPLAN, RTSTRUCT, RTDOSE, RTIMAGE]
        ClinicalData[Clinical outcomes<br/>toxicity, survival, response]
        Proprietary[Proprietary technical files]
    end

    subgraph ETL[Transformation layer]
        Parse[Parse]
        Map[Map concepts]
        Deid[De-identify]
        Validate[Validate]
    end

    subgraph Radium[RADIUM data model]
        Occurrence[rt_occurrence]
        Feature[rt_feature]
        Schema[radium_schema.sql]
        OMOP[OMOP CDM links]
    end

    subgraph Uses[Downstream uses]
        Research[Research cohorts]
        QA[Quality assurance]
        AI[AI / ML datasets]
        Outcomes[Dose-outcome analysis]
    end

    TPS --> DICOM
    TMS --> DICOM
    PACS --> DICOM
    EHR --> ClinicalData
    DICOM --> Parse
    ClinicalData --> Parse
    Proprietary --> Parse
    Parse --> Map --> Deid --> Validate
    Validate --> Occurrence
    Validate --> Feature
    Occurrence --> OMOP
    Feature --> Schema
    OMOP --> Research
    Feature --> QA
    Feature --> AI
    Feature --> Outcomes
```

RADIUM does **not** write standardized structures, doses, or plans back into the treatment planning system. Harmonization occurs only in the downstream analytics layer.

---

## Data Model in 60 Seconds

```mermaid
erDiagram
    PERSON ||--o{ RT_OCCURRENCE : has
    VISIT_OCCURRENCE ||--o{ RT_OCCURRENCE : contextualizes
    RT_OCCURRENCE ||--o{ RT_FEATURE : describes
    CONCEPT ||--o{ RT_OCCURRENCE : classifies
    CONCEPT ||--o{ RT_FEATURE : defines

    PERSON {
        integer person_id PK
    }

    VISIT_OCCURRENCE {
        integer visit_occurrence_id PK
        integer person_id FK
    }

    RT_OCCURRENCE {
        integer rt_occurrence_id PK
        integer person_id FK
        integer visit_occurrence_id FK
        integer rt_concept_id FK
        datetime rt_start_datetime
        datetime rt_end_datetime
        string rt_source_value
    }

    RT_FEATURE {
        integer rt_feature_id PK
        integer rt_occurrence_id FK
        integer feature_concept_id FK
        string feature_concept_name
        number value_as_number
        string value_as_string
        integer value_as_concept_id FK
        integer unit_concept_id FK
        date feature_date
        datetime feature_datetime
    }

    CONCEPT {
        integer concept_id PK
        string concept_name
        string domain_id
        string vocabulary_id
    }
```

A treatment course, imaging acquisition, plan object, dose object, or structure set can be represented as an `rt_occurrence`. Detailed extracted values, such as plan intent, number of fractions, ROI names, contour counts, dose units, image position, gantry angle, or source-to-axis distance, are stored as linked `rt_feature` rows.

---

## What the Extractor Captures

`DICOM.py` parses local DICOM files and emits two CSV-style tables.

| DICOM object | Example extracted fields |
| --- | --- |
| `RTPLAN` | plan label, plan name, plan intent, plan geometry, prescription description, fraction groups, number of beams, planned fractions, beam names, machine name, radiation type, control point angles |
| `RTSTRUCT` | structure set label/name/description/date/time, ROI names, ROI descriptions, interpreted type, observation label, display color, contour counts, contour point counts |
| `RTDOSE` | dose grid scaling, dose units, dose summation type, grid frame count, DVH type, DVH minimum/maximum/mean dose when present |
| `RTIMAGE` | image type, pixel spacing, patient position, gantry angle, table position, SAD, SID |
| `CT` / `MR` / `XA` | image and geometry metadata available through the DICOM image extraction path |
| all supported objects | patient, study, series, institution, equipment, and approval metadata where present |

The concept vocabulary in this reference implementation is preliminary and intentionally local. Production use should replace the placeholder concept IDs with a governed RADIUM vocabulary release.

---

## Quickstart

### 1. Clone the repository

```bash
git clone https://github.com/Erfandarzi/OMOP.git
cd OMOP
```

### 2. Create an environment

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Run the extraction

```bash
python DICOM.py /path/to/exported/dicom/files --recursive --output-dir output
```

Expected outputs:

```text
output/rt_occurrences.csv
output/rt_features.csv
```

Useful options:

```bash
python DICOM.py /path/to/dicom --output-dir output
python DICOM.py /path/to/dicom --recursive --exclude-unknown
python DICOM.py /path/to/dicom --hash-salt institution_specific_salt
python DICOM.py /path/to/dicom --verbose
```

The extractor supports `.dcm`, `.dicom`, `.IMA`, `.zip`, and extensionless DICOM files.

---

## Example Output Shape

### `rt_occurrences.csv`

| rt_occurrence_id | person_id | visit_occurrence_id | rt_concept_id | rt_start_datetime | rt_source_value |
| --- | --- | --- | --- | --- | --- |
| 73420102 | 93316194 | 84051307 | 1000 | 20100113145939.984000 | RTPLAN |
| 33384462 | 93316194 | 84051307 | 1001 | 20100113145939.984000 | RTDOSE |
| 35102250 | 93316194 | 84051307 | 1003 | 20100113145939.984000 | RTIMAGE |

### `rt_features.csv`

| rt_feature_id | rt_occurrence_id | feature_concept_id | feature_concept_name | value_as_string | value_as_number |
| --- | --- | --- | --- | --- | --- |
| 90894720 | 73420102 | 1205 | PLAN_INTENT | CURATIVE |  |
| 93769780 | 73420102 | 1207 | PRESCRIPTION_DESCRIPTION | Boostplan P, 5 x 1.8 GyE |  |
| 72502714 | 35102250 | 1500 | IMAGE_TYPE | DERIVED, SECONDARY, DRR |  |

IDs are generated from source identifiers with a configurable hash salt. Institutions should set an institution-specific salt and review de-identification requirements before sharing outputs.

---

## SQL Schema

The repository includes `radium_schema.sql`, a compact SQL schema for the two RADIUM extension tables. It is intentionally compatible with OMOP-style identifiers:

```bash
psql my_omop_database -f radium_schema.sql
```

In a full OMOP deployment, `person_id` and `visit_occurrence_id` should reference the OMOP `PERSON` and `VISIT_OCCURRENCE` tables. This repository keeps the schema standalone so reviewers and implementers can inspect the proposed extension without requiring a full OMOP installation.

---

## Representative Query

Once loaded into a relational database, RADIUM tables support OMOP-style cohort and feature queries. For example, a researcher can identify treatment plans with more than 25 planned fractions and retrieve their plan intent:

```sql
SELECT
    o.rt_occurrence_id,
    o.person_id,
    f_intent.value_as_string AS plan_intent,
    f_fx.value_as_number AS number_of_fractions
FROM rt_occurrence o
JOIN rt_feature f_intent
    ON o.rt_occurrence_id = f_intent.rt_occurrence_id
   AND f_intent.feature_concept_name = 'PLAN_INTENT'
JOIN rt_feature f_fx
    ON o.rt_occurrence_id = f_fx.rt_occurrence_id
   AND f_fx.feature_concept_name = 'NUMBER_OF_FRACTIONS_PLANNED'
WHERE o.rt_concept_id = 1000
  AND f_fx.value_as_number > 25;
```

This is the kind of query that is difficult to perform directly across heterogeneous DICOM-RT files without prior extraction, normalization, and concept mapping.

---

## Validation Snapshot

This repository supports the RADIUM manuscript as a proof-of-concept reference implementation. In an institutional pilot, the extraction pipeline was applied to exported radiotherapy DICOM data and produced 950 `rt_occurrence` records with associated `rt_feature` rows across multiple radiotherapy-related modalities.

The underlying DICOM files and full pilot export are not included in this repository because they contain protected health information. The included CSV files are output-structure examples. A fully de-identified public regression fixture is planned for a future release.

---

## Project Status

This repository should be interpreted as a **reference implementation**, not a production clinical ETL platform.

| Area | Current status |
| --- | --- |
| DICOM-RT parsing | Initial support for RTPLAN, RTSTRUCT, RTDOSE, RTIMAGE, CT, MR, XA, and common metadata |
| Table generation | CSV outputs for `rt_occurrence` and `rt_feature` |
| SQL schema | Standalone schema in `radium_schema.sql` |
| OMOP compatibility | Table design aligns with OMOP-style identifiers and foreign-key concepts |
| Database loading | Schema provided; automated loading is not yet implemented |
| Vocabulary governance | Preliminary local concept IDs only |
| De-identification | Stable hashed identifiers with configurable salt; not a complete institutional privacy workflow |
| Validation | Institutional pilot completed; public reproducible fixture pending |
| Tests | Planned |

---

## Repository Structure

```text
.
├── DICOM.py              # DICOM-RT to RADIUM CSV extractor
├── README.md             # Project overview and usage guide
├── radium_schema.sql     # SQL schema for rt_occurrence and rt_feature
├── requirements.txt      # Python dependencies
├── rt_occurrences.csv    # Example occurrence output
├── rt_features.csv       # Example feature output
├── tag_analyze.py        # Utility for inspecting available DICOM tags
└── download (3).png      # Existing project image asset
```

---

## Roadmap

- Add a fully de-identified synthetic DICOM-RT fixture
- Add unit tests for each modality-specific extractor
- Add a governed RADIUM vocabulary file with version metadata
- Add automated PostgreSQL and DuckDB loading examples
- Add validation checks for required DICOM attributes and referential integrity
- Expand RTDOSE handling for DVH-derived and voxel/statistical features where available
- Add documentation for multi-institutional harmonization workflows
- Add examples linking RADIUM rows to OMOP `CONDITION_OCCURRENCE`, `MEASUREMENT`, and outcome tables

---

## Design Principles

RADIUM is designed around six principles:

1. **Comprehensiveness** - represent treatment plans, dose, structures, images, and related metadata.
2. **Interoperability** - preserve compatibility with OMOP CDM and DICOM-RT workflows.
3. **Flexibility** - accommodate evolving radiotherapy techniques, including adaptive and MR-guided workflows.
4. **Privacy preservation** - support downstream research without requiring changes to source clinical systems.
5. **Standardization** - map local source values into consistent table structures and concept IDs.
6. **Scalability** - support multi-institutional research, QA, and AI-ready datasets.

---

## Scope and Non-Goals

RADIUM complements existing standards and systems. It does not replace them.

| RADIUM does | RADIUM does not |
| --- | --- |
| Organize exported RT data for research | Replace DICOM-RT |
| Link RT features to OMOP-style clinical context | Replace Eclipse, RayStation, ARIA, Mosaiq, or PACS |
| Preserve source values while enabling concept mapping | Write standardized names back into planning systems |
| Support downstream analytics and QA | Serve as a clinical treatment-delivery system |
| Provide a schema for AI-ready data extraction | Guarantee production-grade ETL, validation, or privacy compliance in this prototype |

---

## Citation

If you use this repository or data model in academic work, please cite the associated RADIUM manuscript when available.

```text
RADIUM: Universal Standard Data Model for Radiotherapy
```

---

## Contributing

Contributions are welcome, especially in the following areas:

- DICOM-RT modality coverage
- OMOP vocabulary mapping
- SQL schema definitions
- Synthetic or de-identified sample data
- Validation tests
- Documentation for institutional ETL workflows

Please avoid committing identifiable patient data, DICOM files containing protected health information, or institutional credentials.
