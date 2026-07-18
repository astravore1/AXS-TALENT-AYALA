from typing import Dict, Any, List, Optional
import os
import numpy as np
from pydantic import BaseModel, Field
from .routing_agent import RoutingAgent

try:
    from .vector_service import vector_engine
    #llm_chain connect (fix hr prob)
    from .llm_chain import generate_structured, TEMP_CREATIVE
except ImportError:
    from agents.vector_service import vector_engine
    from agents.llm_chain import generate_structured, TEMP_CREATIVE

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

    def match_talent_to_bus(self, skill_passport: Dict[str, Any]) -> Dict[str, Any]:
        """
        Evaluates a single candidate skill passport against all active BU slots.
        Returns the best match using dense vector semantic search.
        """
        best_match = None
        highest_similarity = -1.0
        
        # Aggregate candidate text representation and encode it
        candidate_text = vector_engine.aggregate_candidate_text(skill_passport)
        cand_emb = vector_engine.model.encode(candidate_text)
        cand_norm = np.linalg.norm(cand_emb)
        if cand_norm > 0:
            cand_emb = cand_emb / cand_norm
            
        slot_similarities = {}
        for slot in self.bu_slots:
            # Construct a rich IT-centric profile match vector query string from target BU requirements
            essential_skills = ", ".join(slot.get('essential_skills', [])) if slot.get('essential_skills') else "Entry-Level General IT Support"
            matched_role = slot.get('target_position', slot.get('role', ''))
            matched_bu = slot.get('bu_name', '')
            
            slot_text = f"Seeking an Information Technology professional proficient in {essential_skills} for the technical position of {matched_role} at {matched_bu}."
            
            slot_emb = vector_engine.model.encode(slot_text)
            slot_norm = np.linalg.norm(slot_emb)
            if slot_norm > 0:
                slot_emb = slot_emb / slot_norm
                
            similarity = float(np.dot(cand_emb, slot_emb))
            slot_similarities[slot["bu_name"]] = similarity
            
            # Match by highest semantic similarity
            if similarity > highest_similarity:
                highest_similarity = similarity
                best_match = slot
                    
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
                
            except Exception as e:
                # Fallback: Use deterministic hardcoded string if all LLM providers fail
                matched_skills_present = [s for s in essential_skills if any(s.lower() in str(cs).lower() for cs in candidate_skills)]
                skills_matched_str = ", ".join(matched_skills_present) if matched_skills_present else "general technical skills"
                agent_justification = (
                    f"Eligibility: {skill_passport.get('name')} shows a vector alignment profile of {pct}% "
                    f"for the technical position of {matched_role} at {matched_bu}.\n\n"
                    f"Readiness: Driven by verified competencies in {skills_matched_str}. Gap analysis requires manual review due to LLM timeout."
                )
        else:
            agent_justification = f"Eligibility: {skill_passport.get('name')} matched to the General Corporate Talent Pool.\n\nReadiness: Awaiting baseline onboarding."

        return {
            "talent_id": skill_passport.get("id"),
            "talent_name": skill_passport.get("name"),
            "matched_bu": matched_bu,
            "matched_role": matched_role,
            "match_confidence": match_confidence,
            "cosine_similarity": highest_similarity,
            "sprint_pathway": sprint_name,
            "agent_justification": agent_justification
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
