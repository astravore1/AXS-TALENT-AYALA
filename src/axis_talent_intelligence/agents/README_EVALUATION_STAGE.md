# Evaluation Stage — PSF-AAI integration

This bundle rebuilds AXIS's **evaluation** step on the Philippine Skills
Framework for Analytics & AI (PSF-AAI), replacing the invented taxonomy and
magic numbers with the national standard.

## What goes where

Copy into `src/axis_talent_intelligence/`:

```
agents/psf_repository.py      NEW  — loads the PSF data, serves it to the agents
agents/ontology_agent.py      REPLACES the existing file
agents/diagnostic_agent.py    REPLACES the existing file
data/psf/*.csv                NEW  — the 8 PSF tables the repository reads
```

The two `*.original.bak` files are your current agents, kept for rollback.

No changes are needed in `app.py`: both replaced classes keep their existing
constructors and method signatures (`OntologyAgent().map_course_to_skills(...)`,
`DiagnosticAgent(ontology_agent=...).generate_skill_passport(...)`), and the
returned Skill Passport keeps every key the app and frontend already read.

## What each file does

**psf_repository.py** — one in-memory, read-only source of truth. Loads the 78
functional competencies (with per-level rubric text), the 16 enabling skills,
and all 31 roles with their required competency levels. Provides
`role_requirements(role)`, `match_functional(text)`, `levels(comp)` and
`rubric_text(comp, level)`. Cached as a singleton, so it loads once.

**ontology_agent.py** — maps a course title to canonical PSF competencies.
The LLM path is now constrained to the closed 78-competency vocabulary and every
returned name is validated against the repository (invented names are dropped).
The deterministic fallback tokenises on word boundaries (kills the "go" matches
"governance" bug), accumulates matches (a DB+programming course gets both), and
returns `[]` for an unmapped course instead of the old "General Analysis"
placeholder that silently poisoned scores.

**diagnostic_agent.py** — the evaluation itself:
1. turns the candidate's courses / certs / projects into evidence per competency;
2. classifies each into a PSF **level (1–6)** — via the LLM using the real rubric
   descriptors (qualitative, cites its evidence) or a transparent deterministic
   rule when no provider is available;
3. pulls the **required** level for each competency from the target PSF role;
4. computes gaps as level deltas and readiness as mean attainment ratio.

The Skill Passport now carries, per competency: `current_level`, `required_level`,
a human `status` ("Met" / "Gap (L2 → L4)"), and a `rationale`. Legacy display
fields `current`/`required` are kept on the 0–4 axis the current frontend
hardcodes, so the radar and bars render unchanged.

## Behaviour notes / decisions

- **Roles outside PSF-AAI** (e.g. "Risk Analyst", "Project Manager") resolve to
  no PSF role; the agent falls back to the legacy `bu_demand` path and tags the
  passport `framework: "legacy"`. Existing demo candidates keep working.
- **Evidence policy is explicit, not magic** (top of `diagnostic_agent.py`):
  a single course tops out at L2, a certification at L3, stacked independent
  evidence can add +1. Tune these constants in one place.
- **Reassessment bug fixed.** The old code overwrote the freshly computed score
  with the stored one, making reassessment a no-op. That overwrite is removed;
  a stored score is only used when there was genuinely nothing to evaluate.

## The known limitation (be honest about it)

PSF gives the **target** and the **ruler**; it does not measure the person.
Turning weak evidence (a course grade, a resume line) into a level is still an
inference. The rubric makes it a *defensible classification* — "which descriptor
fits this evidence?" with a cited rationale — rather than a guessed float, but it
is not a substitute for real competency assessment.
