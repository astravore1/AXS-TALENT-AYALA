import os
import time
import random
import asyncio
import json   # module-level: used by the matchmaking SSE stream
from pathlib import Path
from typing import Dict, Any, List, Optional
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles

# Route third-party tracebacks (CrewAI/OpenRouter 429s) to axis_errors.log
# instead of the terminal. Set AXIS_ERRORS_CONSOLE=1 to see them live again.
try:
    from agents.axis_log import install_error_capture, axis_log
except ImportError:
    from .agents.axis_log import install_error_capture, axis_log
install_error_capture()
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import select
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent / ".env")
# Import database models and engine
try:
    from database.models import AsyncSessionLocal, TalentRoster, BUDemand, LedgerSettings, engine, Base
except ImportError:
    from .database.models import AsyncSessionLocal, TalentRoster, BUDemand, LedgerSettings, engine, Base

# Synchronous table creation fallback on import to guarantee database tables exist
# even if lifespan or startup events are bypassed by the test runner.
try:
    from sqlalchemy import create_engine
    sync_db_url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///./axis_talent.db").replace("sqlite+aiosqlite://", "sqlite://")
    if "sqlite://" in sync_db_url:
        sync_engine = create_engine(sync_db_url)
        Base.metadata.create_all(sync_engine)
        # Check and add pathway_overrides column dynamically if missing
        try:
            from sqlalchemy import text
            with sync_engine.connect() as conn:
                conn.execute(text("ALTER TABLE talent_roster ADD COLUMN pathway_overrides JSON"))
                conn.commit()
        except Exception:
            pass
        # Add passport_json column dynamically if missing (cached agent output)
        try:
            from sqlalchemy import text
            with sync_engine.connect() as conn:
                conn.execute(text("ALTER TABLE talent_roster ADD COLUMN passport_json JSON"))
                conn.commit()
        except Exception:
            pass
        # Retire the ASSESSING / TARGETING statuses. Nothing ever ASSIGNED them
        # -- they existed only in seed data -- so they could be left but never
        # entered, which made them permanently stuck bars on the status chart.
        # Existing databases get folded into TRAINING, the state a candidate
        # below the readiness bar actually occupies.
        try:
            from sqlalchemy import text
            with sync_engine.connect() as conn:
                conn.execute(text("UPDATE talent_roster SET status = 'TRAINING' "
                                  "WHERE status IN ('ASSESSING', 'TARGETING')"))
                conn.commit()
        except Exception:
            pass
        # Add sprint_started_at (L&D day-by-day schedule anchor)
        try:
            from sqlalchemy import text
            with sync_engine.connect() as conn:
                conn.execute(text("ALTER TABLE talent_roster ADD COLUMN sprint_started_at VARCHAR"))
                conn.commit()
        except Exception:
            pass
        # Add projects and extracurriculars columns dynamically
        try:
            from sqlalchemy import text
            with sync_engine.connect() as conn:
                conn.execute(text("ALTER TABLE talent_roster ADD COLUMN projects JSON"))
                conn.execute(text("ALTER TABLE talent_roster ADD COLUMN extracurriculars JSON"))
                conn.commit()
        except Exception:
            pass
except Exception as e:
    print(f"Sync DB init fallback notice (non-critical): {e}")

# Import agents
try:
    from agents.ontology_agent import OntologyAgent
    from agents.diagnostic_agent import DiagnosticAgent
    from agents.routing_agent import RoutingAgent
    from agents.predictive_matchmaker import PredictiveMatchmaker
    from agents.orchestrator import LiveAgentOrchestrator
    from agents.vector_service import vector_engine
except ImportError:
    from .agents.ontology_agent import OntologyAgent
    from .agents.diagnostic_agent import DiagnosticAgent
    from .agents.routing_agent import RoutingAgent
    from .agents.predictive_matchmaker import PredictiveMatchmaker
    from .agents.orchestrator import LiveAgentOrchestrator
    from .agents.vector_service import vector_engine

# --- Seed Datastores ---

seed_talents: List[Dict[str, Any]] = [
    {"id": "T001", "name": "Jericho Tan", "role": "Data Analyst", "target_bu": "BPI", "readiness_score": 0.97, "academic_records": [{"course": "data analytics", "grade": 0.9}, {"course": "statistics", "grade": 0.88}, {"course": "data visualization", "grade": 0.86}, {"course": "database systems", "grade": 0.85}, {"course": "business analysis", "grade": 0.84}, {"course": "python programming", "grade": 0.85}], "certifications": [{"skill": "SQL", "score": 0.88}, {"skill": "Applications Development", "score": 0.85}, {"skill": "Applications Integration", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Business Needs Analysis", "score": 0.85}, {"skill": "Configuration Tracking", "score": 0.85}, {"skill": "Cyber and Data Breach Incident Management", "score": 0.85}, {"skill": "Data Analytics", "score": 0.85}, {"skill": "Data Engineering", "score": 0.85}, {"skill": "Data Ethics", "score": 0.85}, {"skill": "Data Visualization and Storytelling", "score": 0.85}, {"skill": "Design Thinking Practice", "score": 0.85}, {"skill": "Software Testing", "score": 0.85}], "projects": ["Credit Risk Scorecard Capstone"], "extracurriculars": ["Mapua Finance Club President"], "gaps": ["Design Thinking Practice"], "status": "DEPLOYMENT_READY"},
    {"id": "T002", "name": "Bianca Reyes", "role": "Business Intelligence Analyst", "target_bu": "Ayala Land", "readiness_score": 0.84, "academic_records": [{"course": "business analytics", "grade": 0.9}, {"course": "data visualization", "grade": 0.88}, {"course": "database systems", "grade": 0.85}, {"course": "business needs analysis", "grade": 0.85}, {"course": "reporting & dashboards", "grade": 0.84}], "certifications": [{"skill": "Applications Development", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Business Environment Analysis", "score": 0.85}, {"skill": "Business Needs Analysis", "score": 0.85}, {"skill": "Data Ethics", "score": 0.85}, {"skill": "Data Visualization and Storytelling", "score": 0.85}, {"skill": "Design Thinking Practice", "score": 0.85}, {"skill": "Software Testing", "score": 0.85}, {"skill": "Stakeholder Management", "score": 0.85}, {"skill": "Test Planning", "score": 0.85}], "projects": ["Executive KPI Dashboard Suite"], "extracurriculars": ["Business Analytics Society"], "gaps": ["Artificial Intelligence Ethics and Governance", "Data Visualization and Storytelling", "Design Thinking Practice", "Software Testing"], "status": "DEPLOYMENT_READY"},
    {"id": "T003", "name": "Sofia Dela Cruz", "role": "Data Engineer", "target_bu": "Globe", "readiness_score": 0.83, "academic_records": [{"course": "database systems", "grade": 0.9}, {"course": "data engineering & pipelines", "grade": 0.9}, {"course": "python programming", "grade": 0.9}, {"course": "cloud computing", "grade": 0.88}, {"course": "software development", "grade": 0.86}, {"course": "software testing", "grade": 0.85}, {"course": "data visualization", "grade": 0.84}, {"course": "business needs analysis", "grade": 0.84}], "certifications": [{"skill": "Python", "score": 0.88}, {"skill": "Spark", "score": 0.85}, {"skill": "Agile Software Development", "score": 0.85}, {"skill": "Applications Development", "score": 0.85}, {"skill": "Applications Integration", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Business Needs Analysis", "score": 0.85}, {"skill": "Change Management", "score": 0.85}, {"skill": "Cloud Computing", "score": 0.85}, {"skill": "Configuration Tracking", "score": 0.85}, {"skill": "Continuous Integration and Continuous", "score": 0.85}, {"skill": "Cyber and Data Breach Incident Management", "score": 0.85}, {"skill": "Data Design", "score": 0.85}, {"skill": "Data Engineering", "score": 0.85}, {"skill": "Data Ethics", "score": 0.85}, {"skill": "Data Migration", "score": 0.85}, {"skill": "Data Visualization and Storytelling", "score": 0.85}, {"skill": "Database Administration", "score": 0.85}, {"skill": "Design Thinking Practice", "score": 0.85}, {"skill": "Security Architecture", "score": 0.85}, {"skill": "Software Configuration", "score": 0.85}, {"skill": "Software Design", "score": 0.85}, {"skill": "Software Testing", "score": 0.85}, {"skill": "Stakeholder Management", "score": 0.85}, {"skill": "System Integration", "score": 0.85}, {"skill": "Test Planning", "score": 0.85}], "projects": ["Real-time E-commerce Analytics Pipeline"], "extracurriculars": ["Google Developer Student Club Lead"], "gaps": ["Agile Software Development", "Artificial Intelligence Ethics and Governance", "Change Management", "Continuous Integration and Continuous"], "status": "DEPLOYMENT_READY"},
    {"id": "T004", "name": "Liam Santos", "role": "Associate Data Engineer", "target_bu": "Globe", "readiness_score": 0.58, "academic_records": [{"course": "database systems", "grade": 0.9}, {"course": "data engineering & pipelines", "grade": 0.9}, {"course": "python programming", "grade": 0.9}, {"course": "cloud computing", "grade": 0.88}, {"course": "software development", "grade": 0.86}, {"course": "software testing", "grade": 0.85}, {"course": "data visualization", "grade": 0.84}, {"course": "business needs analysis", "grade": 0.84}], "certifications": [{"skill": "Python", "score": 0.8}, {"skill": "Applications Development", "score": 0.85}, {"skill": "Applications Integration", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Business Needs Analysis", "score": 0.85}, {"skill": "Cloud Computing", "score": 0.85}, {"skill": "Configuration Tracking", "score": 0.85}, {"skill": "Continuous Integration and Continuous", "score": 0.85}, {"skill": "Cyber and Data Breach Incident Management", "score": 0.85}, {"skill": "Data Design", "score": 0.85}, {"skill": "Data Engineering", "score": 0.85}], "projects": ["Batch ETL Refactor (Training Sandbox)"], "extracurriculars": [], "gaps": ["Continuous Integration and Continuous", "Data Design", "Data Ethics", "Data Migration"], "status": "TRAINING"},
    {"id": "T005", "name": "Chloe Lim", "role": "Associate Data Analyst", "target_bu": "BPI", "readiness_score": 0.67, "academic_records": [{"course": "data analytics", "grade": 0.9}, {"course": "statistics", "grade": 0.88}, {"course": "data visualization", "grade": 0.86}, {"course": "database systems", "grade": 0.85}, {"course": "business analysis", "grade": 0.84}, {"course": "python programming", "grade": 0.85}], "certifications": [{"skill": "Applications Development", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Business Needs Analysis", "score": 0.85}, {"skill": "Configuration Tracking", "score": 0.85}], "projects": [], "extracurriculars": [], "gaps": ["Cyber and Data Breach Incident Management", "Data Ethics", "Data Visualization and Storytelling", "Software Testing"], "status": "TRAINING"},
    {"id": "T006", "name": "Miguel Ong", "role": "Data Quality Specialist", "target_bu": "Ayala Land", "readiness_score": 0.42, "academic_records": [{"course": "business analytics", "grade": 0.9}, {"course": "data visualization", "grade": 0.88}, {"course": "database systems", "grade": 0.85}, {"course": "business needs analysis", "grade": 0.85}, {"course": "reporting & dashboards", "grade": 0.84}], "certifications": [{"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Audit and Compliance", "score": 0.85}, {"skill": "Business Risk Management", "score": 0.85}, {"skill": "Change Management", "score": 0.85}, {"skill": "Cyber and Data Breach Incident Management", "score": 0.85}, {"skill": "Data Ethics", "score": 0.85}, {"skill": "Data Protection Management", "score": 0.85}, {"skill": "Data Sharing", "score": 0.85}], "projects": ["Data Quality Audit Framework"], "extracurriculars": [], "gaps": ["Artificial Intelligence Ethics and Governance", "Audit and Compliance", "Business Risk Management", "Change Management"], "status": "TRAINING"},
    {"id": "T007", "name": "Patricia Reyes", "role": "Data Analyst", "target_bu": "Globe", "readiness_score": 0.69, "academic_records": [{"course": "data analytics", "grade": 0.9}, {"course": "statistics", "grade": 0.88}, {"course": "data visualization", "grade": 0.86}, {"course": "database systems", "grade": 0.85}, {"course": "business analysis", "grade": 0.84}, {"course": "python programming", "grade": 0.85}], "certifications": [{"skill": "Applications Development", "score": 0.85}, {"skill": "Applications Integration", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Business Needs Analysis", "score": 0.85}, {"skill": "Configuration Tracking", "score": 0.85}], "projects": ["Sales Trend Analysis Report"], "extracurriculars": [], "gaps": ["Cyber and Data Breach Incident Management", "Data Ethics", "Data Visualization and Storytelling", "Design Thinking Practice"], "status": "TRAINING"},
    {"id": "T008", "name": "Marcus Valerius", "role": "Data Engineer", "target_bu": "BPI", "readiness_score": 0.33, "academic_records": [{"course": "database systems", "grade": 0.9}, {"course": "data engineering & pipelines", "grade": 0.9}, {"course": "python programming", "grade": 0.9}, {"course": "cloud computing", "grade": 0.88}, {"course": "software development", "grade": 0.86}, {"course": "software testing", "grade": 0.85}, {"course": "data visualization", "grade": 0.84}, {"course": "business needs analysis", "grade": 0.84}], "certifications": [{"skill": "Agile Software Development", "score": 0.85}, {"skill": "Applications Development", "score": 0.85}, {"skill": "Applications Integration", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}], "projects": [], "extracurriculars": [], "gaps": ["Agile Software Development", "Artificial Intelligence Ethics and Governance", "Business Needs Analysis", "Change Management"], "status": "TRAINING"},
    {"id": "T009", "name": "Katrina Alcantara", "role": "Machine Learning Engineer", "target_bu": "Ayala Land", "readiness_score": 0.32, "academic_records": [{"course": "machine learning", "grade": 0.9}, {"course": "python programming", "grade": 0.88}, {"course": "statistics", "grade": 0.86}, {"course": "data engineering", "grade": 0.85}, {"course": "cloud computing", "grade": 0.84}], "certifications": [{"skill": "Agile Software Development", "score": 0.85}, {"skill": "Applications Development", "score": 0.85}, {"skill": "Applications Integration", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Business Needs Analysis", "score": 0.85}], "projects": [], "extracurriculars": [], "gaps": ["Agile Software Development", "Artificial Intelligence Ethics and Governance", "Business Needs Analysis", "Change Management"], "status": "TRAINING"},
    {"id": "T010", "name": "Juan Dela Cruz", "role": "Data Scientist", "target_bu": "Globe", "readiness_score": 0.68, "academic_records": [{"course": "machine learning", "grade": 0.9}, {"course": "statistics", "grade": 0.9}, {"course": "data analytics", "grade": 0.88}, {"course": "python programming", "grade": 0.88}, {"course": "data visualization", "grade": 0.85}, {"course": "research methods", "grade": 0.84}, {"course": "database systems", "grade": 0.84}], "certifications": [{"skill": "Python", "score": 0.9}, {"skill": "Spark", "score": 0.88}, {"skill": "Agile Software Development", "score": 0.85}, {"skill": "Applications Development", "score": 0.85}, {"skill": "Applications Integration", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Business Needs Analysis", "score": 0.85}, {"skill": "Change Management", "score": 0.85}, {"skill": "Cloud Computing", "score": 0.85}, {"skill": "Computational Modeling", "score": 0.85}, {"skill": "Computer Vision Technology", "score": 0.85}, {"skill": "Configuration Tracking", "score": 0.85}, {"skill": "Continuous Integration and Continuous", "score": 0.85}, {"skill": "Cyber and Data Breach Incident Management", "score": 0.85}, {"skill": "Data Analytics", "score": 0.85}, {"skill": "Data Engineering", "score": 0.85}, {"skill": "Data Ethics", "score": 0.85}, {"skill": "Data Visualization and Storytelling", "score": 0.85}, {"skill": "Design Thinking Practice", "score": 0.85}, {"skill": "Emerging Technology Synthesis", "score": 0.85}, {"skill": "Intelligent Reasoning", "score": 0.85}, {"skill": "Learning and Development", "score": 0.85}, {"skill": "Manpower Planning", "score": 0.85}, {"skill": "Pattern Recognition Systems", "score": 0.85}, {"skill": "People and Performance Management", "score": 0.85}, {"skill": "Problem Management", "score": 0.85}, {"skill": "Project Management", "score": 0.85}, {"skill": "Research", "score": 0.85}, {"skill": "Security Architecture", "score": 0.85}, {"skill": "Self-Learning Systems", "score": 0.85}, {"skill": "Software Configuration", "score": 0.85}, {"skill": "Software Design", "score": 0.85}, {"skill": "Software Testing", "score": 0.85}, {"skill": "Stakeholder Management", "score": 0.85}, {"skill": "System Integration", "score": 0.85}, {"skill": "Systems Thinking", "score": 0.85}], "projects": ["Customer Churn Prediction Model"], "extracurriculars": ["Hackathon Winner 2024"], "gaps": ["Agile Software Development", "Applications Integration", "Artificial Intelligence Ethics and Governance", "Business Needs Analysis"], "status": "REDEPLOYED"},
    {"id": "T011", "name": "Gerard Cruz", "role": "Associate Data Engineer", "target_bu": "Globe", "readiness_score": 0.83, "academic_records": [{"course": "database systems", "grade": 0.9}, {"course": "data engineering & pipelines", "grade": 0.9}, {"course": "python programming", "grade": 0.9}, {"course": "cloud computing", "grade": 0.88}, {"course": "software development", "grade": 0.86}, {"course": "software testing", "grade": 0.85}, {"course": "data visualization", "grade": 0.84}, {"course": "business needs analysis", "grade": 0.84}], "certifications": [{"skill": "Python", "score": 0.88}, {"skill": "Spark", "score": 0.85}, {"skill": "Applications Development", "score": 0.85}, {"skill": "Applications Integration", "score": 0.85}, {"skill": "Artificial Intelligence Ethics and Governance", "score": 0.85}, {"skill": "Business Needs Analysis", "score": 0.85}, {"skill": "Cloud Computing", "score": 0.85}, {"skill": "Configuration Tracking", "score": 0.85}, {"skill": "Continuous Integration and Continuous", "score": 0.85}, {"skill": "Cyber and Data Breach Incident Management", "score": 0.85}, {"skill": "Data Design", "score": 0.85}, {"skill": "Data Engineering", "score": 0.85}, {"skill": "Data Ethics", "score": 0.85}, {"skill": "Data Migration", "score": 0.85}, {"skill": "Data Visualization and Storytelling", "score": 0.85}, {"skill": "Database Administration", "score": 0.85}, {"skill": "Design Thinking Practice", "score": 0.85}, {"skill": "Software Configuration", "score": 0.85}, {"skill": "Software Testing", "score": 0.85}, {"skill": "Stakeholder Management", "score": 0.85}], "projects": ["IoT Sensor Data Aggregation Framework"], "extracurriculars": ["Hackathon Winner 2024", "Mapua Tech Innovators"], "gaps": ["Continuous Integration and Continuous", "Data Design", "Data Migration", "Design Thinking Practice"], "status": "DEPLOYMENT_READY"}
]

seed_bu_demand = [
    # Open requisitions are now real PSF catalog roles so every job surface
    # (requisitions + registration dropdown + candidate roles) is consistent.
    {
        "bu_name": "Globe",
        "role": "Data Engineer",
        "vacancies": 3,
        "filled": 1,
        "skills": ["Data Engineering", "Applications Development", "Cloud Computing"]
    },
    {
        "bu_name": "BPI",
        "role": "Data Analyst",
        "vacancies": 2,
        "filled": 1,
        "skills": ["Data Analytics", "Data Visualization and Storytelling", "Business Needs Analysis"]
    },
    {
        "bu_name": "Ayala Land",
        "role": "Data Scientist",
        "vacancies": 4,
        "filled": 2,
        "skills": ["Computational Modeling", "Self-Learning Systems", "Data Analytics"]
    }
]

# Lifespan context manager for database initialization
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Establish tables if they do not exist
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    # Seed tables if they are empty
    async with AsyncSessionLocal() as session:
        result_t = await session.execute(select(TalentRoster))
        talents = result_t.scalars().all()
        if not talents:
            for t in seed_talents:
                db_t = TalentRoster(
                    id=t["id"],
                    name=t["name"],
                    role=t["role"],
                    target_bu=t["target_bu"],
                    readiness_score=t["readiness_score"],
                    status=t["status"],
                    academic_records=t["academic_records"],
                    certifications=t["certifications"],
                    projects=t.get("projects", []),
                    extracurriculars=t.get("extracurriculars", []),
                    gaps=t.get("gaps", [])
                )
                # Insert fast; the passport is computed by the background task
                # AFTER the server is up, so startup doesn't block on the AI.
                session.add(db_t)
            await session.commit()
            
        result_bu = await session.execute(select(BUDemand))
        bus = result_bu.scalars().all()
        if not bus:
            for bu in seed_bu_demand:
                db_bu = BUDemand(
                    bu_name=bu["bu_name"],
                    role=bu["role"],
                    vacancies=bu["vacancies"],
                    filled=bu["filled"],
                    skills=bu["skills"]
                )
                session.add(db_bu)
            await session.commit()
            
        # Load database-persisted pathway overrides into memory
        result_t_overrides = await session.execute(select(TalentRoster))
        all_talents = result_t_overrides.scalars().all()
        for t in all_talents:
            if t.pathway_overrides:
                db_pathway_overrides[t.id] = t.pathway_overrides
            
            # Programmatically registration-index candidate into vector service memory layer
            candidate_dict = {
                "id": t.id,
                "name": t.name,
                "role": t.role,
                "target_bu": t.target_bu,
                "readiness_score": t.readiness_score,
                "status": t.status,
                "academic_records": t.academic_records,
                "certifications": t.certifications,
                "projects": getattr(t, "projects", None) or [],
                "extracurriculars": getattr(t, "extracurriculars", None) or [],
                "gaps": getattr(t, "gaps", None) or []
            }
            vector_engine.register_candidate_vector(candidate_dict)
    
    # Server is ready to accept requests now. Compute passports in the
    # background so the UI can show a "processing" state via /api/v1/status.
    app.state.compute_task = asyncio.create_task(_background_compute())
    yield
    # Shutdown: stop the background task if it's still running.
    _task = getattr(app.state, "compute_task", None)
    if _task and not _task.done():
        _task.cancel()

app = FastAPI(
    title="AXIS Talent Intelligence API",
    description="Academic eXcellence & Industry Synergy Orchestration Server",
    version="1.2.0",
    lifespan=lifespan
)

# Enable CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_headers=["*"],
    allow_methods=["*"]
)

# Instantiate AI Agents
ontology_agent = OntologyAgent()
diagnostic_agent = DiagnosticAgent(ontology_agent=ontology_agent)

# --- PSF matchmaker (same-company, top-3 qualitative matching) ---
try:
    from agents.psf_matchmaker import PSFMatchmaker
except ImportError:
    from .agents.psf_matchmaker import PSFMatchmaker
psf_matchmaker = PSFMatchmaker()
routing_agent = RoutingAgent()
matchmaker = PredictiveMatchmaker(routing_agent=routing_agent)
live_orchestrator = LiveAgentOrchestrator()

db_lock = asyncio.Lock()

# --- iPeople Academic Domain ---
db_ipeople = {
    "metrics": {
        "courses_tracked": 8,
        "avg_coverage": 50.0,
        "rising_demand": 6,
        "needs_realignment": 4
    },
    "matrix": [
        {"track": "BS CS", "Globe": 85, "BPI": 70, "Ayala Land": 60, "AC Energy": 40, "Ayala Health": 30},
        {"track": "BS DS", "Globe": 90, "BPI": 80, "Ayala Land": 50, "AC Energy": 30, "Ayala Health": 40},
        {"track": "BS Business", "Globe": 50, "BPI": 85, "Ayala Land": 80, "AC Energy": 40, "Ayala Health": 50},
        {"track": "BS EE", "Globe": 40, "BPI": 50, "Ayala Land": 65, "AC Energy": 85, "Ayala Health": 30},
        {"track": "BFA", "Globe": 60, "BPI": 30, "Ayala Land": 75, "AC Energy": 30, "Ayala Health": 35},
        {"track": "Nursing", "Globe": 20, "BPI": 30, "Ayala Land": 40, "AC Energy": 20, "Ayala Health": 90}
    ],
    "urgent_gaps": [
        {
            "id": "GAP001",
            "course": "PHIL104 - Ethics",
            "coverage": 35,
            "bu_target": "BPI",
            "skills_missing": "Ethical Data Modeling, Governance",
            "status": "Needs Realignment",
            "track": "BS CS"
        },
        {
            "id": "GAP002",
            "course": "HSC101 - Health Systems",
            "coverage": 40,
            "bu_target": "Ayala Health",
            "skills_missing": "Clinical Workflow Automation",
            "status": "Needs Realignment",
            "track": "Nursing"
        },
        {
            "id": "GAP003",
            "course": "EE201 - Circuits",
            "coverage": 45,
            "bu_target": "AC Energy",
            "skills_missing": "Smart Grid Load Management",
            "status": "Needs Realignment",
            "track": "BS EE"
        },
        {
            "id": "GAP004",
            "course": "CS302 - Cloud Basics",
            "coverage": 50,
            "bu_target": "Globe",
            "skills_missing": "Serverless Deployment, AWS Architecture",
            "status": "Needs Realignment",
            "track": "BS CS"
        }
    ],
    "proposals": []
}

# --- In-Memory Pathway Overrides Datastore ---
db_pathway_overrides: Dict[str, List[Dict[str, Any]]] = {}

# --- Request Validation Schemas ---

class MatchmakingRequest(BaseModel):
    filters: Optional[Dict[str, Any]] = None

class ProposalRequest(BaseModel):
    gap_id: str

class AcademicRecord(BaseModel):
    course: str
    grade: float

class Certification(BaseModel):
    skill: str
    score: float = 0.0
    kind: str = "skill"

class AddTalentRequest(BaseModel):
    name: str
    role: str
    target_bu: str
    academic_records: List[AcademicRecord]
    certifications: Optional[List[Certification]] = []
    projects: Optional[List[str]] = []
    extracurriculars: Optional[List[str]] = []

class OverridePathwayRequest(BaseModel):
    module_id: str
    action: str
    notes: Optional[str] = None
    # Day-level scoping for the L&D Gantt. When set, only THESE competencies of
    # the module are credited/withdrawn instead of the whole week. They are
    # validated against the module's own competency list below, so a caller
    # cannot credit something the pathway never assigned.
    competencies: Optional[List[str]] = None

class AddRequisitionRequest(BaseModel):
    bu_name: str
    role: str
    required_skills: List[str]
    vacancies: Optional[int] = 1

class RemediateDriftRequest(BaseModel):
    bu: str

class JobIngestItem(BaseModel):
    bu_name: str
    role: str
    essential_skills: List[str]
    active_vacancies: int

# --- Helper function to apply pathway overrides ---
def apply_pathway_overrides(talent_id: str, pathway: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    overrides = db_pathway_overrides.get(talent_id, [])
    for o in overrides:
        module_id = o.get("module_id")
        action = o.get("action")
        notes = o.get("notes")
        week_num = None
        
        # Parse week identifier
        if isinstance(module_id, int):
            week_num = module_id
        elif isinstance(module_id, str):
            if module_id.isdigit():
                week_num = int(module_id)
            elif "week" in module_id.lower():
                try:
                    week_num = int(module_id.lower().replace("week", "").strip())
                except ValueError:
                    pass
        
        for week in pathway:
            if (week_num and week["week"] == week_num) or (isinstance(module_id, str) and module_id.lower() in week["topic"].lower()):
                if action == "BYPASS":
                    week["status"] = "Bypassed"
                    week["notes"] = notes if notes else "Mastered via L&D Administrator manual override."
                elif action == "ADD":
                    week["status"] = "Active"
                    week["notes"] = notes if notes else "Re-activated to pathway by L&D Administrator."
    return pathway

# --- Passport cache helpers ---
def _candidate_dict(t_db) -> Dict[str, Any]:
    """Builds the plain candidate dict the agents expect from a DB row."""
    # Inject dynamically bypassed modules as acquired skills (certifications)
    certs = list(t_db.certifications) if t_db.certifications else []
    if t_db.pathway_overrides:
        for override in t_db.pathway_overrides:
            if override.get("action") == "BYPASS":
                module_id = override.get("module_id", "")
                if isinstance(module_id, str) and not module_id.lower().startswith("week") and not module_id.isdigit():
                    # If the module ID is a skill name, credit it.
                    certs.append({"skill": module_id, "score": 1.0})

    return {
        "id": t_db.id,
        "name": t_db.name,
        "role": t_db.role,
        "target_bu": t_db.target_bu,
        "readiness_score": t_db.readiness_score,
        "status": t_db.status,
        "academic_records": t_db.academic_records,
        "certifications": certs,
        "projects": t_db.projects or [],
        "extracurriculars": t_db.extracurriculars or [],
        "gaps": t_db.gaps or []
    }

def _rev() -> int:
    """A monotonic revision stamp (nanosecond clock). Used to decide whether the
    cached matchmaking is still in sync with the cached passport."""
    return time.time_ns()

def compute_passport_bundle(candidate: Dict[str, Any],
                            existing_plan: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Runs the (AI or offline) agent pipeline ONCE and returns the cacheable bundle.
    Call this on WRITES only (seed / add / reassess / reset), never on reads.

    The bundle carries TWO independently-refreshable artifacts, each with its own
    revision stamp:
      * passport + pathway  -> refreshed by the View modal's "Re-run" (passport-only)
      * match               -> refreshed by the name view's "Re-run Matchmaking"
    Every fresh passport gets a new `passport_rev`; the match (filled lazily) is
    stamped with `match_rev`. When `match_rev != passport_rev` the matchmaking is
    STALE (the passport moved underneath it) and the name view prompts a re-run.
    """
    passport = diagnostic_agent.generate_skill_passport(candidate)
    # `existing_plan` keeps the 4 weeks pinned to the same competencies across
    # recomputes so "Week 1" always means the same thing to the override modal.
    pathway = routing_agent.generate_4week_pathway(passport, existing_plan=existing_plan)
    return {
        "passport": passport,
        "pathway": pathway,
        # The stable week->competency plan, carried forward on every recompute.
        # Grouped plan: each week's competency bundle joined with "||" so the
        # week->competencies mapping survives recomputes and stays stable.
        "pathway_plan": ["||".join(w.get("competencies") or
                                   ([w["competency"]] if w.get("competency") else []))
                         for w in pathway],
        "passport_rev": _rev(),
    }

def _fill_match(bundle: Dict[str, Any], candidate: Dict[str, Any]) -> Dict[str, Any]:
    """Compute the vector match ONCE and stamp it in-sync with the current passport.
    Mutates and returns the bundle. Used for the lazy first-time fill AND the
    name view's explicit 'Re-run Matchmaking'."""
    bundle["match"] = _compute_match(candidate)
    bundle["match_rev"] = bundle.get("passport_rev")
    return bundle

def _match_stale(bundle: Dict[str, Any]) -> bool:
    """True when a match exists but was computed against an older passport, i.e.
    the passport was re-run afterwards. Absent match is NOT 'stale' (it just needs
    a first-time fill)."""
    return bool(bundle.get("match")) and bundle.get("match_rev") != bundle.get("passport_rev")

def _compute_match(candidate: Dict[str, Any]) -> Dict[str, Any]:
    """
    Runs the predictive matchmaker ONCE for a candidate and returns a plain dict.

    This is the ONLY LLM-billed part of the diagnostic modal (the matchmaker
    fires ~2 provider calls internally: the sprint pathway + the eligibility/
    readiness justification). It is isolated here so every call site caches the
    exact same shape, and so a provider failure degrades to a safe fallback
    instead of blanking the modal. Kept OUT of compute_passport_bundle on
    purpose: the match is filled lazily on first View, not eagerly at
    seed/add time (see diagnostic_view), so a candidate nobody opens never
    costs a match call.
    """
    try:
        return matchmaker.match_talent_to_bus(candidate)
    except Exception as e:
        return {"match_confidence": 0.0,
                "agent_justification": f"Matchmaking unavailable: {str(e)[:120]}",
                "llm_used": False}

def llm_providers_available() -> bool:
    """Is any LLM provider configured AND out of cooldown right now? Local check,
    no network call. Same dual-import dance as the other llm_chain call sites."""
    try:
        from agents.llm_chain import providers_available
    except ImportError:
        from .agents.llm_chain import providers_available
    return providers_available()

def _match_degraded(bundle: Dict[str, Any]) -> bool:
    """
    True when the cached match's prose came from the OFFLINE engine because every
    provider was down or in cooldown at the time.

    This is the bug this predicate exists to kill: a degraded justification used
    to be cached exactly like a real one, so a single 429 during seeding froze
    the offline text into the DB permanently. Every later open hit the cache,
    never re-called the LLM, and the candidate read as AI-less forever even
    after the providers recovered.

    Matches written before this flag existed have no `llm_used` key. Treat those
    as fine (default True) -- re-billing the whole roster on upgrade would be a
    worse surprise than leaving old rows alone; the name view's "Re-run
    Matchmaking" refreshes them on demand.
    """
    match = bundle.get("match")
    return bool(match) and not match.get("llm_used", True)

def _should_retry_match(bundle: Dict[str, Any]) -> bool:
    """
    Retry a degraded match only when a provider is actually live again.

    Without the availability check this would re-attempt on every single page
    open while the outage lasts, adding the full provider timeout to each view
    just to land on the same offline text.
    """
    if not _match_degraded(bundle):
        return False
    try:
        return llm_providers_available()
    except Exception:
        return False

async def ensure_passport(session, t_db) -> Dict[str, Any]:
    """
    Returns the cached bundle for a candidate. If it's missing (e.g. a row that
    existed before this feature was added), it computes it once and stores it,
    so the next read is instant. This is the only place a read may compute.
    Runs the (blocking) compute in a thread so it never freezes the event loop.
    """
    if t_db.passport_json:
        return t_db.passport_json
    bundle = await asyncio.to_thread(compute_passport_bundle, _candidate_dict(t_db))
    t_db.passport_json = bundle
    await session.commit()
    return bundle

# --- First-run initialization status (for the UI "processing" screen) ---
INIT_STATUS: Dict[str, Any] = {"ready": False, "phase": "starting", "done": 0, "total": 0}

async def _background_compute():
    """
    Fills passport_json for any candidate that doesn't have it yet, updating
    INIT_STATUS so the frontend can show progress. Runs after the server is up.
    Each candidate's compute runs in a thread, so the loop stays responsive and
    /api/v1/status keeps answering while this works.
    """
    try:
        async with AsyncSessionLocal() as session:
            rows = (await session.execute(select(TalentRoster))).scalars().all()
            pending = [r for r in rows if not r.passport_json]
            INIT_STATUS["total"] = len(rows)
            INIT_STATUS["done"] = len(rows) - len(pending)
            INIT_STATUS["phase"] = "processing" if pending else "ready"
            for r in pending:
                bundle = await asyncio.to_thread(compute_passport_bundle, _candidate_dict(r))
                r.passport_json = bundle
                await session.commit()
                INIT_STATUS["done"] += 1
        INIT_STATUS["ready"] = True
        INIT_STATUS["phase"] = "ready"
    except asyncio.CancelledError:
        raise
    except Exception as e:
        # Never leave the UI blocked; report ready with an error note.
        INIT_STATUS["ready"] = True
        INIT_STATUS["phase"] = "error"
        INIT_STATUS["error"] = str(e)[:200]

# --- Initialization status endpoint ---
@app.get("/api/v1/status")
async def get_init_status():
    """
    Reports first-run/background processing progress so the UI can show a
    'processing candidates (x/total)' screen and hold off loading until ready.
    """
    return INIT_STATUS

@app.get("/api/v1/system/status")
async def get_system_status():
    import os
    try:
        from agents.llm_chain import _valid, _breaker_open, HAS_OPENAI_SDK
    except ImportError:
        from .agents.llm_chain import _valid, _breaker_open, HAS_OPENAI_SDK

    # AXIS routes all agent traffic through OpenRouter. One provider, three
    # states: unconfigured (no usable key/SDK), offline (key is fine but the
    # circuit breaker is open after a recent failure), online.
    openrouter_key = os.getenv("OPENROUTER_API_KEY", "")
    if not (HAS_OPENAI_SDK and _valid(openrouter_key)):
        openrouter_status = "unconfigured"
    elif _breaker_open("OpenRouter"):
        openrouter_status = "offline"
    else:
        openrouter_status = "online"

    return {
        "status": "online",
        "backend": "online",
        "model": os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
        "providers": {
            "OpenRouter": openrouter_status
        }
    }

# --- Talent Domain Endpoints ---

@app.get("/api/v1/talent/profile")
async def get_talent_profile():
    """
    Returns the target student Gerard Cruz's profile details:
    Passport, 4-Week horizontal Kanban learning pathway, radar chart indices, and recent activities.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == "T011"))
        gerard_db = result.scalar_one_or_none()
        
    if not gerard_db:
        raise HTTPException(status_code=404, detail="Gerard Cruz profile not found in datastore")
        
    gerard = {
        "id": gerard_db.id,
        "name": gerard_db.name,
        "role": gerard_db.role,
        "target_bu": gerard_db.target_bu,
        "readiness_score": gerard_db.readiness_score,
        "status": gerard_db.status,
        "academic_records": gerard_db.academic_records,
        "certifications": gerard_db.certifications,
        "gaps": gerard_db.gaps or []
    }
        
    passport = diagnostic_agent.generate_skill_passport(gerard)
    pathway = routing_agent.generate_4week_pathway(passport)
    pathway = apply_pathway_overrides("T011", pathway)
    
    # Custom Recent Activity Feed
    recent_activities = [
        {"timestamp": "Today, 18:32:05", "type": "Routing", "message": "New module routed: AWS Cloud Streaming Architectures added to Week 4 learning path."},
        {"timestamp": "Today, 18:32:00", "type": "Routing", "message": "Routing Agent executed: Bypassed Week 1 Python Core module based on verified competencies."},
        {"timestamp": "Yesterday, 14:15:30", "type": "Assessment", "message": "Adaptive assessment completed: Python Core programming certified at 3.8/4.0."}
    ]
    
    # Radar chart vectors: Proficiency vs Requirements
    radar_data = {
        "labels": ["Python", "Spark", "Data Pipelines", "AWS Cloud", "Databases", "Agile Core"],
        "current": [3.8, 3.2, 3.5, 1.2, 3.0, 2.5],
        "required": [3.0, 3.0, 3.0, 3.0, 2.5, 2.5]
    }
    
    return {
        "profile": {
            "name": "Gerard Cruz",
            "program": "BS Computer Science, Senior",
            "target_role": "Data Engineer",
            "target_bu": "Globe",
            "readiness_score": gerard["readiness_score"]
        },
        "passport": passport,
        "pathway": pathway,
        "radar": radar_data,
        "recent_activities": recent_activities
    }

# --- L&D Corporate Domain Endpoints ---

@app.get("/api/v1/ld/metrics")
async def get_metrics():
    """
    Returns pipeline aggregate metrics:
    - Deployment Ready Count
    - In Training Count
    - Redeployed Count
    - Avg Sprint Days
    - Full breakdown of stages
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster))
        talents = result.scalars().all()
        
    ready_count = sum(1 for t in talents if t.status == "DEPLOYMENT_READY" and t.id != "T011")
    training_count = sum(1 for t in talents if t.status == "TRAINING")
    redeployed_count = sum(1 for t in talents if t.status == "REDEPLOYED")
    
    return {
        "deployment_ready": ready_count,
        "in_training": training_count,
        "redeployed": redeployed_count,
        "avg_sprint_days": 21,
        # Three states, because three is what the workflow actually supports:
        # TRAINING (default + demotion target), DEPLOYMENT_READY (auto-promoted
        # at >=80% readiness with <=1 gap), REDEPLOYED (manual, via Deploy).
        "funnel": {
            "Training": training_count,
            "Deployment Ready": ready_count,
            "Redeployed": redeployed_count
        }
    }

@app.get("/api/v1/ld/talents")
async def get_talents(status: Optional[str] = "DEPLOYMENT_READY"):
    """
    Returns structured list of talents filtered by status.
    By default, returns candidates who are DEPLOYMENT_READY (excluding Gerard Cruz T011 to keep list neat).
    """
    async with AsyncSessionLocal() as session:
        if status:
            result = await session.execute(select(TalentRoster).filter(TalentRoster.status == status))
        else:
            result = await session.execute(select(TalentRoster))
        talents = result.scalars().all()

        filtered_passports = []
        for t_db in talents:
            if t_db.id == "T011":
                continue
            # Read the cached passport (computed on write); no AI call here.
            bundle = await ensure_passport(session, t_db)
            filtered_passports.append(bundle["passport"])
    return filtered_passports

@app.get("/api/v1/ld/bus")
async def get_bu_demand():
    """
    Returns business unit demand profiles and placement details.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(BUDemand))
        bus = result.scalars().all()
    return [
        {
            "bu_name": b.bu_name,
            "role": b.role,
            "vacancies": b.vacancies,
            "filled": b.filled,
            "skills": b.skills
        }
        for b in bus
    ]

@app.get("/api/v1/psf/roles")
async def get_psf_roles():
    """
    Returns the full PSF-AAI job-role catalog (the ~31 canonical roles) so the
    candidate-registration dropdown can offer real jobs from the app database
    instead of a hardcoded shortlist. Each entry carries its career track and the
    number of functional competencies the role requires.
    """
    from agents.psf_repository import get_repository
    repo = get_repository()
    roles = []
    for name, meta in repo.roles.items():
        roles.append({
            "role": name,
            "career_path": meta.get("career_path", ""),
            "required_competencies": len(meta.get("functional_required", {}) or {}),
        })
    # Stable alphabetical order for a predictable dropdown.
    roles.sort(key=lambda r: r["role"])
    return {"count": len(roles), "roles": roles}

@app.get("/api/v1/ld/matchmake")
@app.post("/api/v1/ld/matchmake")
async def run_matchmaking(req: Optional[MatchmakingRequest] = None, talent_ids: Optional[str] = None):
    """
    FULL RE-EVALUATION of the roster, streamed as Server-Sent Events.

    For EVERY candidate (or only `?talent_ids=T001,T004` when supplied) this:
      1. re-runs the Ontology + Diagnostic agents  -> fresh skill matrix, gaps,
         readiness score and status,
      2. regenerates the upskilling pathway (keeping the stable week ->
         competency grouping so Done/Active cards do not shuffle),
      3. re-runs matchmaking and stamps it in sync with the new passport,
      4. PERSISTS all of it to the database and re-registers the candidate in
         the vector engine.

    Previously this endpoint only streamed agent narration and committed
    nothing, so results disappeared as soon as the tab was closed, and it
    silently skipped anyone who was not already DEPLOYMENT_READY. Everyone is
    processed now, regardless of status.

    Progress tokens use the shape the dashboard expects:
        {"step": "...", "status": "...", "message": "..."}
    """
    selected_ids = None
    if talent_ids:
        selected_ids = [tid.strip() for tid in talent_ids.split(",") if tid.strip()]
    elif req and req.filters and "talent_ids" in req.filters:
        selected_ids = req.filters["talent_ids"]

    async def trace_generator():
        def _tok(step: str, message: str, status: str = "RUNNING") -> str:
            return f"data: {json.dumps({'step': step, 'status': status, 'message': message})}\n\n"

        # Pull the id list first; each candidate then gets its own short session
        # so a long recompute never holds a transaction open.
        async with AsyncSessionLocal() as session:
            if selected_ids is not None:
                result = await session.execute(
                    select(TalentRoster).filter(TalentRoster.id.in_(selected_ids)))
            else:
                result = await session.execute(select(TalentRoster))
            ids = [t.id for t in result.scalars().all()]

        total = len(ids)
        yield _tok("SYSTEM", f"Starting full re-evaluation of {total} candidate(s).")

        processed, failed = 0, 0
        for idx, tid in enumerate(ids, start=1):
            try:
                async with AsyncSessionLocal() as session:
                    row = await session.execute(
                        select(TalentRoster).filter(TalentRoster.id == tid))
                    t_db = row.scalar_one_or_none()
                    if not t_db:
                        continue

                    name = t_db.name
                    candidate = _candidate_dict(t_db)
                    prior_plan = (t_db.passport_json or {}).get("pathway_plan")

                    yield _tok("ONTOLOGY",
                               f"[{idx}/{total}] {name}: mapping academic records to PSF competencies.")

                    # 1 + 2: diagnostic + routing (kept off the event loop).
                    bundle = await asyncio.to_thread(
                        compute_passport_bundle, candidate, prior_plan)

                    passport = bundle.get("passport", {})
                    score = passport.get("readiness_score", 0.0)
                    gaps = passport.get("gaps", []) or []
                    yield _tok("DIAGNOSTIC",
                               f"[{idx}/{total}] {name}: readiness {round(score * 100)}% "
                               f"({len(gaps)} gap(s)).")
                    yield _tok("ROUTING",
                               f"[{idx}/{total}] {name}: upskilling pathway regenerated.")

                    # 3: matchmaking, stamped in sync with the new passport.
                    await asyncio.to_thread(_fill_match, bundle, candidate)
                    match = bundle.get("match", {}) or {}

                    # 4: persist everything.
                    t_db.passport_json = bundle
                    t_db.readiness_score = passport.get("readiness_score", t_db.readiness_score)
                    t_db.gaps = gaps
                    t_db.status = passport.get("status", t_db.status)
                    session.add(t_db)
                    await session.commit()

                    vec_payload = {
                        "id": t_db.id, "name": t_db.name, "role": t_db.role,
                        "target_bu": t_db.target_bu,
                        "readiness_score": t_db.readiness_score,
                        "status": t_db.status,
                        "academic_records": list(t_db.academic_records or []),
                        "certifications": list(t_db.certifications or []),
                        "gaps": gaps,
                    }

                try:
                    vector_engine.register_candidate_vector(vec_payload)
                except Exception as ve:
                    print(f"[MATCHMAKE] vector registration skipped for {tid}: {ve}")

                processed += 1
                yield _tok("MATCHMAKER",
                           f"[{idx}/{total}] {name}: best fit "
                           f"{match.get('matched_role', 'n/a')} @ "
                           f"{match.get('matched_bu', 'n/a')} "
                           f"({round(float(match.get('match_confidence', 0)) * 100)}%). Saved.")
            except Exception as e:
                failed += 1
                yield _tok("SYSTEM", f"[{idx}/{total}] {tid}: failed - {e}", status="ERROR")

        yield _tok(
            "SYSTEM",
            f"COMPLETE: re-evaluated and saved {processed} of {total} candidate(s)"
            + (f", {failed} failed" if failed else "")
            + ". Results are persisted.",
            status="COMPLETE",
        )

    return StreamingResponse(trace_generator(), media_type="text/event-stream")

def _slot_info(d: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """HR-friendly slot status for a requisition row (or None when no req exists).
    `open` = remaining vacancies, `total` = open + filled."""
    if not d:
        return {"has_req": False, "open": 0, "total": 0, "full": False,
                "tone": "none", "label": "No active requisition"}
    open_ = int(d.get("vacancies", 0))
    total = open_ + int(d.get("filled", 0))
    if open_ <= 0:
        return {"has_req": True, "open": 0, "total": total, "full": True,
                "tone": "full", "label": "Fully staffed"}
    return {"has_req": True, "open": open_, "total": total, "full": False, "tone": "open",
            "label": f"{open_} opening" + ("s" if open_ != 1 else "") + (f" of {total}" if total else "")}

@app.get("/api/v1/ld/talents/{talent_id}/company_matches")
async def company_matches(talent_id: str, top_n: int = 3):
    """Rank open roles for the candidate and attach live requisition availability.

    Powers the "Top Best-Fit Roles" popup. Uses the CACHED passport (compute-once)
    rather than re-running the AI on every open. Enriches the result with:
      * per-role slot availability (from the live `bu_demand` requisitions),
      * the declared role's slot status (for the header chip), and
      * a single "+1" recommended opening — the best-fit role that actually has an
        open slot, home-BU first, with a cross-BU fallback note when needed.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(TalentRoster).filter(TalentRoster.id == talent_id)
        )
        t_db = result.scalar_one_or_none()
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent ID not found")
        candidate = _candidate_dict(t_db)

        # Cached passport (fill once if missing) — no AI on repeat opens.
        if t_db.passport_json and t_db.passport_json.get("passport"):
            passport = dict(t_db.passport_json["passport"])
        else:
            bundle = await asyncio.to_thread(compute_passport_bundle, candidate)
            t_db.passport_json = bundle
            t_db.readiness_score = bundle["passport"].get("readiness_score", t_db.readiness_score)
            t_db.gaps = bundle["passport"].get("gaps", t_db.gaps)
            t_db.status = bundle["passport"].get("status", t_db.status)
            await session.commit()
            passport = dict(bundle["passport"])

        # Live requisitions (open + filled) across all BUs.
        bus = (await session.execute(select(BUDemand))).scalars().all()
        demand = [{"bu": b.bu_name, "role": b.role,
                   "vacancies": int(b.vacancies), "filled": int(b.filled)} for b in bus]

        home_bu = t_db.target_bu
        # Make sure the matcher has the identity fields it reads.
        passport.setdefault("id", t_db.id)
        passport.setdefault("name", t_db.name)
        passport.setdefault("role", t_db.role)
        passport.setdefault("target_bu", t_db.target_bu)
        talent_status = t_db.status

    slot_map = {(d["bu"], d["role"]): d for d in demand}

    data = psf_matchmaker.company_role_matches(passport, top_n=top_n, min_fit=0.5)

    # Tag each same-company match card with its live slot availability.
    for m in data.get("matches", []):
        m["slots"] = _slot_info(slot_map.get((home_bu, m.get("role"))))
    if data.get("declared_fit"):
        data["declared_fit"]["slots"] = _slot_info(slot_map.get((home_bu, data["declared_fit"].get("role"))))
    # Declared role's slot status for the header chip.
    data["declared_slots"] = _slot_info(slot_map.get((home_bu, data.get("declared_role"))))

    # The "+1": best open placement (home-BU first, cross-BU fallback + note).
    open_reqs = [d for d in demand if d["vacancies"] > 0]
    rec = psf_matchmaker.rank_open_placements(passport, open_reqs, home_bu=home_bu)
    if rec:
        rec["slots"] = _slot_info(slot_map.get((rec["bu"], rec["role"])))
        if rec.get("redirected"):
            rec["note"] = (f"{home_bu} has no open slot for a matching role — "
                           f"redirected to {rec['bu']}, which is hiring.")
    data["recommended_opening"] = rec
    # The UI needs to know whether this candidate OCCUPIES a slot. Only a
    # REDEPLOYED candidate does, and only for them does "full" actually block a
    # move -- someone still training can target a fully-staffed role.
    data["talent_status"] = talent_status
    data["occupies_slot"] = (talent_status == "REDEPLOYED")
    return data



@app.get("/api/v1/ld/matchmake_stream/{talent_id}")
async def run_live_matchmake_stream(talent_id: str):
    """
    Stateful live-streaming agent simulation endpoint using LiveAgentOrchestrator.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        
    if not t_db:
        raise HTTPException(status_code=404, detail="Talent ID not found")
        
    talent_data = _candidate_dict(t_db)
    
    return StreamingResponse(live_orchestrator.run_orchestration(talent_data), media_type="text/event-stream")

@app.post("/api/v1/ld/deploy/{talent_id}")
async def deploy_talent(talent_id: str):
    """
    Transitions a candidate from DEPLOYMENT_READY to REDEPLOYED.
    Updates the business unit filled/vacancies counts.
    Returns agent execution traces for telemetry visualization.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        candidate = result.scalar_one_or_none()
        
        if not candidate:
            raise HTTPException(status_code=404, detail="Talent ID not found")
            
        if candidate.status != "DEPLOYMENT_READY":
            raise HTTPException(status_code=400, detail="Talent is not in DEPLOYMENT_READY state")
            
        candidate.status = "REDEPLOYED"
        name = candidate.name
        role = candidate.role
        bu = candidate.target_bu
        readiness = int(candidate.readiness_score * 100) if candidate.readiness_score <= 1.0 else int(candidate.readiness_score)
        gaps_str = ", ".join(candidate.gaps or [])
        
        # Interactive update to corporate demand vacancies in DB
        result_bu = await session.execute(
            select(BUDemand).filter(
                BUDemand.bu_name.ilike(bu),
                BUDemand.role.ilike(role)
            )
        )
        demand = result_bu.scalar_one_or_none()
        if demand:
            if demand.vacancies > 0:
                demand.vacancies -= 1
                demand.filled += 1
                session.add(demand)
                
        session.add(candidate)
        await session.commit()
        
    agent_traces = [
        f"ONTOLOGY_AGENT | VERIFIED: Re-evaluating skills taxonomy mapping for {name} to {bu} framework.",
        f"DIAGNOSTIC_AGENT | PROFILED: Candidate {name} has completed baseline assessments (Readiness: {readiness}%). Gap remaining: {gaps_str}.",
        f"ROUTING_AGENT | ROUTED: Custom learning sprints complete. Verified transition credentials.",
        f"PREDICTIVE_MATCHMAKER | DEPLOYED: Dispatched talent to active {role} role under {bu} business unit."
    ]
    
    return {
        "status": "success", 
        "message": f"{name} successfully redeployed.",
        "agent_traces": agent_traces
    }

@app.post("/api/v1/ld/talents/add")
async def add_talent(req: AddTalentRequest):
    """
    Accepts a new user profile payload and triggers the Agent chain.
    """
    async with AsyncSessionLocal() as session:
        # Determine new ID
        result = await session.execute(select(TalentRoster))
        talents = result.scalars().all()
        new_id = f"T{len(talents) + 1:03d}"

        # NOTE: a loop calling ontology_agent.map_course_to_skills() over every
        # academic record used to sit here, building a `mapped_skills` list that
        # was then NEVER READ. It cost one LLM round-trip per course on the
        # slowest path in the app. generate_skill_passport below does this
        # mapping properly (batched) from the same records.

        # Build candidate records
        new_candidate = {
            "id": new_id,
            "name": req.name,
            "role": req.role,
            "target_bu": req.target_bu,
            "academic_records": [{"course": r.course, "grade": r.grade} for r in req.academic_records],
            "certifications": [{"skill": c.skill, "score": c.score} for c in req.certifications] if req.certifications else [],
            # AddTalentRequest accepted these all along, but they were never
            # threaded through -- so CV-extracted projects/orgs were parsed,
            # posted, and then thrown away before scoring.
            "projects": req.projects or [],
            "extracurriculars": req.extracurriculars or [],
        }
        
        # Run diagnostic evaluation + routing ONCE, and cache the result.
        # Both are blocking, network-bound calls. They ran directly on the event
        # loop here -- the only call site in the file that did -- so registering a
        # candidate froze EVERY other request until it finished. asyncio.to_thread
        # puts them on a worker thread, matching ensure_passport / override_pathway.
        def _evaluate():
            p = diagnostic_agent.generate_skill_passport(new_candidate)
            return p, routing_agent.generate_4week_pathway(p)

        passport, pathway = await asyncio.to_thread(_evaluate)
        
        db_t = TalentRoster(
            id=new_id,
            name=req.name,
            role=req.role,
            target_bu=req.target_bu,
            readiness_score=passport["readiness_score"],
            status=passport["status"],
            academic_records=[{"course": r.course, "grade": r.grade} for r in req.academic_records],
            certifications=[{"skill": c.skill, "score": c.score, "kind": getattr(c, "kind", "skill")} for c in req.certifications] if req.certifications else [],
            projects=req.projects or [],
            extracurriculars=req.extracurriculars or [],
            gaps=passport["gaps"],
            # New candidate: passport is stamped; the match is filled lazily on the
            # first View/name open (compute-once, then cached until re-run).
            passport_json={"passport": passport, "pathway": pathway, "passport_rev": _rev()}
        )
        session.add(db_t)
        await session.commit()
        
        # Register in vector engine memory layer
        vector_engine.register_candidate_vector(new_candidate | {
            "readiness_score": passport["readiness_score"],
            "status": passport["status"],
            "gaps": passport["gaps"]
        })
        
    agent_traces = [
        f"ONTOLOGY_AGENT | MAPPED: Translating academic outcome data for {req.name} into corporate taxonomy indices.",
        f"DIAGNOSTIC_AGENT | PROFILED: Compiled Skill Passport for {req.name} with readiness score {int(passport['readiness_score']*100)}%. Gaps identified: {', '.join(passport['gaps']) if passport['gaps'] else 'None'}.",
        f"ROUTING_AGENT | ROUTED: Generated 4-week hyper-personalized sprint pathway. Gaps mapped to training modules, satisfied skills bypassed."
    ]
    
    return {
        "status": "success",
        "message": f"Successfully registered and routed talent {req.name} (ID: {new_id})",
        "candidate": passport,
        "agent_traces": agent_traces
    }

@app.post("/api/v1/ld/talents/extract_cv")
async def extract_cv(cv: Optional[UploadFile] = File(None),
                     transcript: Optional[UploadFile] = File(None),
                     mode: str = Form("ai")):
    """
    Accepts a CV and/or a Transcript (each PDF or JPEG, one file per slot).
      - CV        -> name + skills/certifications (never grades)
      - Transcript-> course grades (the only source of academic records)
    If neither contains grades, academic records are left blank — never invented.
    Returns prefill data; does NOT create the talent.
    """
    try:
        from services.cv_extractor import extract_documents, CVExtractionError
    except ImportError:
        from .services.cv_extractor import extract_documents, CVExtractionError

    if not cv and not transcript:
        raise HTTPException(status_code=400, detail="Upload a CV and/or a transcript.")

    async def _read(f: Optional[UploadFile]):
        if not f:
            return None
        blob = await f.read()
        if len(blob) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail=f"{f.filename}: file too large (max 10 MB).")
        return (f.filename or "", f.content_type or "", blob)

    cv_arg = await _read(cv)
    tr_arg = await _read(transcript)

    try:
        result = await asyncio.to_thread(extract_documents, cv_arg, tr_arg, mode)
    except CVExtractionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Extraction failed: {str(e)[:200]}")
    return result

@app.get("/api/v1/ld/diagnostic_view/{talent_id}")
async def get_diagnostic_view(talent_id: str, refresh: bool = False):
    """
    Returns ONE candidate's full assessment for the workspace modal:
    evaluation (readiness + gaps), matchmaking (fit for the job), and the
    upskilling pathway. Served from the cached passport (no AI call) unless
    refresh=true, which forces a re-run (use after data actually changes).
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent ID not found")

        candidate = _candidate_dict(t_db)

        changed = False
        if not t_db.passport_json:
            # First evaluation ever: compute passport (+ lazy match once).
            bundle = await asyncio.to_thread(compute_passport_bundle, candidate)
            await asyncio.to_thread(_fill_match, bundle, candidate)
            changed = True
        elif refresh:
            # The View "Re-run" is PASSPORT-ONLY. Recompute passport + pathway
            # (new passport_rev) but DO NOT re-run the matchmaking here — carry the
            # existing match forward with its old stamp so it now reads as STALE.
            # The name view is where matchmaking gets re-run. (If a candidate never
            # had a match, fill it once so the modal isn't blank.)
            prev = t_db.passport_json
            # Keep the same four competencies so a refresh re-evaluates statuses
            # rather than reshuffling the grid under the admin.
            bundle = await asyncio.to_thread(
                compute_passport_bundle, candidate, (prev or {}).get("pathway_plan"))
            if prev.get("match") and not _should_retry_match(prev):
                bundle["match"] = prev["match"]
                bundle["match_rev"] = prev.get("match_rev")   # old rev vs new passport_rev -> stale
            else:
                # No match yet, OR the cached one is offline-engine text and a
                # provider is live again — either way, compute a real one rather
                # than carrying the degraded prose into the new passport.
                await asyncio.to_thread(_fill_match, bundle, candidate)
            changed = True
        else:
            # Normal open: serve from cache. Fill the match once if it's never been
            # computed (compute-once). A STALE match is left as-is on purpose — the
            # user re-runs it from the name view; we don't silently re-bill here.
            bundle = dict(t_db.passport_json)
            # Compute-once, with ONE exception: a match whose prose fell back to
            # the offline engine isn't a real result, so it doesn't count as
            # computed. Refill it as soon as a provider is live again --
            # otherwise the offline text stays cached forever.
            if not bundle.get("match") or _should_retry_match(bundle):
                await asyncio.to_thread(_fill_match, bundle, candidate)
                changed = True

        if changed:
            # Reassign a NEW dict so SQLAlchemy's Column(JSON) flags the row dirty.
            t_db.passport_json = bundle
            t_db.readiness_score = bundle["passport"].get("readiness_score", t_db.readiness_score)
            t_db.gaps = bundle["passport"].get("gaps", t_db.gaps)
            t_db.status = bundle["passport"].get("status", t_db.status)
            await session.commit()

        passport = bundle["passport"]
        pathway = apply_pathway_overrides(t_db.id, list(bundle["pathway"]))
        match = bundle["match"]
        match_stale = _match_stale(bundle)

    # Shape matches what the workspace modal already renders.
    return {
        "talent_id": t_db.id,
        "name": t_db.name,
        "role": t_db.role,
        "target_bu": t_db.target_bu,
        "status": passport.get("status", t_db.status),
        "diagnostic": {
            "readiness_score": passport.get("readiness_score", 0),
            "gaps": passport.get("gaps", []),
            "skill_matrix": passport.get("skill_matrix", {}),
        },
        "ontology": {
            "summary": "Academic records and certificates translated into corporate skill taxonomy."
        },
        "routing": {
            "routing_rationale": (
                f"Upskilling route generated to remediate active gaps: {', '.join(passport.get('gaps', [])) or 'none'}."
            ),
            "pathway": pathway,
        },
        "matchmaking": match,
        # True after a passport re-run: the cached match is out of date and the
        # name view will prompt a "Re-run Matchmaking".
        "match_stale": match_stale,
        "source": "cache" if not refresh else "recomputed",
    }

@app.get("/api/v1/ld/talents/{talent_id}")
async def get_talent_detail(talent_id: str):
    """
    Returns the cached Skill Passport, 4-week Learning Pathway, and matchmaking for
    the candidate-profile (name-click) modal. Served ENTIRELY from the cached bundle
    — clicking a name never re-runs the AI. The match is filled once on first access
    (compute-once) and thereafter reused. `match_stale` tells the frontend whether
    the passport has since been re-run, in which case it prompts a "Re-run
    Matchmaking". To re-run matchmaking, call POST .../rematch (match-only).
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent ID not found")

        candidate = _candidate_dict(t_db)

        if not t_db.passport_json:
            # Legacy/first access: build passport once, fill match once, cache.
            bundle = await asyncio.to_thread(compute_passport_bundle, candidate)
            await asyncio.to_thread(_fill_match, bundle, candidate)
            t_db.passport_json = bundle
            t_db.readiness_score = bundle["passport"].get("readiness_score", t_db.readiness_score)
            t_db.gaps = bundle["passport"].get("gaps", t_db.gaps)
            t_db.status = bundle["passport"].get("status", t_db.status)
            await session.commit()
        else:
            bundle = dict(t_db.passport_json)
            # Compute-once: only fill the match if it has never been computed, or
            # if what's cached is offline-engine text that can now be upgraded to
            # a real AI justification. A STALE match is NOT recomputed here — the
            # user does that via rematch.
            if not bundle.get("match") or _should_retry_match(bundle):
                await asyncio.to_thread(_fill_match, bundle, candidate)
                t_db.passport_json = bundle
                await session.commit()

        passport = bundle["passport"]
        pathway = apply_pathway_overrides(talent_id, list(bundle["pathway"]))
        match = bundle["match"]
        match_stale = _match_stale(bundle)

    return {
        "passport": passport,
        "pathway": pathway,
        "matchmaking": match,
        "match_stale": match_stale,
    }

@app.post("/api/v1/ld/talents/{talent_id}/rematch")
async def rematch_talent(talent_id: str):
    """
    Re-runs PLACEMENT ONLY for a candidate (the name view's "Re-run" button).

    Scope is deliberately narrow: it refreshes the vector match that powers the
    "Top Best-Fit Roles" and "Top 3 Alternatives" panels, and clears the stale
    flag. It does NOT touch the passport, the pathway or the readiness score.

    Why: bypassing a module already recomputes the evaluation and credits the
    competency, so the numbers are current the moment you bypass. The only thing
    left out of date is the placement ranking (kept lazy so every bypass does not
    silently spend an AI call). Re-running the whole evaluation here would also
    rebuild the 4-week grid and undo the stable week->competency mapping that
    keeps Done/Active cards in place, so it is intentionally left alone.

    The "Top Best-Fit Roles" endpoint (/company_matches) reads the CACHED
    passport, so it automatically reflects any bypasses once the client reloads
    it after this call.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent ID not found")

        candidate = _candidate_dict(t_db)

        # Keep the existing passport + pathway (and its stable plan) intact.
        if t_db.passport_json:
            bundle = dict(t_db.passport_json)
        else:
            bundle = await asyncio.to_thread(compute_passport_bundle, candidate)

        # Recompute the placement ranking and stamp it in sync with the passport.
        await asyncio.to_thread(_fill_match, bundle, candidate)

        t_db.passport_json = bundle
        session.add(t_db)
        await session.commit()

        match = bundle["match"]
        passport = bundle.get("passport", {})
        vec_payload = {
            "id": t_db.id,
            "name": t_db.name,
            "role": t_db.role,
            "target_bu": t_db.target_bu,
            "readiness_score": passport.get("readiness_score", t_db.readiness_score),
            "status": passport.get("status", t_db.status),
            "academic_records": list(t_db.academic_records or []),
            "certifications": list(t_db.certifications or []),
            "gaps": passport.get("gaps", []),
        }

    # Keep the vector engine aligned with the current evidence.
    try:
        vector_engine.register_candidate_vector(vec_payload)
    except Exception as e:
        print(f"[REMATCH] vector re-registration skipped for {talent_id}: {e}")

    return {
        "status": "success",
        "talent_id": talent_id,
        "matchmaking": match,
        "match_stale": False,
        "readiness_score": vec_payload["readiness_score"],
        "candidate_status": vec_payload["status"],
        "overrides_cleared": False,
        "message": "Placement re-ranked. Top Best-Fit Roles refreshed.",
    }

class SwitchRoleRequest(BaseModel):
    role: str
    target_bu: Optional[str] = None


@app.delete("/api/v1/ld/talents/{talent_id}")
async def delete_talent(talent_id: str):
    """
    Permanently remove a candidate from the roster.

    Also clears their in-memory pathway overrides, which live in a module-level
    dict keyed by talent id -- leaving those behind would let a recycled id
    (ids are generated as T{count+1}) inherit a deleted person's bypasses.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent ID not found")

        name, status = t_db.name, t_db.status
        # A deployed candidate occupies a requisition slot. Releasing it keeps
        # the BU's filled count honest instead of stranding a phantom placement.
        released = None
        if status == "REDEPLOYED":
            bu_row = await session.execute(
                select(BUDemand).filter(BUDemand.bu_name.ilike(t_db.target_bu),
                                        BUDemand.role.ilike(t_db.role)))
            bu = bu_row.scalar_one_or_none()
            if bu and int(bu.filled) > 0:
                bu.filled = int(bu.filled) - 1
                released = f"{bu.role} @ {bu.bu_name}"

        await session.delete(t_db)
        await session.commit()

    db_pathway_overrides.pop(talent_id, None)
    axis_log(f"[AXIS][ADMIN] Deleted candidate {talent_id} ({name}).")
    return {"status": "success", "deleted_id": talent_id, "name": name,
            "released_slot": released,
            "message": f"{name} removed from the roster."
                       + (f" Released 1 slot on {released}." if released else "")}


@app.post("/api/v1/ld/talents/{talent_id}/switch_role")
async def switch_role(talent_id: str, req: SwitchRoleRequest):
    """
    Move a candidate onto a different PSF role and re-run their evaluation.

    Readiness is measured against the TARGET role's required competencies, so
    changing role changes the whole picture: a new gap list, a new readiness
    score, a new status, and a new 4-week sprint. This recomputes all of it.

    Kept deliberately: the candidate's evidence (courses, certifications,
    projects) and any competencies already credited by an override. Those are
    facts about the person, not about the role they were aiming at.

    Cleared deliberately: pathway_plan (the old week->competency pinning is
    meaningless against a different competency set) and sprint_started_at (the
    old schedule described a plan that no longer exists -- L&D restarts it with
    Start pathway, which stamps a fresh date).
    """
    new_role = (req.role or "").strip()
    if not new_role:
        raise HTTPException(status_code=400, detail="role is required")

    # Only allow roles the PSF repository actually knows, otherwise the
    # matchmaker has no competency profile to score against.
    try:
        from agents.psf_repository import get_repository
    except ImportError:
        from .agents.psf_repository import get_repository
    repo = get_repository()
    if new_role not in repo.roles:
        # Tolerate case/spacing differences before rejecting.
        lookup = {r.strip().lower(): r for r in repo.roles}
        canon = lookup.get(new_role.strip().lower())
        if not canon:
            raise HTTPException(status_code=400,
                                detail=f"'{new_role}' is not a role in the PSF catalog")
        new_role = canon

    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent ID not found")

        old_role, old_bu = t_db.role, t_db.target_bu
        old_score = t_db.readiness_score
        new_bu_name = req.target_bu or t_db.target_bu

        # ---- Deployment slot accounting -------------------------------------
        # Only a REDEPLOYED candidate actually OCCUPIES a requisition slot
        # (deploy_talent is what decrements vacancies). For anyone still in
        # training this is purely a change of target, so no slot moves and a
        # fully-staffed requisition is still a legitimate thing to train toward.
        #
        # `vacancies` is REMAINING openings, not capacity: capacity is
        # vacancies + filled. A move therefore returns one to the old row and
        # takes one from the new, keeping both totals constant.
        slot_moved = None
        if t_db.status == "REDEPLOYED":
            new_req = (await session.execute(
                select(BUDemand).filter(BUDemand.bu_name.ilike(new_bu_name),
                                        BUDemand.role.ilike(new_role)))).scalar_one_or_none()
            if not new_req:
                raise HTTPException(status_code=400,
                                    detail=f"No active requisition for {new_role} at {new_bu_name}")
            if int(new_req.vacancies) <= 0:
                raise HTTPException(
                    status_code=409,
                    detail=f"{new_role} at {new_bu_name} is fully staffed "
                           f"({new_req.filled}/{int(new_req.vacancies) + int(new_req.filled)}). "
                           f"No opening to move into.")

            old_req = (await session.execute(
                select(BUDemand).filter(BUDemand.bu_name.ilike(old_bu),
                                        BUDemand.role.ilike(old_role)))).scalar_one_or_none()
            if old_req and int(old_req.filled) > 0:
                old_req.vacancies = int(old_req.vacancies) + 1   # give the opening back
                old_req.filled = int(old_req.filled) - 1
                session.add(old_req)
            new_req.vacancies = int(new_req.vacancies) - 1        # consume one here
            new_req.filled = int(new_req.filled) + 1
            session.add(new_req)
            slot_moved = {"from": f"{old_role} @ {old_bu}", "to": f"{new_role} @ {new_bu_name}"}

        t_db.role = new_role
        t_db.target_bu = new_bu_name

        candidate = _candidate_dict(t_db)
        candidate["role"] = new_role
        candidate["target_bu"] = t_db.target_bu

        # Full re-evaluation against the NEW role. existing_plan is omitted on
        # purpose so the sprint is rebuilt from the new gap list.
        bundle = await asyncio.to_thread(compute_passport_bundle, candidate)
        passport = bundle["passport"]

        t_db.passport_json = bundle
        t_db.readiness_score = passport.get("readiness_score", t_db.readiness_score)
        t_db.gaps = passport.get("gaps", t_db.gaps)
        t_db.status = passport.get("status", t_db.status)
        t_db.sprint_started_at = None          # old schedule no longer describes the plan
        db_pathway_overrides.pop(talent_id, None)
        t_db.pathway_overrides = []
        if slot_moved:
            # They are placed, not training. A recomputed readiness score must
            # not silently demote them out of REDEPLOYED and free their slot.
            t_db.status = "REDEPLOYED"

        name = t_db.name
        new_bu = t_db.target_bu
        new_score = t_db.readiness_score
        gap_count = len(t_db.gaps or [])
        new_status = t_db.status
        await session.commit()

    axis_log(f"[AXIS][ADMIN] {name}: role switched {old_role} -> {new_role} "
             f"(readiness {old_score:.2f} -> {new_score:.2f}).")
    return {
        "status": "success", "talent_id": talent_id, "name": name,
        "previous_role": old_role, "previous_bu": old_bu,
        "role": new_role, "target_bu": new_bu,
        "previous_readiness": round(old_score * 100),
        "readiness": round(new_score * 100),
        "gaps": gap_count, "new_status": new_status,
        "slot_moved": slot_moved,
        "message": (f"{name} moved to {new_role} @ {new_bu}. Slot released on "
                    f"{slot_moved['from']} and taken on {slot_moved['to']}."
                    if slot_moved else
                    f"{name} moved to {new_role}. Re-evaluated at "
                    f"{round(new_score * 100)}% with {gap_count} gap"
                    f"{'' if gap_count == 1 else 's'}; a fresh 4-week sprint is ready to start.")
    }


@app.post("/api/v1/ld/talents/{talent_id}/reassess")
async def reassess_talent(talent_id: str):
    """
    Simulates candidate upskilling by incrementing academic performance/grades, 
    satisfying the first gaps block using the Diagnostic Agent, and recalculating the Skill Passport.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent ID not found")
            
        academic_records = list(t_db.academic_records)
        certifications = list(t_db.certifications)
        gaps = list(t_db.gaps) if t_db.gaps else []
        old_score = t_db.readiness_score
        
        # Mutate scores up to simulate upskilling
        for record in academic_records:
            record["grade"] = min(1.0, round(record["grade"] + 0.15, 2))
        for cert in certifications:
            cert["score"] = min(1.0, round(cert["score"] + 0.15, 2))
            
        # Satisfy one skill gap with certification if gaps are present
        removed_gap = ""
        if gaps:
            removed_gap = gaps.pop(0)
            certifications.append({
                "skill": removed_gap,
                "score": 0.88
            })
            
        candidate_dict = {
            "id": t_db.id,
            "name": t_db.name,
            "role": t_db.role,
            "target_bu": t_db.target_bu,
            "readiness_score": old_score,
            "status": t_db.status,
            "academic_records": academic_records,
            "certifications": certifications,
            "projects": t_db.projects or [],
            "extracurriculars": t_db.extracurriculars or [],
            "gaps": gaps
        }
        
        # Trigger Diagnostic + Routing Agents to recalculate, then refresh cache.
        passport = diagnostic_agent.generate_skill_passport(candidate_dict)
        
        old_bundle = t_db.passport_json
        if old_bundle and "pathway" in old_bundle and len(old_bundle["pathway"]) > 0:
            import copy
            pathway = copy.deepcopy(old_bundle["pathway"])
            
            # Apply any manual overrides so we advance from the true visual state
            pathway = apply_pathway_overrides(t_db.id, pathway)
            
            found_active = False
            for w in pathway:
                if w.get("status") == "Active":
                    w["status"] = "Done"
                    w["notes"] = "Completed via upskilling sprint."
                    found_active = True
                    break
            if found_active:
                for w in pathway:
                    if w.get("status") == "Ready":
                        w["status"] = "Active"
                        w["notes"] = "Currently tracking."
                        break
                        
            # Clear overrides because we have structurally advanced the pathway timeline
            t_db.pathway_overrides = []
            if t_db.id in db_pathway_overrides:
                db_pathway_overrides[t_db.id] = []
        else:
            pathway = routing_agent.generate_4week_pathway(passport)
        
        # Save recalculations back to DB
        t_db.readiness_score = passport["readiness_score"]
        t_db.gaps = passport["gaps"]
        t_db.status = passport["status"]
        t_db.academic_records = academic_records
        t_db.certifications = certifications
        # Overwrite the cached bundle so reads reflect the upskilling immediately.
        # Reassess CHANGES the passport (new grades/certs), so it gets a fresh
        # passport_rev. We carry the old match forward with its old stamp so it now
        # reads as STALE — the name view will prompt "Re-run Matchmaking" rather than
        # silently re-billing an LLM call here.
        new_bundle = {"passport": passport, "pathway": pathway, "passport_rev": _rev()}
        if old_bundle and old_bundle.get("match"):
            new_bundle["match"] = old_bundle["match"]
            new_bundle["match_rev"] = old_bundle.get("match_rev")
        t_db.passport_json = new_bundle
        
        session.add(t_db)
        await session.commit()
        
        # Update vector engine registration
        vector_engine.register_candidate_vector({
            "id": t_db.id,
            "name": t_db.name,
            "role": t_db.role,
            "target_bu": t_db.target_bu,
            "readiness_score": passport["readiness_score"],
            "status": passport["status"],
            "academic_records": academic_records,
            "certifications": certifications,
            "gaps": passport["gaps"]
        })
        
        new_score = passport["readiness_score"]
        gaps_str = ", ".join(passport["gaps"]) if passport["gaps"] else "None"
        candidate_name = t_db.name
        candidate_status = passport["status"]
        
    agent_traces = [
        f"DIAGNOSTIC_AGENT | REASSESSMENT: Triggered competency reassessment for {candidate_name}.",
        f"DIAGNOSTIC_AGENT | UPSKILLED: Recalculated index for {candidate_name}. Improved readiness from {int(old_score*100)}% to {int(new_score*100)}%.",
        f"ONTOLOGY_AGENT | TAXONOMY: Verified competency upskilling certification for {removed_gap or 'N/A'}.",
        f"ROUTING_AGENT | RE-ROUTED: Re-routing dynamic training path. Gaps remaining: {gaps_str}.",
        f"PREDICTIVE_MATCHMAKER | PIPELINE: Re-scoring matchmaking vector. Candidate is now {candidate_status}."
    ]
    
    return {
        "status": "success",
        "message": f"Successfully reassessed and upskilled {candidate_name}.",
        "passport": passport,
        "agent_traces": agent_traces
    }

def _met_and_override_sets(t_db) -> tuple:
    """
    Which competencies the candidate evidences, and which of those were credited
    by an L&D/admin override.

    This is the SINGLE source both views read. Week status (Admin) and day status
    (L&D Gantt) are both derived from it, which is why the two can never disagree.
    The override set is what separates "Bypassed" from genuinely "Completed".
    """
    met, via_override = set(), set()
    for c in (t_db.certifications or []):
        skill = c.get("skill")
        if not skill:
            continue
        if float(c.get("score") or 0) >= 0.999:
            met.add(skill)
            if c.get("source") == "pathway_override":
                via_override.add(skill)
    # Competencies already assessed as Met in the passport count too, so a day
    # the candidate could always do isn't shown as outstanding work.
    bundle = t_db.passport_json or {}
    for row in ((bundle.get("passport") or {}).get("skill_matrix") or []):
        if str(row.get("status", "")).lower().startswith("met") and row.get("name"):
            met.add(row["name"])
    return met, via_override


def _schedule_for(t_db) -> Dict[str, Any]:
    """Build the L&D day-by-day schedule from the cached pathway."""
    try:
        from agents.routing_agent import build_day_schedule
    except ImportError:
        from .agents.routing_agent import build_day_schedule
    bundle = t_db.passport_json or {}
    pathway = apply_pathway_overrides(t_db.id, list(bundle.get("pathway") or []))
    met, via_override = _met_and_override_sets(t_db)
    return build_day_schedule(pathway, t_db.sprint_started_at,
                              met=met, override_sourced=via_override)


@app.get("/api/v1/ld/talents/{talent_id}/schedule")
async def get_pathway_schedule(talent_id: str):
    """Day-by-day dated schedule for one candidate (L&D Gantt)."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent not found")
        sch = _schedule_for(t_db)
        sch.update({"talent_id": t_db.id, "name": t_db.name,
                    "target_bu": t_db.target_bu, "role": t_db.role,
                    "readiness_score": t_db.readiness_score, "status": t_db.status})
        return sch


@app.get("/api/v1/ld/schedules")
async def get_all_schedules(only_scheduled: bool = False):
    """
    Every candidate's schedule, for the L&D Gantt board.

    Unscheduled candidates are INCLUDED by default (scheduled=False) so the UI
    can offer them a Start pathway button rather than hiding them.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster))
        rows = result.scalars().all()
        out = []
        for t_db in rows:
            sch = _schedule_for(t_db)
            if only_scheduled and not sch.get("scheduled"):
                continue
            sch.update({"talent_id": t_db.id, "name": t_db.name,
                        "target_bu": t_db.target_bu, "role": t_db.role,
                        "readiness_score": t_db.readiness_score, "status": t_db.status})
            out.append(sch)
        out.sort(key=lambda x: (not x.get("scheduled"), x.get("name") or ""))
        return {"count": len(out), "schedules": out}


@app.post("/api/v1/ld/talents/{talent_id}/start_pathway")
async def start_pathway(talent_id: str, start_date: Optional[str] = None):
    """
    Stamp the sprint start date, which is what anchors the whole Gantt.

    Defaults to today. Deliberately explicit rather than automatic at
    registration: a candidate assessed in January but starting training in March
    should get March dates, not a timeline that quietly began without them.
    Passing start_date="" clears it (back to unscheduled).
    """
    from datetime import date
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent not found")

        if start_date == "":
            t_db.sprint_started_at = None
            await session.commit()
            return {"status": "success", "scheduled": False,
                    "message": f"{t_db.name}'s pathway schedule cleared."}
        try:
            chosen = date.fromisoformat(start_date) if start_date else date.today()
        except ValueError:
            raise HTTPException(status_code=400, detail="start_date must be YYYY-MM-DD")

        t_db.sprint_started_at = chosen.isoformat()
        await session.commit()
        await session.refresh(t_db)
        sch = _schedule_for(t_db)
        return {"status": "success", "scheduled": True,
                "start_date": sch.get("start_date"), "end_date": sch.get("end_date"),
                "message": f"{t_db.name}'s 4-week pathway starts {sch.get('start_date')}."}


@app.post("/api/v1/ld/talents/{talent_id}/override_pathway")
async def override_pathway(talent_id: str, req: OverridePathwayRequest):
    """
    Accepts module/week ID and action (BYPASS or ADD) to manually adjust pathway settings.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent ID not found")
            
        # Set override in DB json column
        current_overrides = list(t_db.pathway_overrides) if t_db.pathway_overrides else []
        # Remove existing override for this module if any
        current_overrides = [o for o in current_overrides if o["module_id"] != req.module_id]
        current_overrides.append({
            "module_id": req.module_id,
            "action": req.action,
            "notes": req.notes
        })
        t_db.pathway_overrides = current_overrides

        # ------------------------------------------------------------------
        # Make the override actually MOVE the numbers.
        #
        # A bypass previously only recoloured a card: the pathway is cosmetic,
        # while readiness is computed from evidence (courses / certs / projects).
        # So a candidate could "finish" every week and stay at the same score
        # with the same competency still sitting at Beginner.
        #
        # Each week now carries the PSF competency it targets (see
        # RoutingAgent.generate_4week_pathway). On BYPASS we credit that exact
        # competency as asserted mastery by writing a certification with
        # score 1.0 — the value the Diagnostic Agent already interprets as an
        # "L&D override (asserted)" and grades at BYPASS_ASSERTED_LEVEL. ADD
        # withdraws that credit again. Then we recompute the passport so the
        # readiness score, the gap list and the skill matrix all update together.
        # ------------------------------------------------------------------
        bundle_now = t_db.passport_json or {}
        base_pathway = list(bundle_now.get("pathway") or [])
        target_comp = None            # human label for messages
        target_comps: List[str] = []  # EVERY competency this module trains
        for wk in base_pathway:
            wid = str(wk.get("week"))
            mid = str(req.module_id).lower().replace("week", "").strip()
            if wid == mid or (isinstance(req.module_id, str)
                              and req.module_id.lower() in str(wk.get("topic", "")).lower()):
                # A week is a MODULE bundling several competencies, so bypassing
                # it must credit ALL of them. Crediting only one meant finishing
                # every week still left gaps and 100% was unreachable.
                target_comps = [c for c in (wk.get("competencies") or []) if c]
                if not target_comps and wk.get("competency"):
                    target_comps = [wk["competency"]]
                if req.competencies:
                    # Day-scoped call from the L&D Gantt: narrow to the subset
                    # scheduled on that weekday, keeping the module's ordering.
                    # Anything not belonging to this module is silently dropped.
                    wanted = set(req.competencies)
                    target_comps = [c for c in target_comps if c in wanted]
                target_comp = (target_comps[0] if len(target_comps) == 1
                               else f"{len(target_comps)} competencies")
                break

        certs = list(t_db.certifications or [])
        credit_changed = False
        already_done = False
        ASSERTED = 1.0   # >= 0.999 is the diagnostic's asserted-mastery signal
        if target_comps:
            def _credited(comp):
                return next((c for c in certs
                             if c.get("skill") == comp
                             and float(c.get("score") or 0) >= 0.999), None)

            if req.action == "BYPASS":
                for comp in target_comps:
                    if not _credited(comp):
                        certs.append({"skill": comp, "score": ASSERTED,
                                      "kind": "skill", "source": "pathway_override"})
                        credit_changed = True
                if not credit_changed:
                    already_done = True
                    current_overrides = [o for o in current_overrides
                                         if o["module_id"] != req.module_id]
                    t_db.pathway_overrides = current_overrides
            elif req.action == "ADD":
                keep = []
                for c in certs:
                    if (c.get("skill") in target_comps
                            and float(c.get("score") or 0) >= 0.999
                            and c.get("source") == "pathway_override"):
                        credit_changed = True
                        continue
                    keep.append(c)
                certs = keep

        if credit_changed:
            # The competency is now real, permanent evidence, so the cosmetic
            # week-number override is redundant AND harmful: the pathway is
            # regenerated from the new gap list, week 1 becomes a DIFFERENT
            # competency, and a stale "week 1 = Bypassed" entry would mislabel it.
            # Drop the override and let the recomputed passport speak for itself.
            current_overrides = [o for o in current_overrides
                                 if o["module_id"] != req.module_id]
            t_db.pathway_overrides = current_overrides
            t_db.certifications = certs
            candidate = _candidate_dict(t_db)
            candidate["certifications"] = certs
            # Preserve the week->competency mapping so the bypassed card turns
            # Done in place instead of the grid reshuffling under the user.
            # Derive the plan from the grid the user is actually looking at.
            # base_pathway is the rendered 4 weeks, so this pins the order to what
            # is on screen and survives any bundle that predates pathway_plan.
            prior_plan = ["||".join(w.get("competencies") or
                                    ([w["competency"]] if w.get("competency") else []))
                          for w in base_pathway]
            if not prior_plan:
                prior_plan = bundle_now.get("pathway_plan") or None
            new_bundle = await asyncio.to_thread(
                compute_passport_bundle, candidate, prior_plan)
            # Carry the previous match forward; it is now stale against the new
            # passport, so the UI will prompt a re-run rather than silently re-bill.
            if bundle_now.get("match"):
                new_bundle["match"] = bundle_now["match"]
                new_bundle["match_rev"] = bundle_now.get("match_rev")
            # ADD = "put this module back on the plan". The competency returns to
            # the gap list, but the generator only marks the FIRST gap as Active,
            # so the module the user just re-activated would show as "Ready" and
            # look like nothing happened. Mark it Active IN PLACE - do not move it
            # to slot 1, because the week numbers must stay stable for the override
            # modal ("Week 3" has to keep meaning week 3 on screen).
            if req.action == "ADD" and target_comp:
                pw = new_bundle.get("pathway") or []
                for w in pw:
                    if set(w.get("competencies") or []) & set(target_comps):
                        w["status"] = "Active"
                        w["notes"] = (f"Re-activated by L&D - {target_comp} is back on "
                                      f"the plan and must be evidenced again.")
                    elif w.get("status") == "Active":
                        # Only one Active week at a time.
                        w["status"] = "Ready"
                new_bundle["pathway"] = pw

            t_db.passport_json = new_bundle
            t_db.readiness_score = new_bundle["passport"].get("readiness_score", t_db.readiness_score)
            t_db.gaps = new_bundle["passport"].get("gaps", t_db.gaps)
            t_db.status = new_bundle["passport"].get("status", t_db.status)

        session.add(t_db)
        await session.commit()

        updated_readiness = t_db.readiness_score
        updated_status = t_db.status

        # Sync in-memory datastore
        db_pathway_overrides[talent_id] = current_overrides
        
        action_str = "Bypassing" if req.action == "BYPASS" else "Re-activating"
        
        agent_traces = [
            f"HR ADMINISTRATOR OVERRIDE: {action_str} {req.module_id} for {t_db.name}.",
            f"ROUTING_AGENT | OVERRIDE: Manually overriding learning path module {req.module_id} to status: {req.action}.",
            f"ROUTING_AGENT | RECALCULATED: Course modules mapped. Recalculated Kanban sequence."
        ]
        
        if credit_changed and target_comp:
            verb = "credited" if req.action == "BYPASS" else "withdrawn"
            agent_traces.append(
                f"DIAGNOSTIC_AGENT | COMPETENCY {verb.upper()}: '{target_comp}' "
                f"-> readiness now {round((updated_readiness or 0) * 100)}% ({updated_status})."
            )

        msg = f"Pathway override applied successfully for {t_db.name}."
        if already_done:
            msg = (f"'{target_comp}' is already completed for {t_db.name} — "
                   f"nothing to bypass. Pick a module that is Active or Ready.")

        return {
            "status": "success",
            "message": msg,
            "overrides": db_pathway_overrides[talent_id],
            "competency_updated": target_comp if credit_changed else None,
            "already_completed": already_done,
            "target_competency": target_comp,
            "readiness_score": updated_readiness,
            "candidate_status": updated_status,
            "passport_changed": credit_changed,
            "agent_traces": agent_traces
        }

@app.post("/api/v1/ld/bus/add_requisition")
async def add_requisition(req: AddRequisitionRequest):
    """
    Registers a new active vacancy in corporate demand profiles.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(BUDemand).filter(
                BUDemand.bu_name.ilike(req.bu_name),
                BUDemand.role.ilike(req.role)
            )
        )
        existing = result.scalar_one_or_none()
        if existing:
            existing.vacancies += req.vacancies
            session.add(existing)
        else:
            new_req = BUDemand(
                bu_name=req.bu_name,
                role=req.role,
                vacancies=req.vacancies,
                filled=0,
                skills=req.required_skills
            )
            session.add(new_req)
        await session.commit()
        
        # Get updated list of demand for response
        result_all = await session.execute(select(BUDemand))
        bu_demands = result_all.scalars().all()
        requisitions = [
            {
                "bu_name": d.bu_name,
                "role": d.role,
                "vacancies": d.vacancies,
                "filled": d.filled,
                "skills": d.skills
            }
            for d in bu_demands
        ]
        
    agent_traces = [
        f"ONTOLOGY_AGENT | TAXONOMY: Parsing new requisition for {req.role} at {req.bu_name}.",
        f"ONTOLOGY_AGENT | INDEXED: Standardized skills ({', '.join(req.required_skills)}) cataloged against corporate frameworks.",
        f"ROUTING_AGENT | RECALCULATED: Custom learning tracks updated for new role requirements.",
        f"PREDICTIVE_MATCHMAKER | PIPELINE: Search parameters modified. Matching active candidates."
    ]
    
    return {
        "status": "success",
        "message": f"Successfully published active requisition for {req.role} under {req.bu_name}.",
        "requisitions": requisitions,
        "agent_traces": agent_traces
    }


# --- Enterprise ledger: cost attribution -------------------------------------
#
# Every peso on the admin dashboard is traced back to a named candidate and a
# named module here. Two rules make the figures auditable:
#
#   1. A module only earns savings once it is COMPLETE. Active/Ready modules are
#      still work in front of you, not money kept.
#   2. Inside a completed module the value is split evenly across the
#      competencies it trains, so a 6-competency module is not priced the same
#      as a 1-competency one, and a partly-bypassed module splits correctly.
#
# Each competency is then classified by HOW it was closed:
#
#   ASSERTED  - an L&D admin pressed Bypass. The certification carries
#               source="pathway_override" and score 1.0. Nobody verified it.
#   EVIDENCED - the module closed on the candidate's own transcript,
#               certifications, or projects. The passport proved it.
#
# They are reported as separate lines on purpose. Bypass asserts UNVERIFIED
# mastery, so folding it into one total would let an administrator inflate the
# platform's own ROI simply by clicking Bypass.

LEDGER_DEFAULTS: Dict[str, float] = {
    "recruitment_cost_php": 200000.0,
    "module_hours": 40.0,
    "hourly_rate_php": 2900.0,
    "platform_cost_php": 150000.0,
}

COMPLETED_MODULE_STATES = {"Done", "Bypassed"}


async def get_ledger_rates(session) -> Dict[str, float]:
    """Current cost assumptions, seeding the defaults row on first use."""
    row = (await session.execute(
        select(LedgerSettings).filter(LedgerSettings.id == 1))).scalar_one_or_none()
    if not row:
        row = LedgerSettings(id=1, **LEDGER_DEFAULTS)
        session.add(row)
        await session.commit()
    return {
        "recruitment_cost_php": float(row.recruitment_cost_php),
        "module_hours": float(row.module_hours),
        "hourly_rate_php": float(row.hourly_rate_php),
        "platform_cost_php": float(row.platform_cost_php),
    }


def _asserted_competencies(certifications) -> set:
    """Competencies credited by an L&D bypass rather than earned by evidence.

    This is the DURABLE trace of a bypass. The old analytics code counted
    pathway weeks labelled "Bypassed", but override_pathway deletes that
    cosmetic label the moment it credits the competency, so the counter could
    only ever read zero.
    """
    out = set()
    for c in certifications or []:
        if not isinstance(c, dict):
            continue
        try:
            score = float(c.get("score") or 0)
        except (TypeError, ValueError):
            continue
        if score >= 0.999 and c.get("source") == "pathway_override" and c.get("skill"):
            out.add(c["skill"])
    return out


def build_ledger(rows: List[Any], rates: Dict[str, float]) -> Dict[str, Any]:
    """Full per-candidate cost attribution for the whole roster."""
    module_value = round(rates["module_hours"] * rates["hourly_rate_php"], 2)
    candidates: List[Dict[str, Any]] = []

    for t_db in rows:
        bundle = t_db.passport_json or {}
        pathway = apply_pathway_overrides(t_db.id, list(bundle.get("pathway") or []))
        asserted_set = _asserted_competencies(t_db.certifications)

        modules: List[Dict[str, Any]] = []
        asserted_php = evidenced_php = 0.0
        asserted_n = evidenced_n = 0

        for wk in pathway:
            comps = [c for c in (wk.get("competencies") or []) if c]
            if not comps and wk.get("competency"):
                comps = [wk["competency"]]
            complete = wk.get("status") in COMPLETED_MODULE_STATES
            # An empty module is filler ("no outstanding competency assigned"),
            # not a saving. Skipping it here stops padding the total.
            if not complete or not comps:
                continue

            # Even split, with the residue landing on the last competency so a
            # module's rows always reconcile to exactly module_value. Without
            # this, 116,000 split six ways loses a fraction on every row and the
            # grand total reads 898,999.90 instead of 899,000.
            per_comp = round(module_value / len(comps), 2)
            allocations = [per_comp] * len(comps)
            allocations[-1] = round(module_value - per_comp * (len(comps) - 1), 2)

            rows_out, m_asserted, m_evidenced = [], 0.0, 0.0
            for comp, value in zip(comps, allocations):
                basis = "asserted" if comp in asserted_set else "evidenced"
                if basis == "asserted":
                    m_asserted += value
                    asserted_n += 1
                else:
                    m_evidenced += value
                    evidenced_n += 1
                rows_out.append({"competency": comp, "basis": basis, "value_php": value})

            asserted_php += m_asserted
            evidenced_php += m_evidenced
            modules.append({
                "week": wk.get("week"),
                "topic": wk.get("topic"),
                "status": wk.get("status"),
                "module_value_php": module_value,
                "competency_count": len(comps),
                "value_per_competency_php": per_comp,
                "asserted_php": round(m_asserted, 2),
                "evidenced_php": round(m_evidenced, 2),
                "competencies": rows_out,
            })

        redeployed = t_db.status == "REDEPLOYED"
        recruitment_php = rates["recruitment_cost_php"] if redeployed else 0.0
        training_php = round(asserted_php + evidenced_php, 2)

        candidates.append({
            "id": t_db.id,
            "name": t_db.name,
            "role": t_db.role,
            "target_bu": t_db.target_bu,
            "status": t_db.status,
            "redeployed": redeployed,
            "recruitment_php": recruitment_php,
            "modules_completed": len(modules),
            "asserted_competencies": asserted_n,
            "evidenced_competencies": evidenced_n,
            "asserted_php": round(asserted_php, 2),
            "evidenced_php": round(evidenced_php, 2),
            "training_php": training_php,
            "total_php": round(training_php + recruitment_php, 2),
            "modules": modules,
        })

    # Biggest contributors first; the page is read top-down as an audit trail.
    candidates.sort(key=lambda c: c["total_php"], reverse=True)

    asserted_total = round(sum(c["asserted_php"] for c in candidates), 2)
    evidenced_total = round(sum(c["evidenced_php"] for c in candidates), 2)
    training_total = round(asserted_total + evidenced_total, 2)
    recruitment_total = round(sum(c["recruitment_php"] for c in candidates), 2)
    gross = round(training_total + recruitment_total, 2)
    platform_cost = rates["platform_cost_php"]
    net = round(gross - platform_cost, 2)
    roi = round((net / platform_cost) * 100, 1) if platform_cost else 0.0

    return {
        "rates": rates,
        "module_value_php": module_value,
        "totals": {
            "redeployed_count": sum(1 for c in candidates if c["redeployed"]),
            "recruitment_php": recruitment_total,
            "modules_completed": sum(c["modules_completed"] for c in candidates),
            "asserted_competencies": sum(c["asserted_competencies"] for c in candidates),
            "evidenced_competencies": sum(c["evidenced_competencies"] for c in candidates),
            "asserted_php": asserted_total,
            "evidenced_php": evidenced_total,
            "training_php": training_total,
            "gross_savings_php": gross,
            "platform_cost_php": platform_cost,
            "net_savings_php": net,
            "roi_percentage": roi,
        },
        "candidates": candidates,
    }


class LedgerRatesRequest(BaseModel):
    recruitment_cost_php: Optional[float] = None
    module_hours: Optional[float] = None
    hourly_rate_php: Optional[float] = None
    platform_cost_php: Optional[float] = None


@app.get("/api/v1/ld/ledger/settings")
async def get_ledger_settings():
    """The cost assumptions the ledger is currently using."""
    async with AsyncSessionLocal() as session:
        rates = await get_ledger_rates(session)
    return {"rates": rates, "defaults": LEDGER_DEFAULTS}


@app.post("/api/v1/ld/ledger/settings")
async def update_ledger_settings(req: LedgerRatesRequest):
    """Change a cost assumption. Every figure recalculates from the new rate."""
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    for field, value in updates.items():
        if value < 0:
            raise HTTPException(status_code=400,
                                detail=f"{field} cannot be negative.")
    if updates.get("platform_cost_php") == 0:
        raise HTTPException(
            status_code=400,
            detail="Platform cost cannot be zero — ROI would divide by zero.")

    async with AsyncSessionLocal() as session:
        await get_ledger_rates(session)  # guarantees the row exists
        row = (await session.execute(
            select(LedgerSettings).filter(LedgerSettings.id == 1))).scalar_one()
        for field, value in updates.items():
            setattr(row, field, float(value))
        session.add(row)
        await session.commit()
        rates = await get_ledger_rates(session)
    return {"status": "success", "message": "Cost assumptions updated.", "rates": rates}


@app.post("/api/v1/ld/ledger/settings/reset")
async def reset_ledger_settings():
    """Restore the original cost assumptions."""
    async with AsyncSessionLocal() as session:
        await get_ledger_rates(session)
        row = (await session.execute(
            select(LedgerSettings).filter(LedgerSettings.id == 1))).scalar_one()
        for field, value in LEDGER_DEFAULTS.items():
            setattr(row, field, value)
        session.add(row)
        await session.commit()
        rates = await get_ledger_rates(session)
    return {"status": "success", "message": "Cost assumptions reset to defaults.", "rates": rates}


@app.get("/api/v1/ld/ledger/explain")
async def explain_ledger():
    """Line-by-line audit of every peso on the ledger cards. No LLM, no guessing."""
    async with AsyncSessionLocal() as session:
        rates = await get_ledger_rates(session)
        rows = (await session.execute(select(TalentRoster))).scalars().all()
        ledger = build_ledger(rows, rates)

    ledger["method"] = {
        "recruitment": (
            "Each candidate whose status is REDEPLOYED counts once at the "
            "recruitment cost rate — an external hire the group did not have to run."
        ),
        "training": (
            "Only completed modules count. A module's value is split evenly across "
            "the competencies it trains, so module size is reflected in the figure."
        ),
        "asserted_vs_evidenced": (
            "Asserted savings come from an L&D bypass, which records mastery without "
            "verifying it. Evidenced savings come from the candidate's own transcript, "
            "certifications, or projects. They are listed separately because only the "
            "second kind is independently supported."
        ),
        "roi": "Net ROI = (gross savings − platform cost) ÷ platform cost.",
    }
    return ledger


@app.get("/ledger", response_class=HTMLResponse)
async def serve_ledger_explainer():
    """Human-readable breakdown of the financial ledger."""
    html_path = Path(__file__).parent / "frontend" / "ledger.html"
    if not html_path.exists():
        return HTMLResponse(content="<h1>ledger.html not found</h1>", status_code=404)
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


# --- High-tier Analytics, Compliance Drift, & Scaling Simulator ---

@app.get("/api/v1/ld/analytics")
async def get_ld_analytics():
    """
    Calculates L&D budget optimization and micro-learning cost-savings.
    Collects compliance drift alert events and projected future requirements.
    """
    try:
        async with AsyncSessionLocal() as session:
            rates = await get_ledger_rates(session)
            result = await session.execute(select(TalentRoster))
            talents = result.scalars().all()
            # One shared engine backs both this endpoint and /ld/ledger/explain,
            # so the headline cards and the breakdown page can never disagree.
            ledger = build_ledger(talents, rates)

        totals = ledger["totals"]
        redeployed_savings = totals["recruitment_php"]
        bypassed_savings = totals["training_php"]
        total_savings = totals["gross_savings_php"]
        budget_spent = totals["platform_cost_php"]
        roi_percent = totals["roi_percentage"]
        total_bypassed_weeks = totals["modules_completed"]
        
        compliance_drift_logs = [
            {
                "timestamp": "09:05:12",
                "bu": "Globe",
                "alert_level": "WARNING",
                "message": "ALERT: Globe updated Cloud security protocol. Sofia Dela Cruz baseline passport shifted to 3/4. Re-routing required."
            },
            {
                "timestamp": "08:12:45",
                "bu": "BPI",
                "alert_level": "INFO",
                "message": "INFO: BPI modified Risk modeling parameters. Jericho Tan gaps re-mapped automatically by Ontology Agent."
            },
            {
                "timestamp": "Yesterday",
                "bu": "Ayala Land",
                "alert_level": "CRITICAL",
                "message": "CRITICAL: Ayala Land altered budget EVM templates. Bianca Reyes project pathway re-routed with 1 new module."
            }
        ]
        
        projected_requirements = [
            {"bu": "Globe", "role": "Data Engineer", "current": 3, "projected_q3": 5, "projected_q4": 8},
            {"bu": "BPI", "role": "Risk Analyst", "current": 2, "projected_q3": 3, "projected_q4": 5},
            {"bu": "Ayala Land", "role": "Project Manager", "current": 4, "projected_q3": 6, "projected_q4": 8}
        ]
        
        return {
            # Original keys, unchanged shape so the existing dashboard keeps working.
            "recruitment_savings_php": redeployed_savings,
            "training_savings_php": bypassed_savings,
            "total_savings_php": total_savings,
            "total_bypassed_weeks": total_bypassed_weeks,
            "budget_spent_php": budget_spent,
            "roi_percentage": roi_percent,
            # Enough detail for the cards to show their own workings inline.
            "ledger_summary": {
                "redeployed_count": totals["redeployed_count"],
                "recruitment_rate_php": rates["recruitment_cost_php"],
                "modules_completed": totals["modules_completed"],
                "module_value_php": ledger["module_value_php"],
                "module_hours": rates["module_hours"],
                "hourly_rate_php": rates["hourly_rate_php"],
                "asserted_php": totals["asserted_php"],
                "evidenced_php": totals["evidenced_php"],
                "asserted_competencies": totals["asserted_competencies"],
                "evidenced_competencies": totals["evidenced_competencies"],
                "gross_savings_php": totals["gross_savings_php"],
                "net_savings_php": totals["net_savings_php"],
            },
            "compliance_drift_logs": compliance_drift_logs,
            "projected_requirements": projected_requirements
        }
    except Exception as e:
        # Returning {} here used to hide real failures as silent zeroes on the
        # dashboard, which is exactly how a broken counter went unnoticed.
        axis_log(f"[AXIS][LEDGER] analytics failed: {str(e)[:200]}")
        return {"error": str(e)[:200]}


@app.post("/api/v1/ld/remediate_drift")
async def remediate_drift(req: RemediateDriftRequest):
    """
    Simulates a fresh Agent orchestration sweep for compliance drift remediation.
    """
    bu = req.bu
    agent_traces = [
        f"ONTOLOGY_AGENT | TAXONOMY: Re-evaluating skills taxonomy mapping for {bu}.",
        f"ONTOLOGY_AGENT | ALIGN: Re-calculating course alignment matrix coefficients.",
        f"DIAGNOSTIC_AGENT | CHECK: Profiling candidate passports against newly updated {bu} protocols.",
        f"ROUTING_AGENT | RE-ROUTE: Generating new learning pathways to heal compliance drift.",
        f"PREDICTIVE_MATCHMAKER | RE-SCORE: Recalculating alignment vectors for target vacancies."
    ]
    return {
        "status": "success",
        "message": f"Pathway realignment complete for {bu}.",
        "agent_traces": agent_traces
    }


# --- iPeople Academic Domain Endpoints ---

@app.get("/api/v1/ipeople/data")
async def get_ipeople_data():
    """
    Returns the tracked university curriculum state:
    Strategic metrics, program coverage matrix, urgent gaps.
    """
    return db_ipeople

@app.post("/api/v1/ipeople/propose")
async def propose_curriculum_update(req: ProposalRequest):
    """
    Triggered when an Academic Dean clicks 'Propose Update'.
    Coordinates the 4-Agent core recalculation loops behind the scenes and returns execution telemetry.
    """
    gap = None
    for g in db_ipeople["urgent_gaps"]:
        if g["id"] == req.gap_id:
            gap = g
            break
            
    if not gap:
        raise HTTPException(status_code=404, detail="Urgent gap ID not found")
        
    if gap["status"] == "Aligned":
        return {
            "status": "success",
            "message": "Curriculum update has already been processed.",
            "data": db_ipeople,
            "agent_traces": []
        }
        
    gap["status"] = "Aligned"
    
    # Recalculate metrics dynamically
    db_ipeople["metrics"]["needs_realignment"] = max(0, db_ipeople["metrics"]["needs_realignment"] - 1)
    db_ipeople["metrics"]["avg_coverage"] = min(100.0, db_ipeople["metrics"]["avg_coverage"] + 5.0)
    
    # Adjust curriculum vector matching BS CS track vs BUs
    track = gap["track"]
    bu = gap["bu_target"]
    
    for row in db_ipeople["matrix"]:
        if row["track"] == track:
            row[bu] = min(100, row[bu] + 15)  # Raise matching factor
            
    db_ipeople["proposals"].append({
        "gap_id": req.gap_id,
        "course": gap["course"],
        "bu": bu,
        "track": track,
        "status": "Proposed",
        "timestamp": "Today"
    })
    
    agent_traces = [
        f"ONTOLOGY_AGENT | RE-MAPPED: Standardizing proposed learning modules for {gap['course']} into {bu}'s competency taxonomy.",
        f"ONTOLOGY_AGENT | ALIGNED: Resolved missing coverage vectors ({gap['skills_missing']}) against corporate job descriptors.",
        f"ROUTING_AGENT | RE-CALCULATED: Re-evaluating student program syllabus for {track}. Path coverage vector raised to {int(gap['coverage'] + 15)}%.",
        f"ROUTING_AGENT | UPDATED: Course code {gap['course']} registered as an approved skip-track option.",
        f"PREDICTIVE_MATCHMAKER | SIMULATED: Adjusted talent pool pipeline metrics. Target readiness rates predicted to rise by 4.2%."
    ]
    
    return {
        "status": "success",
        "message": f"Proposal for {gap['course']} successfully registered and integrated.",
        "data": db_ipeople,
        "agent_traces": agent_traces
    }


# --- Inbound Job Ingestion API Gateway ---

@app.post("/api/v1/ld/jobs/ingest")
async def ingest_jobs(payload: Optional[List[JobIngestItem]] = None):
    """
    Ingests vacancy metadata into the business unit demand database.
    If no payload is provided, triggers the public career portal scraper.
    """
    # 1. Fetch data from scraper if payload is missing or empty
    if not payload:
        try:
            try:
                from services.vacancy_scraper import AyalaVacancyScraper
            except ImportError:
                from .services.vacancy_scraper import AyalaVacancyScraper
            scraper = AyalaVacancyScraper()
            scraped_data = scraper.scrape_vacancies()
            payload = [
                JobIngestItem(
                    bu_name=item["bu_name"],
                    role=item["role"],
                    essential_skills=item["essential_skills"],
                    active_vacancies=item["active_vacancies"]
                )
                for item in scraped_data
            ]
        except Exception as err:
            import logging
            logger = logging.getLogger("axis_talent_intelligence.app")
            logger.error(f"Failed during career portal scraping sequence: {err}", exc_info=True)
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": f"Scraper execution failed: {str(err)}",
                    "data": []
                }
            )

    # 2. Database update transaction under global db_lock
    import logging
    logger = logging.getLogger("axis_talent_intelligence.app")
    
    async with db_lock:
        async with AsyncSessionLocal() as session:
            try:
                for item in payload:
                    stmt = select(BUDemand).where(
                        BUDemand.bu_name == item.bu_name,
                        BUDemand.role == item.role
                    )
                    result = await session.execute(stmt)
                    db_demand = result.scalars().first()
                    
                    if db_demand:
                        db_demand.vacancies = item.active_vacancies
                        db_demand.skills = item.essential_skills
                        logger.info(f"Updated demand for {item.bu_name} | {item.role} to {item.active_vacancies} vacancies.")
                    else:
                        new_demand = BUDemand(
                            bu_name=item.bu_name,
                            role=item.role,
                            vacancies=item.active_vacancies,
                            filled=0,
                            skills=item.essential_skills
                        )
                        session.add(new_demand)
                        logger.info(f"Created new demand record for {item.bu_name} | {item.role} with {item.active_vacancies} vacancies.")
                
                await session.commit()
            except Exception as e:
                await session.rollback()
                logger.error(f"Database ingestion transaction failed: {e}", exc_info=True)
                return JSONResponse(
                    status_code=500,
                    content={
                        "status": "error",
                        "message": "Database transaction failed, rolled back changes cleanly.",
                        "data": []
                    }
                )
                
    return {
        "status": "success",
        "message": f"Successfully processed vacancy ingestion for {len(payload)} roles.",
        "data": [
            {
                "bu_name": item.bu_name,
                "role": item.role,
                "vacancies": item.active_vacancies,
                "skills": item.essential_skills
            }
            for item in payload
        ]
    }


# --- System Controls ---

@app.post("/api/v1/ld/reset")
async def reset_database():
    """
    Resets the database tables and clears override states.
    """
    global db_pathway_overrides
    async with db_lock:
        db_pathway_overrides.clear()
        
        async with AsyncSessionLocal() as session:
            from sqlalchemy import text
            await session.execute(text("DELETE FROM talent_roster;"))
            await session.execute(text("DELETE FROM bu_demand;"))
            
            for t in seed_talents:
                db_t = TalentRoster(
                    id=t["id"],
                    name=t["name"],
                    role=t["role"],
                    target_bu=t["target_bu"],
                    readiness_score=t["readiness_score"],
                    status=t["status"],
                    academic_records=t["academic_records"],
                    certifications=t["certifications"],
                    projects=t.get("projects", []),
                    extracurriculars=t.get("extracurriculars", []),
                    gaps=t.get("gaps", [])
                )
                # Old passports were removed by the DELETE above. Leave the cache
                # empty; the background task below recomputes fresh ones.
                session.add(db_t)
                
            for bu in seed_bu_demand:
                db_bu = BUDemand(
                    bu_name=bu["bu_name"],
                    role=bu["role"],
                    vacancies=bu["vacancies"],
                    filled=bu["filled"],
                    skills=bu["skills"]
                )
                session.add(db_bu)
            await session.commit()
            
        # Reset vector engine and seed vectors
        vector_engine.clear()
        for t in seed_talents:
            vector_engine.register_candidate_vector(t)
        
        # Reset iPeople state
        db_ipeople["metrics"] = {
            "courses_tracked": 8,
            "avg_coverage": 50.0,
            "rising_demand": 6,
            "needs_realignment": 4
        }
        db_ipeople["matrix"] = [
            {"track": "BS CS", "Globe": 85, "BPI": 70, "Ayala Land": 60, "AC Energy": 40, "Ayala Health": 30},
            {"track": "BS DS", "Globe": 90, "BPI": 80, "Ayala Land": 50, "AC Energy": 30, "Ayala Health": 40},
            {"track": "BS Business", "Globe": 50, "BPI": 85, "Ayala Land": 80, "AC Energy": 40, "Ayala Health": 50},
            {"track": "BS EE", "Globe": 40, "BPI": 50, "Ayala Land": 65, "AC Energy": 85, "Ayala Health": 30},
            {"track": "BFA", "Globe": 60, "BPI": 30, "Ayala Land": 75, "AC Energy": 30, "Ayala Health": 35},
            {"track": "Nursing", "Globe": 20, "BPI": 30, "Ayala Land": 40, "AC Energy": 20, "Ayala Health": 90}
        ]
        db_ipeople["urgent_gaps"] = [
            {"id": "GAP001", "course": "PHIL104 - Ethics", "coverage": 35, "bu_target": "BPI", "skills_missing": "Ethical Data Modeling, Governance", "status": "Needs Realignment", "track": "BS CS"},
            {"id": "GAP002", "course": "HSC101 - Health Systems", "coverage": 40, "bu_target": "Ayala Health", "skills_missing": "Clinical Workflow Automation", "status": "Needs Realignment", "track": "Nursing"},
            {"id": "GAP003", "course": "EE201 - Circuits", "coverage": 45, "bu_target": "AC Energy", "skills_missing": "Smart Grid Load Management", "status": "Needs Realignment", "track": "BS EE"},
            {"id": "GAP004", "course": "CS302 - Cloud Basics", "coverage": 50, "bu_target": "Globe", "skills_missing": "Serverless Deployment, AWS Architecture", "status": "Needs Realignment", "track": "BS CS"}
        ]
        db_ipeople["proposals"] = []
        
    # Clear provider cooldowns and recompute passports in the background,
    # so the dashboard shows the 'processing' screen again after a reset.
    try:
        from agents.llm_chain import reset_breakers
    except ImportError:
        from .agents.llm_chain import reset_breakers
    reset_breakers()
    # Drop memoised course/skill mappings too, so a reset really is a clean
    # slate and the rebuild re-asks the model rather than replaying this
    # process's earlier answers.
    try:
        from agents.ontology_agent import clear_mapping_cache
    except ImportError:
        from .agents.ontology_agent import clear_mapping_cache
    clear_mapping_cache()
    INIT_STATUS.update({"ready": False, "phase": "processing", "done": 0, "total": 0})
    asyncio.create_task(_background_compute())
    
    return {"status": "success", "message": "Database reset completed."}

@app.post("/api/v1/ld/deploy_lms")
async def deploy_to_lms(req: Dict[str, Any]):
    """
    Mock endpoint to receive the generated upskilling pathway payload and deploy it to corporate LMS.
    """
    import logging
    logging.info(f"LMS | RECEIVED: Deploying pathway to corporate LMS: {req.get('routing', {}).get('routing_rationale')}")
    return {"status": "success", "message": "Pathway successfully dispatched to corporate LMS."}

# --- Explainability: show the candidate WHY they scored what they scored ------

@app.get("/api/v1/ld/talents/{talent_id}/explain")
async def explain_talent_score(talent_id: str):
    """
    Full audit trail for one candidate's match score: every BU considered, the
    exact text compared on each dimension, the raw score, the weight, and the
    contribution to the final number -- plus what they can do to raise it.
    Deterministic and cheap (no LLM call).
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(TalentRoster).filter(TalentRoster.id == talent_id))
        t_db = result.scalar_one_or_none()
        if not t_db:
            raise HTTPException(status_code=404, detail="Talent ID not found")

        candidate = _candidate_dict(t_db)
        bundle = t_db.passport_json
        if not bundle:
            bundle = await asyncio.to_thread(compute_passport_bundle, candidate)
            t_db.passport_json = bundle
            await session.commit()

    passport = dict(bundle["passport"])
    # The passport carries skills/skill_matrix; the raw record carries the
    # academic grades used for the Tier-2 veracity fallback.
    passport["academic_records"] = candidate.get("academic_records", [])
    passport["projects"] = candidate.get("projects", [])
    passport["extracurriculars"] = candidate.get("extracurriculars", [])

    explanation = await asyncio.to_thread(matchmaker.explain_match, passport)
    explanation["inputs"] = {
        "academic_records": candidate.get("academic_records", []),
        "certifications": candidate.get("certifications", []),
        "projects": candidate.get("projects", []),
        "extracurriculars": candidate.get("extracurriculars", []),
    }
    return explanation


@app.get("/explain/{talent_id}", response_class=HTMLResponse)
async def serve_score_explainer(talent_id: str):
    """Human-readable score breakdown page for a candidate."""
    html_path = Path(__file__).parent / "frontend" / "explain.html"
    if not html_path.exists():
        return HTMLResponse(content="<h1>explain.html not found</h1>", status_code=404)
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


# Serve HTML Dashboard
@app.get("/", response_class=HTMLResponse)
async def serve_dashboard():
    html_path = Path(__file__).parent / "frontend" / "dashboard.html"
    if not html_path.exists():
        return HTMLResponse(content="<h1>Dashboard file not found</h1>", status_code=404)
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))

# Serve static assets (logos, icons, images)
_frontend_path = Path(__file__).parent / "frontend"
if (_frontend_path / "assets").exists():
    app.mount("/assets", StaticFiles(directory=_frontend_path / "assets"), name="assets")
app.mount("/static", StaticFiles(directory=_frontend_path), name="static")

if __name__ == "__main__":
    import uvicorn
    import sys
    import os
    from pathlib import Path
    
    # Ensure the parent directory ('src') is in sys.path and PYTHONPATH
    # so that uvicorn and its reload/multiprocess subprocesses can import
    # 'axis_talent_intelligence' correctly.
    src_dir = str(Path(__file__).resolve().parent.parent)
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
        
    pythonpath = os.environ.get("PYTHONPATH", "")
    if pythonpath:
        os.environ["PYTHONPATH"] = f"{src_dir}{os.pathsep}{pythonpath}"
    else:
        os.environ["PYTHONPATH"] = src_dir

    # When running as a package/module, reference the full module path so
    # the reloader and multiprocess spawn can import the ASGI app correctly.
    uvicorn.run("axis_talent_intelligence.app:app", host="0.0.0.0", port=8000, reload=True)
