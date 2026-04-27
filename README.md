<p align="center">
  <img src="download%20(3).png" alt="RADIUM data model" width="820">
</p>

<h1 align="center">RADIUM</h1>

<p align="center">
  <b>Radiotherapy data, normalized for OMOP-style research.</b>
  <br>
  Parse exported DICOM-RT into query-ready <code>rt_occurrence</code> and <code>rt_feature</code> tables.
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.8%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python"></a>
  <a href="https://www.dicomstandard.org/"><img src="https://img.shields.io/badge/DICOM--RT-RTPLAN%20%7C%20RTSTRUCT%20%7C%20RTDOSE%20%7C%20RTIMAGE-2B6CB0?style=for-the-badge" alt="DICOM-RT"></a>
  <a href="https://ohdsi.github.io/CommonDataModel/"><img src="https://img.shields.io/badge/OMOP-compatible-38A169?style=for-the-badge" alt="OMOP compatible"></a>
  <img src="https://img.shields.io/badge/status-reference%20implementation-F6AD55?style=for-the-badge" alt="Reference implementation">
</p>

---

## What Is RADIUM?

RADIUM is a radiotherapy-specific extension pattern for the OMOP Common Data Model. It converts technical radiation oncology data into a relational structure that can be linked with clinical outcomes for research, quality assurance, dose-outcome analysis, and AI development.

RADIUM is **downstream-only**. It does not replace DICOM-RT, ARIA, Mosaiq, Eclipse, RayStation, PACS, or the EHR, and it does not write standardized structures or plans back into clinical systems.

| Source reality | RADIUM output |
| --- | --- |
| DICOM-RT files are object/file centered | Relational `rt_occurrence` and `rt_feature` tables |
| Structure names differ across institutions | Source values preserved, mapped features standardized |
| Plan, structure, dose, and outcome data are separated | RT data can link to OMOP `PERSON`, `VISIT_OCCURRENCE`, and outcomes |
| Multi-institutional analysis requires manual cleanup | Shared schema, local concept vocabulary, SQL-ready outputs |

---

## Install

```bash
git clone https://github.com/Erfandarzi/OMOP.git
cd OMOP

python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Conda users can use an existing environment instead:

```bash
conda activate dify
python -m pip install -r requirements.txt
```

---

## Use

```bash
python DICOM.py /path/to/dicom-export --recursive --output-dir output --write-concepts
```

Outputs:

```text
output/
├── rt_occurrences.csv
├── rt_features.csv
└── radium_concepts.csv
```

Supported inputs: `.dcm`, `.dicom`, `.IMA`, `.zip`, and extensionless DICOM files.

---

## Extracted Coverage

| Object | Examples captured |
| --- | --- |
| `RTPLAN` | plan label, intent, prescription, planned fractions, beams, machine, control point angles |
| `RTSTRUCT` | ROI names, descriptions, interpreted type, display color, contour count, contour point count |
| `RTDOSE` | dose units, dose grid scaling, summation type, DVH min/max/mean when present |
| `RTIMAGE`, `CT`, `MR`, `XA` | image type, spacing, orientation, patient position, gantry/table geometry |
| Common metadata | study, series, equipment, institution, approval, source file |

---

## Data Model

```mermaid
erDiagram
    PERSON ||--o{ RT_OCCURRENCE : has
    VISIT_OCCURRENCE ||--o{ RT_OCCURRENCE : contextualizes
    RT_OCCURRENCE ||--o{ RT_FEATURE : describes
    CONCEPT ||--o{ RT_FEATURE : defines

    RT_OCCURRENCE {
        bigint rt_occurrence_id PK
        bigint person_id FK
        bigint visit_occurrence_id FK
        int rt_concept_id
        text rt_source_value
        text source_file
    }

    RT_FEATURE {
        bigint rt_feature_id PK
        bigint rt_occurrence_id FK
        int feature_concept_id
        text feature_concept_name
        text value_as_string
        double value_as_number
        int unit_concept_id
    }
```

SQL schema: [`radium_schema.sql`](radium_schema.sql)

Vocabulary snapshot: [`radium_concepts.csv`](radium_concepts.csv)

---

## Query Example

Find RT plans with more than 25 planned fractions:

```sql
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
```

More examples:

- [`examples/plan_fraction_query.sql`](examples/plan_fraction_query.sql)
- [`examples/dose_outcome_query.sql`](examples/dose_outcome_query.sql)

---

## Workflow Position

```mermaid
flowchart LR
    A[TPS / TMS / PACS / EHR] --> B[DICOM-RT + clinical exports]
    B --> C[Parse, map, de-identify]
    C --> D[RADIUM tables]
    D --> E[Research cohorts]
    D --> F[QA analytics]
    D --> G[AI / ML datasets]
    D --> H[Dose-outcome analysis]
```

Data flow is unidirectional. RADIUM harmonizes exported data for analysis; source clinical systems remain unchanged.

---

## Validation Snapshot

An institutional pilot extraction produced **950 `rt_occurrence` records** with associated `rt_feature` rows across radiotherapy-related DICOM modalities. Protected DICOM files and the full pilot export are not included. The tracked CSVs demonstrate the output shape.

For reviewer mapping, see [`docs/reviewer_alignment.md`](docs/reviewer_alignment.md).

---

## Project Status

| Area | Status |
| --- | --- |
| DICOM-RT extraction | Reference implementation |
| SQL schema | Included |
| Vocabulary | Local preliminary snapshot |
| OMOP integration | Compatible identifiers; full CDM loading not automated |
| De-identification | Stable hashed IDs with configurable salt |
| Public test fixture | Planned |

---

## Repository

```text
.
├── DICOM.py
├── radium_schema.sql
├── radium_concepts.csv
├── rt_occurrences.csv
├── rt_features.csv
├── examples/
├── docs/
└── tag_analyze.py
```

---

## Citation

```text
RADIUM: Universal Standard Data Model for Radiotherapy
```
