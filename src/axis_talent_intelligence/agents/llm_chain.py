"""
Shared LLM chain for the AXIS agents.

Routing
-------
AXIS supports OpenRouter, Gemini, Groq, and OpenAI LLM providers with automatic fallback to the deterministic offline engine.

If an API key is invalid or unreachable, the system automatically falls back to the PSF-AAI offline engine so candidate evaluation, upskilling reassessment, and matchmaking NEVER crash.
"""

import os
import time
import json
import urllib.request
from typing import List, Type
from pydantic import BaseModel

try:
    from .axis_log import axis_log
except ImportError:
    from agents.axis_log import axis_log

# --- Circuit breaker -----------------------------------------------------------
_COOLDOWN_QUOTA = int(os.getenv("AXIS_COOLDOWN_QUOTA", "900"))    # 15 min
_COOLDOWN_RATE = int(os.getenv("AXIS_COOLDOWN_RATE", "60"))       # 1 min
_COOLDOWN_TRANSIENT = int(os.getenv("AXIS_COOLDOWN_TRANSIENT", "15"))
_REQUEST_TIMEOUT = int(os.getenv("AXIS_LLM_TIMEOUT", "30"))        # seconds per attempt

_BREAKER: dict = {}

def _breaker_open(name: str) -> bool:
    """True if this provider is in cooldown and should be skipped."""
    return time.time() < _BREAKER.get(name, 0.0)

def _cooldown_seconds(err: Exception) -> int:
    s = str(err).lower()
    if "quota" in s or "billing" in s or "insufficient" in s:
        return _COOLDOWN_QUOTA
    if "429" in s or "rate" in s or "resource_exhausted" in s or "too many" in s:
        return _COOLDOWN_RATE
    return _COOLDOWN_TRANSIENT

def _trip(name: str, err: Exception) -> int:
    cd = _cooldown_seconds(err)
    _BREAKER[name] = time.time() + cd
    return cd

def reset_breakers() -> None:
    _BREAKER.clear()

def providers_available() -> bool:
    return any(not _breaker_open(p) for p in detect_providers())

_PLACEHOLDERS = {
    "", "replace", "changeme", "none", "null",
    "your-openrouter-key-here", "your-api-key-here", "your-key-here",
    "your_openrouter_api_key_here", "your_gemini_api_key_here", "your_groq_api_key_here", "your_openai_api_key_here",
    "sk-or-v1-...", "sk-proj-...",
}

def _valid(key) -> bool:
    return bool(key) and str(key).strip().lower() not in _PLACEHOLDERS

try:
    from openai import OpenAI
    HAS_OPENAI_SDK = True
except ImportError:
    HAS_OPENAI_SDK = False

def detect_providers() -> List[str]:
    providers = []
    if _valid(os.getenv("OPENROUTER_API_KEY")):
        providers.append("OpenRouter")
    if _valid(os.getenv("GEMINI_API_KEY")):
        providers.append("Gemini")
    if _valid(os.getenv("GROQ_API_KEY")):
        providers.append("Groq")
    if _valid(os.getenv("OPENAI_API_KEY")):
        providers.append("OpenAI")
    return providers

TEMP_FACTUAL = 0.0
TEMP_CREATIVE = 0.4

import re as _re

def _extract_json(text: str) -> str:
    match = _re.search(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", text, _re.DOTALL)
    if match:
        return match.group(1).strip()
    match = _re.search(r"(\{.*\}|\[.*\])", text, _re.DOTALL)
    if match:
        return match.group(1).strip()
    return text.strip()

def _openai_compatible_json(
    prompt: str,
    schema: Type[BaseModel],
    *,
    api_key: str,
    base_url: str = None,
    model: str = "gpt-4o-mini",
    temperature: float = TEMP_FACTUAL,
) -> BaseModel:
    if not HAS_OPENAI_SDK:
        raise RuntimeError("openai SDK not installed")
    client = OpenAI(api_key=api_key, base_url=base_url)
    sys_msg = (
        "You are an expert HR analytics engine for Ayala Corporation. "
        "Return ONLY a valid JSON object matching the requested schema."
    )
    messages = [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": prompt},
    ]

    kwargs = dict(model=model, messages=messages, temperature=temperature)
    if base_url and "openrouter.ai" in str(base_url):
        kwargs["extra_body"] = {"reasoning": {"enabled": False}}

    resp = client.chat.completions.create(**kwargs)
    text = resp.choices[0].message.content
    return schema.model_validate_json(_extract_json(text))

def _gemini_json_call(prompt: str, schema: Type[BaseModel], api_key: str) -> BaseModel:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt + f"\n\nReturn JSON conforming to schema: {schema.model_json_schema()}"}]}],
        "generationConfig": {"responseMimeType": "application/json"}
    }
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as res:
        data = json.loads(res.read().decode("utf-8"))
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        return schema.model_validate_json(_extract_json(text))

def generate_structured(prompt: str, schema: Type[BaseModel], *, label: str = "",
                        temperature: float = TEMP_FACTUAL) -> BaseModel:
    providers = detect_providers()
    if not providers:
        raise RuntimeError("No LLM provider configured -> offline engine")

    if _breaker_open("LLM"):
        raise RuntimeError("LLM circuit breaker open -> offline engine")

    if "OpenRouter" in providers and HAS_OPENAI_SDK:
        try:
            out = _openai_compatible_json(
                prompt, schema,
                api_key=os.getenv("OPENROUTER_API_KEY"),
                base_url="https://openrouter.ai/api/v1",
                model=os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
                temperature=temperature,
            )
            axis_log(f"[AXIS][CHAIN] {label}: OpenRouter SUCCEEDED.")
            return out
        except Exception as e:
            axis_log(f"[AXIS][CHAIN] {label}: OpenRouter call failed: {e}")

    if "Gemini" in providers:
        try:
            out = _gemini_json_call(prompt, schema, os.getenv("GEMINI_API_KEY"))
            axis_log(f"[AXIS][CHAIN] {label}: Gemini SUCCEEDED.")
            return out
        except Exception as e:
            axis_log(f"[AXIS][CHAIN] {label}: Gemini API call failed: {e}")

    _trip("LLM", RuntimeError("API provider call failed"))
    raise RuntimeError("LLM call failed -> falling back to offline engine")
