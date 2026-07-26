"""
psf_repository.py
=================
Single source of truth for the Philippine Skills Framework for Analytics & AI
(PSF-AAI). Everything the evaluation stage needs about *the standard* — the
closed competency vocabulary, the per-level rubric text, and each role's
required competency levels — is loaded here once and served to the agents.

Why this file exists
--------------------
Previously the "taxonomy" was scattered as magic numbers across two agents:
the Ontology Agent invented skill names from a 5-branch keyword ladder, and the
Diagnostic Agent hardcoded 3 roles with lines like `2.5 if s == "SQL"`. Nothing
was citable. This repository replaces all of that with the national framework,
parsed straight from the TESDA PDF into CSVs and loaded read-only at startup.

It is deliberately dependency-free (stdlib csv only) and cached, so importing it
is cheap and the agents can call it on every candidate without touching disk
again.
"""
from __future__ import annotations

import csv
import os
import difflib
from functools import lru_cache
from typing import Dict, List, Optional, Any

# The pipe delimiter used when the parser flattened multi-bullet rubric cells.
_PIPE = " | "

# Where the CSVs live: <package>/data/psf/*.csv  (this file is <package>/agents/)
_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "psf")


def _read(name: str) -> List[Dict[str, str]]:
    path = os.path.join(_DATA_DIR, name)
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _split(cell: str) -> List[str]:
    return [p.strip() for p in cell.split(_PIPE) if p.strip()] if cell else []


class PSFRepository:
    """Read-only, in-memory view of the PSF-AAI dataset."""

    def __init__(self) -> None:
        # --- Functional competencies (the 78-skill closed vocabulary) ---
        self.functional: Dict[str, Dict[str, Any]] = {}
        for row in _read("psf_functional_competencies.csv"):
            self.functional[row["competency"]] = {
                "competency_id": row["competency_id"],
                "description": row["description"],
                "range_of_application": row.get("range_of_application", ""),
                "levels": {},  # filled below: level(int) -> rubric dict
            }
        for row in _read("psf_functional_levels.csv"):
            comp = self.functional.get(row["competency"])
            if comp is None:
                continue
            comp["levels"][int(row["level"])] = {
                "code": row["code"],
                "level_description": row["level_description"],
                "underpinning_knowledge": _split(row["underpinning_knowledge"]),
                "skills_application": _split(row["skills_application"]),
            }

        # --- Enabling (soft) competencies, on a Basic/Intermediate/Advanced scale ---
        self.enabling: Dict[str, Dict[str, Any]] = {}
        for row in _read("psf_enabling_competencies.csv"):
            self.enabling[row["competency"]] = {
                "competency_id": row["competency_id"],
                "description": row["description"],
                "levels": {},
            }
        for row in _read("psf_enabling_levels.csv"):
            comp = self.enabling.get(row["competency"])
            if comp is None:
                continue
            comp["levels"][row["stage"].upper()] = {
                "stage_num": int(row["stage_num"]),
                "level_description": row["level_description"],
                "underpinning_knowledge": _split(row["underpinning_knowledge"]),
                "skills_application": _split(row["skills_application"]),
            }

        # --- Roles + their required competency levels ---
        self.roles: Dict[str, Dict[str, Any]] = {}
        for row in _read("psf_job_roles.csv"):
            self.roles[row["role"]] = {
                "role_id": row["role_id"],
                "career_path": row["career_path"],
                "description": row["description"],
                "functional_required": {},   # competency -> required level (int)
                "enabling_required": {},      # competency -> required stage (str)
            }
        for row in _read("psf_role_functional_skills.csv"):
            r = self.roles.get(row["role"])
            if r is not None:
                r["functional_required"][row["competency"]] = int(row["required_level"])
        for row in _read("psf_role_enabling_skills.csv"):
            r = self.roles.get(row["role"])
            if r is not None:
                r["enabling_required"][row["competency"]] = row["required_stage"].upper()

        # lowercase lookup for fuzzy course/skill matching
        self._func_lower = {name.lower(): name for name in self.functional}
        self._role_lower = {name.lower(): name for name in self.roles}

    # ----------------------------------------------------------------- roles
    def resolve_role(self, role_name: str) -> Optional[str]:
        """Map a free-text candidate role to the closest canonical PSF role.

        Returns the canonical PSF role name, or None if nothing is close enough
        (e.g. 'Risk Analyst' — a finance role PSF-AAI does not cover). Callers
        should treat None as "outside the analytics/AI framework" and fall back.
        """
        if not role_name:
            return None
        key = role_name.strip().lower()
        if key in self._role_lower:
            return self._role_lower[key]
        # substring containment either direction
        for lk, canon in self._role_lower.items():
            if key in lk or lk in key:
                return canon
        # fuzzy last resort
        hit = difflib.get_close_matches(key, list(self._role_lower), n=1, cutoff=0.82)
        return self._role_lower[hit[0]] if hit else None

    def role_requirements(self, role_name: str) -> Optional[Dict[str, Any]]:
        canon = self.resolve_role(role_name)
        if not canon:
            return None
        r = self.roles[canon]
        return {
            "canonical_role": canon,
            "career_path": r["career_path"],
            "functional_required": dict(r["functional_required"]),
            "enabling_required": dict(r["enabling_required"]),
        }

    # ------------------------------------------------------------ competencies
    def is_functional(self, name: str) -> bool:
        return name in self.functional

    def match_functional(self, text: str) -> Optional[str]:
        """Resolve a possibly-messy skill/competency string to a canonical FSC
        name (exact, then containment, then fuzzy). Returns None if no match —
        callers must NOT invent a placeholder skill for a miss."""
        if not text:
            return None
        key = text.strip().lower()
        if key in self._func_lower:
            return self._func_lower[key]
        for lk, canon in self._func_lower.items():
            if key == lk:
                return canon
        hit = difflib.get_close_matches(key, list(self._func_lower), n=1, cutoff=0.9)
        return self._func_lower[hit[0]] if hit else None

    def levels(self, competency: str) -> Dict[int, Dict[str, Any]]:
        c = self.functional.get(competency)
        return c["levels"] if c else {}

    def rubric_text(self, competency: str, level: int) -> Dict[str, Any]:
        """The qualitative rationale for one competency at one level."""
        lv = self.levels(competency).get(level)
        if not lv:
            return {}
        return {
            "competency": competency,
            "level": level,
            "code": lv["code"],
            "description": lv["level_description"],
            "knowledge": lv["underpinning_knowledge"],
            "abilities": lv["skills_application"],
        }

    def defined_levels(self, competency: str) -> List[int]:
        return sorted(self.levels(competency).keys())


@lru_cache(maxsize=1)
def get_repository() -> PSFRepository:
    """Process-wide singleton. First call loads the CSVs; the rest are free."""
    return PSFRepository()
