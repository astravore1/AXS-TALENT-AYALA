"""
Curriculum reference for AXIS course validation.

This is a REFERENCE list of known subjects (CpE program), used as a SOFT signal
when validating extracted academic records:

  - A course that fuzzy-matches an entry here is a KNOWN subject -> trusted.
  - A course that does NOT match is not automatically rejected (the list is not
    exhaustive, and other programs exist) -- it must instead pass the stricter
    "does this look like a real subject AND have a printed grade" checks.
  - Prose fragments like "consistently top" match nothing here and are rejected
    by the prose/grade guards in cv_extractor.

Add other programs' subjects to CURRICULUM_SUBJECTS as needed.
"""

from __future__ import annotations
import re
from typing import List

CPE_SUBJECTS: List[str] = [
    # Mathematics
    "Calculus 1", "Calculus 2", "Calculus 3", "Differential Equations",
    "Linear Algebra with Computer Application", "Discrete Mathematics",
    "Numerical Methods", "Engineering Data Analysis",
    "Mathematics in the Modern World",
    # Sciences
    "General Chemistry for Engineers (Lecture)",
    "General Chemistry for Engineers (Laboratory)",
    "Physics for Engineering", "Physics for Engineering Laboratory",
    "People and Earth's Ecosystem",
    # Core computing / CpE
    "Computer Engineering as a Discipline",
    "Programming Logic and Design", "Object Oriented Programming",
    "Data Structures and Algorithms", "Operating Systems",
    "Software Design", "Software Design Laboratory",
    "Logic Circuits and Design", "Logic Circuits and Design Laboratory",
    "Microprocessors", "Microprocessors Laboratory",
    "Introduction to HDL", "Embedded Systems", "Embedded Systems Laboratory",
    "Computer Architecture and Organization",
    "Computer Architecture and Organization Laboratory",
    "Digital Signal and Processing", "Digital Signal and Processing Laboratory",
    "Feedback and Control Systems",
    "Fundamentals of Mixed Signals and Sensors",
    "Computer-Aided Drafting",
    "Computer Engineering Drafting and Design",
    # Electrical / electronics
    "Fundamentals of Electrical Circuits",
    "Fundamentals of Electrical Circuits Laboratory",
    "Fundamentals of Electronic Circuits",
    "Fundamentals of Electronic Circuits Laboratory",
    # Networks / security
    "Data and Digital Communication 1", "Data and Digital Communications 2",
    "Computer Networks and Security 1", "Computer Networks and Security 2",
    "Cybersecurity and Cyberspace: An Introduction",
    "The Structures of Cyberspace: The Internet Backbone and Infrastructures",
    "Security Architecture and Security Management",
    # Data / AI
    "Applied Data Science", "Introduction to Artificial Intelligence",
    "Emerging Technologies in Computer Engineering",
    "Introduction to Biomedical Engineering",
    # Thesis / practice / professional
    "CpE Thesis 1", "CpE Thesis 2", "CpE Thesis 3",
    "CpE Practice and Design 1", "CpE Practice and Design 2",
    "CpE Practice and Design 3",
    "Methods of Research for CPE", "CpE Laws and Professional Practice",
    "Project Management", "Engineering Economics", "Technopreneurship 101",
    "Basic Occupational Safety and Health", "Seminars and Field Trips",
    # GE / NSTP / PE
    "The Contemporary World", "Understanding the Self",
    "Science, Technology and Society", "Art Appreciation", "Ethics",
    "Readings in Philippine History", "The Life and Works of Rizal",
    "Purposive Communication", "Gender and Society", "Great Books",
    "National Service Training Program 1", "National Service Training Program 2",
    "National Service Training Program 3", "National Service Training Program 4",
    "Physical Activities Toward Health and Fitness 1 (PATHFIT 1): Movement Competency Training",
    "Physical Activities Toward Health and Fitness 2 (PATHFIT 2): Exercise-Based Fitness Activities",
    "Physical Activities Toward Health and Fitness 3 (PATHFIT 3): Dance / Martial Arts",
    "Physical Activities Toward Health and Fitness 4 (PATHFIT 4): Group Exercise",
]

# All known subjects (extend with other programs later).
CURRICULUM_SUBJECTS: List[str] = list(CPE_SUBJECTS)


def _canon(s: str) -> str:
    """Lowercase, strip punctuation/extra spaces for tolerant comparison."""
    s = s.lower()
    s = re.sub(r"\(.*?\)", " ", s)          # drop parentheticals
    s = re.sub(r"[^a-z0-9 ]+", " ", s)      # drop punctuation
    return re.sub(r"\s+", " ", s).strip()


_CANON_SET = {_canon(x) for x in CURRICULUM_SUBJECTS}
# significant tokens per subject, for partial matching
_CANON_LIST = [(_canon(x), x) for x in CURRICULUM_SUBJECTS]


def is_known_subject(course: str) -> bool:
    """
    True if `course` plausibly matches a subject in the curriculum reference.
    Tolerant of abbreviations, casing, and trailing section codes.
    """
    c = _canon(course)
    if not c:
        return False
    if c in _CANON_SET:
        return True
    # containment either way (e.g. "Calculus 1" vs "Calculus 1 Lecture")
    for canon, _orig in _CANON_LIST:
        if c == canon or c in canon or canon in c:
            return True
    return False
