"""
CV / Transcript extraction service for AXIS.

Accepts PDF ONLY (one file per slot) — PDFs carry a text layer, so extraction is
reliable and needs no OCR install.

Pipeline:
    1. TEXT   : pdfplumber pulls the text layer.
    2. STRUCTURE: the shared LLM chain (Gemini -> Groq -> OpenAI + circuit
       breaker) turns text into structured data; an offline regex/keyword parser
       takes over if no provider answers.
    3. VALIDATE: extracted courses must have a REAL printed grade and look like a
       genuine subject (checked against the curriculum reference). Anything else
       is dropped.

Grade sourcing rule:
    Grades are taken from the CV if it actually contains them; otherwise from the
    transcript. If NEITHER document has printed grades, academic records are left
    BLANK. Nothing is ever invented.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional, Tuple
from pydantic import BaseModel, Field

# --- Optional dependencies ----------------------------------------------------
try:
    import pdfplumber
    HAS_PDF = True
except Exception:
    HAS_PDF = False

try:
    from services.curriculum import is_known_subject
except ImportError:
    try:
        from .curriculum import is_known_subject
    except ImportError:
        def is_known_subject(_c: str) -> bool:  # graceful if the file is missing
            return False

try:
    from agents.llm_chain import generate_structured
except ImportError:
    try:
        from .llm_chain import generate_structured  # pragma: no cover
    except ImportError:
        from ..agents.llm_chain import generate_structured


class CVExtractionError(Exception):
    """Raised for invalid file types or unreadable files (-> HTTP 400)."""


# --- Structured output schemas ------------------------------------------------
class _Course(BaseModel):
    course: str = Field(..., description="Course or subject name exactly as printed.")
    grade: float = Field(..., description="Grade normalized to 0.0-1.0 (1.0 = best).")

class _Cert(BaseModel):
    skill: str = Field(..., description="Skill or certification name.")
    score: float = Field(default=0.0, description="Deprecated; always 0. Certifications are not scored.")

class CVExtraction(BaseModel):
    """CV / RESUME: name, skills, and (only if genuinely printed) course grades."""
    name: str = Field(..., description="Full candidate name.")
    certifications: List[_Cert] = Field(default_factory=list)
    projects: List[str] = Field(default_factory=list, description="Descriptions of major projects, capstones, or thesis work.")
    extracurriculars: List[str] = Field(default_factory=list, description="Organizational memberships, clubs, or leadership roles.")
    academic_records: List[_Course] = Field(
        default_factory=list,
        description="ONLY courses with a grade actually printed in the CV. "
                    "Most resumes have none -- in that case return an empty list.")

class TranscriptExtraction(BaseModel):
    """TRANSCRIPT (TOR): course grades."""
    name: str = Field(default="", description="Full student name, if printed.")
    academic_records: List[_Course] = Field(default_factory=list)


# --- Known skill keywords for the OFFLINE fallback parser ---------------------
# Only used when no LLM provider answers. Longer names must come before their
# substrings (e.g. "Node.js" before "Java") so the longest match wins.
_SKILL_KEYWORDS = [
    # Languages
    "TypeScript", "JavaScript", "Python", "Java", "C++", "C#", "Golang", "Go",
    "Ruby", "PHP", "Swift", "Kotlin", "Scala", "Rust", "R Programming", "MATLAB",
    # Frontend
    "React Native", "React", "Angular", "Vue", "Next.js", "Svelte",
    "HTML", "CSS", "Tailwind", "Bootstrap", "jQuery",
    # Backend / runtime
    "Node.js", "NestJS", "Express", "Django", "Flask", "FastAPI",
    "Spring Boot", "Spring", ".NET", "Laravel", "Rails",
    # Cloud / infra / devops
    "AWS Lambda", "AWS", "Azure", "GCP", "Google Cloud", "Cloud Architecture",
    "Terraform", "IaC", "Infrastructure-as-Code", "Docker", "Kubernetes",
    "CI/CD", "Jenkins", "GitHub Actions", "Ansible", "Serverless",
    "Microservices", "ECS", "EC2", "S3", "Cloudflare", "Nginx",
    # Data / databases
    "PostgreSQL", "MySQL", "MongoDB", "Redis", "SQL", "NoSQL", "Oracle",
    "Elasticsearch", "Cassandra", "DynamoDB", "Snowflake", "BigQuery",
    "Data Pipelines", "Data Engineering", "ETL", "Spark", "PySpark", "Hadoop",
    "Airflow", "Kafka", "RabbitMQ", "Data Warehousing", "Data Modeling",
    # Analytics / ML
    "Machine Learning", "Deep Learning", "TensorFlow", "PyTorch", "Pandas",
    "NumPy", "Scikit-learn", "Data Analysis", "Data Visualization",
    "Tableau", "Power BI", "Looker", "Excel", "Statistics",
    # Business / finance
    "Financial Risk Analysis", "Financial Analysis", "Risk Management",
    "Accounting", "Auditing", "Budget Estimation", "Forecasting",
    "Business Analysis", "Market Research",
    # Practices / soft
    "Agile Methodologies", "Agile", "Scrum Master", "Scrum", "Kanban", "Jira",
    "Team Leadership", "Stakeholder Management", "Project Management",
    "Mentoring", "Code Review", "System Design", "REST API", "GraphQL",
    "Unit Testing", "Test Automation", "Cybersecurity", "Networking",
    "Linux", "Git", "Technical Writing",
]

# --- Step 1: raw text (PDF only) ---------------------------------------------
_PDF_MAGIC = b"%PDF"

def _text_from_pdf(data: bytes, label: str) -> str:
    if not HAS_PDF:
        raise CVExtractionError(
            "PDF support is not installed on the server (pip install pdfplumber)."
        )
    import io
    parts: List[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            parts.append(page.extract_text() or "")
    text = "\n".join(parts).strip()
    if not text:
        raise CVExtractionError(
            f"{label}: this PDF has no readable text layer (it looks like a scan "
            f"or photo). Please upload a text-based PDF."
        )
    return text

def _file_to_text(filename: str, content_type: str, data: bytes, label: str) -> str:
    """Validate the file is a real PDF and return its text."""
    if not data:
        raise CVExtractionError(f"{label}: empty file.")
    is_pdf = (data[:4] == _PDF_MAGIC
              or (filename or "").lower().endswith(".pdf")
              or "pdf" in (content_type or ""))
    if not is_pdf:
        raise CVExtractionError(f"{label}: only PDF files are accepted.")
    if data[:4] != _PDF_MAGIC:
        raise CVExtractionError(f"{label}: this file is not a valid PDF.")
    return _text_from_pdf(data, label)


# --- Step 2a: structure via the LLM chain ------------------------------------
def _llm_cv(text: str, label: str) -> Dict[str, Any]:
    """CV/RESUME -> name + skills, plus grades ONLY if genuinely printed."""
    prompt = f"""
You are parsing a candidate's CV / RESUME.

Extract:
- name: the candidate's full name.
- certifications: every technical skill, tool, framework, language, or formal
  certification the CV actually mentions. Use the exact names printed (e.g.
  "React", "Docker", "AWS", "OSCP", "AWS Certified Solutions Architect"). For a
  technical SKILL/tool/language, give a modest proficiency score 0.6-0.85 based
  on evidence (0.85 = years of hands-on use; 0.7 = listed skill). For a FORMAL
  CERTIFICATION (name contains "Certified"/"Certificate", or is a known cert like
  OSCP, CEH, CISSP, PMP), set score to 0 — certifications are credentials, not
  rated proficiencies.
- projects: a list of string descriptions for major projects, capstones, thesis, or significant system implementations.
- extracurriculars: a list of strings for organizational memberships, clubs, hackathons, or leadership roles.
- academic_records: ONLY courses that have an ACTUAL numeric grade printed next
  to them in this CV. Normalize to 0.0-1.0 (1.0 = best): percentage/100;
  4.0-GPA/4.0; Philippine 1.00-5.00 where 1.00 is HIGHEST (1.00 -> ~1.0,
  1.25 -> ~0.94, 3.00 -> ~0.5, 5.00 -> 0.0).

CRITICAL RULES:
- Most resumes contain NO course grades. If this one has none, return an EMPTY
  academic_records list. NEVER invent a course. NEVER invent a grade.
- Do not turn prose, honors, achievements, job titles, or descriptions into
  courses. A degree name alone (e.g. "BS Computer Science") is NOT a course.
- Do not invent skills that are absent from the text.

Return ONLY the structured object.

CV TEXT:
---
{text[:6000]}
---
""".strip()
    return generate_structured(prompt, CVExtraction, label=label).model_dump()


def _llm_transcript(text: str, label: str) -> Dict[str, Any]:
    """TRANSCRIPT -> course grades only."""
    prompt = f"""
You are parsing an academic TRANSCRIPT OF RECORDS (TOR).

Extract:
- name: the student's full name if printed (else empty string).
- academic_records: each course/subject that has an ACTUAL printed grade,
  normalized to 0.0-1.0 where 1.0 is best. Convert the scale correctly:
    * percentage (e.g. 92) -> 0.92
    * 4.0-GPA scale        -> value / 4.0
    * Philippine 1.00-5.00 -> 1.00 is HIGHEST, 5.00 is failing. So 1.00 -> ~1.0,
      1.25 -> ~0.94, 3.00 -> ~0.5, 5.00 -> 0.0.

CRITICAL RULES:
- Only include a course if a real grade is printed next to it in the text.
- Some uploads are just a LIST OF SUBJECTS / curriculum with NO grades at all.
  In that case return an EMPTY academic_records list. Do not attach guessed
  grades to a bare list of subject names.
- If the document contains NO course grades at all, return an EMPTY
  academic_records list. NEVER invent a course, and NEVER invent a grade.
- Do not turn prose, honors, or descriptions into courses.

Return ONLY the structured object.

TRANSCRIPT TEXT:
---
{text[:6000]}
---
""".strip()
    return generate_structured(prompt, TranscriptExtraction, label=label).model_dump()


# --- Anti-hallucination grounding --------------------------------------------
_PROSE_RE = re.compile(
    r"\b(consistently|excellent|outstanding|top|honors?|dean'?s|award|good|strong|"
    r"overall|average|gwa|summary|experience|skills?|proficient|passionate)\b",
    re.IGNORECASE)

def _grade_is_printed_near(course: str, source_text: str) -> bool:
    """
    True only if a GRADE-SHAPED number is printed for this course in the ORIGINAL
    document -- and is NOT part of a course title ("Calculus 1", "CpE Thesis 2").

    A grade must look like a grade: a decimal (1.25), a percentage (92%), or a
    value after an explicit ':' / '-' separator. Bare integers are rejected,
    because they are almost always course numbers or unit counts.

    This is the guard that defeats a grade-less curriculum / list-of-subjects
    upload: those have course names but no grade-shaped numbers, so nothing
    passes and academic records correctly come back blank.
    """
    c_canon = _canon_light(course)
    if not c_canon:
        return False

    grade_re = re.compile(
        r"(?<![\w.])(?:"
        r"(?P<dec>\d{1,2}\.\d{1,2})"          # 1.25 / 92.5
        r"|(?P<pct>\d{1,3})\s*%"              # 92%
        r"|[:\-]\s*(?P<sep>\d{1,3}(?:\.\d{1,2})?)"  # : 0.88   - 92
        r")(?![\w.])"
    )

    for raw in source_text.splitlines():
        line = raw.strip().lstrip("*•- ").strip()
        if not line:
            continue
        # The course must be THIS line's subject, not merely a substring of some
        # other line (prevents "Calculus 1" borrowing the 2 from "Calculus 2").
        line_canon = _canon_light(line)
        if not line_canon.startswith(c_canon):
            continue
        # Strip the course title off the RAW line; only what's LEFT can be a grade.
        # Walk the raw line until we've consumed as many alphanumerics as the
        # canonical course name has, so "Calculus 1" eats its own trailing "1".
        need = len(c_canon.replace(" ", ""))
        seen = 0
        idx = 0
        for idx, ch in enumerate(line):
            if ch.isalnum():
                seen += 1
            if seen >= need:
                break
        residue = line[idx + 1:]
        m = grade_re.search(residue)
        if not m:
            continue
        tok = m.group("dec") or m.group("pct") or m.group("sep")
        if tok is None:
            continue
        val = float(tok)
        if 1900 <= val <= 2100:      # a year, not a grade
            continue
        if 0.0 <= val <= 100.0:
            return True
    return False

def _canon_light(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def _ground_courses(records: List[Dict[str, Any]], source_text: str) -> List[Dict[str, Any]]:
    """
    Keep a course ONLY if:
      1. its name actually appears in the source document,
      2. it isn't prose/honors filler,
      3. a real grade number is printed next to it in the source, and
      4. it looks like a subject (known curriculum entry, or a plausible name).
    Everything else is dropped -- this is what killed 'consistently top:0.1' and
    what stops a grade-less list of subjects from getting invented grades.
    """
    low = _canon_light(source_text)
    clean: List[Dict[str, Any]] = []
    seen = set()
    for r in records or []:
        course = str(r.get("course", "")).strip(" .:-")
        if not course or len(course) < 3 or len(course.split()) > 12:
            continue
        if _PROSE_RE.search(course):
            continue
        if _canon_light(course) not in low:          # must exist in the document
            continue
        if not _grade_is_printed_near(course, source_text):   # must have a real grade
            continue
        try:
            grade = float(r.get("grade"))
        except (TypeError, ValueError):
            continue
        if not (0.0 <= grade <= 1.0):
            continue
        # Known curriculum subject OR a plausibly-formatted subject name.
        if not (is_known_subject(course) or re.match(r"^[A-Za-z][A-Za-z0-9 /&:\.\-\(\)]+$", course)):
            continue
        key = _canon_light(course)
        if key in seen:
            continue
        seen.add(key)
        clean.append({"course": course, "grade": round(grade, 2)})
    return clean


# --- Step 2b: offline regex / keyword fallback -------------------------------
def _norm_grade(raw: str) -> float:
    """
    Best-effort normalize a grade token to 0.0-1.0 (1.0 = best).
    NOTE: the 1.0-5.0 range is ambiguous offline (a US 4.0-GPA and a Philippine
    1.00-5.00 grade overlap and mean opposite things). Since this is a PH-context
    system, we default that range to the PH scale (1.00 = best -> invert). The
    LLM path disambiguates properly; offline results should be reviewed.
    """
    raw = raw.strip().rstrip("%")
    try:
        v = float(raw)
    except ValueError:
        return 0.8
    if v > 5:            # percentage-like (e.g. 85)
        return max(0.0, min(1.0, v / 100.0))
    if v <= 1.0:         # already 0-1
        return v
    # 1.0 < v <= 5.0 : Philippine 1(best)-5(worst) scale -> invert
    return round(max(0.0, min(1.0, (5.0 - v) / 4.0)), 2)

def _kw_present(kw: str, text: str) -> bool:
    """Word-boundary match for alphanumeric keywords; substring for symbol ones
    (e.g. C++). Avoids 'R' matching the 'r' inside 'Structures'."""
    if re.fullmatch(r"[A-Za-z0-9 ]+", kw):
        return re.search(r"(?<![A-Za-z0-9])" + re.escape(kw) + r"(?![A-Za-z0-9])",
                         text, re.IGNORECASE) is not None
    return kw.lower() in text.lower()

def _offline_name(text: str) -> str:
    m = re.search(r"name[ \t]*[:\-][ \t]*([A-Z][A-Za-z.\-']+(?:[ \t]+[A-Z][A-Za-z.\-']+){1,3})",
                  text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    for line in text.splitlines():
        s = line.strip()
        if 2 <= len(s.split()) <= 4 and re.fullmatch(r"[A-Za-z.\-'’ ]{4,50}", s):
            return s
    return ""

import re as _re_cert

# Formal certifications get NO proficiency rating (they're credentials, not a
# measurable skill level). Everything else is a technical skill and IS rated.
_CERT_PATTERNS = _re_cert.compile(
    r"\b(certified|certificate|certification|oscp|osce|ceh|cissp|cisa|cism|"
    r"comptia|security\+|network\+|a\+|pmp|prince2|itil|ccna|ccnp|ccie|"
    r"aws certified|azure|gcp professional|scrum master|six sigma|togaf)\b",
    _re_cert.IGNORECASE,
)

# Default rating for a listed technical skill (modest; skills aren't certs).
_SKILL_DEFAULT_SCORE = 0.7


def _is_certificate(name: str) -> bool:
    return bool(_CERT_PATTERNS.search(name or ""))


def _classify_and_rate(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tag each item skill vs certification. Skills keep/receive a numeric
    rating; certificates are recorded WITHOUT a score."""
    out = []
    for it in items or []:
        name = str(it.get("skill", "")).strip()
        if not name:
            continue
        if _is_certificate(name):
            out.append({"skill": name, "kind": "certification", "score": 0.0})
        else:
            sc = it.get("score")
            try:
                sc = float(sc)
            except (TypeError, ValueError):
                sc = 0.0
            if sc <= 0.0:
                sc = _SKILL_DEFAULT_SCORE
            out.append({"skill": name, "kind": "skill", "score": round(sc, 2)})
    return out


def _offline_skills(text: str) -> List[Dict[str, Any]]:
    """Keyword scan for the CV. Longest match wins; no invention.
    Skills are rated with a modest default; certificates are not rated."""
    certs: List[Dict[str, Any]] = []
    seen = set()
    for kw in _SKILL_KEYWORDS:  # ordered longest-first for overlapping names
        if kw.lower() in seen:
            continue
        if _kw_present(kw, text):
            if any(kw.lower() in s and kw.lower() != s for s in seen):
                continue
            seen.add(kw.lower())
            if _is_certificate(kw):
                certs.append({"skill": kw, "kind": "certification", "score": 0.0})
            else:
                certs.append({"skill": kw, "kind": "skill", "score": _SKILL_DEFAULT_SCORE})
    return certs[:20]

def _offline_courses(text: str) -> List[Dict[str, Any]]:
    """
    Pull 'course <grade>' pairs. A grade must be an explicit DECIMAL (1.25),
    a PERCENTAGE (92%), or follow a ':' / '-' separator. A bare trailing integer
    is NOT accepted, because "Calculus 1" / "CpE Thesis 2" end in a course
    number, not a grade. A grade-less list of subjects therefore yields [].
    """
    out: List[Dict[str, Any]] = []
    patterns = [
        # "Database Systems 1.25"  /  "Calculus 1 1.75"   (decimal grade)
        r"^(?P<c>[A-Za-z][A-Za-z0-9 /&\.\-\(\)]{2,60}?)\s+(?P<g>\d{1,2}\.\d{1,2})\s*$",
        # "Calculus 92%"  /  "Calculus 92 %"              (percentage)
        r"^(?P<c>[A-Za-z][A-Za-z0-9 /&\.\-\(\)]{2,60}?)\s+(?P<g>\d{1,3})\s*%\s*$",
        # "Database Systems: 0.85"  /  "Calculus - 92"    (explicit separator)
        r"^(?P<c>[A-Za-z][A-Za-z0-9 /&\.\-\(\)]{2,60}?)\s*[:\-]\s*(?P<g>\d{1,3}(?:\.\d{1,2})?)%?\s*$",
    ]
    for raw in text.splitlines():
        line = raw.strip().lstrip("*•- ").strip()
        if not line:
            continue
        for pat in patterns:
            m = re.match(pat, line)
            if not m:
                continue
            course = m.group("c").strip(" .:-")
            if _PROSE_RE.search(course):
                break
            if re.search(r"\b(gwa|average|total|units?|semester|year)\b", course, re.IGNORECASE):
                break
            if len(course) < 3 or len(course.split()) > 10:
                break
            val = float(m.group("g"))
            if 1900 <= val <= 2100:      # a year, not a grade
                break
            out.append({"course": course, "grade": _norm_grade(m.group("g"))})
            break
    return out[:20]


# --- Orchestrator ------------------------------------------------------------
def _to_pair_string(items: List[Dict[str, Any]], key: str, val: str) -> str:
    return ", ".join(f"{i[key]}:{round(float(i[val]), 2)}" for i in items if i.get(key))


def _certs_display(items: List[Dict[str, Any]]) -> str:
    """Skills show a rating; certificates show as names only."""
    skills = [i for i in items if i.get("kind") != "certification"]
    certs = [i for i in items if i.get("kind") == "certification"]
    parts = []
    if skills:
        parts.append(", ".join(f"{i['skill']}:{i.get('score', 0.7):.2f}" for i in skills))
    if certs:
        parts.append("Certs: " + ", ".join(i["skill"] for i in certs))
    return "  |  ".join(parts)


def extract_documents(cv: Optional[Tuple[str, str, bytes]] = None,
                      transcript: Optional[Tuple[str, str, bytes]] = None,
                      mode: str = "ai") -> Dict[str, Any]:
    """
    Extract from a CV and/or a transcript (each a PDF: filename, content_type, bytes).

    Grade sourcing rule:
      1. Use grades from the CV if it genuinely contains printed grades.
      2. Otherwise use grades from the transcript.
      3. If NEITHER has printed grades, leave academic_records EMPTY.
    Skills come from whichever document lists them (usually the CV).
    Nothing is ever invented.
    """
    if not cv and not transcript:
        raise CVExtractionError("Upload a CV and/or a transcript (PDF).")

    use_ai = (mode or "ai").lower() != "offline"
    ai_requested = use_ai
    fell_back_to_offline = False

    name = ""
    certifications: List[Dict[str, Any]] = []
    projects: List[str] = []
    extracurriculars: List[str] = []
    cv_courses: List[Dict[str, Any]] = []
    tor_courses: List[Dict[str, Any]] = []
    sources: Dict[str, str] = {}
    notes: List[str] = []
    grade_source = None

    # --- CV: skills + name + grades IF printed ---
    if cv:
        cv_text = _file_to_text(cv[0], cv[1], cv[2], "CV")
        parsed = None
        if use_ai:
            try:
                parsed = _llm_cv(cv_text, label=f"CV[{cv[0][:20]}]")
            except Exception:
                parsed = None
                fell_back_to_offline = True
        if parsed is not None:
            certifications = parsed.get("certifications") or []
            projects = parsed.get("projects") or []
            extracurriculars = parsed.get("extracurriculars") or []
            name = (parsed.get("name") or "").strip()
            cv_courses = parsed.get("academic_records") or []
            sources["cv"] = "ai"
        else:
            certifications = _offline_skills(cv_text)
            name = _offline_name(cv_text)
            cv_courses = _offline_courses(cv_text)
            sources["cv"] = "offline"
        # Skills get a rating; certificates do not.
        certifications = _classify_and_rate(certifications)
        # Grades must be genuinely printed in the CV to count.
        cv_courses = _ground_courses(cv_courses, cv_text)
        if not certifications:
            notes.append("No skills detected in the CV.")

    # --- TRANSCRIPT: grades ---
    if transcript:
        tr_text = _file_to_text(transcript[0], transcript[1], transcript[2], "Transcript")
        parsed = None
        if use_ai:
            try:
                parsed = _llm_transcript(tr_text, label=f"TOR[{transcript[0][:20]}]")
            except Exception:
                parsed = None
                fell_back_to_offline = True
        if parsed is not None:
            tor_courses = parsed.get("academic_records") or []
            if not name:
                name = (parsed.get("name") or "").strip()
            sources["transcript"] = "ai"
        else:
            tor_courses = _offline_courses(tr_text)
            if not name:
                name = _offline_name(tr_text)
            sources["transcript"] = "offline"
        tor_courses = _ground_courses(tor_courses, tr_text)

    # --- Apply the sourcing rule: CV first, then transcript, else blank ---
    if cv_courses:
        academic = cv_courses
        grade_source = "cv"
    elif tor_courses:
        academic = tor_courses
        grade_source = "transcript"
    else:
        academic = []
        grade_source = None
        if transcript:
            notes.append("No printed course grades found in either document "
                         "(a list of subjects without grades doesn't count) — "
                         "academic records left blank.")
        else:
            notes.append("No transcript uploaded and no grades printed in the CV — "
                         "academic records left blank.")

    return {
        "name": name,
        "academic_records": academic,
        "certifications": certifications,
        "projects": projects,
        "extracurriculars": extracurriculars,
        "courses_str": _to_pair_string(academic, "course", "grade"),
        "certs_str": _certs_display(certifications),
        "sources": sources,
        "grade_source": grade_source,
        "ai_requested": ai_requested,
        "used_offline_fallback": fell_back_to_offline,
        # Precise per-document accounting so the UI never over-claims.
        "ai_parts": [k.upper() for k, v in sources.items() if v == "ai"],
        "offline_parts": [k.upper() for k, v in sources.items() if v == "offline"],
        "engine": ("offline" if not ai_requested
                   else ("mixed" if (fell_back_to_offline and any(v == "ai" for v in sources.values()))
                         else ("offline (AI unavailable)" if fell_back_to_offline else "ai"))),
        "note": " ".join(notes) if notes else
                f"Auto-filled (grades from {grade_source}) — please review before registering.",
    }


# Backwards-compatible single-file entry point (treated as a CV).
def extract_cv_bytes(filename: str, content_type: str, data: bytes) -> Dict[str, Any]:
    return extract_documents(cv=(filename, content_type, data))
