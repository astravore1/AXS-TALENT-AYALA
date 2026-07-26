"""
Loads API keys from a .env file into environment variables.

Setup (one time):
    pip install python-dotenv

Usage in your code:
    from config import OPENROUTER_API_KEY, OPENROUTER_MODEL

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

# AXIS routes all LLM traffic through OpenRouter. OPENROUTER_MODEL picks the
# upstream model (e.g. "openai/gpt-4o-mini", "google/gemini-2.5-flash") without
# needing another key or SDK.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "inclusionai/ling-3.0-flash:free")


def check_keys():
    problems = []
    for name, value in {
        "OPENROUTER_API_KEY": OPENROUTER_API_KEY,
    }.items():
        if not value or value in ("replace", "your-openrouter-key-here"):
            problems.append(name)
    if problems:
        print(f"[config] Warning: these keys are not set yet: {', '.join(problems)}")
        print(f"[config] Edit your .env file at: {env_path}")


if __name__ == "__main__":
    check_keys()
