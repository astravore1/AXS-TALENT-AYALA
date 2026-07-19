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
9. [The matchmaking engine](#9-the-matchmaking-engine)
10. [LLM usage: temperatures, call sites, triggers](#10-llm-usage)
11. [Resilience: circuit breakers & offline fallback](#11-resilience)
12. [API reference](#12-api-reference)
13. [Key functions reference](#13-key-functions-reference)
14. [Frontend guide](#14-frontend-guide)
15. [Common workflows](#15-common-workflows)
16. [Where AI is used](#16-so-where-does-the-llm-actually-work)
17. [Troubleshooting](#17-troubleshooting)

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
- **Admin Portal** — candidate database inspector, requisitions manager, demand simulator, text-to-SQL sandbox.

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
│  Gemini │ OpenRouter │ Groq │ OAI│   │  31 roles, competencies│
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
│   ├── predictive_matchmaker.py # candidate    -> best BU slot
│   ├── vector_service.py        # embeddings + cosine similarity
│   ├── psf_repository.py        # loads/queries the PSF CSV framework
│   ├── psf_matchmaker.py        # PSF role fit ranking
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
    └── dashboard.html           # entire UI (HTML + Tailwind + vanilla JS)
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
#   then edit and add your GEMINI_API_KEY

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
<<<<<<< HEAD

All optional — with none set, AXIS runs in fully deterministic **offline mode**.

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | – | Google Gemini key |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model id |
| `OPENROUTER_API_KEY` | – | OpenRouter key |
| `OPENROUTER_MODEL` | `openai/gpt-4o-mini` | OpenRouter model |
| `GROQ_API_KEY` | – | Groq key |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Groq model |
| `OPENAI_API_KEY` | – | OpenAI key |
| `OPENAI_MODEL` | `gpt-4o-mini` | OpenAI model |
| `AXIS_LLM_TIMEOUT` | `30` | Seconds per LLM attempt |
| `AXIS_COOLDOWN_QUOTA` | `900` | Breaker cooldown after quota error (s) |
| `AXIS_COOLDOWN_RATE` | `60` | Breaker cooldown after rate limit (s) |
| `AXIS_COOLDOWN_TRANSIENT` | `15` | Breaker cooldown after transient error (s) |
| `AXIS_LOG_FILE` / `AXIS_LOG_CONSOLE` | – | Logging destinations |
| `AXIS_ERROR_FILE` / `AXIS_ERRORS_CONSOLE` | – | Error logging |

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

A score `≥ 0.999` is the Diagnostic Agent's **asserted-mastery** signal, graded at `BYPASS_ASSERTED_LEVEL` (L4). The passport is then recomputed, so readiness, gaps, skill matrix, and status all update together.

`ADD` (re-activate) removes those credits, returning the competencies to the gap list and the card to `Active`.

> **Note:** bypass asserts *unverified* mastery. Bypassing every module will drive any candidate to 100% / `DEPLOYMENT_READY`. That is the intended admin power, not a bug.

---

## 9. The matchmaking engine

Two independent things are often confused:

### Match % — pure math, no LLM
`agents/vector_service.py` + `predictive_matchmaker.py`

1. Build a text blob for the candidate (role, courses, skills, gaps).
2. Build a text blob per open slot: *"Seeking an IT professional proficient in {skills} for {role} at {BU}."*
3. Encode both. If `sentence-transformers` is installed → **MiniLM embeddings**; otherwise a deterministic **hash-based fallback** (MD5-seeded word vectors, summed and normalised ≈ bag-of-words overlap).
4. `match_confidence = cosine(candidate, slot)`, clamped to `[0, 1]`, highest slot wins.

**Temperature has no effect on this number.**

### Justification prose — LLM
The Eligibility / Readiness narrative is generated by one LLM call at `TEMP_CREATIVE` (see §10).

### Top Best-Fit Roles
`GET /api/v1/ld/talents/{id}/company_matches` ranks open roles using the **cached passport**, enriched with live requisition availability, and applies a ≥50% fit bar for alternatives.

---

## 10. LLM usage

### Provider fallback order
`agents/llm_chain.py` → `detect_providers()` returns providers that have **both** a valid key and an installed SDK, tried in this order:

```
OpenRouter → Gemini → Groq → OpenAI → (offline deterministic fallback)
```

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
| 2 | `ontology_agent.py` (single) | Maps one course title → competencies | When a course is not resolved by the keyword table |
| 3 | `ontology_agent.py` (batch) | Maps many course titles at once | Passport computation with multiple unmapped courses |
| 4 | `cv_extractor.py:_llm_cv` | Extracts name/role/skills/projects from CV text | `POST /ld/talents/extract_cv` with AI mode |
| 5 | `cv_extractor.py:_llm_transcript` | Extracts courses + grades from a transcript | Same endpoint, transcript upload |
| 6 | `app.py:translate_text_to_sql` | Natural language → SQLite query | `POST /admin/sandbox/nlp` |

> Call 6 previously passed **no** temperature and inherited the provider default (~1.0) — the highest-variance call in the app, on the feature least tolerant of it. Now pinned to `0.0`.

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
| Match % (cosine similarity) | Match justification prose |
| `DEPLOYMENT_READY` threshold logic | Text-to-SQL translation |
| Requirement sets (read from PSF CSVs) | Learning-path prose |

In short: **the AI supplies judgement; local code does the arithmetic and bookkeeping.**

---

## 11. Resilience

`llm_chain.py` implements a **per-provider circuit breaker**:

| Failure | Cooldown |
|---|---|
| Quota exceeded | 900 s (`AXIS_COOLDOWN_QUOTA`) |
| Rate limited | 60 s (`AXIS_COOLDOWN_RATE`) |
| Transient error | 15 s (`AXIS_COOLDOWN_TRANSIENT`) |

Each attempt is bounded by `AXIS_LLM_TIMEOUT` (default 30 s). When a provider's breaker is open it is skipped; when **all** providers fail or none are configured, every agent falls back to its **deterministic offline path**. The app never blocks on an AI failure.

`GET /api/v1/system/status` reports each provider as `ready` / `unconfigured` / `offline`.

---

## 12. API reference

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
| `GET` | `/explain/{id}` | HTML score explainer page |
| `GET` | `/talent/profile` | Talent-portal profile (demo candidate) |

### Evaluation & pathway

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/ld/talents/{id}/rematch` | **Placement only.** Re-ranks the vector match, clears stale flag. Does *not* touch passport/pathway/readiness |
| `POST` | `/ld/talents/{id}/reassess` | **Upskill simulation.** Raises all grades/certs by +0.15, grants the first gap as a cert, advances the pathway, recomputes |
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
| `POST` | `/ld/simulate_demand` | Predictive market demand simulator |
| `POST` | `/ld/remediate_drift` | Curriculum drift remediation |
| `GET` | `/ipeople/data` | Curriculum/institution data |
| `POST` | `/ipeople/propose` | Propose a curriculum update |
| `POST` | `/ld/deploy_lms` | Push pathway to enterprise LMS |
| `POST` | `/admin/sandbox/nlp` | Natural language → SQL |
| `POST` | `/admin/sandbox/query` | Execute a sandbox SQL query |
| `POST` | `/ld/reset` | **Wipe and re-seed the database** |

---

## 13. Key functions reference

### `app.py`

| Function | Purpose |
|---|---|
| `compute_passport_bundle(candidate, existing_plan=None)` | Runs diagnostic + routing once, returns the cacheable bundle with a new `passport_rev`. `existing_plan` preserves week grouping. |
| `_fill_match(bundle, candidate)` | Computes the vector match and stamps `match_rev` in sync. |
| `_match_stale(bundle)` | `True` when `match_rev != passport_rev`. |
| `ensure_passport(t_db, session)` | Returns the cached bundle, computing it once if absent. |
| `_candidate_dict(t_db)` | ORM row → plain dict for the agents. |
| `apply_pathway_overrides(talent_id, pathway)` | Applies cosmetic week overrides. |
| `translate_text_to_sql(nlp_query)` | Text-to-SQL (temperature `0.0`). |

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

## 14. Frontend guide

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

### UI behaviour notes
- Week cards show **"(show all N)"** to expand a module's full competency list; completed modules render their competencies struck through.
- The profile header carries a colour-coded **readiness badge** (green ≥80%, amber ≥50%, red below).
- After any bypass/reassess, **all** rosters refresh — the L&D list only returns `DEPLOYMENT_READY` candidates, so trainees appear in the admin inspector.

---

## 15. Common workflows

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
## 16. So where does the LLM actually work?

The LLM handles the parts needing **judgment or writing** — things with no fixed formula:

| Job | Why an LLM |
|---|---|
| **Grading competency levels** | "Does this transcript prove Level 3 Data Design?" — reading evidence against a rubric is judgment |
| **Course → competency mapping** | Understanding that "database systems" means Data Engineering |
| **Reading CVs/transcripts** | Pulling structured fields out of messy PDF text |
| **Writing the justification** | The Eligibility/Readiness paragraphs — actual prose |
| **Text-to-SQL** | Translating English into a query |

## 17. Troubleshooting

| Symptom | Cause & fix |
|---|---|
| Seed/data changes don't appear | The app only seeds an **empty** DB. Delete `axis_talent.db` (all copies) or `POST /ld/reset`. |
| UI changes don't appear | Browser HTML cache. **Hard refresh** (Ctrl+Shift+R / Cmd+Shift+R). |
| Readiness stuck at 0.00 | The role's required skills aren't competency names the ontology can emit. Use a **PSF role**, or align `bu_demand.skills` to real competency names. |
| Readiness changes between identical runs | A prose/creative temperature leaked into a grading call. Grading must be `TEMP_FACTUAL = 0.0`. |
| Candidate missing from the roster | `GET /ld/talents` defaults to `DEPLOYMENT_READY`. Pass an explicit `status`. |
| Requests hang for ~30 s | LLM provider unreachable. It will time out and fall back offline; clear the key to skip entirely. |
| "Bypass did nothing" | Cached pathway predates the `competencies` field. Reset the DB so pathways regenerate. |
| Pathway weeks shuffle after an action | `existing_plan` isn't being threaded through `compute_passport_bundle`. |

---

## License & credits

Built on the **PSF-AAI** (Philippine Skills Framework for Analytics & AI) competency standard. Demo business units (Globe, BPI, Ayala Land) and all candidate records are fictional sample data.
=======

All optional — with none set, AXIS runs in fully deterministic **offline mode**.

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | – | Google Gemini key |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model id |
| `OPENROUTER_API_KEY` | – | OpenRouter key |
| `OPENROUTER_MODEL` | `openai/gpt-4o-mini` | OpenRouter model |
| `GROQ_API_KEY` | – | Groq key |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Groq model |
| `OPENAI_API_KEY` | – | OpenAI key |
| `OPENAI_MODEL` | `gpt-4o-mini` | OpenAI model |
| `AXIS_LLM_TIMEOUT` | `30` | Seconds per LLM attempt |
| `AXIS_COOLDOWN_QUOTA` | `900` | Breaker cooldown after quota error (s) |
| `AXIS_COOLDOWN_RATE` | `60` | Breaker cooldown after rate limit (s) |
| `AXIS_COOLDOWN_TRANSIENT` | `15` | Breaker cooldown after transient error (s) |
| `AXIS_LOG_FILE` / `AXIS_LOG_CONSOLE` | – | Logging destinations |
| `AXIS_ERROR_FILE` / `AXIS_ERRORS_CONSOLE` | – | Error logging |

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

A score `≥ 0.999` is the Diagnostic Agent's **asserted-mastery** signal, graded at `BYPASS_ASSERTED_LEVEL` (L4). The passport is then recomputed, so readiness, gaps, skill matrix, and status all update together.

`ADD` (re-activate) removes those credits, returning the competencies to the gap list and the card to `Active`.

> **Note:** bypass asserts *unverified* mastery. Bypassing every module will drive any candidate to 100% / `DEPLOYMENT_READY`. That is the intended admin power, not a bug.

---

## 9. The matchmaking engine

Two independent things are often confused:

### Match % — pure math, no LLM
`agents/vector_service.py` + `predictive_matchmaker.py`

1. Build a text blob for the candidate (role, courses, skills, gaps).
2. Build a text blob per open slot: *"Seeking an IT professional proficient in {skills} for {role} at {BU}."*
3. Encode both. If `sentence-transformers` is installed → **MiniLM embeddings**; otherwise a deterministic **hash-based fallback** (MD5-seeded word vectors, summed and normalised ≈ bag-of-words overlap).
4. `match_confidence = cosine(candidate, slot)`, clamped to `[0, 1]`, highest slot wins.

**Temperature has no effect on this number.**

### Justification prose — LLM
The Eligibility / Readiness narrative is generated by one LLM call at `TEMP_CREATIVE` (see §10).

### Top Best-Fit Roles
`GET /api/v1/ld/talents/{id}/company_matches` ranks open roles using the **cached passport**, enriched with live requisition availability, and applies a ≥50% fit bar for alternatives.

---

## 10. LLM usage

### Provider fallback order
`agents/llm_chain.py` → `detect_providers()` returns providers that have **both** a valid key and an installed SDK, tried in this order:

```
OpenRouter → Gemini → Groq → OpenAI → (offline deterministic fallback)
```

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
| 2 | `ontology_agent.py` (single) | Maps one course title → competencies | When a course is not resolved by the keyword table |
| 3 | `ontology_agent.py` (batch) | Maps many course titles at once | Passport computation with multiple unmapped courses |
| 4 | `cv_extractor.py:_llm_cv` | Extracts name/role/skills/projects from CV text | `POST /ld/talents/extract_cv` with AI mode |
| 5 | `cv_extractor.py:_llm_transcript` | Extracts courses + grades from a transcript | Same endpoint, transcript upload |
| 6 | `app.py:translate_text_to_sql` | Natural language → SQLite query | `POST /admin/sandbox/nlp` |

> Call 6 previously passed **no** temperature and inherited the provider default (~1.0) — the highest-variance call in the app, on the feature least tolerant of it. Now pinned to `0.0`.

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
| Match % (cosine similarity) | Match justification prose |
| `DEPLOYMENT_READY` threshold logic | Text-to-SQL translation |
| Requirement sets (read from PSF CSVs) | Learning-path prose |

In short: **the AI supplies judgement; local code does the arithmetic and bookkeeping.**

---

## 11. Resilience

`llm_chain.py` implements a **per-provider circuit breaker**:

| Failure | Cooldown |
|---|---|
| Quota exceeded | 900 s (`AXIS_COOLDOWN_QUOTA`) |
| Rate limited | 60 s (`AXIS_COOLDOWN_RATE`) |
| Transient error | 15 s (`AXIS_COOLDOWN_TRANSIENT`) |

Each attempt is bounded by `AXIS_LLM_TIMEOUT` (default 30 s). When a provider's breaker is open it is skipped; when **all** providers fail or none are configured, every agent falls back to its **deterministic offline path**. The app never blocks on an AI failure.

`GET /api/v1/system/status` reports each provider as `ready` / `unconfigured` / `offline`.

---

## 12. API reference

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
| `GET` | `/explain/{id}` | HTML score explainer page |
| `GET` | `/talent/profile` | Talent-portal profile (demo candidate) |

### Evaluation & pathway

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/ld/talents/{id}/rematch` | **Placement only.** Re-ranks the vector match, clears stale flag. Does *not* touch passport/pathway/readiness |
| `POST` | `/ld/talents/{id}/reassess` | **Upskill simulation.** Raises all grades/certs by +0.15, grants the first gap as a cert, advances the pathway, recomputes |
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
| `POST` | `/ld/simulate_demand` | Predictive market demand simulator |
| `POST` | `/ld/remediate_drift` | Curriculum drift remediation |
| `GET` | `/ipeople/data` | Curriculum/institution data |
| `POST` | `/ipeople/propose` | Propose a curriculum update |
| `POST` | `/ld/deploy_lms` | Push pathway to enterprise LMS |
| `POST` | `/admin/sandbox/nlp` | Natural language → SQL |
| `POST` | `/admin/sandbox/query` | Execute a sandbox SQL query |
| `POST` | `/ld/reset` | **Wipe and re-seed the database** |

---

## 13. Key functions reference

### `app.py`

| Function | Purpose |
|---|---|
| `compute_passport_bundle(candidate, existing_plan=None)` | Runs diagnostic + routing once, returns the cacheable bundle with a new `passport_rev`. `existing_plan` preserves week grouping. |
| `_fill_match(bundle, candidate)` | Computes the vector match and stamps `match_rev` in sync. |
| `_match_stale(bundle)` | `True` when `match_rev != passport_rev`. |
| `ensure_passport(t_db, session)` | Returns the cached bundle, computing it once if absent. |
| `_candidate_dict(t_db)` | ORM row → plain dict for the agents. |
| `apply_pathway_overrides(talent_id, pathway)` | Applies cosmetic week overrides. |
| `translate_text_to_sql(nlp_query)` | Text-to-SQL (temperature `0.0`). |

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

## 14. Frontend guide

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

### UI behaviour notes
- Week cards show **"(show all N)"** to expand a module's full competency list; completed modules render their competencies struck through.
- The profile header carries a colour-coded **readiness badge** (green ≥80%, amber ≥50%, red below).
- After any bypass/reassess, **all** rosters refresh — the L&D list only returns `DEPLOYMENT_READY` candidates, so trainees appear in the admin inspector.

---

## 15. Common workflows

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
## 16. So where does the LLM actually work?

The LLM handles the parts needing **judgment or writing** — things with no fixed formula:

| Job | Why an LLM |
|---|---|
| **Grading competency levels** | "Does this transcript prove Level 3 Data Design?" — reading evidence against a rubric is judgment |
| **Course → competency mapping** | Understanding that "database systems" means Data Engineering |
| **Reading CVs/transcripts** | Pulling structured fields out of messy PDF text |
| **Writing the justification** | The Eligibility/Readiness paragraphs — actual prose |
| **Text-to-SQL** | Translating English into a query |

## 17. Troubleshooting

| Symptom | Cause & fix |
|---|---|
| Seed/data changes don't appear | The app only seeds an **empty** DB. Delete `axis_talent.db` (all copies) or `POST /ld/reset`. |
| UI changes don't appear | Browser HTML cache. **Hard refresh** (Ctrl+Shift+R / Cmd+Shift+R). |
| Readiness stuck at 0.00 | The role's required skills aren't competency names the ontology can emit. Use a **PSF role**, or align `bu_demand.skills` to real competency names. |
| Readiness changes between identical runs | A prose/creative temperature leaked into a grading call. Grading must be `TEMP_FACTUAL = 0.0`. |
| Candidate missing from the roster | `GET /ld/talents` defaults to `DEPLOYMENT_READY`. Pass an explicit `status`. |
| Requests hang for ~30 s | LLM provider unreachable. It will time out and fall back offline; clear the key to skip entirely. |
| "Bypass did nothing" | Cached pathway predates the `competencies` field. Reset the DB so pathways regenerate. |
| Pathway weeks shuffle after an action | `existing_plan` isn't being threaded through `compute_passport_bundle`. |

---

## License & credits

Built on the **PSF-AAI** (Philippine Skills Framework for Analytics & AI) competency standard. Demo business units (Globe, BPI, Ayala Land) and all candidate records are fictional sample data.

>>>>>>> 7280bfd (Fixed run matchmake no linkdin or other jobs yet and graph)
