"""
Loads API keys from a .env file into environment variables.

Setup (one time):
    pip install python-dotenv

Usage in your code:
    from config import GEMINI_API_KEY, GROQ_API_KEY, OPENAI_API_KEY

This finds the .env file sitting NEXT TO this config.py, no matter
which folder you run python from.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Look for .env in the same directory as this file (not the current
# working directory), so it works no matter where you run python from.
env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=env_path)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")


def check_keys():
    problems = []
    for name, value in {
        "GEMINI_API_KEY": GEMINI_API_KEY,
        "GROQ_API_KEY": GROQ_API_KEY,
        "OPENAI_API_KEY": OPENAI_API_KEY,
    }.items():
        if not value or value in ("replace", "your-groq-key-here"):
            problems.append(name)
    if problems:
        print(f"[config] Warning: these keys are not set yet: {', '.join(problems)}")
        print(f"[config] Edit your .env file at: {env_path}")


if __name__ == "__main__":
    check_keys()
