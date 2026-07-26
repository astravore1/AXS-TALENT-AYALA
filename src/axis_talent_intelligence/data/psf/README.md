# PSF AI Workforce Dataset

This dataset contains the extracted Philippine Skills Framework (PSF) AI workforce data, including career paths, competency rubrics, job-role requirements, and supporting reference files.

---

# Career Paths and Job Roles

A total of **31 job roles** were extracted across **6 career paths**, spanning from entry-level positions to executive leadership.

## 1. Business Intelligence & Strategy (7 Roles)

- Associate Data Analyst
- Data Analyst
- Business Intelligence Analyst
- Senior BI Analyst
- Business Analytics Manager
- Business Analytics Director
- Chief Business Function Officer

## 2. Data Stewardship (4 Roles)

- Data Quality Specialist
- Data Governance Officer
- Data Governance Manager
- Chief Data Officer

## 3. Data Engineering (6 Roles)

- Associate Data Engineer
- Data Engineer
- Senior Data Engineer
- Data Architect
- Chief Data Architect
- Chief Information Officer

## 4. Data Science (5 Roles)

- Machine Learning Engineer
- Data Scientist
- Senior Data Scientist
- Chief Data Scientist
- Chief Analytics Officer

## 5. AI Engineering (4 Roles)

- AI Engineer
- Senior AI Engineer
- Chief AI Engineer
- Chief Technology Officer

## 6. Applied Data/AI Research (5 Roles)

- Applied Data/AI Researcher
- Senior Applied Data/AI Researcher
- Research Manager
- Director of Research
- Chief Scientific Officer

> **Observation:** The number of required competencies increases with seniority. For example, an **Associate Data Analyst** requires **11 functional skills**, while a **Chief AI Engineer** requires **43 functional skills**, naturally forming a career progression ladder.

---

# Dataset Files

## Layer 1 — Competency Rubric (Qualitative Evaluation Reference)

These files define **how competency levels are evaluated**.

### `psf_functional_competencies.csv`

Contains **78 functional competencies**, including:

- Competency name
- Official description
- Range of application

---

### `psf_functional_levels.csv`

Contains **256 competency-level records**.

Each row corresponds to a specific competency at a particular proficiency level and includes:

- Official competency code
  - Example: `AAI-DIM1-3001-1.1`
- Level description
- Underpinning knowledge
- Skills application

This serves as the qualitative rubric for determining competency levels rather than relying solely on numerical scores.

---

### `psf_enabling_competencies.csv`

Contains the **16 enabling (soft) competencies**.

---

### `psf_enabling_levels.csv`

Defines the proficiency expectations for each enabling competency across:

- Basic
- Intermediate
- Advanced

A total of **48 competency-level records** are included.

---

## Layer 2 — Job Role Requirements (Demand)

These files define the competency requirements for each job role.

### `psf_job_roles.csv`

Contains the catalog of **31 AI-related job roles**, including:

- Role title
- Career path
- Role description

---

### `psf_role_functional_skills.csv`

Contains **882 role-to-functional competency mappings**.

Each record specifies:

- Job role
- Required functional competency
- Required proficiency level

This file serves as the primary reference for determining the technical competencies required for each position.

---

### `psf_role_enabling_skills.csv`

Contains **379 role-to-enabling competency mappings**, specifying the required soft-skill proficiency for each role.

---

### `psf_role_work_functions.csv`

Contains **635 work-function records**, including:

- Critical work functions
- Key tasks
- Typical responsibilities

These descriptions are useful for:

- Job descriptions
- Candidate experience matching
- Behavioral justification during assessments

---

## Layer 3 — Convenience Files

### `psf_aai.db`

SQLite database containing all dataset tables preloaded for direct querying.

---

### JSON Files

JSON versions of the dataset are also included for applications that prefer hierarchical object structures instead of relational tables.

---

# Notes

- The **Data/AI Education** career path does **not** include role tables. This is intentional, as the PSF framework refers users to the **UNESCO AI Competency Framework for Teachers** (page 102). Therefore, the extracted **31 roles represent the complete set of AI workforce roles defined within the PSF document**.

- Long text fields use the **`|` (pipe)** character as an internal delimiter to separate multiple knowledge or skill bullet points within a single database field.

---

# Conceptual Model

The dataset is designed around three interconnected layers:

```
          Job Roles
              │
              ▼
      Required Competencies
              │
              ▼
      Competency Rubric
              │
              ▼
   Candidate Assessment
              │
              ▼
      Readiness Evaluation
```

In summary:

- **Job roles define the target.**
- **The competency rubric defines the evaluation criteria.**
- **Candidates are assessed against both to determine readiness, identify competency gaps, and support career progression recommendations.**
