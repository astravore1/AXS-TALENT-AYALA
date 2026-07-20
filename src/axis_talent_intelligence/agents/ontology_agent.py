"""
ontology_agent.py  (PSF-AAI edition)
====================================
Translates academic course titles into the *closed* PSF-AAI functional
competency vocabulary. This is the bridge between how a university labels a
course and how the framework labels the underlying competency.

What changed and why
--------------------
The previous version returned free-text skill strings from either an
unconstrained LLM call or a 5-branch keyword ladder. That produced three bugs:

  1. Substring collisions ("go" matched "corporate goVernance", "triGOnometry").
  2. First-match-wins `elif` (a "Database Programming" course got Python credit
     but never SQL credit).
  3. A "General Analysis" sinkhole — any unmatched course became a phantom skill
     that no role requires, silently dragging readiness scores down.

Worst of all, the LLM path and the fallback path emitted *different*
vocabularies, so a candidate's score depended on whether the API quota was alive.

This version fixes all of that by mapping into ONE vocabulary — the 78 PSF
functional competencies loaded by psf_repository. Both paths return only
canonical competency names. An unmapped course returns [] (invisible to
scoring) instead of a poisoning placeholder.

Public interface is unchanged: `map_course_to_skills(course_name) -> List[str]`,
so app.py needs no edits.
"""
from __future__ import annotations

import re
from typing import Dict, List
from pydantic import BaseModel, Field

try:
    from .llm_chain import generate_structured, detect_providers
except ImportError:  # pragma: no cover
    from agents.llm_chain import generate_structured, detect_providers

try:
    from .psf_repository import get_repository
except ImportError:  # pragma: no cover
    from agents.psf_repository import get_repository


class CourseMapping(BaseModel):
    # NOTE: the LLM is instructed to choose ONLY from the supplied competency
    # list. We still validate every returned name against the repository below,
    # so anything invented off-list is dropped rather than trusted.
    mapped_competencies: List[str] = Field(
        default_factory=list,
        description="PSF functional competencies this course maps to, chosen ONLY from the provided list.",
    )


class _CourseMap(BaseModel):
    course: str = Field(..., description="The course name.")
    competencies: List[str] = Field(default_factory=list, description="0-3 PSF competencies.")


class BatchCourseMapping(BaseModel):
    mappings: List[_CourseMap] = Field(default_factory=list)


# Deterministic fallback: keyword -> canonical PSF competency name.
# Keys are matched on WORD BOUNDARIES (see _tokens) so short tokens like "go"
# or "ai" can never match inside another word. A course may match several
# entries — we accumulate, we do not stop at the first.
_KEYWORD_TO_COMPETENCY: Dict[str, List[str]] = {
    # data / analytics
    "analytics": ["Data Analytics"],
    "analysis": ["Data Analytics", "Business Needs Analysis"],
    "statistics": ["Data Analytics", "Computational Modeling"],
    "statistical": ["Data Analytics", "Computational Modeling"],
    "visualization": ["Data Visualization and Storytelling"],
    "visualisation": ["Data Visualization and Storytelling"],
    "dashboard": ["Data Visualization and Storytelling", "Data Analytics"],
    "reporting": ["Data Visualization and Storytelling"],
    # data engineering / db
    "database": ["Data Engineering", "Data Analytics"],
    "databases": ["Data Engineering", "Data Analytics"],
    "dbms": ["Data Engineering"],
    "sql": ["Data Engineering", "Data Analytics"],
    "etl": ["Data Engineering"],
    "pipeline": ["Data Engineering"],
    "pipelines": ["Data Engineering"],
    "warehouse": ["Data Engineering"],
    "warehousing": ["Data Engineering"],
    "spark": ["Data Engineering"],
    "hadoop": ["Data Engineering"],
    "big": ["Data Engineering"],          # "big data"
    # software / programming
    "programming": ["Applications Development", "Applications Integration"],
    "coding": ["Applications Development"],
    "software": ["Applications Development", "Software Testing"],
    "python": ["Applications Development", "Data Analytics"],
    "java": ["Applications Development"],
    "development": ["Applications Development"],
    "web": ["Applications Development"],
    "mobile": ["Applications Development"],
    "object": ["Applications Development"],   # "object-oriented"
    "data structures": ["Applications Development"],
    "algorithms": ["Applications Development", "Computational Modeling"],
    # ai / ml
    "machine": ["Computational Modeling", "Self-Learning Systems"],
    "learning": ["Self-Learning Systems"],
    "deep": ["Self-Learning Systems"],
    "neural": ["Self-Learning Systems"],
    "artificial": ["Artificial Intelligence Ethics and Governance", "Self-Learning Systems"],
    "intelligence": ["Artificial Intelligence Ethics and Governance"],
    # cloud / infra
    "cloud": ["Cloud Computing"],
    "aws": ["Cloud Computing"],
    "azure": ["Cloud Computing"],
    "devops": ["Cloud Computing"],
    "network": ["Networking"],
    "networking": ["Networking"],
    # security / governance
    "security": ["Cyber and Data Breach Incident Management"],
    "cybersecurity": ["Cyber and Data Breach Incident Management"],
    "cyber": ["Cyber and Data Breach Incident Management"],
    "governance": ["Data Governance"],
    "privacy": ["Data Ethics", "Data Governance"],
    "ethics": ["Data Ethics"],
    "quality": ["Software Testing", "Data Governance"],
    "assurance": ["Software Testing"],
    # testing
    "testing": ["Software Testing"],
    # business / management
    "business": ["Business Needs Analysis", "Business Environment Analysis"],
    "requirements": ["Business Needs Analysis"],
    "stakeholder": ["Stakeholder Management"],
    "project": ["Project Management", "Stakeholder Management"],
    "management": ["Project Management"],
    "agile": ["Project Management"],
    "scrum": ["Project Management"],
    "finance": ["Business Needs Analysis"],
    "financial": ["Business Needs Analysis", "Data Analytics"],
    "economics": ["Business Environment Analysis"],
    "risk": ["Business Risk Management"],
    "audit": ["Audit and Compliance"],
    "compliance": ["Audit and Compliance"],
    "capstone": ["Applications Development", "Project Management"],
    "thesis": ["Research", "Data Analytics"],
    "research": ["Research"],
    # security / pentesting / devsecops
    "pentesting": ["Cyber and Data Breach Incident Management"],
    "pentest": ["Cyber and Data Breach Incident Management"],
    "penetration": ["Cyber and Data Breach Incident Management"],
    "exploitation": ["Cyber and Data Breach Incident Management"],
    "vulnerability": ["Cyber and Data Breach Incident Management"],
    "hacking": ["Cyber and Data Breach Incident Management"],
    "oscp": ["Cyber and Data Breach Incident Management"],
    "ceh": ["Cyber and Data Breach Incident Management"],
    "iam": ["Cyber and Data Breach Incident Management", "Cloud Computing"],
    "sast": ["Software Testing", "Cyber and Data Breach Incident Management"],
    "dast": ["Software Testing", "Cyber and Data Breach Incident Management"],
    "devsecops": ["Cyber and Data Breach Incident Management", "Applications Integration"],
    # devops / infra / containers
    "docker": ["Cloud Computing", "Applications Integration"],
    "kubernetes": ["Cloud Computing", "Applications Integration"],
    "k8s": ["Cloud Computing", "Applications Integration"],
    "container": ["Cloud Computing"],
    "terraform": ["Cloud Computing"],
    "ansible": ["Cloud Computing"],
    "gitlab": ["Applications Integration"],
    "jenkins": ["Applications Integration"],
    "ci/cd": ["Applications Integration"],
    "cicd": ["Applications Integration"],
    "linux": ["Networking"],
    "bash": ["Applications Development"],
    "shell": ["Applications Development"],
    # web frameworks / apis
    "django": ["Applications Development"],
    "flask": ["Applications Development"],
    "react": ["Applications Development"],
    "node": ["Applications Development"],
    "api": ["Applications Integration"],
    "rest": ["Applications Integration"],
}


def _tokens(text: str) -> set:
    """Lowercase word tokens; keeps '+'/'#' so 'c++'/'c#' survive."""
    return set(re.findall(r"[a-z0-9+#]+", str(text).lower()))


# --- Mapping memo cache -------------------------------------------------------
# course/skill name (lowercased) -> [canonical PSF competencies]
#
# The same strings repeat constantly: every candidate has "database systems",
# "python programming", "data visualization". Without this, each candidate paid a
# fresh LLM round-trip for names already resolved for the previous candidate.
#
# Safe to cache because these calls run at TEMP_FACTUAL (0.0) against a FIXED
# 78-competency vocabulary loaded from CSV -- same input, same output by design.
# IF ANYONE RAISES THAT TEMPERATURE, this cache silently freezes one sample of a
# now-varying result. Re-check this comment before changing it.
#
# Deliberately NOT cached: results produced after a provider FAILURE. Otherwise a
# single outage would freeze deterministic-fallback mappings in for the life of
# the process, exactly the way a failed match justification used to freeze into
# the passport. A failure leaves the key absent so the next call retries.
_MAPPING_CACHE: Dict[str, List[str]] = {}


def clear_mapping_cache() -> None:
    """Drop all memoised mappings (used by the admin reset)."""
    _MAPPING_CACHE.clear()


class OntologyAgent:
    """Maps academic courses onto the PSF functional-competency vocabulary."""

    def __init__(self) -> None:
        self.repo = get_repository()

    # ------------------------------------------------------------------ public
    def map_course_to_skills(self, course_name: str) -> List[str]:
        """Return canonical PSF competency names for a course (possibly empty)."""
        if not course_name:
            return []

        key = str(course_name).strip().lower()
        cached = _MAPPING_CACHE.get(key)
        if cached is not None:
            return list(cached)          # copy: callers must not mutate the cache

        # --- LLM path: constrained to the closed vocabulary ---
        if detect_providers():
            try:
                vocab = ", ".join(sorted(self.repo.functional.keys()))
                prompt = (
                    "You map university courses to competencies from the Philippine "
                    "Skills Framework for Analytics & AI.\n"
                    f"Course title: '{course_name}'.\n"
                    "Choose ONLY competencies from this list (return the exact names, "
                    "1-3 of them, or an empty list if none genuinely apply):\n"
                    f"{vocab}"
                )
                data = generate_structured(prompt, CourseMapping, label=f"Ontology[{course_name}]")
                # validate every returned name against the repository; drop unknowns
                valid = []
                for name in data.mapped_competencies:
                    canon = self.repo.match_functional(name)
                    if canon and canon not in valid:
                        valid.append(canon)
                if valid:
                    _MAPPING_CACHE[key] = list(valid)
                    return valid
                # Model answered but nothing was usable -> deterministic mapping is
                # the final answer for this input, so it's cacheable below.
            except Exception:
                # Provider FAILED (already logged by the chain). Return the
                # deterministic mapping WITHOUT caching, so this name is retried
                # against the real model once the provider recovers.
                return self._deterministic_map(course_name)

        found = self._deterministic_map(course_name)
        _MAPPING_CACHE[key] = list(found)
        return found

    def _deterministic_map(self, course_name: str) -> List[str]:
        """Word-boundary keyword accumulation. No network, always available."""
        toks = _tokens(course_name)
        low = str(course_name).lower()
        found: List[str] = []
        for keyword, competencies in _KEYWORD_TO_COMPETENCY.items():
            hit = keyword in toks if " " not in keyword else keyword in low
            if not hit:
                continue
            for competency in competencies:
                if self.repo.is_functional(competency) and competency not in found:
                    found.append(competency)
        # An unmapped course returns [] on purpose: it should be invisible to
        # scoring, never a phantom "General Analysis" that poisons readiness.
        return found

    def map_courses_batch(self, course_names: List[str]) -> Dict[str, List[str]]:
        """Map MANY courses in ONE LLM call (avoids one request per course, which
        is slow on big models). Returns {course_name: [competencies]}. Falls back
        to the per-course deterministic mapper for anything the batch misses."""
        courses = [c for c in course_names if c]
        if not courses:
            return {}
        result: Dict[str, List[str]] = {}

        # Serve anything already resolved for an earlier candidate, and send ONLY
        # the genuinely new names to the model. On a warm process this usually
        # empties `pending` completely and the batch call is skipped entirely.
        pending = []
        for c in courses:
            cached = _MAPPING_CACHE.get(str(c).strip().lower())
            if cached is not None:
                if cached:
                    result[c] = list(cached)
            else:
                pending.append(c)

        if pending and detect_providers():
            try:
                vocab = ", ".join(sorted(self.repo.functional.keys()))
                listing = "\n".join(f"{i+1}. {c}" for i, c in enumerate(pending))
                prompt = (
                    "Map each university course to competencies from the Philippine "
                    "Skills Framework for Analytics & AI. Choose ONLY from this list "
                    "(exact names), 0-3 per course:\n" + vocab + "\n\nCourses:\n" + listing +
                    "\n\nReturn a mappings array; each item has course and competencies."
                )
                data = generate_structured(prompt, BatchCourseMapping, label=f"Ontology[{len(pending)} courses]")
                for m in data.mappings:
                    valid = []
                    for nm in m.competencies:
                        canon = self.repo.match_functional(nm)
                        if canon and canon not in valid:
                            valid.append(canon)
                    if valid:
                        result[m.course] = valid
                        _MAPPING_CACHE[str(m.course).strip().lower()] = list(valid)
            except Exception:
                pass
        for c in courses:  # deterministic fill-in for anything the batch missed
            if c not in result:
                mapped = self.map_course_to_skills(c)
                if mapped:
                    result[c] = mapped
        return result

    def get_skill_details(self, skill_name: str) -> Dict[str, str]:
        """Description + range-of-application for a mapped PSF competency."""
        c = self.repo.functional.get(skill_name)
        if not c:
            return {"description": "Not a recognised PSF competency.", "domain": "Unknown"}
        return {
            "description": c["description"],
            "domain": c.get("range_of_application", "") or "PSF-AAI Functional Competency",
        }
