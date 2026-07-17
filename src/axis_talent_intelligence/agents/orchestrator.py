import os
import asyncio
import json
import numpy as np

try:
    from .axis_log import axis_log
except ImportError:
    from agents.axis_log import axis_log
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from sqlalchemy import create_engine, select

try:
    from crewai import Agent, Crew, Process, Task, LLM
    from crewai.tools import tool
    HAS_CREWAI = True
except ImportError:
    HAS_CREWAI = False
    # Safe fallback dummy decorator if CrewAI is not available
    def tool(*args, **kwargs):
        def decorator(func):
            return func
        return decorator

# Import our database models
try:
    from database.models import BUDemand
except ImportError:
    try:
        from ..database.models import BUDemand
    except ImportError:
        from axis_talent_intelligence.database.models import BUDemand

# Import our existing agents/services to run fallback/heuristic logic
try:
    from .diagnostic_agent import DiagnosticAgent
    from .routing_agent import RoutingAgent
    from .predictive_matchmaker import PredictiveMatchmaker
    from .ontology_agent import OntologyAgent
    from .vector_service import vector_engine
except ImportError:
    from agents.diagnostic_agent import DiagnosticAgent
    from agents.routing_agent import RoutingAgent
    from agents.predictive_matchmaker import PredictiveMatchmaker
    from agents.ontology_agent import OntologyAgent
    from agents.vector_service import vector_engine

# Keys that are placeholders, not real credentials. A provider only counts as
# "configured" if its key is present AND not one of these.
_PLACEHOLDER_KEYS = {
    "", "replace", "changeme", "none", "null",
    "your-groq-key-here", "your-api-key-here", "your-openai-key-here",
    "your-key-here", "sk-proj-...",
}


def _valid_key(key) -> bool:
    return bool(key) and str(key).strip().lower() not in _PLACEHOLDER_KEYS

# --- Pydantic Schemas for Structured Output ---

class MappedSkill(BaseModel):
    course_or_cert: str = Field(..., description="The academic course or certification from the candidate profile.")
    mapped_corporate_skills: List[str] = Field(..., description="List of corporate standard skills this course/cert maps to.")
    justification: str = Field(..., description="Brief institutional rationale for this mapping.")

class OntologyState(BaseModel):
    mapped_skills: List[MappedSkill] = Field(..., description="Standard corporate skills taxonomy mappings derived from the candidate's history.")
    summary: str = Field(..., description="Corporate translation summary.")

class SkillReadiness(BaseModel):
    skill: str = Field(..., description="Corporate skill name.")
    current_proficiency: float = Field(..., description="Calculated proficiency level (between 0.0 and 4.0).")
    required_proficiency: float = Field(..., description="Target proficiency level required for target role.")
    is_met: bool = Field(..., description="Whether current proficiency meets or exceeds required proficiency.")

class DiagnosticState(BaseModel):
    readiness_score: float = Field(..., description="Overall readiness score (mean proficiency relative to requirements, mapped to 0.0 - 1.0).")
    gaps: List[str] = Field(..., description="Identified critical skill gaps that need remediation.")
    skills_assessment: List[SkillReadiness] = Field(..., description="Detailed assessments for each required skill.")
    diagnostic_justification: str = Field(..., description="Brief diagnostic evaluation rationale.")

class PathwayWeek(BaseModel):
    week: int = Field(..., description="The week number (1 to 4).")
    topic: str = Field(..., description="The upskilling course topic.")
    status: str = Field(..., description="Status of the module: Active (for gaps) or Bypassed (for met skills).")
    notes: str = Field(..., description="Bypass or activation explanation note.")

class RoutingState(BaseModel):
    pathway: List[PathwayWeek] = Field(..., description="A 4-week personalized upskilling pathway.")
    routing_rationale: str = Field(..., description="A summary of why this pathway structure was generated.")

class MatchmakingResult(BaseModel):
    match_confidence: float = Field(..., description="Match confidence score between 0.0 and 1.0 based on skill overlap and readiness.")
    agent_justification: str = Field(..., description="A 1-2 sentence detailed analytical justification for the match.")

class FinalOrchestrationResult(BaseModel):
    ontology: OntologyState = Field(..., description="Ontology mapping results.")
    diagnostic: DiagnosticState = Field(..., description="Diagnostic profiling assessment results.")
    routing: RoutingState = Field(..., description="Learning path routing results.")
    matchmaking: MatchmakingResult = Field(..., description="Corporate matchmaking results.")

class CompetencyGapProfile(BaseModel):
    readiness_score: float = Field(..., description="Overall readiness score (0.0 to 1.0) relative to requirements.")
    detected_gaps: List[str] = Field(..., description="Identified critical skill gaps that need remediation.")
    kanban_pathway: List[str] = Field(..., description="Recommended personalized upskilling pathway topics.")


# --- CrewAI Tools ---

@tool("Fetch Active Vacancies")
def fetch_active_vacancies() -> str:
    """
    Fetches all active corporate vacancies and their required skills from the database.
    Use this to look up current BU demands, roles, and required skills.
    """
    from sqlalchemy.orm import Session
    db_url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///./axis_talent.db").replace("sqlite+aiosqlite://", "sqlite://")
    sync_engine = create_engine(db_url)
    with Session(sync_engine) as session:
        stmt = select(BUDemand)
        results = session.scalars(stmt).all()
        output = []
        for row in results:
            if row.vacancies > row.filled:
                skills_list = row.skills
                if isinstance(skills_list, str):
                    try:
                        skills_list = json.loads(skills_list)
                    except Exception:
                        pass
                output.append({
                    "bu_name": row.bu_name,
                    "role": row.role,
                    "vacancies": row.vacancies,
                    "filled": row.filled,
                    "skills": skills_list
                })
        return json.dumps(output)

@tool("Search Top Matches")
def search_candidate_top_matches(query_text: str) -> str:
    """
    Searches candidates or matches vacancies using semantic similarity against query text.
    Use this to perform vector search queries to find the most similar candidate profile or job slot match.
    """
    results = vector_engine.search_top_matches(query_text, top_k=5)
    
    def clean_obj(obj):
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, dict):
            return {k: clean_obj(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [clean_obj(x) for x in obj]
        if isinstance(obj, (np.float32, np.float64)):
            return float(obj)
        if isinstance(obj, (np.int32, np.int64)):
            return int(obj)
        return obj

    cleaned_results = clean_obj(results)
    return json.dumps(cleaned_results)


# Initialize the orchestration LLM based on whichever provider key is set.
# Priority: Gemini (GEMINI_API_KEY) -> Groq (GROQ_API_KEY) -> OpenAI (OPENAI_API_KEY).
# This is what fixes the "invalid OpenAI key" error: previously the crew was
# hard-wired to the Groq/OpenAI-compatible endpoint, so a GEMINI_API_KEY was
# ignored and the call failed. If NO key is set (or construction fails),
# local_llm stays None and the orchestrator runs the deterministic offline
# fallback pipeline instead of crashing.
local_llm = None
if HAS_CREWAI:
    _gemini_key = os.getenv("GEMINI_API_KEY")
    _groq_key = os.getenv("GROQ_API_KEY")
    _openai_key = os.getenv("OPENAI_API_KEY")
    try:
        if _gemini_key:
            local_llm = LLM(
                model="gemini/gemini-2.5-flash",
                api_key=_gemini_key,
                temperature=0.2,
            )
        elif _groq_key:
            local_llm = LLM(
                model="groq/llama-3.3-70b-versatile",
                api_key=_groq_key,
                temperature=0.2,
            )
        elif _openai_key:
            local_llm = LLM(
                model="openai/gpt-4o-mini",
                api_key=_openai_key,
                temperature=0.2,
            )

        if local_llm is not None:
            # Force prompt-based tool calling for cross-provider compatibility
            # (the tasks are prompted to emit raw JSON, so we don't rely on the
            # provider's native function-calling schema).
            local_llm.supports_function_calling = lambda: False
    except Exception:
        local_llm = None

# One-time startup summary of which AI providers are available (POC visibility).
_detected_providers = [
    name for name, keyname in (("Gemini", "GEMINI_API_KEY"), ("Groq", "GROQ_API_KEY"), ("OpenAI", "OPENAI_API_KEY"))
    if _valid_key(os.getenv(keyname))
]
if not HAS_CREWAI:
    axis_log("[AXIS][PROVIDER] CrewAI not installed -> orchestrator runs in OFFLINE deterministic mode.")
elif _detected_providers:
    axis_log(f"[AXIS][PROVIDER] Detected AI providers (priority order): {' -> '.join(_detected_providers)} -> Offline(deterministic)")
else:
    axis_log("[AXIS][PROVIDER] No provider API keys set -> orchestrator runs in OFFLINE deterministic mode.")


def _provider_terminal_log(message: str):
    """
    Writes a provider-selection line straight to the REAL terminal.
    Uses sys.__stdout__ so the message is visible even while the streaming
    endpoint temporarily redirects sys.stdout into an in-memory buffer.
    This is what makes "which AI is being used" show up next to the uvicorn logs.
    """
    # Routed to the AXIS log file (axis.log) instead of the terminal, so the
    # terminal stays quiet. This works even while the streaming endpoint
    # redirects sys.stdout, because the file handler is independent of stdout.
    try:
        axis_log(message)
    except Exception:
        pass


def build_llm_chain():
    """
    Builds an ORDERED list of (provider_name, LLM) for every provider whose key
    is set, so the orchestrator can try them one after another and fall from one
    to the next on failure (e.g. a Gemini 429 rate-limit).

    Order: Gemini -> Groq -> OpenAI. Model names can be overridden with the
    GEMINI_MODEL / GROQ_MODEL / OPENAI_MODEL environment variables.
    Returns [] if CrewAI isn't installed or no keys are set (deterministic mode).
    """
    chain = []
    if not HAS_CREWAI:
        return chain

    specs = []
    if _valid_key(os.getenv("GEMINI_API_KEY")):
        specs.append(("Gemini", os.getenv("GEMINI_MODEL", "gemini/gemini-2.5-flash"), os.getenv("GEMINI_API_KEY")))
    if _valid_key(os.getenv("GROQ_API_KEY")):
        specs.append(("Groq", os.getenv("GROQ_MODEL", "groq/llama-3.3-70b-versatile"), os.getenv("GROQ_API_KEY")))
    if _valid_key(os.getenv("OPENAI_API_KEY")):
        specs.append(("OpenAI", os.getenv("OPENAI_MODEL", "openai/gpt-4o-mini"), os.getenv("OPENAI_API_KEY")))

    # Honour the shared circuit breaker: a provider that recently failed (429
    # quota, 503 overload) is skipped entirely instead of being retried for
    # every candidate. This is what stops the repeated CrewAI error storms.
    try:
        from .llm_chain import _breaker_open
    except ImportError:
        from agents.llm_chain import _breaker_open
    skipped = [n for n, _m, _k in specs if _breaker_open(n)]
    specs = [s for s in specs if not _breaker_open(s[0])]
    if skipped:
        axis_log(f"[AXIS][PROVIDER] Skipping providers on cooldown: {', '.join(skipped)}")

    for name, model, key in specs:
        try:
            llm = LLM(model=model, api_key=key, temperature=0.2)
            llm.supports_function_calling = lambda: False
            chain.append((name, model, llm))
        except Exception:
            # Skip a provider we can't even construct; try the next one.
            pass
    return chain


async def stream_agent_step_to_frontend(step_output):
    """
    Custom asynchronous step callback function to intercept the agent's intermediate
    thoughts, tool calls, and final step outputs, and print them to stdout
    so they are streamed to the frontend in real-time.
    """
    from crewai.agents.parser import AgentAction, AgentFinish
    import sys
    
    thought_clean = ""
    tool = ""
    tool_input = ""
    output_clean = ""
    
    if isinstance(step_output, AgentAction):
        thought = getattr(step_output, "thought", "") or ""
        tool = getattr(step_output, "tool", "") or ""
        tool_input = getattr(step_output, "tool_input", "") or ""
        thought_clean = thought.replace("\n", " ").strip()
    elif isinstance(step_output, AgentFinish):
        thought = getattr(step_output, "thought", "") or ""
        output = getattr(step_output, "output", "") or ""
        thought_clean = thought.replace("\n", " ").strip()
        output_clean = str(output).replace("\n", " ").strip()
    else:
        thought_clean = str(step_output).replace("\n", " ").strip()

    # Determine status/agent marker based on tool names and thought keywords
    thought_lower = thought_clean.lower()
    tool_lower = tool.lower() if tool else ""
    
    agent_marker = "ONTOLOGY_AGENT"
    if "fetch_active_vacancies" in tool_lower or any(k in thought_lower for k in ["diagnostic", "profiler", "gap", "readiness", "score"]):
        agent_marker = "DIAGNOSTIC_AGENT"
    elif any(k in thought_lower for k in ["routing", "pathway", "sprint", "week", "curriculum"]):
        agent_marker = "ROUTING_AGENT"
    elif "search_candidate_top_matches" in tool_lower or any(k in thought_lower for k in ["matchmak", "placement", "similarity", "match_confidence", "analytical", "audit", "validation"]):
        agent_marker = "PREDICTIVE_MATCHMAKER"

    if isinstance(step_output, AgentAction):
        msg = f"{agent_marker} | Agent Thought: {thought_clean} | Tool: {tool} | Input: {tool_input}"
    elif isinstance(step_output, AgentFinish):
        msg = f"{agent_marker} | Agent Finished Step: {thought_clean} | Result: {output_clean}"
    else:
        msg = f"{agent_marker} | Step: {thought_clean}"
        
    print(msg)
    sys.stdout.flush()


def create_local_crew(talent_data: Dict[str, Any], surge_context: Optional[Dict[str, Any]] = None, llm=None) -> "Crew":
    """
    Constructs the 5-Agent sequential CrewAI orchestration flow.
    Uses the `llm` passed in (one provider from build_llm_chain); if none is
    given it falls back to the module-level local_llm.
    """
    active_llm = llm if llm is not None else local_llm
    # 1. Ontology Agent
    ontology_agent = Agent(
        role="Taxonomy Framework Builder",
        goal="Translate candidate academic courses and certifications into standard corporate frameworks.",
        backstory="You are an expert academic taxonomy translator. You take course names and certifications and align them precisely to industry standard corporate skills.",
        verbose=False,
        llm=active_llm,
        max_iter=1
    )
    
    # 2. Diagnostic Agent
    diagnostic_agent = Agent(
        role="Talent Competency Profiler",
        goal="Perform gap analysis and calculate the overall readiness score for the candidate based on target requirements and their skills.",
        backstory="You are a detailed talent performance profiler. You evaluate candidate skills against target roles to identify critical proficiency gaps and compute a readiness score.",
        verbose=False,
        llm=active_llm,
        tools=[fetch_active_vacancies],
        max_iter=1
    )
    
    # 3. Routing Agent
    routing_agent = Agent(
        role="Dynamic Learning Path Router",
        goal="Structure a 4-week personalized learning pathway with module topics and status notes (Active or Bypassed).",
        backstory="You are an educational curriculum router. You design week-by-week learning paths that target the candidate's skill gaps while bypassing their existing competencies.",
        verbose=False,
        llm=active_llm,
        max_iter=1
    )
    
    # 4. Matchmaking Agent
    matchmaking_agent = Agent(
        role="Predictive Corporate Matchmaker",
        goal="Analyze the candidate's skill passport and evaluate alignment against active corporate Business Unit (BU) vacancies.",
        backstory="You are a predictive corporate placement specialist. You calculate matchmaking confidence scores and produce detailed, analytical placement justifications.",
        verbose=False,
        llm=active_llm,
        tools=[search_candidate_top_matches],
        max_iter=1
    )
    
    # 5. Validation Agent
    validation_agent = Agent(
        role="Quality Assurance and Alignment Auditor",
        goal="Audit candidate upskilling pathways, corporate matches, and skill assessments to verify technical alignment, prevent non-tech skill misclassification, and ensure proficiency schema consistency.",
        backstory=(
            "You are an expert QA auditor specializing in corporate and technical talent alignment. "
            "Your job is to verify that all skills matched to core IT frameworks are truly technical, no misclassifications exist, "
            "and that the proficiencies listed in the final payload's diagnostic.skills_assessment perfectly mirror the original target role requirements and corporate definitions."
        ),
        verbose=False,
        llm=active_llm,
        max_iter=1
    )
    
    # Setup Tasks
    ontology_task = Task(
        description=(
            f"Analyze candidate profile data: {talent_data}.\n"
            "Translate all academic records (courses) and certifications into standard corporate skills.\n"
            "Provide a list of mapped skills (with course_or_cert, mapped_corporate_skills, and justification) and a summary.\n"
            "The properties of the JSON output must be 'mapped_skills' (a list of objects, each containing 'course_or_cert', 'mapped_corporate_skills', 'justification') and 'summary' (a text string).\n"
            "CRITICAL: You must output your complete response as a single, raw, valid minified JSON object matching the required schema properties. Do not wrap the output in markdown code blocks, do not include backticks like ```json, and omit all conversational preambles or explanations."
        ),
        expected_output="A single raw minified JSON object matching the OntologyState schema.",
        agent=ontology_agent
    )
    
    diagnostic_task = Task(
        description=(
            "Based on the ontology mapping results, evaluate the candidate's skills against target role requirements.\n"
            "You MUST query the 'Fetch Active Vacancies' tool to retrieve role requirements and active vacancies.\n"
            "Calculate the overall readiness score (0.0 to 1.0), identify critical gaps, and provide a list of assessments for each skill (is_met, current and required proficiency 0.0-4.0).\n"
            "The properties of the JSON output must be 'readiness_score' (float), 'gaps' (list of strings), 'skills_assessment' (list of objects containing 'skill', 'current_proficiency', 'required_proficiency', 'is_met'), and 'diagnostic_justification' (string).\n"
            "CRITICAL: You must output your complete response as a single, raw, valid minified JSON object matching the required schema properties. Do not wrap the output in markdown code blocks, do not include backticks like ```json, and omit all conversational preambles or explanations."
        ),
        expected_output="A single raw minified JSON object matching the DiagnosticState schema.",
        agent=diagnostic_agent,
        max_iter=1
    )
    
    routing_task = Task(
        description=(
            "Using the candidate profile and gap assessments, generate a personalized 4-week learning pathway.\n"
            "Produce exactly 4 sequential weeks (week 1 to 4) specifying topics, status (Active for gaps, Bypassed for met skills), and notes.\n"
            "The properties of the JSON output must be 'pathway' (a list of 4 objects containing 'week', 'topic', 'status', 'notes') and 'routing_rationale' (string).\n"
            "CRITICAL: You must output your complete response as a single, raw, valid minified JSON object matching the required schema properties. Do not wrap the output in markdown code blocks, do not include backticks like ```json, and omit all conversational preambles or explanations."
        ),
        expected_output="A single raw minified JSON object matching the RoutingState schema.",
        agent=routing_agent
    )
    
    matchmaking_task = Task(
        description=(
            "You MUST strictly execute the 'Search Top Matches' tool using a constructed query string describing the candidate's profile, skills, and target role.\n"
            "Analyze the search results returned by the tool to determine the best matching Business Unit (BU) and target position.\n"
            "Do NOT use any hardcoded fallback matching logic. You must base your alignment confidence (0.0 to 1.0) and text justification on the semantic search results.\n"
            "Formulate a 1-2 sentence detailed analytical justification referencing the similarity score and matching skills.\n"
            "The properties of the JSON output must be 'match_confidence' (float) and 'agent_justification' (string).\n"
            "CRITICAL: You must output your complete response as a single, raw, valid minified JSON object matching the required schema properties. Do not wrap the output in markdown code blocks, do not include backticks like ```json, and omit all conversational preambles or explanations."
        ),
        expected_output="A single raw minified JSON object matching the MatchmakingResult schema.",
        agent=matchmaking_agent
    )

    tasks_list = [ontology_task, diagnostic_task, routing_task, matchmaking_task]
    context_list = [ontology_task, diagnostic_task, routing_task, matchmaking_task]

    # Dynamically inject runtime role surge task if surge_context is provided
    if surge_context and "role" in surge_context:
        target_role = surge_context["role"]
        surge_pct = surge_context.get("surge_percentage", 20)
        surge_task = Task(
            description=(
                f"MARKET SURGE: Evaluate the candidate's fit score under a workforce surge event of +{surge_pct}% for target role: '{target_role}'.\n"
                "You MUST run a semantic vector lookup using the 'Search Top Matches' tool against this target role.\n"
                "Calculate the alignment confidence (0.0 to 1.0) and write a 1-2 sentence analytical justification for placement under these surge pressures.\n"
                "The properties of the JSON output must be 'match_confidence' (float) and 'agent_justification' (string).\n"
                "CRITICAL: You must output your complete response as a single, raw, valid minified JSON object matching the required schema properties. Do not wrap the output in markdown code blocks, do not include backticks like ```json, and omit all conversational preambles or explanations."
            ),
            expected_output="A single raw minified JSON object matching the MatchmakingResult schema for the surgered role.",
            agent=matchmaking_agent
        )
        tasks_list.append(surge_task)
        context_list.append(surge_task)

    validation_task = Task(
        description=(
            "Review and audit the matchmaking results, upskilling pathways, and diagnostic profiles. "
            "Verify the technical alignment to ensure that no non-tech skills were misclassified into core IT frameworks. "
            "Crucially, explicitly verify that the proficiencies listed in the final payload's diagnostic.skills_assessment "
            "perfectly mirror the original target role requirements and corporate definitions.\n"
            "The properties of the JSON output must be 'ontology' (object matching OntologyState), 'diagnostic' (object matching DiagnosticState), 'routing' (object matching RoutingState), and 'matchmaking' (object matching MatchmakingResult).\n"
            "CRITICAL: You must output your complete response as a single, raw, valid minified JSON object matching the required schema properties. Do not wrap the output in markdown code blocks, do not include backticks like ```json, and omit all conversational preambles or explanations."
        ),
        expected_output="A single raw minified JSON object matching the FinalOrchestrationResult schema.",
        agent=validation_agent,
        context=context_list,
        max_iter=1
    )
    tasks_list.append(validation_task)
    
    crew = Crew(
        agents=[ontology_agent, diagnostic_agent, routing_agent, matchmaking_agent, validation_agent],
        tasks=tasks_list,
        process=Process.sequential,
        verbose=False,
        stream=True,
        step_callback=stream_agent_step_to_frontend
    )
    return crew


# --- Live Agent Orchestrator class ---

class LiveAgentOrchestrator:
    def __init__(self):
        pass

    async def run_candidate_orchestration(self, talent_data: Dict[str, Any], surge_context: Optional[Dict[str, Any]] = None) -> FinalOrchestrationResult:
        """
        Executes the CrewAI orchestration for a single candidate profile.
        If CrewAI fails or is not present, falls back to deterministic rule-based generator.
        """
        success = False
        final_result = None
        
        if HAS_CREWAI and local_llm is not None:
            try:
                # Initialize Crew
                crew = create_local_crew(talent_data, surge_context=surge_context)
                
                # Kickoff Crew synchronously in executor thread
                loop = asyncio.get_event_loop()
                crew_output = await loop.run_in_executor(
                    None,
                    lambda: crew.kickoff(inputs={"talent_data": str(talent_data)})
                )
                
                if crew_output:
                    if type(crew_output).__name__ == "CrewStreamingOutput":
                        for _ in crew_output:
                            pass
                        final_output = crew_output.result
                    else:
                        final_output = crew_output
                        
                    if final_output and final_output.raw:
                        raw_text = final_output.raw.strip()
                        if raw_text.startswith("```"):
                            raw_text = raw_text.split("```")[1]
                            if raw_text.startswith("json"):
                                raw_text = raw_text[4:].strip()
                            raw_text = raw_text.strip()
                        data = json.loads(raw_text)
                        final_result = FinalOrchestrationResult.model_validate(data)
                        success = True
            except Exception as e:
                # Log or print error, will fall back
                print(f"CrewAI execution failed for {talent_data.get('name')}: {e}. Falling back to deterministic rules.")
                
        if not success:
            # Fallback to local rule-based pipeline
            final_result = self.generate_fallback_result(talent_data, surge_context=surge_context)
            
        return final_result

    async def run_orchestration(self, talent_data: Dict[str, Any], surge_context: Optional[Dict[str, Any]] = None):
        """
        Asynchronously streams the execution trace of the stateful multi-agent system.
        """
        async for token_str in self.execute_talent_pipeline_stream(talent_data, surge_context=surge_context):
            yield f"data: {token_str}\n\n"

    async def execute_talent_pipeline_stream(self, talent_data: Dict[str, Any], surge_context: Optional[Dict[str, Any]] = None):
        """
        Executes the multi-agent pipeline and streams JSON status tokens in real-time.

        Provider cascade: tries every configured provider in order
        (Gemini -> Groq -> OpenAI). If one fails (e.g. a 429 rate-limit / quota),
        it announces the shift in the log stream and tries the next provider.
        If all providers fail (or none are configured), it drops to the offline
        deterministic engine. The pipeline therefore never hard-fails.
        """
        import sys
        import io
        import json
        from concurrent.futures import ThreadPoolExecutor

        current_status = "ONTOLOGY"  # Default starting step

        def _filter_line(line, status):
            """Filters/relabels a raw stdout log line. Returns (emit, line, status)."""
            if not line.strip():
                return (False, line, status)
            if "SURGE:" in line or "ACCELERATION:" in line:
                return (False, line, status)
            line_upper = line.upper()
            allowed_prefixes = ["ONTOLOGY_AGENT |", "DIAGNOSTIC_AGENT |", "ROUTING_AGENT |", "PREDICTIVE_MATCHMAKER |"]
            if not any(p in line_upper for p in allowed_prefixes):
                return (False, line, status)
            if "SEARCH_CANDIDATE_TOP_MATCHES" in line_upper:
                line = "PREDICTIVE_MATCHMAKER | SIMULATION: Recalculating dense vector similarity metrics across current business unit demands..."
            elif "FETCH_ACTIVE_VACANCIES" in line_upper:
                line = "DIAGNOSTIC_AGENT | SIMULATION: Fetching latest vacancies and target requirements from active slots database..."
            if "ONTOLOGY_AGENT" in line_upper or "TAXONOMY" in line_upper:
                status = "ONTOLOGY"
            elif "DIAGNOSTIC_AGENT" in line_upper or "PROFILED" in line_upper or "GAP" in line_upper:
                status = "DIAGNOSTIC"
            elif "ROUTING_AGENT" in line_upper or "PATHWAY" in line_upper:
                status = "ROUTING"
            elif "PREDICTIVE_MATCHMAKER" in line_upper or "MATCHED" in line_upper:
                status = "MATCHMAKING"
            return (True, line, status)

        def _final_token(fr, fallback=False):
            mc = fr.matchmaking.match_confidence
            pct = int(mc * 100) if mc <= 1.0 else int(mc)
            role = talent_data.get("role", "Generalist")
            bu = talent_data.get("target_bu", "General BU")
            suffix = " (Fallback Mode)" if fallback else ""
            return json.dumps({
                "status": "MATCHMAKING",
                "message": f"PREDICTIVE_MATCHMAKER | MATCHED: Calculated {pct}% alignment index to {role} vacancy at {bu}{suffix}.",
                "data": json.loads(fr.model_dump_json())
            })

        def run_kickoff(_llm):
            crew = create_local_crew(talent_data, surge_context=surge_context, llm=_llm)
            crew_output = crew.kickoff(inputs={"talent_data": str(talent_data)})
            if type(crew_output).__name__ == "CrewStreamingOutput":
                for _ in crew_output:
                    pass
                final_output = crew_output.result
            else:
                final_output = crew_output
            if not final_output or not final_output.raw:
                raise ValueError("CrewAI computation did not return the expected structured output schema.")
            raw_text = final_output.raw.strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.split("```")[1]
                if raw_text.startswith("json"):
                    raw_text = raw_text[4:].strip()
                raw_text = raw_text.strip()
            data = json.loads(raw_text)
            return FinalOrchestrationResult.model_validate(data)

        chain = build_llm_chain()
        executor = ThreadPoolExecutor(max_workers=1)
        buffer = io.StringIO()
        old_stdout = sys.stdout
        sys.stdout = buffer

        success = False
        final_result = None
        last_position = 0

        cand_name = talent_data.get("name", "?")
        if chain:
            _provider_terminal_log(
                f"[AXIS][PROVIDER] Provider chain for '{cand_name}': "
                + " -> ".join(n for n, _m, _l in chain)
                + " -> Offline(deterministic)"
            )
        else:
            _provider_terminal_log(
                f"[AXIS][PROVIDER] No LLM providers configured -> using OFFLINE deterministic engine for '{cand_name}'."
            )

        try:
            for idx, (provider_name, model_name, llm) in enumerate(chain):
                _provider_terminal_log(
                    f"[AXIS][PROVIDER] --> Trying {provider_name} ({model_name}) for '{cand_name}'..."
                )
                yield json.dumps({
                    "status": current_status,
                    "message": f"SYSTEM | PROVIDER: Attempting live orchestration via {provider_name} ({model_name})..."
                })

                crew_future = executor.submit(run_kickoff, llm)

                while not crew_future.done():
                    await asyncio.sleep(0.1)
                    buffer.seek(last_position)
                    new_logs = buffer.read()
                    last_position = buffer.tell()
                    for line in new_logs.splitlines():
                        emit, out_line, current_status = _filter_line(line, current_status)
                        if emit:
                            yield json.dumps({"status": current_status, "message": out_line})

                try:
                    final_result = crew_future.result()
                    # Drain any trailing logs from a successful run
                    buffer.seek(last_position)
                    remaining = buffer.read()
                    last_position = buffer.tell()
                    for line in remaining.splitlines():
                        emit, out_line, current_status = _filter_line(line, current_status)
                        if emit:
                            yield json.dumps({"status": current_status, "message": out_line})
                    success = True
                    _provider_terminal_log(
                        f"[AXIS][PROVIDER] ==> SUCCESS: {provider_name} ({model_name}) handled '{cand_name}'."
                    )
                    yield json.dumps({
                        "status": current_status,
                        "message": f"SYSTEM | PROVIDER: {provider_name} ({model_name}) succeeded -- live AI orchestration used."
                    })
                    break  # This provider worked -> stop cascading
                except Exception as provider_err:
                    err_msg = str(provider_err)
                    err_upper = err_msg.upper()
                    is_rate = ("429" in err_msg or "RESOURCE_EXHAUSTED" in err_upper
                               or "QUOTA" in err_upper or "RATE LIMIT" in err_upper
                               or "RATELIMIT" in err_upper)
                    reason = "rate limit / quota exceeded" if is_rate else (err_msg[:120] or "unknown error")
                    # Open the shared circuit breaker for this provider so the NEXT
                    # candidate doesn't retry a provider we already know is down.
                    try:
                        try:
                            from .llm_chain import _trip
                        except ImportError:
                            from agents.llm_chain import _trip
                        cd = _trip(provider_name, provider_err)
                        _provider_terminal_log(
                            f"[AXIS][PROVIDER] {provider_name} disabled for {cd}s (circuit breaker)."
                        )
                    except Exception:
                        pass
                    # Skip past the noisy traceback lines this failure just printed
                    buffer.seek(0, io.SEEK_END)
                    last_position = buffer.tell()
                    next_provider = chain[idx + 1][0] if (idx + 1) < len(chain) else None
                    _provider_terminal_log(
                        f"[AXIS][PROVIDER] xx FAILED: {provider_name} ({reason}). "
                        + (f"Shifting to {next_provider}." if next_provider else "No providers left -> OFFLINE engine.")
                    )
                    if next_provider:
                        yield json.dumps({
                            "status": current_status,
                            "message": f"SYSTEM | PROVIDER: {provider_name} failed ({reason}) -- shifting to {next_provider}..."
                        })
                    else:
                        yield json.dumps({
                            "status": current_status,
                            "message": f"SYSTEM | PROVIDER: {provider_name} failed ({reason}) -- no providers left, switching to offline engine..."
                        })
                    # loop continues to next provider

            if success and final_result is not None:
                yield _final_token(final_result, fallback=False)
            else:
                # No provider succeeded (all failed, or none configured) -> deterministic engine
                if not chain:
                    yield json.dumps({
                        "status": "ONTOLOGY",
                        "message": "SYSTEM | FAILSAFE: No LLM provider configured. Running offline deterministic engine..."
                    })
                final_result = self.generate_fallback_result(talent_data, surge_context=surge_context)
                _provider_terminal_log(
                    f"[AXIS][PROVIDER] ==> OFFLINE deterministic engine produced result for '{cand_name}'."
                )
                yield json.dumps({"status": "DIAGNOSTIC", "message": "SYSTEM | FALLBACK: Analyzing candidate profile and gap matrix directly."})
                yield json.dumps({"status": "ROUTING", "message": "SYSTEM | FALLBACK: Formulating learning path curriculum blocks."})
                yield _final_token(final_result, fallback=True)

        except Exception as e:
            # Last-resort safety net so the stream always returns a result
            err_msg = str(e)
            _provider_terminal_log(
                f"[AXIS][PROVIDER] xx Orchestration error ({err_msg[:120]}) -> OFFLINE deterministic engine for '{cand_name}'."
            )
            yield json.dumps({
                "status": "ONTOLOGY",
                "message": f"SYSTEM | FAILSAFE: Orchestration error ({err_msg[:120]}). Switching to offline deterministic engine..."
            })
            final_result = self.generate_fallback_result(talent_data, surge_context=surge_context)
            yield _final_token(final_result, fallback=True)

        finally:
            sys.stdout = old_stdout
            executor.shutdown(wait=False)

    def generate_fallback_result(self, talent_data: Dict[str, Any], surge_context: Optional[Dict[str, Any]] = None) -> FinalOrchestrationResult:
        """
        Calculates fallback outputs deterministically using rule-based algorithms.
        """
        # 1. Ontology State Fallback
        ontology_agent = OntologyAgent()
        mapped_skills = []
        
        for course in talent_data.get("academic_records", []):
            course_name = course.get("course", "")
            skills = ontology_agent.map_course_to_skills(course_name)
            mapped_skills.append(MappedSkill(
                course_or_cert=course_name,
                mapped_corporate_skills=skills,
                justification=f"Academic curriculum mapping for {course_name} to skills: {', '.join(skills)}."
            ))
            
        for cert in talent_data.get("certifications", []):
            cert_skill = cert.get("skill", "")
            mapped_skills.append(MappedSkill(
                course_or_cert=cert_skill,
                mapped_corporate_skills=[cert_skill],
                justification=f"Professional certification verification for {cert_skill}."
            ))
            
        ontology_state = OntologyState(
            mapped_skills=mapped_skills,
            summary=f"Successfully translated academic records and certificates into corporate skill taxonomy."
        )
        
        # 2. Diagnostic State Fallback
        diagnostic_agent = DiagnosticAgent(ontology_agent=ontology_agent)
        passport = diagnostic_agent.generate_skill_passport(talent_data)
        
        skills_assessment = []
        for item in passport.get("skill_matrix", []):
            skills_assessment.append(SkillReadiness(
                skill=item.get("name"),
                current_proficiency=item.get("current"),
                required_proficiency=item.get("required"),
                is_met="Met" in item.get("status")
            ))
            
        diagnostic_state = DiagnosticState(
            readiness_score=passport.get("readiness_score", 0.0),
            gaps=passport.get("gaps", []),
            skills_assessment=skills_assessment,
            diagnostic_justification=f"Candidate gap analysis completed. Readiness index: {int(passport.get('readiness_score', 0.0)*100)}%."
        )
        
        # 3. Routing State Fallback
        routing_agent = RoutingAgent()
        pathway_weeks = routing_agent.generate_4week_pathway(passport)
        
        weeks = []
        for w in pathway_weeks:
            weeks.append(PathwayWeek(
                week=w.get("week"),
                topic=w.get("topic"),
                status=w.get("status"),
                notes=w.get("notes")
            ))
            
        routing_state = RoutingState(
            pathway=weeks,
            routing_rationale=f"Upskilling route generated to remediate active gaps: {', '.join(passport.get('gaps', []))}."
        )
        
        # 4. Matchmaking Result Fallback
        matchmaker = PredictiveMatchmaker(routing_agent=routing_agent)
        if surge_context and "role" in surge_context:
            slot = {
                "bu_name": "Surge BU",
                "role": surge_context["role"],
                "target_position": surge_context["role"],
                "essential_skills": [surge_context["role"]]
            }
            matchmaker.bu_slots = [slot]
        match_res = matchmaker.match_talent_to_bus(passport)
        
        matchmaking_result = MatchmakingResult(
            match_confidence=match_res.get("match_confidence", 0.5),
            agent_justification=match_res.get("agent_justification", "Matched to pool.")
        )
        
        return FinalOrchestrationResult(
            ontology=ontology_state,
            diagnostic=diagnostic_state,
            routing=routing_state,
            matchmaking=matchmaking_result
        )
