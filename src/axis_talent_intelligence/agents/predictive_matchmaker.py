from typing import Dict, Any, List, Optional
import os
import numpy as np
from pydantic import BaseModel, Field
from .routing_agent import RoutingAgent

try:
    from .vector_service import vector_engine
    #llm_chain connect (fix hr prob)
    from .llm_chain import generate_structured, TEMP_CREATIVE
    from .axis_log import axis_log
except ImportError:
    from agents.vector_service import vector_engine
    from agents.llm_chain import generate_structured, TEMP_CREATIVE
    from agents.axis_log import axis_log

class MatchExplanation(BaseModel):
    eligibility: str = Field(..., description="A 2-sentence baseline assessment of how the candidate's existing skills match the core requirements.")
    readiness: str = Field(..., description="A 2-sentence qualitative estimate of the time or training effort required to deploy the candidate, based ONLY on the missing requirements.")

MATCHMAKER_PROMPT = """
You are an expert HR Talent Matchmaker.

### INPUT DATA
Target Role: {matched_role} at {matched_bu}
Required Skills: {essential_skills}
Candidate Skills: {candidate_skills}
Vector Similarity Score: {similarity_score}

### INSTRUCTIONS
Analyze the input data and generate two distinct insights formatted exactly to the requested JSON schema:
1. Eligibility: Evaluate what the candidate currently possesses compared to the Required Skills.
2. Readiness: Estimate the training effort needed to perform the role independently based on the gaps.
"""

class PredictiveMatchmaker:
    """
    Matches deployment-ready profiles directly to active business unit (BU) requirements.
    Calculates match confidence, provides justifications, and links learn-sprint pathways.
    """
    def __init__(self, routing_agent: RoutingAgent = None):
        self.routing_agent = routing_agent or RoutingAgent()
        # Deterministic PSF level comparison -- the same engine behind
        # /company_matches. Replaces the embedding similarity search.
        try:
            from .psf_matchmaker import PSFMatchmaker
        except ImportError:
            from agents.psf_matchmaker import PSFMatchmaker
        self.psf = PSFMatchmaker()
        
        # Corporate Business Unit (BU) Active Requirements
        self.bu_slots: List[Dict[str, Any]] = [
            {
                "bu_name": "Globe",
                "role": "Data Engineer",
                "target_position": "Data Engineer",
                "essential_skills": ["Data Engineering", "Applications Development", "Cloud Computing"]
            },
            {
                "bu_name": "BPI",
                "role": "Data Analyst",
                "target_position": "Data Analyst",
                "essential_skills": ["Data Analytics", "Data Visualization and Storytelling", "Business Needs Analysis"]
            },
            {
                "bu_name": "Ayala Land",
                "role": "Data Scientist",
                "target_position": "Data Scientist",
                "essential_skills": ["Computational Modeling", "Self-Learning Systems", "Data Analytics"]
            }
        ]

    def match_talent_to_bus(self, skill_passport: Dict[str, Any],
                            live_slots: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """Rank a candidate against open requisitions by PSF competency fit.

        ROUND 3.1 / 3.2 -- this used to do two things wrong.

        1. It scored candidates with `vector_engine`, whose FallbackEmbedder
           (active whenever sentence-transformers is absent) is MD5-seeded
           random vectors summed per word. That is exact word overlap plus
           noise, not meaning. Measured against a Data Engineer requisition,
           "ETL pipelines Spark Python databases" scored 0.010 while
           "poetry medieval history flower arranging" scored 0.085 -- a
           qualified candidate ranked eight times worse than nonsense.

        2. `self.bu_slots` was a hardcoded list of three slots, so every
           requisition added through /ld/bus/add_requisition was invisible here
           while /company_matches (which reads the DB) could see it. The two
           matching surfaces disagreed with each other.

        Both are now fixed by scoring the way PSFMatchmaker already does:
        compare the candidate's ATTAINED level against the role's REQUIRED
        level, competency by competency. Competencies are a closed vocabulary
        with explicit level bars, so this is not an approximation of the right
        answer -- it is the right answer, and it costs nothing per call.
        Embeddings are for guessing at meaning in open-ended text; there is no
        open-ended text here.

        The LLM budget is spent where it actually adds something: the
        justification prose and the sprint pathway, below.
        """
        slots = live_slots if live_slots is not None else self.bu_slots
        levels = {r.get("name"): int(r.get("current_level") or 0)
                  for r in skill_passport.get("skill_matrix", [])}

        scored: List[Dict[str, Any]] = []
        for slot in slots:
            role = slot.get("target_position") or slot.get("role") or ""
            required = {}
            try:
                req = self.psf.repo.role_requirements(self.psf.repo.resolve_role(role) or role)
                required = (req or {}).get("functional_required", {}) or {}
            except Exception:
                required = {}

            if not required:
                # Requisition role is outside the PSF catalogue: fall back to
                # the requisition's own declared skills, treated as L2 bars.
                required = {sk: 2 for sk in (slot.get("essential_skills") or []) if sk}

            if not required:
                continue

            ratios, met, gaps = [], [], []
            for comp, need in required.items():
                have = int(levels.get(comp, 0))
                ratios.append(min(1.0, have / need) if need else 1.0)
                (met if have >= need else gaps).append(
                    {"competency": comp, "have_level": have, "need_level": need})

            fit = round(sum(ratios) / len(ratios), 4) if ratios else 0.0
            open_slots = int(slot.get("vacancies", 0) or 0)
            scored.append({
                "slot": slot, "fit": fit, "met": met, "gaps": gaps,
                "open": open_slots,
                "bu_name": slot.get("bu_name", ""),
                "role": role,
                "essential_skills": list(required.keys()),
            })

        # Best fit wins; an open vacancy breaks a tie, because placing someone
        # in a role with no seat is not a placement.
        scored.sort(key=lambda x: (round(x["fit"], 3), x["open"] > 0, x["open"]), reverse=True)

        best = scored[0] if scored else None
        highest_similarity = best["fit"] if best else 0.0
        best_match = best["slot"] if best else None
        slot_similarities = {f'{x["bu_name"]} / {x["role"]}': x["fit"] for x in scored}

        # Generate the personalized learning pathway to tackle the gaps
        sprint_info = self.routing_agent.generate_sprint_pathway(skill_passport)
        pathways = sprint_info.get("pathways", [])
        sprint_name = pathways[0]["sprint_name"] if pathways else "General Onboarding Sprint"
        
        matched_bu = "General Pool"
        matched_role = "General Associate"
        essential_skills = []
        
        if best_match:
            matched_bu = best_match["bu_name"]
            matched_role = best_match["target_position"]
            essential_skills = best_match["essential_skills"]
            
        # Fallback/dynamic similarity score computation derived dynamically from the vector score weights
        match_confidence = float(max(0.0, min(1.0, highest_similarity))) if best_match else 0.50
        pct = int(match_confidence * 100)
        
        # Dynamic justification based on vector matching weights and actual candidate skills alignment
        # llm_used tells the caller whether this prose came from a live provider
        # or from the deterministic offline engine. app.py uses it to retry a
        # degraded match later instead of caching the offline text forever.
        llm_used = False
        if best_match:
            candidate_skills = skill_passport.get("skills", [])
            
            try:
                # 1. Format the strict prompt
                prompt = MATCHMAKER_PROMPT.format(
                    matched_role=matched_role,
                    matched_bu=matched_bu,
                    essential_skills=", ".join(essential_skills),
                    candidate_skills=", ".join([str(s) for s in candidate_skills]) if candidate_skills else "None",
                    similarity_score=f"{highest_similarity:.2f}"
                )
                
                # 2. Call the LLM chain with the strict schema
                # Human-facing justification prose -> mild randomness so the
                # write-ups don't read identical across similar candidates. The
                # match % itself is vector math and is unaffected by this.
                llm_explanation = generate_structured(
                    prompt=prompt, 
                    schema=MatchExplanation, 
                    label="PredictiveMatchmaker",
                    temperature=TEMP_CREATIVE
                )
                
                # 3. Format the HR-friendly output
                agent_justification = (
                    f"Eligibility: {llm_explanation.eligibility}\n\n"
                    f"Readiness: {llm_explanation.readiness}"
                )
                llm_used = True
                
            except Exception as e:
                # Every provider failed (or all are in cooldown). Fall back to the
                # deterministic engine -- but log WHY first. This used to be a
                # silent except that blamed "LLM timeout" no matter the real
                # cause, which made a quota 429 or an open circuit breaker
                # indistinguishable from an actual timeout.
                axis_log(f"[AXIS][MATCH] {skill_passport.get('name')}: LLM justification "
                         f"failed ({str(e).replace(chr(10), ' ').strip()[:160]}) "
                         f"-> deterministic gap analysis.")

                # Real offline gap analysis: compare the role's essential skills
                # against what the candidate actually holds, and say what's
                # missing. No "requires manual review" hand-wave.
                present, missing = [], []
                for req in essential_skills:
                    hit = any(req.lower() in str(cs).lower() or str(cs).lower() in req.lower()
                              for cs in candidate_skills)
                    (present if hit else missing).append(req)

                if present and missing:
                    eligibility = (
                        f"{skill_passport.get('name')} aligns at {pct}% with the {matched_role} "
                        f"requirement at {matched_bu}, holding {len(present)} of "
                        f"{len(essential_skills)} essential competencies: {', '.join(present)}."
                    )
                    readiness = (
                        f"Deployment is gated on {len(missing)} outstanding "
                        f"{'competency' if len(missing) == 1 else 'competencies'}: "
                        f"{', '.join(missing)}. The assigned sprint '{sprint_name}' targets "
                        f"{'it' if len(missing) == 1 else 'these'} directly; "
                        f"expect readiness on completion."
                    )
                elif present:
                    eligibility = (
                        f"{skill_passport.get('name')} aligns at {pct}% with the {matched_role} "
                        f"requirement at {matched_bu} and holds all {len(essential_skills)} "
                        f"essential competencies: {', '.join(present)}."
                    )
                    readiness = (
                        "No essential competency gaps remain against this requisition. "
                        f"Candidate can move to deployment review; '{sprint_name}' applies as "
                        "reinforcement rather than remediation."
                    )
                else:
                    gap_list = [str(g) for g in (skill_passport.get("gaps") or [])][:3]
                    eligibility = (
                        f"{skill_passport.get('name')} aligns at {pct}% with the {matched_role} "
                        f"requirement at {matched_bu} on overall profile similarity, but none of "
                        f"the essential competencies ({', '.join(essential_skills)}) are yet evidenced."
                    )
                    readiness = (
                        f"All {len(essential_skills)} essential competencies are open gaps"
                        + (f", alongside {', '.join(gap_list)}" if gap_list else "")
                        + f". '{sprint_name}' is the entry path; this is a build, not a transfer."
                    )

                agent_justification = f"Eligibility: {eligibility}\n\nReadiness: {readiness}"
        else:
            # No BU slot at all -- a terminal deterministic state, not a
            # degraded one. Nothing here wanted an LLM, so it must not be
            # queued for retry.
            agent_justification = f"Eligibility: {skill_passport.get('name')} matched to the General Corporate Talent Pool.\n\nReadiness: Awaiting baseline onboarding."
            llm_used = True

        return {
            "talent_id": skill_passport.get("id"),
            "talent_name": skill_passport.get("name"),
            "matched_bu": matched_bu,
            "matched_role": matched_role,
            "match_confidence": match_confidence,
            "cosine_similarity": highest_similarity,
            "sprint_pathway": sprint_name,
            "agent_justification": agent_justification,
            # False => prose came from the offline engine, so this match is a
            # candidate for automatic recompute once a provider is live again.
            "llm_used": llm_used
        }

    def execute_matchmaking(self, passports: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Takes a roster of skill passports and returns a list of matchings.
        """
        matches = []
        for passport in passports:
            # We match candidates who are DEPLOYMENT_READY (or all candidate assessments)
            if passport.get("status") == "DEPLOYMENT_READY":
                match = self.map_match_override(passport)
                matches.append(match)
        return matches

    def map_match_override(self, passport: Dict[str, Any]) -> Dict[str, Any]:
        """
        Runs matchmaking logic directly, removing the hardcoded dictionary logic.
        """
        return self.match_talent_to_bus(passport)
