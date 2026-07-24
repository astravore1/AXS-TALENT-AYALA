# AXIS — Academic eXcellence & Industry Synergy

**AI-powered talent intelligence platform for the academe-to-industry pipeline.**

AXIS evaluates student/candidate competency against the **PSF-AAI** (Philippine Skills Framework — Analytics & AI) job-role standard, identifies concrete skill gaps, generates a personalised 4-week upskilling syllabus, and matches candidates to open business-unit requisitions.

---

## Table of Contents

1. [What the project does](#1-what-the-project-does)
2. [Architecture](#2-architecture)
3. [Project structure](#3-project-structure)
4. [Setup & installation](#4-setup--installation)
5. [Environment variables](#5-environment-variables)
6. [Core concepts & data model](#6-core-concepts--data-model)
7. [The scoring engine (how readiness is computed)](#7-the-scoring-engine)
8. [The learning pathway (4-week syllabus)](#8-the-learning-pathway)
8a. [Upskill / Reassess](#8a-upskill--reassess)
9. [The matchmaking engine](#9-the-matchmaking-engine)
10. [LLM usage: temperatures, call sites, triggers](#10-llm-usage)
11. [Resilience: circuit breakers & offline fallback](#11-resilience)
12. [The financial ledger (admin ROI)](#12-the-financial-ledger)
13. [API reference](#13-api-reference)
14. [Key functions reference](#14-key-functions-reference)
15. [Frontend guide](#15-frontend-guide)
16. [Common workflows](#16-common-workflows)
17. [Where AI is used](#17-so-where-does-the-llm-actually-work)
18. [Troubleshooting](#18-troubleshooting)
19. [Change log](#19-change-log)

---

## 1. What the project does

Universities produce graduates. Companies have vacancies. The gap between them is rarely "no talent" — it is **no shared vocabulary** for what a graduate actually knows versus what a role actually requires.

AXIS closes that gap by:

| Step | What happens |
|------|--------------|
| **Ingest** | Candidate profile built from academic transcript, certifications, projects, extracurriculars. CVs/TORs can be uploaded as PDF and auto-parsed. |
| **Ontology** | Free-text course titles (e.g. `"database systems"`) are translated into standard **PSF competencies** (e.g. `Data Engineering`, `Data Design`). |
| **Diagnose** | Each required competency is graded against the PSF rubric to produce an attained level (L1–L5), a **skill matrix**, a **gap list**, and a **readiness score**. |
| **Route** | Outstanding gaps are distributed across a **4-week syllabus**, where each week is a module bundling several competencies. |
| **Match** | The candidate is vector-matched to open requisitions, producing **Top Best-Fit Roles** and alternatives with fit %. |
| **Deploy** | L&D admins can bypass modules (assert mastery), reassess, override pathways, and deploy the candidate into a requisition. |

**Two portals** share one dashboard:
- **L&D Portal** — metrics, candidate roster, analytics, matchmaking.
- **Admin Portal** — candidate database inspector and requisitions manager.

---

## 2. Architecture

```
┌──────────────────────────────────────────────────────────────┐
│  frontend/dashboard.html   (single-page UI, Tailwind + JS)   │
└───────────────────────────┬──────────────────────────────────┘
                            │  REST  /api/v1/...
┌───────────────────────────▼──────────────────────────────────┐
│  app.py  — FastAPI application                               │
│  routing · caching (passport bundle) · persistence · admin   │
└───────┬───────────────────────────────────┬──────────────────┘
        │                                   │
┌───────▼─────────────┐          ┌──────────▼─────────────────┐
│  AGENT PIPELINE     │          │  SERVICES                  │
│  ontology_agent     │          │  cv_extractor              │
│  diagnostic_agent   │          │  vacancy_scraper           │
│  routing_agent      │          │  curriculum                │
│  predictive_match   │          └────────────────────────────┘
│  vector_service     │
│  psf_repository     │
└───────┬─────────────┘
        │
┌───────▼─────────────────────────┐   ┌────────────────────────┐
│  llm_chain.py                   │   │  data/psf/*.csv        │
│  provider fallback + breakers   │   │  PSF-AAI framework     │
│         OpenRouter                │   │  31 roles, competencies│
└─────────────────────────────────┘   └────────────────────────┘
        │
┌───────▼──────────────────────────────────────────────────────┐
│  SQLite via async SQLAlchemy  (axis_talent.db)               │
│  talent_roster · bu_demand                                    │
└──────────────────────────────────────────────────────────────┘
```

**Design principle: compute-once, cache, refresh explicitly.**
The expensive pipeline (ontology → diagnostic → routing) runs on **writes only** (seed, add, reassess, override, reset). Reads serve a cached `passport_json` bundle. This keeps the UI fast and prevents runaway API spend.

---

## 3. Project structure

```
src/axis_talent_intelligence/
├── app.py                       # FastAPI app: all routes, caching, persistence
├── config.py                    # Settings (DB URL, paths)
├── requirements.txt
├── .env                         # API keys (NEVER COMMIT)
│
├── agents/
│   ├── llm_chain.py             # Provider fallback, temperatures, circuit breakers
│   ├── ontology_agent.py        # course text  -> PSF competency
│   ├── diagnostic_agent.py      # evidence     -> levels, gaps, readiness
│   ├── routing_agent.py         # gaps         -> 4-week syllabus
│   ├── predictive_matchmaker.py # candidate -> best BU slot (PSF levels)
│   ├── vector_service.py        # legacy candidate registry (NOT used for scoring)
│   ├── psf_repository.py        # loads/queries the PSF CSV framework
│   ├── psf_matchmaker.py        # PSF role fit ranking (shared scoring core)
│   ├── orchestrator.py          # CrewAI live-telemetry stream (demo view)
│   └── axis_log.py              # structured logging
│
├── services/
│   ├── cv_extractor.py          # PDF CV / transcript parsing
│   ├── vacancy_scraper.py       # external job ingestion
│   └── curriculum.py            # curriculum proposals
│
├── database/
│   └── models.py                # TalentRoster, BUDemand
│
├── data/psf/                    # PSF-AAI framework CSVs
│   ├── psf_job_roles.csv                 # 31 canonical roles
│   ├── psf_functional_competencies.csv
│   ├── psf_functional_levels.csv         # rubric descriptors L1..L5
│   ├── psf_enabling_competencies.csv
│   ├── psf_enabling_levels.csv
│   ├── psf_role_functional_skills.csv    # role -> required competency + level
│   ├── psf_role_enabling_skills.csv
│   └── psf_role_work_functions.csv
│
└── frontend/
    ├── dashboard.html           # entire UI (HTML + Tailwind + vanilla JS)
    └── ledger.html              # admin ROI breakdown page (served at /ledger)
```

---

## 4. Setup & installation

### Requirements
- Python 3.10+
- No external database (SQLite is created automatically)

### Install & run

```bash
# 1. install dependencies
pip install -r src/axis_talent_intelligence/requirements.txt

# 2. configure keys (optional — the app runs fully offline without them)
cp .env.example src/axis_talent_intelligence/.env
#   then edit and add your OPENROUTER_API_KEY

# 3. run
python src/axis_talent_intelligence/app.py
#   or:
python -m uvicorn app:app --host 127.0.0.1 --port 8000

# 4. open
http://127.0.0.1:8000/
```

### First run
On startup, if `axis_talent.db` is **absent or empty**, the app seeds 11 demo candidates and 3 requisitions, then computes each passport in a background task. `GET /api/v1/status` reports progress (`{"ready":true,"phase":"ready","done":11,"total":11}`).

> **Important:** the app only seeds when the database is empty. To re-seed after changing seed data, delete `axis_talent.db` or call `POST /api/v1/ld/reset`.

---

## 5. Environment variables

All optional — with none set, AXIS runs in fully deterministic **offline mode**.

| Variable | Default | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | – | OpenRouter key. **The only provider key AXIS reads.** |
| `OPENROUTER_MODEL` | `openai/gpt-4o-mini` | OpenRouter model. OpenRouter fronts any upstream model, so switch models here rather than adding providers. |
| `AXIS_LLM_TIMEOUT` | `30` | Seconds per LLM attempt |
| `AXIS_COOLDOWN_QUOTA` | `900` | Breaker cooldown after quota error (s) |
| `AXIS_COOLDOWN_RATE` | `60` | Breaker cooldown after rate limit (s) |
| `AXIS_COOLDOWN_TRANSIENT` | `15` | Breaker cooldown after transient error (s) |
| `AXIS_LOG_FILE` / `AXIS_LOG_CONSOLE` | – | Logging destinations |
| `AXIS_ERROR_FILE` / `AXIS_ERRORS_CONSOLE` | – | Error logging |

`GEMINI_API_KEY`, `GROQ_API_KEY` and `OPENAI_API_KEY` are **ignored**. See §10.

> ⚠️ **Never commit `.env`.** Add it to `.gitignore`. If a key has ever been committed, rotate it.

---

## 6. Core concepts & data model

### Competency levels (PSF)
Levels run **L1 → L5**, from "performs simple tasks under supervision" to "sets strategy / recognised authority". Each role requires specific competencies at specific levels.

### Evidence types and their ceilings

| Evidence | Max level | Constant |
|---|---|---|
| Academic course | **L2** | `ACADEMIC_MAX_LEVEL = 2` |
| Certification / rated skill | **L3** | `CERT_MAX_LEVEL = 3` |
| Certification base mapping | L2 | `CERT_EVIDENCE_LEVEL = 2` |
| Project | **L3** | `PROJECT_MAX_LEVEL = 3` |
| Stacking bonus cap | **L5** | `STACK_BONUS_CAP = 5` |
| L&D bypass (asserted) | **L4** | `BYPASS_ASSERTED_LEVEL = 4` |

Rationale: a single course cannot prove independent professional mastery, so it is capped at L2 regardless of grade. Multiple independent sources for the same competency grant **+1 level** (stacking), capped at L5.

### Database tables

**`talent_roster`**

| Column | Type | Notes |
|---|---|---|
| `id` | String PK | e.g. `T004` |
| `name`, `role`, `target_bu` | String | `role` should be a PSF role name |
| `readiness_score` | Float | 0.0–1.0, mirrors the cached passport |
| `status` | String | `ASSESSING` / `TARGETING` / `TRAINING` / `DEPLOYMENT_READY` / `REDEPLOYED` |
| `academic_records` | JSON | `[{"course": "database systems", "grade": 0.90}]` |
| `certifications` | JSON | `[{"skill": "Python", "score": 0.88}]` |
| `gaps` | JSON | competency names not yet met |
| `projects`, `extracurriculars` | JSON | free-text lists |
| `pathway_overrides` | JSON | cosmetic week overrides |
| `passport_json` | JSON | **cached bundle** (see below) |

**`bu_demand`**

| Column | Type | Notes |
|---|---|---|
| `bu_name` | String PK | e.g. `Globe` |
| `role` | String PK | e.g. `Data Engineer` |
| `vacancies` / `filled` | Integer | slot accounting |
| `skills` | JSON | essential competencies |

**`ledger_settings`** — single row (`id=1`) holding the editable cost assumptions behind the financial ledger. See [§12](#12-the-financial-ledger).

| Column | Type | Default |
|---|---|---|
| `recruitment_cost_php` | Float | 200000 |
| `module_hours` | Float | 40 |
| `hourly_rate_php` | Float | 2900 |
| `platform_cost_php` | Float | 150000 |

The table is created automatically on startup, so an existing database picks it up without a reset.

### The passport bundle (`passport_json`)

```jsonc
{
  "passport":     { "readiness_score": 0.67, "status": "TRAINING",
                    "gaps": [...], "skill_matrix": [...], "categories": {...} },
  "pathway":      [ { "week": 1, "topic": "...", "competencies": [...],
                      "status": "Active", "target_level": 3, "notes": "..." } ],
  "pathway_plan": ["a||b||c", "d||e", ...],   // stable week -> competency mapping
  "passport_rev": 1737012345678901,           // ns timestamp
  "match":        { "matched_role": "...", "match_confidence": 0.85, ... },
  "match_rev":    1737012345678901
}
```

**Staleness rule:** when `match_rev != passport_rev`, the matchmaking is **stale** — the passport changed underneath it. The UI shows an "outdated" prompt and the user clicks **Re-run** to re-rank.

---

## 7. The scoring engine

Implemented in `agents/diagnostic_agent.py` → `generate_skill_passport(candidate)`.

### Algorithm

1. **Collect evidence.** Courses, certifications, and projects are each mapped to one or more competencies (via the Ontology Agent).
2. **Grade → level.** `grade ≥ 0.90 → L3`, `≥ 0.75 → L2`, else `L1`; then capped by evidence type (see table above).
3. **Collapse & stack.** Keep the best level per competency; if 2+ independent sources support it, **+1** (max L5).
4. **Determine the requirement set:**
   - **PSF role** (in `psf_job_roles.csv`) → pull required competencies + levels from `psf_role_functional_skills.csv`. *(e.g. Data Engineer requires **24** competencies.)*
   - **Non-PSF role** → fall back to that role's `bu_demand.skills`, each required at L3.
5. **Optional AI refinement.** If a provider is configured **and** the role is a PSF role, one batched LLM call re-grades attained levels against the rubric text (see [§10](#10-llm-usage)).
6. **Score:**

   ```
   ratio_i    = min(1, attained_i / required_i)
   readiness  = mean(ratio_i)  over ALL required competencies
   ```

   A competency with no evidence contributes `0`.

7. **Status:** `DEPLOYMENT_READY` requires **readiness ≥ 0.80 AND ≤ 1 gap** (`DEFAULT_MIN_READY = 0.80`).

### Why scores can look low
Readiness is an average across *every* required competency. A candidate with excellent evidence for 3 of 24 competencies scores ≈ 0.12, not "excellent". This is intentional — it measures role coverage, not talent.

---

## 8. The learning pathway

Implemented in `agents/routing_agent.py` → `generate_4week_pathway(skill_passport, existing_plan=None)`.

### Design rules

**1. Every week is bound to real PSF competencies.**
Each week carries a `competencies` array. This is what allows completing a week to actually move the score — a week with an invented topic name (e.g. "Python Core Development") cannot be mapped back to a requirement, so completing it would credit nothing.

**2. All gaps are distributed across the 4 weeks.**
A role may require far more competencies than there are weeks. One-competency-per-week would cap a candidate at 4 closed gaps, making 100% unreachable. Instead the full gap list is spread across the four modules (~5–6 competencies each), so **completing all four weeks closes every gap → readiness 100%**.

**3. The grouping is stable.**
`existing_plan` pins the week → competency mapping across recomputes. Without it, closing a gap would remove it from the list and every later week would shuffle up — so "Week 1" would silently point at a different module each time, and cards could never move from Done back to Active.

**4. Status is derived from evidence, never stored.**

| Status | Meaning |
|---|---|
| `Done` | every competency in the module is Met |
| `Active` | first module not yet complete |
| `Ready` | queued behind the active module |

### Bypass mechanics

"Bypass" = an L&D administrator asserting the candidate has mastered a module.

When a module is bypassed, **every competency in it** is written to `certifications` as:

```json
{ "skill": "Data Design", "score": 1.0, "kind": "skill", "source": "pathway_override" }
```

A score `≥ 0.999` **combined with a recognised `source`** is the Diagnostic Agent's **asserted-mastery** signal, graded at `BYPASS_ASSERTED_LEVEL` (L4) or the role's requirement, whichever is higher. The passport is then recomputed, so readiness, gaps, skill matrix, and status all update together.

`ADD` (re-activate) removes those credits, returning the competencies to the gap list and the card to `Active`.

### The three system credit sources

`diagnostic_agent.ASSERTED_SOURCES` — a credit is only asserted mastery if its `source` is one of these:

| Source | Written by | Meaning |
|---|---|---|
| `pathway_override` | Bypass / Edit Path | "They already know this — skip the module." Credits at full mastery. |
| `module_completion` | ✓ on a week card | "They completed this module." Credits at full mastery. |
| `upskill_training` | Upskill / Reassess | "They trained one level." Carries an explicit `level`, capped at the role's requirement. |

> **Why the source matters.** This check used to key on the **score alone**, so
> *any* caller sending `≥ 0.999` received unverified L4 credit. The registration
> form sent `score: 4.0`, which meant every skill typed into it was silently
> credited as an admin bypass at L4. Registration payloads are now bounded to
> `0.0–1.0` and carry no source, so they can never assert mastery.

All three are booked as **asserted** in the ledger — none of them is verified evidence.

> **Note:** bypass asserts *unverified* mastery. Bypassing every module will drive any candidate to 100% / `DEPLOYMENT_READY`. That is the intended admin power, not a bug.

---

## 8a. Upskill / Reassess

`POST /api/v1/ld/talents/{id}/reassess`

Pressing **Upskill / Reassess** trains the candidate's **current module** by one
PSF level, then re-evaluates:

1. Find the **active module** — the first week not already complete.
2. For each competency that module trains, raise the attained level by **one**,
   capped at what the role requires. Training is incremental: one press is one
   step, not instant mastery.
3. Write it as `upskill_training` with an explicit `level`, so the ledger books
   it as **asserted** — nobody verified a transcript.
4. Mark the module complete once every competency in it meets the bar.
5. **Recompute the passport from that evidence.**

The readiness score is never written directly. It is whatever the Diagnostic
Agent derives once the evidence changes — which is the invariant that keeps the
headline number and the competency matrix in agreement.

A typical run (T005, seeded):

| Press | Readiness | Gaps | Module finished? |
|---|---|---|---|
| 1 | 0.76 | 5 | no — one level short |
| 2 | 0.85 | 3 | yes |
| 3 | 0.88 | 2 | yes |
| 4 | 0.91 | 1 | yes |
| 5 | 0.95 | 1 | no |
| 6 | 1.00 | 0 | yes |
| 7 | — | — | *"has completed every module — nothing left to upskill"* |

> **What it used to do.** It built a real passport and then threw the result
> away:
>
> ```python
> passport = diagnostic_agent.generate_skill_passport(candidate_dict)
> passport["readiness_score"] = new_readiness   # <-- overwritten
> ```
>
> `new_readiness` was `base + (1 - base) × (done_weeks / 4)` — a count of
> pathway cards. It never touched a grade, a certification, or any other
> evidence. Readiness moved while the gap list and skill matrix stayed exactly
> where they were, so the headline number and the competency data were computed
> by two different mechanisms that disagreed. On T007 that showed as readiness
> rising 0.69 → 0.77 with **gaps unchanged at 5** and not one competency level
> altered.

---

## 9. The matchmaking engine

Two independent things are often confused:

### Match % — pure math, no LLM, no embeddings
`agents/predictive_matchmaker.py` + `agents/psf_matchmaker.py`

1. Read the candidate's **attained PSF level** per competency from the cached passport's `skill_matrix`.
2. Read each open requisition's **required level** per competency from the PSF catalogue. Requisitions whose role is outside the catalogue fall back to their own declared `skills`, treated as L2 bars.
3. `fit = mean(min(1, attained / required))` across the role's required competencies.
4. Highest fit wins; an **open vacancy breaks a tie**, because placing someone in a role with no seat is not a placement.

Requisitions are read **live from `bu_demand`**, so anything added through `/ld/bus/add_requisition` is immediately visible here and to `/company_matches`.

**Temperature has no effect on this number.**

> **Why not embeddings?** Earlier builds scored with cosine similarity over
> `vector_service`. Whenever `sentence-transformers` was absent — which is easy,
> it is a ~1 GB PyTorch dependency — the fallback embedder summed MD5-seeded
> random vectors per word. That measures exact word overlap plus noise, not
> meaning. Measured against a Data Engineer requisition:
>
> | text | score |
> |---|---|
> | `ETL pipelines Spark Python databases` | **0.010** |
> | `poetry medieval history flower arranging` | **0.085** |
>
> A qualified candidate ranked eight times worse than nonsense.
>
> Embeddings exist to guess at meaning in open-ended text. AXIS has no
> open-ended text: competencies are a **closed 78-item vocabulary with explicit
> level bars per role**. Comparing those directly is not an approximation of the
> right answer — it *is* the right answer, and it costs nothing per call.
> `vector_service` survives only for the legacy candidate registry.

### Justification prose — LLM
The Eligibility / Readiness narrative is generated by one LLM call at `TEMP_CREATIVE` (see §10).

### Top Best-Fit Roles
`GET /api/v1/ld/talents/{id}/company_matches` ranks open roles using the **cached passport**, enriched with live requisition availability, and applies a ≥50% fit bar for alternatives.

---

## 10. LLM usage

### Provider fallback order
`agents/llm_chain.py` → `detect_providers()` returns providers that have **both** a valid key and an installed SDK:

```
OpenRouter → (offline deterministic fallback)
```

> **AXIS is OpenRouter-only.** Earlier builds advertised a four-provider chain,
> but `generate_structured()` only ever implemented OpenRouter and Gemini.
> A Groq- or OpenAI-only key made every agent take the "AI is available"
> branch and then fail *without a network call* — a silent, permanent offline
> mode while the UI reported AI as active.
>
> The Gemini branch has also been removed: it ignored the `temperature`
> argument entirely, so an OpenRouter failure falling over to Gemini
> reintroduced non-deterministic grading. Do not set `GEMINI_API_KEY`,
> `GROQ_API_KEY` or `OPENAI_API_KEY` — they are ignored. OpenRouter fronts
> any upstream model, so pick the model with `OPENROUTER_MODEL` instead.

### Temperature policy

Two named constants in `agents/llm_chain.py` govern every call:

```python
TEMP_FACTUAL  = 0.0   # classification / extraction / grading
TEMP_CREATIVE = 0.4   # human-facing prose
```

**Why the split.** Grading and extraction must be reproducible — with a non-zero temperature the same evidence can yield different competency levels between runs, so a readiness score could jump (e.g. 60% → 39%) with no data change, and "Upskill" could even *lower* a score. Prose, by contrast, benefits from mild variation so write-ups do not read copy-pasted across candidates.

`generate_structured(prompt, schema, *, label="", temperature=TEMP_FACTUAL)` threads the value to whichever provider is active.

### Complete call-site inventory

#### Factual — `temperature = 0.0`

| # | Call site | What it does | When it fires |
|---|---|---|---|
| 1 | `diagnostic_agent.py:_llm_refine` | Re-grades attained competency levels against the PSF rubric, in **one batched call** | Every passport computation, **only if** a provider exists **and** the role is a PSF role |
| 2 | `ontology_agent.py` (single) | Maps one free-text item → competencies | Rare: only for items the batch call did not resolve |
| 3 | `ontology_agent.py` (batch) | Maps **all** courses, certifications and projects in one call | Every passport computation with unmapped free text |
| 4 | `cv_extractor.py:_llm_cv` | Extracts name/role/skills/projects from CV text | `POST /ld/talents/extract_cv` with AI mode |
| 5 | `cv_extractor.py:_llm_transcript` | Extracts courses + grades from a transcript | Same endpoint, transcript upload |

> Call 6 previously passed **no** temperature and inherited the provider default (~1.0) — the highest-variance call in the app, on the feature least tolerant of it. Now pinned to `0.0`.

#### Call volume

Courses were batched but certifications and projects each made their own
round-trip, and the batch keyed results on the model's echoed name, so any
capitalisation drift fell through to a per-item call anyway. Measured per
passport:

| Candidate | Evidence | Before | After |
|---|---|---|---|
| T005 | 6 courses, 4 certs | 12 calls (~10.6K tokens) | **2** |
| T010 | 7 courses, 36 certs, 1 project | 46 calls (~41.6K tokens) | **3** |
| `POST /ld/reset` | all 11 candidates | ~244 calls | **33** |

All free text now goes through one batched call, echoed names are matched
case-insensitively, and asserted credits skip the ontology entirely (they are
already canonical PSF names).

#### Creative — `temperature = 0.4`

| # | Call site | What it does | When it fires |
|---|---|---|---|
| 7 | `predictive_matchmaker.py` | Eligibility / Readiness justification prose | Whenever a match is computed or re-run |
| 8 | `routing_agent.py` (sprint) | Sprint pathway topics & notes | Pathway prose generation |
| 9 | `routing_agent.py` (alternate) | Alternate pathway generator | Fallback pathway prose |

#### Separate — `temperature = 0.2`

| Call site | Notes |
|---|---|
| `orchestrator.py` (CrewAI agents ×4) | Powers the **live telemetry stream** in the agent workspace. Cosmetic narration; feeds nothing numeric. Left at 0.2 deliberately. |

### What is AI vs. what is deterministic code

| Deterministic (no AI) | AI-assisted |
|---|---|
| Readiness formula (mean of ratios) | Competency level judgement vs. rubric |
| Which competencies a week contains, and Done/Active/Ready status | Course-title → competency mapping |
| Bypass crediting and level assertion | CV / transcript field extraction |
| Match % (PSF level comparison) | Match justification prose |
| `DEPLOYMENT_READY` threshold logic | — |
| The entire financial ledger | — |
| Requirement sets (read from PSF CSVs) | Learning-path prose |

In short: **the AI supplies judgement; local code does the arithmetic and bookkeeping.**

---

### Endpoints not reached by the Next.js UI

After the Round 1 wiring pass, these routes work but nothing in the React app
calls them. They are **kept, not deleted** — each is a valid API surface and
some are one small component away from being useful. Deleting working
endpoints to tidy a list is a worse trade than documenting them.

| Endpoint | Status | Note |
|---|---|---|
| `POST /ld/talents/{id}/rematch` | keep | Drawer already receives `match_stale`; add a "Re-run" button. |
| `GET /api/v1/system/status` | keep | Now safe to wire — the breaker fix means it reports `offline` honestly. |
| `POST /ld/bus/add_requisition` | keep | A manual counterpart to the scraper form. |
| `POST /ld/deploy_lms` | legacy | Dashboard-era; no UI planned. |
| `POST /ld/remediate_drift` | legacy | Dashboard-era; no UI planned. |
| `GET /api/v1/talent/profile` | legacy | Superseded by `/ld/talents/{id}`. |
| `POST /ld/matchmake_stream` | legacy | SSE variant; the batch endpoint is used instead. |


## 11. Resilience

`llm_chain.py` implements a circuit breaker. When it is open, agents fall back to their **deterministic offline path** — the app never blocks on an AI failure.

| Failure | Cooldown |
|---|---|
| Quota / billing / insufficient credit | 900 s (`AXIS_COOLDOWN_QUOTA`) |
| Rate limited (429, resource exhausted) | 60 s (`AXIS_COOLDOWN_RATE`) |
| Transient error | 15 s (`AXIS_COOLDOWN_TRANSIENT`) |

The breaker is keyed **per provider**. A successful call clears that provider's
breaker immediately. Each attempt is bounded by `AXIS_LLM_TIMEOUT` (default
30 s), applied to the client. `providers_available()` reports whether any
configured provider is out of cooldown, and `GET /api/v1/system/status` reads
the same key the breaker writes.

> **Previously** the breaker was keyed globally as `"LLM"` while
> `providers_available()` and `/system/status` both checked provider *names*
> that were never written — so the breaker could be open while both reported
> healthy. `_trip()` was also called with a hardcoded literal, discarding the
> real exception, so `_cooldown_seconds()` never saw "quota" or "429" and every
> failure got 15 s. `AXIS_LLM_TIMEOUT` was dead config: `_REQUEST_TIMEOUT` was
> defined and never referenced, leaving the client with no timeout at all.

---

## 12. The financial ledger

The Admin Portal carries three money cards under **AXIS Enterprise Financial & Velocity Ledger**. They answer one question: *what did the group avoid spending because AXIS did something?*

Nothing here is cash. Every peso is a **modelled avoided cost**, built from assumptions you control. Treat the figures as a business case, not as accounting.

### Where savings come from

Exactly three events produce a saving. Two of them close a competency; they differ only in **who vouches for it**.

| Source | What happened | Evidence behind it |
|---|---|---|
| **Redeployed** | A candidate's status became `REDEPLOYED` — placed internally instead of hired externally | The placement itself |
| **Evidenced** | A competency was met from the candidate's own transcript, certifications, or projects | The candidate's records, graded by the Diagnostic Agent |
| **Asserted** | An L&D admin pressed Bypass (the ✓ button) and declared the competency met | **None.** Nobody verified it |

An asserted competency is recorded as a certification with `score: 1.0` and `source: "pathway_override"`. That flag is the only durable trace of a bypass, and it is what the ledger counts.

Both kinds close a gap and both raise readiness — but only one has a document behind it, so **they are reported as separate lines**. Folding them into a single total would let an administrator raise the platform's own ROI by clicking Bypass.

### The three cards

**Total Recruitment Capital Saved**

```
redeployed candidates × recruitment_cost_php
```

The premise: an internal placement is an external hire you didn't run — no agency fee, advertising, screening, or onboarding ramp.

**Micro-Learning Cost Mitigation**

```
module_value = module_hours × hourly_rate_php
completed modules × module_value,  split across each module's competencies
```

The premise: a module the candidate never had to sit through is delivery you didn't pay for. Split into evidenced and asserted lines.

**Net Platform ROI**

```
gross   = recruitment savings + training savings
net     = gross − platform_cost_php
ROI %   = net ÷ platform_cost_php × 100
```

### Counting rules

1. **A module only counts once it is complete** (`Done` or `Bypassed`). Active and Ready modules are work still in front of you, not money kept.
2. **Module value is split evenly across the competencies it trains.** Modules vary in size — 1 competency for one candidate, 6 for another — so a flat per-module rate would price them identically. The split also handles partly-bypassed modules: a 4-competency module with 3 bypassed and 1 earned divides into 3/4 asserted and 1/4 evidenced.
3. **The remainder lands on the last competency in the module**, so a module's rows always reconcile to exactly `module_value`. Without this, PHP 116,000 split six ways loses a fraction per row and the grand total drifts.
4. **Empty modules earn nothing.** A week with no outstanding competency is filler and is skipped.
5. **Nothing is estimated or inferred.** The ledger is pure arithmetic over roster records — no LLM call, no tokens.

### Cost assumptions

The rates were previously magic numbers inside the analytics endpoint, which made the ROI figure impossible to audit or adjust. They now live in the `ledger_settings` table (single row, `id=1`) and are editable at the top of the breakdown page.

| Rate | Default | Meaning |
|---|---|---|
| `recruitment_cost_php` | 200,000 | What one external hire would have cost |
| `module_hours` | 40 | Delivery time for one module |
| `hourly_rate_php` | 2,900 | Loaded cost of delivering an hour |
| `platform_cost_php` | 150,000 | What running AXIS costs; the ROI denominator |

`module_hours × hourly_rate_php` = PHP 116,000 per module. Expressing it as two fields lets the breakdown show the derivation instead of an unexplained lump sum. Changing any rate recalculates every figure immediately. `platform_cost_php` may not be zero — ROI divides by it.

### The breakdown page

`GET /ledger` serves `frontend/ledger.html`, reachable from the **View Ledger Breakdown** button in the ledger section header, or by clicking any of the three cards.

It shows a proportional bar of where the gross came from, the arithmetic line by line down to net savings, the editable rates, and a per-candidate table that opens to reveal each module and each competency with its basis and peso value. Amounts reconcile bottom-up: competency rows sum to module totals, modules sum to candidate totals, candidates sum to the grand total.

The page and the dashboard cards are computed by the **same function** (`build_ledger` in `app.py`), so the headline figures and the breakdown can never disagree.

### Marking modules complete from the profile

Each week card in the candidate profile carries two controls:

| Control | Endpoint | Effect |
|---|---|---|
| **✓ Accomplished** | `POST .../mark_week` (`DONE`) | Credits every competency in the module (`module_completion`) and recomputes the passport |
| **✗ Not yet** | `POST .../mark_week` (`READY`) | Withdraws that credit; competencies return to the gap list |
| **Bypass / Edit Path** | `POST .../override_pathway` | Same crediting, sourced as `pathway_override`, chosen by week number |
| **Upskill / Reassess** | `POST .../reassess` | Advances the *active* module by one PSF level per competency |

> **Previously** `mark_week` was **cosmetic**: it wrote a label into the cached
> pathway and nothing else — no competency credit, no recompute — and any later
> recompute regenerated the status from evidence and wiped it. It also wrote the
> caller's raw string (`"DONE"`) while the ledger matches `{"Done", "Bypassed"}`,
> so a ticked week never counted toward savings either.

Only one is ever enabled — ✓ on incomplete modules, ✗ on complete ones — so a module cannot be credited twice or un-credited when it was never credited.

These hit the same endpoint as the Bypass/Edit Path dialog, and both routes share one frontend function (`applyPathwayOverride`) so they cannot drift apart. Every override refreshes readiness, candidate status, the roster percentage beside the View button, and the ledger cards together.

Pressing ✗ on a module that completed from the candidate's own records does nothing and says so — there is no override credit to withdraw.

### A caution worth reading before you present this

Bypass asserts *unverified* mastery, and four clicks of ✓ take any candidate to 100% readiness, `DEPLOYMENT_READY`, and a large addition to the ledger. That is the intended administrative power, not a bug — but it means the headline savings figure is only as trustworthy as the administrators behind it.

This is why the breakdown separates the two lines and flags the asserted share in amber. If the number is ever challenged, the defensible answer is: *"this portion is backed by candidate records, this portion is what our administrators asserted, and here is the per-person trail."*

---

## 13. API reference

Base path: `/api/v1`

### System

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/status` | Seeding/init progress `{ready, phase, done, total}` |
| `GET` | `/system/status` | Per-provider LLM availability |
| `GET` | `/` | Serves `dashboard.html` |

### Candidates

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/ld/talents?status=` | Roster. **Defaults to `DEPLOYMENT_READY`** — pass `TRAINING`, `ASSESSING`, `TARGETING`, `REDEPLOYED` for others |
| `GET` | `/ld/talents/{id}` | Full profile: passport + pathway + match + `match_stale` |
| `POST` | `/ld/talents/add` | Register a candidate (computes passport) |
| `POST` | `/ld/talents/extract_cv` | Upload CV/TOR PDF → parsed fields |
| `GET` | `/ld/diagnostic_view/{id}?refresh=` | Agent workspace view; `refresh=true` recomputes passport + pathway |
| `GET` | `/ld/talents/{id}/explain` | Score explainability payload |
| `GET` | `/talent/profile` | Talent-portal profile (demo candidate) |

### Evaluation & pathway

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/ld/talents/{id}/rematch` | **Placement only.** Re-ranks against live requisitions, clears stale flag. Does *not* touch passport/pathway/readiness |
| `POST` | `/ld/talents/{id}/mark_week` | Marks one week complete/incomplete. Body: `{"week": 1, "status": "DONE"\|"READY"}`. Credits the module's competencies (`module_completion`) and recomputes |
| `POST` | `/ld/talents/{id}/reassess` | **Upskill one module.** See §8a. Advances the active week by one PSF level per competency, then recomputes. Returns `steps[]`, `module_completed`, and the recomputed `readiness_score` |
| `POST` | `/ld/talents/{id}/override_pathway` | Bypass / re-activate a module. Body: `{"module_id": "Week 1", "action": "BYPASS"\|"ADD", "notes": null}`. Credits every competency in the module and recomputes readiness |

### Matching

| Method | Path | Purpose |
|---|---|---|
| `GET`/`POST` | `/ld/matchmake` | Batch matchmaking (`?talent_ids=T001,T002`) |
| `GET` | `/ld/matchmake_stream/{id}` | SSE live matchmaking stream |
| `GET` | `/ld/talents/{id}/company_matches?top_n=3` | Top Best-Fit Roles + alternatives (≥50% fit) |
| `POST` | `/ld/deploy/{id}` | Deploy candidate into a requisition |

### Requisitions & framework

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/ld/bus` | Business-unit requisitions |
| `POST` | `/ld/bus/add_requisition` | Create a requisition |
| `GET` | `/psf/roles` | **All 31 PSF roles** + career path + required-competency count (drives the Target Role dropdown) |
| `POST` | `/ld/jobs/ingest` | Ingest external job postings |

### Analytics & admin

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/ld/metrics` | Headline KPIs |
| `GET` | `/ld/analytics` | Charts data |
| `POST` | `/ld/remediate_drift` | Curriculum drift remediation |
| `GET` | `/ipeople/data` | Curriculum/institution data |
| `POST` | `/ipeople/propose` | Propose a curriculum update |
| `POST` | `/ld/deploy_lms` | Push pathway to enterprise LMS |
| `POST` | `/ld/reset` | **Wipe and re-seed the database** |

### Financial ledger

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/ld/ledger/explain` | Full per-candidate cost attribution: every module and competency behind each peso |
| `GET` | `/ld/ledger/settings` | Current cost assumptions + the defaults |
| `POST` | `/ld/ledger/settings` | Update one or more rates. Rejects negatives and a zero platform cost |
| `POST` | `/ld/ledger/settings/reset` | Restore the default rates |
| `GET` | `/ledger` | Serves `ledger.html`, the human-readable breakdown page |

`GET /ld/analytics` keeps its original response shape and adds a `ledger_summary` block so the dashboard cards can show their own workings inline.

---

## 14. Key functions reference

### `app.py`

| Function | Purpose |
|---|---|
| `compute_passport_bundle(candidate, existing_plan=None)` | Runs diagnostic + routing once, returns the cacheable bundle with a new `passport_rev`. `existing_plan` preserves week grouping. |
| `_fill_match(bundle, candidate)` | Computes the vector match and stamps `match_rev` in sync. |
| `_match_stale(bundle)` | `True` when `match_rev != passport_rev`. |
| `ensure_passport(t_db, session)` | Returns the cached bundle, computing it once if absent. |
| `_candidate_dict(t_db)` | ORM row → plain dict for the agents. |
| `apply_pathway_overrides(talent_id, pathway)` | Applies cosmetic week overrides. |
| `build_ledger(rows, rates)` | Per-candidate cost attribution. Backs BOTH the dashboard cards and the breakdown page, so they cannot disagree. |
| `get_ledger_rates(session)` | Loads the cost assumptions, seeding the defaults row on first use. |
| `_asserted_competencies(certifications)` | Competencies credited by an L&D bypass (`source="pathway_override"`) rather than earned by evidence. |

### `agents/diagnostic_agent.py`

| Function | Purpose |
|---|---|
| `generate_skill_passport(candidate)` | Main entry: evidence → skill matrix, gaps, readiness, status. |
| `_llm_refine(...)` | One batched LLM call re-grading levels against the rubric. |

### `agents/routing_agent.py`

| Function | Purpose |
|---|---|
| `generate_4week_pathway(passport, existing_plan=None)` | Distributes all gaps across 4 competency-bound modules. |

### `agents/psf_repository.py`

| Function | Purpose |
|---|---|
| `get_repository()` | Singleton loader for the PSF CSVs. |
| `role_requirements(role)` | `{functional_required: {competency: level}}` for a role. |
| `match_functional(name)` | Fuzzy-resolves a string to a canonical competency. |

### `agents/llm_chain.py`

| Function | Purpose |
|---|---|
| `generate_structured(prompt, schema, *, label, temperature)` | Provider-fallback structured JSON call. |
| `detect_providers()` | Ordered list of usable providers. |
| `reset_breakers()` | Clears circuit breakers. |

---

## 15. Frontend guide

Everything lives in `frontend/dashboard.html`.

### Key JS functions

| Function | Purpose |
|---|---|
| `viewTalentProfile(id)` | Renders the candidate profile modal (readiness badge, skill matrix, pathway cards, inline matches). |
| `openDiagnosticFor(id, {refresh})` | Agent workspace / telemetry view. |
| `refreshDiagnosticForCurrent()` | Workspace **Re-run** — recomputes passport + pathway, then refreshes rosters. |
| `rematchTalent(id, name)` | Profile **Re-run** — re-ranks Top Best-Fit Roles only. |
| `submitModifyPathway(event)` | Submits a bypass/re-activate, then auto-refreshes every roster and reopens the profile. |
| `triggerTalentReassess(id, name)` | Upskill/Reassess. |
| `openModifyPathwayModal(id, name)` | Populates the module picker from the candidate's live pathway. |
| `loadAdminTalents()` | Renders the Active Candidates Database Inspector table. |
| `loadPsfRoles()` | Fills the Target Role dropdown from `/psf/roles` (31 roles). |
| `loadInlineMatches(id)` | Renders Top Best-Fit Roles + alternatives. |
| `applyPathwayOverride(opts)` | **Single code path for every override**, used by both the Bypass/Edit Path dialog and the ✓ / ✗ buttons on a week card. Sends the request, then refreshes every roster, the profile, and the ledger cards. |
| `loadAnalytics()` | Ledger cards + their inline derivations. |

### UI behaviour notes
- Week cards show **"(show all N)"** to expand a module's full competency list; completed modules render their competencies struck through.
- The profile header carries a colour-coded **readiness badge** (green ≥80%, amber ≥50%, red below).
- After any bypass/reassess, **all** rosters refresh — the L&D list only returns `DEPLOYMENT_READY` candidates, so trainees appear in the admin inspector.
- Week cards carry **✓ Accomplished** and **✗ Not yet**; exactly one is enabled depending on whether the module is complete. See [§12](#12-the-financial-ledger).
- The ledger cards are clickable, and the section header carries a **View Ledger Breakdown** button → `/ledger`.

---

## 16. Common workflows

### Re-seeding after changing demo data
```bash
rm axis_talent.db            # check project root, src/, and src/axis_talent_intelligence/
python app.py                # or: curl -X POST .../api/v1/ld/reset
```

### Taking a candidate from assessing to deployment ready
1. Open **Admin Portal → Active Candidates Database Inspector**.
2. Click **Override** on the candidate.
3. Select a module, action **Bypass Module**, submit → readiness updates immediately.
4. Repeat for the remaining modules → all competencies met → `DEPLOYMENT_READY`.
5. Open the profile and click **Re-run** to re-rank Top Best-Fit Roles.
6. Click **Deploy** to place them into a requisition.

### Running fully offline (no API cost, deterministic)
Leave all `*_API_KEY` values empty. Every agent uses its rule-based path; scores are perfectly reproducible. Recommended for demos and grading.

---
## 17. So where does the LLM actually work?

The LLM handles the parts needing **judgment or writing** — things with no fixed formula:

| Job | Why an LLM |
|---|---|
| **Grading competency levels** | "Does this transcript prove Level 3 Data Design?" — reading evidence against a rubric is judgment |
| **Course → competency mapping** | Understanding that "database systems" means Data Engineering |
| **Reading CVs/transcripts** | Pulling structured fields out of messy PDF text |
| **Writing the justification** | The Eligibility/Readiness paragraphs — actual prose |
| **Text-to-SQL** | Translating English into a query |

## 18. Troubleshooting

| Symptom | Cause & fix |
|---|---|
| Seed/data changes don't appear | The app only seeds an **empty** DB. Delete `axis_talent.db` (all copies) or `POST /ld/reset`. |
| UI changes don't appear | Browser HTML cache. **Hard refresh** (Ctrl+Shift+R / Cmd+Shift+R). |
| Readiness stuck at 0.00 | The role's required skills aren't competency names the ontology can emit. Use a **PSF role**, or align `bu_demand.skills` to real competency names. |
| Readiness changes between identical runs | A prose/creative temperature leaked into a grading call. Grading must be `TEMP_FACTUAL = 0.0`. |
| Candidate missing from the roster | `GET /ld/talents` returns **all** statuses; pass `?status=` to filter. (The old note claiming it defaults to `DEPLOYMENT_READY` was wrong.) |
| Deployed candidate still reads `DEPLOYMENT_READY` | Fixed. The DB column is now authoritative for status in both the roster list and the detail view, so the cached passport can no longer disagree with it — and already-stale rows self-heal on next read. |
| "Upskill / Reassess" moves the score but the gaps don't change | Fixed. It used to compute a real passport and then overwrite the score with a count of completed week cards. It now advances real evidence and lets the agent recompute, so the score and the competency matrix always agree. |
| Match % is identical or nonsensical across candidates | Fixed. Scoring is now PSF level comparison, not cosine similarity over a non-semantic fallback embedder. See §9. |
| A new requisition doesn't appear in matchmaking | Fixed. `PredictiveMatchmaker` read three slots hardcoded in its constructor; it now reads `bu_demand` live, same as `/company_matches`. |
| Requests hang for ~30 s | LLM provider unreachable. It will time out and fall back offline; clear the key to skip entirely. |
| "Bypass did nothing" | Cached pathway predates the `competencies` field. Reset the DB so pathways regenerate. |
| Pathway weeks shuffle after an action | `existing_plan` isn't being threaded through `compute_passport_bundle`. |
| Micro-Learning Cost Mitigation reads PHP 0 | The old code counted pathway weeks labelled `Bypassed`, but `override_pathway` deletes that cosmetic label as soon as it credits the competency — so the counter could only ever be zero. It now counts `source="pathway_override"` certifications instead. If it still reads 0, no module has been completed yet. |
| Ledger cards didn't change after a bypass | Browser HTML cache. **Hard refresh** (Ctrl+Shift+R / Cmd+Shift+R). `GET /api/v1/ld/analytics` shows the true server-side numbers. |
| `/ledger` returns "ledger.html not found" | `ledger.html` is missing from `src/axis_talent_intelligence/frontend/`. The Next.js ROI modal is the primary breakdown now. |
| Frontend changes don't appear at all | `app.py` mounts the **compiled** `frontend/out` at `/`. Run `npm run build` in `frontend/` — editing `.tsx` alone changes nothing. |
| Newly registered candidates score much lower than expected | Working as intended. Registration used to send `score: 4.0`, which tripped the asserted-mastery branch and credited every typed skill at L4. Scores are now bounded to `0.0–1.0` and carry no credit source. |
| Ledger shows large "asserted" and PHP 0 "evidenced" | Working as intended. Bypass, ✓ Accomplished and Upskill all book as **asserted** — nobody verified a transcript. Evidenced value only appears when candidates' own records close a gap. |
| ROI looks implausibly high | Check the asserted line on `/ledger`. Bypasses are unverified assertions and can dominate the total. |
| `/ld/talents/{id}/explain` returns 500, `/explain/{id}` returns 404 | **Fixed.** `/ld/talents/{id}/explain` now explains from `PSFMatchmaker` (deterministic level comparison, same source as `/company_matches`) instead of calling the non-existent `PredictiveMatchmaker.explain_match`. `/explain/{id}` has been **removed** — it served an HTML file that was never created; the breakdown now lives in the Next.js talent drawer. |

---

## License & credits

Built on the **PSF-AAI** (Philippine Skills Framework for Analytics & AI) competency standard. Demo business units (Globe, BPI, Ayala Land) and all candidate records are fictional sample data.

---

## 19. Change log

A remediation pass across the backend and the Next.js frontend. Grouped by what
was actually wrong, since several symptoms shared one cause.

### The two systemic causes

Most reported failures were not backend logic. They were wiring.

1. **`lib/data.ts` swallowed every error and returned `{ok: true}`.** A 422, a
   500 and an unreachable backend were all indistinguishable from success. This
   is why the pathway override looked like it "did nothing" instead of
   returning a 422.
2. **The React UI rendered `lib/data.ts` constants instead of live endpoints.**
   The ledger, analytics and academic views contained **zero** `fetch` calls.
   The older `dashboard.html` did call those endpoints, but `app.py` mounts
   `frontend/out` at `/`, so the legacy dashboard became unreachable and its
   wiring was never ported.

### Frontend contract fixes

| Area | Was | Now |
|---|---|---|
| Pathway override | Sent `module_name` (backend wants `module_id`), the module **title** (backend matches on week number), and UI labels like `"Bypass Module & Mark Mastered"` (backend compares to `"BYPASS"`/`"ADD"`) — four stacked bugs, any one fatal | Correct field, week number, and action literal |
| Error handling | `{ok: true}` on every path | Real `{ok, status, detail}`, with FastAPI validation arrays flattened and surfaced in the toast |
| Registration | `grade: "1.50"` (string, PH scale) and `score: 4.0` | Bounded `0.0–1.0`; accepts `"Python: 0.9"` inline |
| Roster pathway | Mapped over `pathway_plan` **strings** as if they were week objects, producing four identical "Upskilling Sprint" week-1 cards for every candidate | Non-object entries filtered; override modal loads the real pathway |
| Domain summary | Read `t.skills` (a flat **array**) as an object, so every candidate showed identical Intermediate/Intermediate/Intermediate/Intermediate | Reads `t.categories`; 13 distinct profiles across 15 candidates |
| Pipeline stages | `PipelineStage` declared `DIAGNOSTIC`/`READY`, which the backend never emits — six comparisons were unreachable and the stage badge rendered blank for `ASSESSING`, `TARGETING`, `DEPLOYMENT_READY` | Backend vocabulary adopted; `normalizeStage()` coerces legacy aliases |
| Requisition scraper | Posted `{url, keywords}`; endpoint expects a **list** of requisitions | Posts structured requisitions |
| `OverrideModal` | `page.tsx` passed `defaultCandidateId`, component declared `presetCandidateId` — candidate never preselected | Fixed |

`next.config.mjs` had `typescript.ignoreBuildErrors: true`, which is why several
of these shipped. The frontend now compiles with **zero** TypeScript errors —
turning that flag off is recommended.

### Views wired to live data

`roi-modal.tsx`, `analytics-view.tsx` and `academic-view.tsx` had no `fetch`
calls at all. Gross savings was `savings || 150000` per candidate — a field the
backend never returns, so the headline was always PHP 150,000 × headcount.

Now backed by `/ld/ledger/explain`, `/ld/analytics`, `/ld/metrics`,
`/ipeople/data`, `/company_matches` and `/psf/roles`. The Career Simulator
builds its progression ladder from PSF roles sharing the candidate's career
path. The hardcoded `SKILL_GAP_MATRIX` / `BU_READINESS` / `SPRINT_THROUGHPUT` /
`ACADEMIC_*` / `CURRICULUM_GAPS` / `DEFAULT_ROI` datasets were **deleted** so
they cannot creep back.

The "Sprint Throughput" chart was dropped: there is no backend time series
behind it, so any trend line was decorative. Replaced with the pipeline funnel.

### Scoring & lifecycle

- **Asserted mastery now requires a source.** The check keyed on `score ≥ 0.999`
  alone, so the registration form's `4.0` credited every typed skill at L4. It
  now also requires a member of `ASSERTED_SOURCES`. See §8.
- **`mark_week` credits.** It was cosmetic and wrote `"DONE"` where the ledger
  matches `{"Done", "Bypassed"}`, so ticked weeks never counted.
- **`reassess` no longer fabricates the score.** See §8a.
- **Status has one source of truth.** The roster served `status` from the cached
  passport while `?status=` filtered on the DB column, so the list disagreed
  with its own filter and deployed candidates still read `DEPLOYMENT_READY`. The
  column is authoritative in both list and detail; stale rows self-heal.

### Matchmaking

Retired the embedding path (§9), scored on PSF levels, and read requisitions
live so `/matchmake` and `/company_matches` finally agree.

### LLM chain

OpenRouter-only detection, the unreachable Gemini branch removed, per-provider
breakers with real error classification, `AXIS_LLM_TIMEOUT` actually applied,
and one batched ontology call — **86% fewer LLM calls** (§10).

### Routes & docs

`/ld/talents/{id}/explain` returned `AttributeError` (`PredictiveMatchmaker` has
no `explain_match`); it now explains from `PSFMatchmaker`. `/explain/{id}` was
**removed** — it served an HTML file that never existed. Four endpoints this
README documented but which were never implemented (`translate_text_to_sql`,
`/admin/sandbox/nlp`, `/admin/sandbox/query`, `/ld/simulate_demand`) have been
cut from the docs.

### Known limitations

- **Evidenced savings will read PHP 0** until candidates' own records close a
  gap. Bypass, ✓ Accomplished and Upskill all book as *asserted*. The ledger is
  right to say so — see §12.
- **Readiness scores dropped** relative to earlier builds. Registration no
  longer hands out unverified L4 credit. Lower is correct.
- The circuit-breaker and matchmaking changes were verified **offline**, with
  every provider call mocked. The first live OpenRouter run is where anything
  environment-specific will surface.
