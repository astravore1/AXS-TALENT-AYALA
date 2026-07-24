"""
diagnostic_agent.py  (PSF-AAI edition)
======================================
Evaluates a candidate against a target role and produces the Skill Passport.

The core idea
-------------
Every number the old agent produced was a guess: a course grade copied verbatim
as a "proficiency", an LLM float with no rubric, or a hardcoded `2.5 if SQL`.
This version grounds evaluation in the PSF-AAI framework:

  * REQUIRED bar  -> comes from the role's PSF competency levels (psf_repository),
                     not from invented magic numbers.
  * ATTAINED level -> the candidate's evidence (courses, certifications, projects)
                     is classified into a PSF level (1-6) PER competency, either by
                     the LLM using the actual rubric descriptors (qualitative,
                     quotes its evidence) or by a transparent deterministic rule.
  * GAP           -> required_level - attained_level, in whole PSF levels, with the
                     rubric text available so a reviewer sees *what* is missing.
  * READINESS     -> mean attainment ratio across the role's required competencies.

Backward compatibility
-----------------------
`generate_skill_passport(candidate_profile) -> dict` keeps the same signature and
the same output keys (readiness_score, gaps, skills, status, categories,
skill_matrix, ...). skill_matrix `current`/`required` stay on the 0-4 display
scale the current frontend hardcodes (radar max 4.0), so nothing breaks. Richer
PSF fields (`current_level`, `required_level`, `rationale`) are added alongside
for a future frontend to use. If the candidate's role is outside PSF-AAI (e.g.
'Risk Analyst'), the agent falls back to the legacy bu_demand path so existing
demo candidates still work.
"""
from __future__ import annotations

import os
import json
import sqlite3
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

try:
    from .ontology_agent import OntologyAgent
    from .llm_chain import generate_structured, detect_providers
    from .psf_repository import get_repository
except ImportError:  # pragma: no cover
    from agents.ontology_agent import OntologyAgent
    from agents.llm_chain import generate_structured, detect_providers
    from agents.psf_repository import get_repository


# ----------------------------------------------------------------------------
# Tunable evidence policy (documented, not magic). These express a defensible
# stance: a single undergraduate course demonstrates supervised/independent
# practice at most; a certification can show a bit more; only stacked evidence
# reaches the higher, leadership-oriented PSF levels.
# ----------------------------------------------------------------------------
ACADEMIC_MAX_LEVEL = 2      # one course tops out at PSF L2 ("performs routine tasks independently")
CERT_MAX_LEVEL = 3          # a certification can evidence up to L3 ("handles non-routine problems")
CERT_EVIDENCE_LEVEL = 2     # a professional cert/skill maps to competencies at L2 (stacking can raise it)
PROJECT_MAX_LEVEL = 3       # a substantial project likewise
STACK_BONUS_CAP = 5         # multiple independent sources can add +1, never past L5
BYPASS_ASSERTED_LEVEL = 4   # an L&D "bypass" override asserts (unverified) up to L4
DISPLAY_SCALE = 6.0         # PSF levels are 1-6; frontend radar/bars are 0-4
DEFAULT_MIN_READY = 0.80


def _grade_to_level(grade: float, ceiling: int) -> int:
    """Map a 0..1 evidence score to a PSF level, capped by evidence strength."""
    if grade >= 0.90:
        lvl = 3
    elif grade >= 0.75:
        lvl = 2
    else:
        lvl = 1
    return max(1, min(lvl, ceiling))


def _to_display(level: float) -> float:
    """PSF level (0-6) -> 0-4 axis the current frontend expects."""
    return round(level / DISPLAY_SCALE * 4.0, 1)


def _level_word(n) -> str:
    """PSF numeric proficiency (0-6) -> HR-friendly band for status text.
    0 -> No evidence | 1-2 -> Beginner | 3-4 -> Intermediate | 5-6 -> Expert."""
    try:
        n = int(round(float(n)))
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return "No evidence"
    if n <= 2:
        return "Beginner"
    if n <= 4:
        return "Intermediate"
    return "Expert"


# ---- legacy DB fallback (only used for non-PSF roles) ----------------------
def _get_db_path() -> str:
    db_url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///./axis_talent.db")
    for prefix in ["sqlite+aiosqlite:///", "sqlite:///", "sqlite+aiosqlite://", "sqlite://"]:
        if db_url.startswith(prefix):
            return db_url[len(prefix):]
    return db_url


def _legacy_role_requirements(role_name: str) -> Optional[Dict[str, Any]]:
    try:
        db_path = _get_db_path()
        if not os.path.exists(db_path):
            return None
        conn = sqlite3.connect(db_path)
        try:
            cur = conn.cursor()
            cur.execute("SELECT skills, bu_name FROM bu_demand WHERE role LIKE ?", (role_name,))
            row = cur.fetchone()
            if row:
                skills = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                if isinstance(skills, list):
                    return {"required_skills": skills, "target_bu": row[1]}
        finally:
            conn.close()
    except Exception as e:
        print(f"[DiagnosticAgent] legacy DB notice: {e}")
    return None


# ---- LLM classification schema (qualitative path) --------------------------
class CompetencyAssessment(BaseModel):
    level: int = Field(..., ge=0, le=6, description="PSF level the evidence supports (0 = none).")
    rationale: str = Field(..., description="One sentence citing the specific evidence for this level.")


class _OneAssessment(BaseModel):
    competency: str = Field(..., description="The competency name being assessed.")
    level: int = Field(..., ge=0, le=6, description="PSF level the evidence supports (0 = none).")
    rationale: str = Field(default="", description="One sentence citing the evidence.")


class BatchAssessment(BaseModel):
    assessments: List[_OneAssessment] = Field(default_factory=list)


# System-generated credit markers. A certification carrying score >= 0.999 AND
# one of these sources is treated as ASSERTED mastery (credited at the level the
# role requires) rather than as ordinary rated evidence.
#
#   pathway_override  - an L&D admin pressed Bypass ("they already know this")
#   module_completion - the candidate was marked complete on a pathway week
#   upskill_training  - simulated training progress (Upskill / Reassess)
#
# Crucially this does NOT include user-supplied certifications (source=None).
# Keying on the score alone meant the registration form, which sent 4.0, handed
# out unverified L4 credit for every skill typed into it.
ASSERTED_SOURCES = {"pathway_override", "module_completion", "upskill_training"}


class DiagnosticAgent:
    """Grounds candidate evaluation in the PSF-AAI rubric."""

    def __init__(self, ontology_agent: OntologyAgent = None):
        self.ontology_agent = ontology_agent or OntologyAgent()
        self.repo = get_repository()

    # =====================================================================
    def generate_skill_passport(self, candidate_profile: Dict[str, Any]) -> Dict[str, Any]:
        candidate_id = candidate_profile.get("id", "T000")
        name = candidate_profile.get("name", "Unnamed Candidate")
        target_role = candidate_profile.get("role", "Generalist")
        target_bu = candidate_profile.get("target_bu", "General BU")

        # 1) Build the candidate's evidence per competency ------------------
        # evidence[competency] = list of (attained_level, source_label)
        evidence: Dict[str, List[Any]] = {}
        # Competencies credited by an L&D bypass override. Tracked explicitly so
        # the LLM refine pass cannot silently re-grade them (see step 3).
        asserted: set = set()
        # comp -> explicitly asserted PSF level (upskilling); absent = full bypass
        asserted_levels: Dict[str, int] = {}

        def add(comp: str, level: int, label: str):
            if comp:
                evidence.setdefault(comp, []).append((level, label))

        # ROUND 3.3 -- ONE batched ontology call for ALL free text.
        #
        # Courses were batched, but certifications and projects each made their
        # own LLM round-trip. Measured cost per passport:
        #     T005 (6 courses,  4 certs) -> 12 sequential calls, ~10.6K tokens
        #     T010 (7 courses, 36 certs) -> 46 sequential calls, ~41.6K tokens
        #     one POST /ld/reset         -> ~244 sequential calls
        # Certification names repeat heavily across candidates, so batching also
        # lets the ontology agent's cache do real work.
        academic = candidate_profile.get("academic_records", [])
        certs_in = candidate_profile.get("certifications", []) or []
        projects_in = candidate_profile.get("projects", []) or []

        course_names = [c.get("course", "") for c in academic]
        # Asserted credits are already canonical PSF names and are resolved by
        # match_functional(), so they never need an ontology lookup.
        cert_names = [c.get("skill", "") for c in certs_in
                      if isinstance(c, dict) and c.get("skill")
                      and not (float(c.get("score", 0) or 0) >= 0.999
                               and c.get("source") in ASSERTED_SOURCES)]
        project_texts = [p if isinstance(p, str) else json.dumps(p) for p in projects_in]

        all_text = [t for t in (course_names + cert_names + project_texts) if t]
        combined = self.ontology_agent.map_courses_batch(all_text) if all_text else {}

        course_map = {n: combined.get(n, []) for n in course_names}
        cert_map = {n: combined.get(n, []) for n in cert_names}
        project_map = {t: combined.get(t, []) for t in project_texts}
        for course in academic:
            cname = course.get("course", "")
            grade = float(course.get("grade", 0.70) or 0.70)
            for comp in course_map.get(cname, []):
                add(comp, _grade_to_level(grade, ACADEMIC_MAX_LEVEL), f"course '{cname}'")

        for cert in candidate_profile.get("certifications", []):
            skill = cert.get("skill", "")
            if not skill:
                continue
            kind = cert.get("kind", "skill")
            score = float(cert.get("score", 0.0) or 0.0)
            # An L&D "bypass" override (asserted mastery) is identified by BOTH a
            # score of 1.0 AND source="pathway_override" -- the marker that
            # override_pathway() writes and that _asserted_competencies() in
            # app.py already requires.
            #
            # Previously this branch keyed on the score alone. Any caller that
            # sent a score >= 0.999 for an ordinary rated skill (the registration
            # form sent 4.0) silently received unverified L4 credit. Requiring
            # the source flag means only a real bypass can assert mastery.
            if score >= 0.999 and cert.get("source") in ASSERTED_SOURCES:
                canon = self.repo.match_functional(skill)
                comp_asserted = canon or skill
                asserted.add(comp_asserted)
                # An asserted credit may name an EXPLICIT level. Upskilling
                # ("Upskill / Reassess") advances a competency one PSF level at
                # a time, so it must be able to assert L2 without jumping the
                # candidate straight to full mastery the way a bypass does.
                # Without a level, the old all-or-nothing bypass behaviour
                # applies.
                explicit = cert.get("level")
                if explicit is not None:
                    try:
                        lv = int(explicit)
                    except (TypeError, ValueError):
                        lv = BYPASS_ASSERTED_LEVEL
                    asserted_levels[comp_asserted] = max(
                        asserted_levels.get(comp_asserted, 0), lv)
                    add(comp_asserted, lv, "L&D upskilling (asserted)")
                else:
                    add(comp_asserted, BYPASS_ASSERTED_LEVEL, "L&D override (asserted)")
                continue
            comps = set()
            canon = self.repo.match_functional(skill)
            if canon:
                comps.add(canon)
            for c in cert_map.get(skill, []):
                comps.add(c)
            if kind == "certification":
                # Certificates are credentials, not rated proficiencies: they
                # count as light evidence at a base level only.
                for c in comps:
                    add(c, 1, f"certification '{skill}'")
            else:
                # Technical skills ARE rated: their score sets the PSF level.
                lvl = _grade_to_level(score, CERT_MAX_LEVEL) if score > 0 else CERT_EVIDENCE_LEVEL
                for c in comps:
                    add(c, lvl, f"skill '{skill}'")

        for proj in candidate_profile.get("projects", []):
            text = proj if isinstance(proj, str) else json.dumps(proj)
            for comp in project_map.get(text, []):
                add(comp, PROJECT_MAX_LEVEL - 1, "project experience")

        # collapse evidence -> a single attained level per competency
        attained: Dict[str, int] = {}
        attained_reason: Dict[str, str] = {}
        for comp, items in evidence.items():
            best = max(lvl for lvl, _ in items)
            if len({lbl for _, lbl in items}) >= 2:      # stacked independent sources
                best = min(best + 1, STACK_BONUS_CAP)
            attained[comp] = best
            attained_reason[comp] = "; ".join(sorted({lbl for _, lbl in items}))

        # 2) Resolve the REQUIRED bar from PSF (or legacy fallback) ---------
        req = self.repo.role_requirements(target_role)
        used_psf = req is not None
        if used_psf:
            required: Dict[str, int] = req["functional_required"]
            canonical_role = req["canonical_role"]
        else:
            legacy = _legacy_role_requirements(target_role) or {"required_skills": []}
            required = {s: 3 for s in legacy.get("required_skills", [])}  # legacy default bar
            canonical_role = target_role

        # 3) Optionally refine attained levels with the LLM + rubric --------
        # An L&D bypass is an ADMINISTRATIVE ASSERTION, not evidence to be
        # re-graded. Two bugs lived here:
        #   * BYPASS_ASSERTED_LEVEL is a flat 4, so bypassing a competency whose
        #     role bar is L5/L6 left it below the bar -- still a gap, readiness
        #     unchanged. Credit it at the level THIS role actually requires.
        #   * _llm_refine then overwrote both the level AND the rationale, wiping
        #     the "L&D override" marker the routing agent looks for. That is why
        #     a bypassed week came back as "Ready" instead of "Done" whenever a
        #     provider key was configured. Hide asserted competencies from it.
        for comp in asserted:
            if comp in required:
                if comp in asserted_levels:
                    # Explicit level: credit exactly that, never above the bar.
                    # Partial progress must remain a gap so readiness climbs
                    # gradually instead of jumping to 100% on the first press.
                    lv = min(asserted_levels[comp], required[comp])
                    prior = attained.get(comp, 0)
                    attained[comp] = max(prior, lv)
                    # Only claim credit for the level if the training is what
                    # actually set it. Stacked evidence can already sit higher,
                    # and overwriting the rationale there would misattribute an
                    # evidenced level to an unverified assertion.
                    if lv > prior:
                        attained_reason[comp] = (
                            f"L&D upskilling (asserted) - trained to L{lv} of "
                            f"L{required[comp]} required.")
                else:
                    attained[comp] = max(attained.get(comp, 0),
                                         max(BYPASS_ASSERTED_LEVEL, required[comp]))
                    attained_reason[comp] = ("L&D override (asserted) - credited at the "
                                             "level this role requires.")

        if used_psf and detect_providers():
            self._llm_refine(name, evidence, required, attained, attained_reason,
                             skip=asserted)

        # 4) Gap analysis + readiness --------------------------------------
        min_ready = DEFAULT_MIN_READY
        gaps: List[str] = []
        skill_matrix: List[Dict[str, Any]] = []
        ratios: List[float] = []

        for comp, req_level in sorted(required.items()):
            cur_level = attained.get(comp, 0)
            ratio = min(1.0, cur_level / req_level) if req_level else 1.0
            ratios.append(ratio)
            met = cur_level >= req_level
            if not met:
                gaps.append(comp)
            # Pull the PSF rubric for the REQUIRED level so the UI can explain,
            # on hover/click, what this competency at this level actually means.
            rubric = self.repo.rubric_text(comp, req_level) if used_psf else {}
            skill_matrix.append({
                "name": comp,
                # display fields (0-4 axis) keep the current frontend intact:
                "current": _to_display(cur_level),
                "required": _to_display(req_level),
                # rich PSF fields for the explain popover:
                "current_level": cur_level,
                "required_level": req_level,
                "status": "Met" if met else "Needs development",
                # Explicit flag for the routing agent. It previously searched the
                # rationale text for "L&D override", which the LLM refine pass
                # rewrote -- a string sniff is not a contract.
                "credited": comp in asserted,
                "rationale": (attained_reason.get(comp)
                              or "No course, certificate, or project on file maps to this "
                                 "competency yet, so it is flagged as a development area."),
                # qualitative rubric detail (empty for non-PSF/legacy roles):
                "required_expectation": rubric.get("description", ""),
                "required_knowledge": (rubric.get("knowledge") or [])[:4],
                "required_abilities": (rubric.get("abilities") or [])[:4],
                "framework": "PSF-AAI" if used_psf else "legacy",
            })

        readiness_score = round(sum(ratios) / len(ratios), 2) if ratios else 0.0

        # 5) Categories (0-4 display scale, kept for frontend compatibility) 
        categories = self._categories(attained, required)

        # 6) Status transition (promote/demote). NOTE: unlike the old code we do
        #    NOT overwrite the freshly-computed score with the stored one — that
        #    was the bug that made reassessment a no-op. We only fall back to a
        #    stored score when there was genuinely nothing to evaluate.
        if not ratios and "readiness_score" in candidate_profile:
            readiness_score = candidate_profile["readiness_score"]
            gaps = candidate_profile.get("gaps", gaps)

        current_status = candidate_profile.get("status", "TRAINING")
        if current_status in ["TRAINING", "ASSESSING", "TARGETING"] and readiness_score >= min_ready and len(gaps) <= 1:
            status = "DEPLOYMENT_READY"
        elif current_status == "DEPLOYMENT_READY" and readiness_score < min_ready:
            status = "TRAINING"
        else:
            status = current_status

        return {
            "id": candidate_id,
            "name": name,
            "role": target_role,
            "canonical_role": canonical_role,
            "framework": "PSF-AAI" if used_psf else "legacy",
            "target_bu": target_bu,
            "readiness_score": readiness_score,
            "skills": list(attained.keys()) if attained else list(required.keys()),
            "skill_levels": attained,          # competency -> PSF level
            "gaps": gaps,
            "status": status,
            "categories": categories,
            "skill_matrix": skill_matrix,
            "projects": candidate_profile.get("projects", []),
            "extracurriculars": candidate_profile.get("extracurriculars", []),
        }

    # =====================================================================
    def _llm_refine(self, name, evidence, required, attained, attained_reason, skip=None):
        """Classify the candidate's evidenced competencies against the PSF rubric
        in ONE batched LLM call (not one call per competency, which made a single
        assessment fire 20-30+ sequential requests and hang the UI on slow models).
        """
        # Only competencies the candidate actually has evidence for, MINUS any
        # credited by an L&D bypass -- those are asserted, not assessed.
        skip = skip or set()
        targets = [c for c in required
                   if c not in skip and evidence.get(c) and self.repo.levels(c)]
        if not targets:
            return

        blocks = []
        for comp in targets:
            levels = self.repo.levels(comp)
            rubric = []
            for lvl in sorted(levels):
                d = levels[lvl]
                know = "; ".join(d["underpinning_knowledge"][:3])
                do = "; ".join(d["skills_application"][:3])
                rubric.append(f"    L{lvl}: {d['level_description']} | knows: {know} | can do: {do}")
            ev_text = "; ".join(f"{lbl}" for _, lbl in evidence[comp])
            blocks.append(f"Competency: {comp}\n  Evidence: {ev_text}\n  Rubric:\n" + "\n".join(rubric))

        prompt = (
            f"Candidate '{name}'. For EACH competency below, classify the single PSF "
            "level (0-6) the evidence best supports, and give a one-sentence rationale "
            "citing the evidence. Be conservative: coursework rarely exceeds Level 2; "
            "only strong, applied, or repeated evidence justifies Level 3+.\n\n"
            + "\n\n".join(blocks) +
            "\n\nReturn an assessments array with one entry per competency "
            "(fields: competency, level, rationale)."
        )
        try:
            res = generate_structured(prompt, BatchAssessment, label=f"Assess[{len(targets)} comps]")
            for a in res.assessments:
                comp = self.repo.match_functional(a.competency) or a.competency
                if comp in attained and 0 <= a.level <= 6:
                    attained[comp] = a.level
                    if a.rationale:
                        attained_reason[comp] = a.rationale
        except Exception:
            pass  # keep the deterministic levels already in `attained`

    # =====================================================================
    def _categories(self, attained: Dict[str, int], required: Dict[str, int]) -> Dict[str, float]:
        """Bucket required competencies into the four legacy display categories
        and score each as mean attainment ratio on the 0-4 axis. This is a
        presentation shim so the existing dashboard keeps rendering; the real
        signal lives in skill_matrix / skill_levels."""
        buckets = {"Technical": [], "Data": [], "Business": [], "Soft": []}
        kw = {
            "Data": ["data", "analytics", "visuali", "model", "statistic", "research", "learning"],
            "Technical": ["application", "software", "cloud", "network", "engineering",
                          "infrastructure", "testing", "security", "cyber", "systems"],
            "Business": ["business", "governance", "budget", "audit", "compliance",
                         "strategy", "ethics", "needs", "stakeholder"],
            "Soft": ["management", "communication", "collaboration", "people", "agile"],
        }
        for comp, req_level in required.items():
            cl = comp.lower()
            placed = False
            for cat, words in kw.items():
                if any(w in cl for w in words):
                    ratio = min(1.0, attained.get(comp, 0) / req_level) if req_level else 1.0
                    buckets[cat].append(ratio)
                    placed = True
            if not placed:
                ratio = min(1.0, attained.get(comp, 0) / req_level) if req_level else 1.0
                buckets["Technical"].append(ratio)
        out = {}
        for cat, ratios in buckets.items():
            out[cat] = round((sum(ratios) / len(ratios)) * 4.0, 1) if ratios else 2.0
        return out
