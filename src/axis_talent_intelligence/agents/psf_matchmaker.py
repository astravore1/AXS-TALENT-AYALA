"""
psf_matchmaker.py
=================
Qualitative, same-company placement matching built on the PSF-AAI rubric.

Given a candidate's Skill Passport (from the PSF diagnostic agent, which carries
`skill_levels`: competency -> attained PSF level), this ranks the OPEN ROLES
WITHIN THE CANDIDATE'S OWN COMPANY and explains, for each, *why* the person does
or does not fit — in terms of the specific competencies and levels they are
missing, not just a percentage.

Design goals (from the brief)
-----------------------------
1. Same company only. We never suggest a role at a different business unit.
2. Top 3 alternatives, excluding the role the candidate already declared.
3. Qualitative first. A fit percentage is shown, but the headline is always the
   concrete reason — "ready except she has no evidence of Stakeholder Management
   (needs Level 2) and only Level 1 in Data Engineering (needs Level 2)".

Why a new module instead of editing predictive_matchmaker.py
------------------------------------------------------------
The existing matchmaker is vector-based and wired into the live orchestrator.
This one is pure level-comparison (no embeddings), self-contained, and safe to
run alongside it for the post-diagnostic popup.
"""
from __future__ import annotations

from typing import Dict, Any, List, Optional

try:
    from .psf_repository import get_repository
except ImportError:  # pragma: no cover
    from agents.psf_repository import get_repository


# Which PSF roles each Ayala business unit hires for. This is what makes
# "same company, top 3" meaningful: a company needs several open roles to rank
# among. Themed to each BU's real focus; every name is a canonical PSF role.
# Override per-deployment, or replace with live `bu_demand` rows (see
# `open_roles_for_company` below).
COMPANY_ROLE_MAP: Dict[str, List[str]] = {
    "Globe": [
        "Associate Data Engineer", "Data Engineer", "Machine Learning Engineer",
        "Data Scientist", "Associate Data Analyst",
    ],
    "BPI": [
        "Associate Data Analyst", "Data Analyst", "Business Intelligence Analyst",
        "Data Quality Specialist", "Data Governance Officer",
    ],
    "Ayala Land": [
        "Associate Data Analyst", "Data Analyst", "Business Intelligence Analyst",
        "Senior Business Intelligence Analyst", "Business Analytics Manager",
    ],
}


# Verdict bands. Qualitative label first; the number is secondary.
def _level_word(n) -> str:
    """Map a PSF numeric proficiency (0-6) to an HR-friendly band.
    Lowercased for use mid-sentence in summaries; the UI capitalises for labels.
      0 -> no evidence | 1-2 -> beginner | 3-4 -> intermediate | 5-6 -> expert
    """
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        return "no evidence"
    if n <= 2:
        return "beginner"
    if n <= 4:
        return "intermediate"
    return "expert"

def _verdict(fit: float, blocking_gaps: int) -> str:
    if fit >= 0.85 and blocking_gaps == 0:
        return "Ready now"
    if fit >= 0.85:
        return "Ready pending a few competencies"
    if fit >= 0.65:
        return "Promising — needs targeted upskilling"
    if fit >= 0.40:
        return "Stretch — significant gaps"
    return "Not a fit yet"


class PSFMatchmaker:
    def __init__(self) -> None:
        self.repo = get_repository()

    # ------------------------------------------------------------------ public
    def company_role_matches(
        self,
        passport: Dict[str, Any],
        company: Optional[str] = None,
        open_roles: Optional[List[str]] = None,
        top_n: int = 3,
        min_fit: float = 0.5,
    ) -> Dict[str, Any]:
        """Rank the candidate against open roles within their own company.

        `open_roles` (canonical PSF role names) wins if given; otherwise we use
        COMPANY_ROLE_MAP for the company. The candidate's declared role is scored
        too (shown as the baseline) but excluded from the top-N alternatives.
        Only alternatives at or above `min_fit` are returned.
        """
        company = company or passport.get("target_bu") or ""
        declared = self.repo.resolve_role(passport.get("role", "")) or passport.get("role", "")
        candidate_levels = self._candidate_levels(passport)

        roles = open_roles or COMPANY_ROLE_MAP.get(company, [])
        # de-dup while preserving order
        seen = set()
        roles = [r for r in roles if not (r in seen or seen.add(r))]

        scored = [self._score_role(r, candidate_levels, passport) for r in roles]
        scored = [s for s in scored if s]  # drop roles not in PSF
        scored.sort(key=lambda s: s["fit"], reverse=True)

        declared_card = next((s for s in scored if s["role"] == declared), None)
        others = [s for s in scored if s["role"] != declared]

        # Honour the <min_fit> hide rule; but if nothing clears the bar, show the
        # closest few anyway (flagged) so the popup is never a blank mystery.
        strong = [s for s in others if s["fit"] >= min_fit][:top_n]
        if strong:
            matches, mode = strong, "threshold"
        else:
            matches, mode = others[:top_n], "closest"

        # Explain the situation so the UI/log is never a silent blank.
        reason = ""
        if not candidate_levels:
            reason = ("No PSF competencies were derived from this candidate's courses "
                      "or certifications, so every role scores ~0%. This usually means "
                      "the profile has very few courses, or the course names didn't map "
                      "to PSF competencies. Add a fuller transcript to raise fit.")
        elif not others:
            reason = f"No PSF roles are configured for '{company}'."
        elif mode == "closest":
            best = others[0]["fit_pct"] if others else 0
            reason = (f"No role at {company} reached the {int(min_fit*100)}% bar "
                      f"(best fit was {best}%). Showing the closest {len(matches)} so you "
                      f"can see what each would require.")

        return {
            "talent_id": passport.get("id"),
            "talent_name": passport.get("name"),
            "company": company,
            "declared_role": declared,
            "declared_fit": declared_card,
            "matches": matches,
            "mode": mode,
            "min_fit_pct": int(min_fit * 100),
            "reason": reason,
            "candidate_competencies": candidate_levels,
            "note": (
                "Matches are limited to open roles within the candidate's own "
                "business unit, ranked by how many required PSF competencies they "
                "already meet. Fit is qualitative: the reasons matter more than the number."
            ),
        }

    def _candidate_levels(self, passport: Dict[str, Any]) -> Dict[str, int]:
        """Candidate's competency->level map, robust to passport shape.

        Prefers `skill_levels` (full set from the PSF diagnostic). Falls back to
        deriving from `skill_matrix` (current_level per competency) so an older
        or partial passport still yields non-zero matches where possible.
        """
        levels = dict(passport.get("skill_levels") or {})
        if levels:
            return {k: int(v) for k, v in levels.items()}
        for m in passport.get("skill_matrix") or []:
            name = m.get("name")
            lvl = m.get("current_level")
            if name and lvl:
                levels[name] = int(lvl)
        return levels

    # ------------------------------------------------------------------ scoring
    def _score_role(self, role: str, candidate_levels: Dict[str, int],
                    passport: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        req = self.repo.role_requirements(role)
        if not req:
            return None
        required: Dict[str, int] = req["functional_required"]
        if not required:
            return None

        met: List[Dict[str, Any]] = []
        gaps: List[Dict[str, Any]] = []
        ratios: List[float] = []

        for comp, need in sorted(required.items()):
            have = int(candidate_levels.get(comp, 0))
            ratio = min(1.0, have / need) if need else 1.0
            ratios.append(ratio)
            if have >= need:
                met.append({"competency": comp, "have_level": have, "need_level": need})
            else:
                gaps.append({
                    "competency": comp,
                    "have_level": have,
                    "need_level": need,
                    "levels_short": need - have,
                    # a one-line qualitative hint pulled from the rubric of the
                    # TARGET level, so the UI can say *what* is missing:
                    "target_expectation": self._level_hint(comp, need),
                    "evidence": ("no evidence on file" if have == 0
                                 else f"only {_level_word(have)}-level demonstrated"),
                })

        fit = round(sum(ratios) / len(ratios), 2) if ratios else 0.0
        # a "blocking" gap is one where the candidate has nothing at all
        blocking = sum(1 for g in gaps if g["have_level"] == 0)
        verdict = _verdict(fit, blocking)

        return {
            "role": role,
            "career_path": req["career_path"],
            "fit": fit,
            "fit_pct": int(round(fit * 100)),
            "verdict": verdict,
            "met": met,
            "gaps": gaps,
            "summary": self._summary(role, fit, met, gaps),
        }

    def rank_open_placements(
        self,
        passport: Dict[str, Any],
        open_reqs: List[Dict[str, Any]],
        home_bu: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Pick the single OPEN requisition the candidate fits best.

        `open_reqs` is a list of live requisition rows with open slots, each like
        {'bu','role','vacancies','filled'}. Roles that aren't canonical PSF roles
        (no rubric) are skipped, so the pick always has a real fit score.

        Home-BU preference: if the candidate's own BU has any scorable opening we
        recommend from there; only if it has none do we fall back to other BUs
        (flagged with `redirected=True` so the UI can explain the cross-BU nudge).
        Returns None when nothing open is scorable.
        """
        candidate_levels = self._candidate_levels(passport)
        role_cache: Dict[str, Any] = {}
        scored: List[Dict[str, Any]] = []
        for req in open_reqs:
            if int(req.get("vacancies", 0)) <= 0:
                continue
            role = req.get("role", "")
            if role not in role_cache:
                role_cache[role] = self._score_role(role, candidate_levels, passport)
            s = role_cache[role]
            if not s:
                continue  # not a PSF role -> can't score it
            scored.append({
                "bu": req.get("bu"),
                "role": role,
                "career_path": s.get("career_path"),
                "vacancies": int(req.get("vacancies", 0)),
                "filled": int(req.get("filled", 0)),
                "fit": s["fit"],
                "fit_pct": s["fit_pct"],
                "verdict": s["verdict"],
                "summary": s["summary"],
                "gaps": s.get("gaps", []),
                "met": s.get("met", []),
            })
        if not scored:
            return None
        home_pool = [x for x in scored if home_bu and x["bu"] == home_bu]
        pool = home_pool if home_pool else scored
        pool.sort(key=lambda x: (x["fit"], x["vacancies"]), reverse=True)
        best = dict(pool[0])
        best["redirected"] = bool(home_bu and best["bu"] != home_bu)
        best["home_bu"] = home_bu
        return best

    def _level_hint(self, competency: str, level: int) -> str:
        rt = self.repo.rubric_text(competency, level)
        if rt and rt.get("description"):
            return rt["description"]
        # nearest defined level as a fallback
        defined = self.repo.defined_levels(competency)
        if defined:
            nearest = min(defined, key=lambda d: abs(d - level))
            rt = self.repo.rubric_text(competency, nearest)
            return rt.get("description", "") if rt else ""
        return ""

    @staticmethod
    def _summary(role: str, fit: float, met: List[Dict], gaps: List[Dict]) -> str:
        """One qualitative sentence. Always leads with fit, then names the 1-2
        gaps that actually hold the candidate back — never just a number."""
        pct = int(round(fit * 100))
        if not gaps:
            return (f"Strong match for {role}: meets all {len(met)} required "
                    f"competencies ({pct}% profile fit).")
        # rank gaps by how far short they are, then by no-evidence first
        worst = sorted(gaps, key=lambda g: (-(g["have_level"] == 0), -g["levels_short"]))[:2]
        parts = []
        for g in worst:
            if g["have_level"] == 0:
                parts.append(f"no evidence of {g['competency']} (needs {_level_word(g['need_level'])} proficiency)")
            else:
                parts.append(f"{g['competency']} at {_level_word(g['have_level'])} level vs "
                             f"{_level_word(g['need_level'])} required")
        held = "; ".join(parts)
        lead = ("Close fit" if fit >= 0.75 else "Partial fit" if fit >= 0.5 else "Early fit")
        return (f"{lead} for {role} — {pct}% of required competencies met, "
                f"but held back by {held}.")
