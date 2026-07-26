import os
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import declarative_base
from sqlalchemy import Column, String, Float, Integer, JSON

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///./axis_talent.db")

engine = create_async_engine(DATABASE_URL, echo=False)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

Base = declarative_base()

class TalentRoster(Base):
    __tablename__ = "talent_roster"
    
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    role = Column(String, nullable=False)
    target_bu = Column(String, nullable=False)
    readiness_score = Column(Float, nullable=False)
    status = Column(String, nullable=False)
    academic_records = Column(JSON, nullable=False)
    certifications = Column(JSON, nullable=False)
    gaps = Column(JSON, nullable=True)
    projects = Column(JSON, nullable=True)
    extracurriculars = Column(JSON, nullable=True)
    pathway_overrides = Column(JSON, nullable=True)
    # ISO date (YYYY-MM-DD) the candidate STARTED their 4-week sprint. NULL means
    # "assessed but not scheduled yet" -- the L&D Gantt shows a Start pathway
    # button for those. Set explicitly rather than at registration, so a
    # candidate assessed in January but starting in March gets real dates
    # instead of a timeline that silently began without them.
    sprint_started_at = Column(String, nullable=True)
    # Cached result of the agent pipeline: {"passport": {...}, "pathway": [...]}.
    # Computed on write (seed/add/reassess/reset) and read back on GET endpoints
    # so dashboard loads never re-run the AI.
    passport_json = Column(JSON, nullable=True)

class LedgerSettings(Base):
    """Editable cost assumptions behind the Enterprise Financial & Velocity Ledger.

    Single row (id=1). These used to be magic numbers buried in the analytics
    endpoint, which made the ROI figure impossible to audit or adjust. Storing
    them here lets an admin change the assumptions and lets the breakdown page
    show exactly which rate produced which peso figure.
    """
    __tablename__ = "ledger_settings"

    id = Column(Integer, primary_key=True)
    # Cost avoided each time a candidate is redeployed internally instead of
    # hired externally (agency fee, advertising, screening, onboarding ramp).
    recruitment_cost_php = Column(Float, nullable=False, default=200000.0)
    # A learning module is priced as (hours x hourly rate) so the breakdown can
    # show the derivation instead of an unexplained lump sum.
    module_hours = Column(Float, nullable=False, default=40.0)
    hourly_rate_php = Column(Float, nullable=False, default=2900.0)
    # What running the platform costs over the same period; the ROI denominator.
    platform_cost_php = Column(Float, nullable=False, default=150000.0)


class BUDemand(Base):
    __tablename__ = "bu_demand"
    
    bu_name = Column(String, primary_key=True)
    role = Column(String, primary_key=True)
    vacancies = Column(Integer, nullable=False)
    filled = Column(Integer, nullable=False)
    skills = Column(JSON, nullable=False)
