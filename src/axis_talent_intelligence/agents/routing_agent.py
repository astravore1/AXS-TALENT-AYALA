from typing import Dict, Any, List, Optional
import os
from pydantic import BaseModel, Field

try:
    from .llm_chain import generate_structured, TEMP_CREATIVE
except ImportError:
    from agents.llm_chain import generate_structured, TEMP_CREATIVE

class SprintPathwayItem(BaseModel):
    sprint_name: str = Field(..., description="Name of the sprint.")
    duration_days: int = Field(..., description="Duration in days.")
    modules: List[str] = Field(..., description="List of module names.")
    difficulty: str = Field(..., description="Difficulty level.")

class SprintPathwayResponse(BaseModel):
    pathways: List[SprintPathwayItem] = Field(..., description="Personalized learning pathways.")

class PathwayWeek(BaseModel):
    week: int = Field(..., description="The week number (1 to 4).")
    topic: str = Field(..., description="The upskilling course topic.")
    status: str = Field(..., description="Status of the module: Done, Active, Ready, Locked, or Bypassed.")
    notes: str = Field(..., description="Bypass or activation explanation note.")

class PathwayResponse(BaseModel):
    pathway: List[PathwayWeek] = Field(..., description="A 4-week personalized upskilling pathway.")

class RoutingAgent:
    """
    Generates hyper-personalized micro-learning sprint pathways based on skill gaps 
    identified in the Skill Passport.
    """
    def __init__(self):
        # No provider client is held here: every LLM call goes through
        # llm_chain.generate_structured (OpenRouter + circuit breaker), so the
        # agent stays provider-agnostic. The old google-genai client built here
        # was never actually called.
        pass


    def generate_sprint_pathway(self, skill_passport: Dict[str, Any]) -> Dict[str, Any]:
        """
        Creates a custom learning path based on the candidate's gaps.
        """
        gaps = skill_passport.get("gaps", [])
        name = skill_passport.get("name", "Candidate")
        
        pathways = []
        total_duration = 0
        
        prompt = f"""
        Generate a learning pathway for the following gaps: {gaps}.
        For each gap, provide:
        1. sprint_name (string)
        2. duration_days (integer)
        3. modules (list of strings)
        4. difficulty (string: Beginner, Intermediate, or Advanced)
        """
        
        try:
            # Runs the OpenRouter chain with the circuit breaker.
            # Learning-path topics/notes are prose -> keep some variety.
            data = generate_structured(prompt, SprintPathwayResponse, label=f"Routing[{name}]",
                                       temperature=TEMP_CREATIVE)
            for sprint in data.pathways:
                pathways.append(sprint.model_dump())
                total_duration += sprint.duration_days
        except Exception:
            # Local fallback dictionary in case of network/key errors
            fallback_library = {
                "R Programming": {
                    "sprint_name": "Advanced Credit Risk Simulation Sprint",
                    "duration_days": 14,
                    "modules": ["R syntax & matrices", "Risk estimation algorithms", "Monte Carlo Simulations in R"],
                    "difficulty": "Intermediate"
                },
                "Budget Estimation": {
                    "sprint_name": "Enterprise Real Estate Project Delivery Sprint",
                    "duration_days": 21,
                    "modules": ["Capital budgeting basics", "Earned Value Management (EVM)", "Ayala Land cost frameworks"],
                    "difficulty": "Advanced"
                },
                "Cloud Architecture (AWS)": {
                    "sprint_name": "Telecom Data Streams (Globe AWS Stack) Sprint",
                    "duration_days": 28,
                    "modules": ["AWS Kinesis & streaming", "Serverless ingestion pipelines", "Big Data security & governance"],
                    "difficulty": "Advanced"
                },
                "Financial Risk Analysis": {
                    "sprint_name": "Modern Financial Instrument Valuation Sprint",
                    "duration_days": 14,
                    "modules": ["Derivatives pricing", "Market VaR models", "Basics of credit risk rating"],
                    "difficulty": "Intermediate"
                },
                "Agile Methodologies": {
                    "sprint_name": "Practical Scrum Mastery Sprint",
                    "duration_days": 10,
                    "modules": ["Sprint planning and execution", "Agile estimation", "Velocity tracking"],
                    "difficulty": "Intermediate"
                },
                "Spark": {
                    "sprint_name": "Distributed Data Processing with PySpark",
                    "duration_days": 15,
                    "modules": ["Spark DataFrames", "Resilient Distributed Datasets (RDD)", "PySpark SQL"],
                    "difficulty": "Intermediate"
                }
            }
            for gap in gaps:
                if gap in fallback_library:
                    sprint = fallback_library[gap]
                    pathways.append(sprint)
                    total_duration += sprint["duration_days"]
                    
        # Default fallback pathway if there are no pathways
        if not pathways:
            pathways.append({
                "sprint_name": f"Continuous Intelligence & Performance Optimization for {skill_passport.get('role', 'Talent')}",
                "duration_days": 7,
                "modules": ["Business case analysis", "Stakeholder communications"],
                "difficulty": "General"
            })
            total_duration = 7

        return {
            "talent_id": skill_passport.get("id"),
            "talent_name": name,
            "pathways": pathways,
            "total_sprint_days": total_duration,
            "recommendation_summary": f"Personalized curriculum generated for {name} targeting {len(pathways)} core gaps."
        }

    def generate_4week_pathway(self, skill_passport: Dict[str, Any],
                               existing_plan: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """
        Builds a 4-week syllabus that covers EVERY outstanding competency.

        A PSF role can require far more competencies than there are weeks (Data
        Engineer requires 24). One-competency-per-week therefore capped the
        candidate at 4 closed gaps and he could never reach 100%. Instead the
        full gap list is DISTRIBUTED across the four weeks, so each week is a
        module bundling several competencies, and completing all four weeks
        closes every gap -> readiness 100%.

        Each week exposes:
          competencies -> the full list the week trains (credited on bypass)
          competency   -> the first one (kept for backwards compatibility)
          topic        -> a readable label for the card

        Status is derived from evidence, never stored:
          Done   -> every competency in the week is Met
          Active -> first week not yet complete
          Ready  -> queued behind the active week
        `existing_plan` pins the week->competency grouping so the grid stays
        stable across recomputes (the override modal targets weeks by number).
        """
        gaps = [g for g in (skill_passport.get("gaps") or []) if g]
        matrix = skill_passport.get("skill_matrix") or []

        req_level, met_set, all_required = {}, set(), []
        for row in matrix:
            if isinstance(row, dict) and row.get("name"):
                nm = row["name"]
                all_required.append(nm)
                req_level[nm] = row.get("required_level") or row.get("required") or 3
                if row.get("status") == "Met":
                    met_set.add(nm)

        # ---- 1) Decide the grouping (4 buckets covering everything) ---------
        buckets: List[List[str]] = [[], [], [], []]
        if existing_plan:
            # Stored as "a||b||c" per week to survive a flat list round-trip.
            for idx, chunk in enumerate(existing_plan[:4]):
                buckets[idx] = [c for c in str(chunk).split("||") if c]

        known = {c for b in buckets for c in b}
        missing = [g for g in gaps if g not in known]
        if not known:
            # Fresh plan: spread ALL outstanding competencies over the 4 weeks.
            pool = gaps or [r for r in all_required if r not in met_set]
            for n, comp in enumerate(pool):
                buckets[n % 4].append(comp)
        elif missing:
            # New gaps appeared (e.g. a bypass was withdrawn) -> top up evenly.
            for n, comp in enumerate(missing):
                buckets[min(range(4), key=lambda k: len(buckets[k]))].append(comp)

        # ---- 2) Derive status from current evidence -------------------------
        weeks: List[Dict[str, Any]] = []
        active_assigned = False
        for i, comps in enumerate(buckets):
            comps = [c for c in comps if c]
            outstanding = [c for c in comps if c not in met_set]
            lvl = max([req_level.get(c, 3) for c in comps], default=3)

            if comps and not outstanding:
                status = "Done"
                note = f"Completed - all {len(comps)} competencies in this module are met."
            elif not comps:
                status = "Done"
                note = "No outstanding competency assigned to this module."
            elif not active_assigned:
                status, active_assigned = "Active", True
                note = (f"In progress - {len(outstanding)} of {len(comps)} competencies "
                        f"remaining: {', '.join(outstanding[:3])}"
                        + (f" +{len(outstanding) - 3} more" if len(outstanding) > 3 else ""))
            else:
                status = "Ready"
                note = (f"Queued - trains {len(comps)} competencies: "
                        f"{', '.join(comps[:3])}"
                        + (f" +{len(comps) - 3} more" if len(comps) > 3 else ""))

            if comps:
                topic = comps[0] if len(comps) == 1 else f"{comps[0]} +{len(comps) - 1} more"
            else:
                topic = "Consolidation & Practice"

            weeks.append({
                "week": i + 1,
                "topic": topic,
                "competency": comps[0] if comps else None,
                "competencies": comps,
                "target_level": lvl,
                "status": status,
                "notes": note,
            })
        return weeks


# =============================================================================
# Day-by-day schedule (L&D Gantt)
# =============================================================================
# The 4-week pathway is the unit the Admin view works in. L&D needs the same
# plan broken down to individual weekdays against real calendar dates.
#
# DESIGN NOTE -- there is deliberately NO separate day-completion store.
# A day is complete when the competencies scheduled on it are met, and "met"
# lives in the candidate's evidence (certifications), which is also what decides
# week status in generate_4week_pathway above. One fact, two views. That is what
# keeps Admin and L&D from ever disagreeing: an admin bypassing a week credits
# its competencies, so every day in that week turns complete on its own, and
# L&D ticking all of a week's days credits the same competencies, so the week
# turns complete in Admin on its own. A second store would reintroduce exactly
# the drift this avoids.

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]
DAYS_PER_WEEK = 5


def split_week_across_days(competencies: List[str]) -> List[List[str]]:
    """
    Spread ONE week's competencies over 5 weekdays as evenly as possible.

        7 topics -> [2, 2, 1, 1, 1]      (remainder lands on the earliest days)
        5 topics -> [1, 1, 1, 1, 1]
        2 topics -> [1, 1, 0, 0, 0]      (Wed-Fri become buffer)
        1 topic  -> [1, 0, 0, 0, 0]
        0 topics -> [0, 0, 0, 0, 0]      (whole week is buffer)

    No day is ever more than one topic heavier than any other, so a heavy week
    can't dump six items on Monday. Days that come back empty are buffer /
    review: they carry no competency, so they are never overdue and never count
    toward progress.

    Deterministic: same ordered input always yields the same layout. The order
    itself is pinned by pathway_plan, so days don't reshuffle on recompute.
    """
    comps = [c for c in (competencies or []) if c]
    base, rem = divmod(len(comps), DAYS_PER_WEEK)
    out, pos = [], 0
    for i in range(DAYS_PER_WEEK):
        take = base + (1 if i < rem else 0)
        out.append(comps[pos:pos + take])
        pos += take
    return out


def build_day_schedule(pathway: List[Dict[str, Any]],
                       start_iso: Optional[str],
                       met: Optional[set] = None,
                       override_sourced: Optional[set] = None,
                       today_iso: Optional[str] = None) -> Dict[str, Any]:
    """
    Turn the 4-week pathway into dated weekday entries for the L&D Gantt.

    start_iso   -- YYYY-MM-DD the sprint began; None => not scheduled yet.
    met         -- competencies the candidate already evidences.
    override_sourced -- of those, the ones credited by an L&D/admin override,
                        used to tell "Bypassed" apart from "Completed".
    today_iso   -- injectable for testing; defaults to the real today.

    Day status: buffer | done | bypassed | overdue | today | upcoming
    """
    from datetime import date, timedelta

    met = met or set()
    override_sourced = override_sourced or set()
    today = date.fromisoformat(today_iso) if today_iso else date.today()

    if not start_iso:
        return {"scheduled": False, "start_date": None, "end_date": None, "weeks": []}

    start = date.fromisoformat(start_iso)
    start -= timedelta(days=start.weekday())      # anchor to that week's Monday

    weeks_out, last_day = [], None
    for w_idx, week in enumerate(pathway[:4]):
        comps = [c for c in (week.get("competencies") or []) if c]
        buckets = split_week_across_days(comps)
        days_out = []
        for d_idx, day_comps in enumerate(buckets):
            d = start + timedelta(days=w_idx * 7 + d_idx)
            last_day = d
            if not day_comps:
                status = "buffer"
            elif all(c in met for c in day_comps):
                status = "bypassed" if any(c in override_sourced for c in day_comps) else "done"
            elif d < today:
                status = "overdue"
            elif d == today:
                status = "today"
            else:
                status = "upcoming"
            days_out.append({
                "date": d.isoformat(),
                "weekday": WEEKDAYS[d_idx],
                "competencies": day_comps,
                "label": " + ".join(day_comps) if day_comps else "Review & buffer",
                "status": status,
            })
        weeks_out.append({
            "week": week.get("week", w_idx + 1),
            # Week status still comes from generate_4week_pathway -- L&D does not
            # compute its own, so the two views cannot disagree.
            "status": week.get("status", "Ready"),
            "topic": week.get("topic"),
            "days": days_out,
        })

    return {
        "scheduled": True,
        "start_date": start.isoformat(),
        "end_date": last_day.isoformat() if last_day else None,
        "today": today.isoformat(),
        "weeks": weeks_out,
    }
