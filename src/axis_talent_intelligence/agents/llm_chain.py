"""
Shared multi-provider LLM chain for the AXIS agents.

Why this exists
---------------
The Ontology and Diagnostic agents used to call Gemini directly, so when Gemini
returned an error (e.g. a 429 free-tier quota exhaustion) they dropped STRAIGHT
to the offline heuristics. This module makes them try providers in order and
shift to the next VALID one on the first failure, re-running the same request:

        Gemini  ->  Groq  ->  OpenAI  ->  (raise -> caller uses offline)

A provider only counts if it has a REAL key. Placeholder values such as
"your-groq-key-here" or "replace" are treated as NOT configured, so Groq drops
off the list until you paste a real Groq key.

All logging goes to the terminal (stdout), never the UI.
"""

import os
import time

try:
    from .axis_log import axis_log
except ImportError:
    from agents.axis_log import axis_log
from typing import List, Type
from pydantic import BaseModel

# --- Circuit breaker -----------------------------------------------------------
# Once a provider fails, we stop calling it for a cooldown window instead of
# re-trying it for every candidate. Cooldown length depends on WHY it failed:
#   - quota/billing exhausted  -> long (won't recover this run)
#   - rate limit (RPM)         -> ~1 minute
#   - transient (timeout/5xx)  -> short
# Values are overridable via env so you can tune without touching code.
_COOLDOWN_QUOTA = int(os.getenv("AXIS_COOLDOWN_QUOTA", "900"))    # 15 min
_COOLDOWN_RATE = int(os.getenv("AXIS_COOLDOWN_RATE", "60"))       # 1 min
_COOLDOWN_TRANSIENT = int(os.getenv("AXIS_COOLDOWN_TRANSIENT", "15"))
_REQUEST_TIMEOUT = int(os.getenv("AXIS_LLM_TIMEOUT", "30"))        # seconds per attempt
# Gemini rejects any http deadline below 10s ("Minimum allowed deadline is 10s"),
# so floor the value the Gemini client sees regardless of AXIS_LLM_TIMEOUT.
_GEMINI_TIMEOUT = max(10, _REQUEST_TIMEOUT)

# provider name -> epoch time it becomes eligible again
_BREAKER: dict = {}

def _breaker_open(name: str) -> bool:
    """True if this provider is in cooldown and should be skipped."""
    return time.time() < _BREAKER.get(name, 0.0)

def _cooldown_seconds(err: Exception) -> int:
    """Pick a cooldown based on the error text."""
    s = str(err).lower()
    if "quota" in s or "billing" in s or "insufficient" in s:
        return _COOLDOWN_QUOTA
    if "429" in s or "rate" in s or "resource_exhausted" in s or "too many" in s:
        return _COOLDOWN_RATE
    return _COOLDOWN_TRANSIENT

def _trip(name: str, err: Exception) -> int:
    """Open the breaker for `name` and return the cooldown used (for logging)."""
    cd = _cooldown_seconds(err)
    _BREAKER[name] = time.time() + cd
    return cd

def reset_breakers() -> None:
    """Clear all cooldowns (e.g. after a manual reset)."""
    _BREAKER.clear()

# Keys that are placeholders / not real credentials.
_PLACEHOLDERS = {
    "", "replace", "changeme", "none", "null",
    "your-groq-key-here", "your-api-key-here", "your-openai-key-here",
    "your-key-here", "sk-proj-...",
}


def _valid(key) -> bool:
    """A key is usable only if it exists and is not a known placeholder."""
    return bool(key) and str(key).strip().lower() not in _PLACEHOLDERS


# --- SDK availability ---------------------------------------------------------
try:
    from google import genai
    HAS_GENAI = True
except ImportError:
    HAS_GENAI = False

try:
    # The openai>=1.x SDK talks to OpenAI AND to Groq (via base_url override).
    from openai import OpenAI
    HAS_OPENAI_SDK = True
except ImportError:
    HAS_OPENAI_SDK = False


def detect_providers() -> List[str]:
    """
    Ordered list of provider names that have BOTH a real key and a usable SDK.
    This is what the agents fall through, in this order.
    """
    providers: List[str] = []
    if HAS_OPENAI_SDK and _valid(os.getenv("OPENROUTER_API_KEY")):
        providers.append("OpenRouter")
    if HAS_GENAI and _valid(os.getenv("GEMINI_API_KEY")):
        providers.append("Gemini")
    if HAS_OPENAI_SDK and _valid(os.getenv("GROQ_API_KEY")):
        providers.append("Groq")
    if HAS_OPENAI_SDK and _valid(os.getenv("OPENAI_API_KEY")):
        providers.append("OpenAI")
    return providers


# --- Sampling temperature policy ---------------------------------------------
# Two distinct kinds of LLM work run through this module, and they want opposite
# sampling behaviour:
#
#   TEMP_FACTUAL (0.0) -> classification / extraction / grading. The same input
#       must yield the same output, otherwise readiness scores drift between
#       re-runs and uploaded CVs/transcripts parse differently each time.
#       Used by: diagnostic competency grading, ontology course mapping,
#       CV + transcript extraction, text-to-SQL.
#
#   TEMP_CREATIVE (0.4) -> human-facing prose. Mild randomness keeps write-ups
#       from reading copy-pasted across candidates. Nothing numeric depends on
#       these, so variation is harmless.
#       Used by: matchmaker eligibility/readiness justification, routing agent
#       sprint pathway topics and notes.
TEMP_FACTUAL = 0.0
TEMP_CREATIVE = 0.4


# --- Per-provider structured (JSON) calls ------------------------------------
def _gemini_json(prompt: str, schema: Type[BaseModel], temperature: float = TEMP_FACTUAL):
    # http_options.timeout is in milliseconds; keep a single attempt so a dead
    # provider fails fast instead of backing off.
    client = genai.Client(
        api_key=os.getenv("GEMINI_API_KEY"),
        http_options={"timeout": _GEMINI_TIMEOUT * 1000},
    )
    resp = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        contents=prompt,
        config={
            "response_mime_type": "application/json",
            "response_schema": schema,
            "temperature": temperature,
        },
    )
    return schema.model_validate_json(resp.text)


import re as _re
import json as _json


def _extract_json(text: str) -> str:
    """Pull a clean JSON object out of a model response.

    Some OpenRouter models (e.g. Hy3) wrap output in ```json fences or emit a
    reasoning preamble before the JSON. We strip fences and, failing that, take
    the outermost {...} block so parsing doesn't choke on the extras.
    """
    if not text:
        return text
    t = text.strip()
    # strip ```json ... ``` or ``` ... ``` fences
    fence = _re.search(r"```(?:json)?\s*(.*?)```", t, _re.DOTALL)
    if fence:
        t = fence.group(1).strip()
    # if there's still leading/trailing prose, grab the outermost object
    if not t.startswith("{"):
        first, last = t.find("{"), t.rfind("}")
        if first != -1 and last != -1 and last > first:
            t = t[first:last + 1]
    return t


def _openai_compatible_json(prompt: str, schema: Type[BaseModel], *, api_key: str, base_url, model: str, temperature: float = TEMP_FACTUAL):
    # max_retries=0 stops the SDK's default 2x backoff (which made every dead
    # call take ~2s); timeout caps a single attempt.
    client = OpenAI(api_key=api_key, base_url=base_url,
                    timeout=_REQUEST_TIMEOUT, max_retries=0)
    sys_msg = (
        "You are a strict JSON generator. Respond with ONLY a single valid JSON "
        "object that matches this JSON schema. No markdown, no code fences, no "
        "commentary, no reasoning.\nJSON schema:\n" + str(schema.model_json_schema())
    )
    messages = [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": prompt},
    ]

    def _call(use_response_format: bool):
        kwargs = dict(model=model, messages=messages, temperature=temperature)
        if use_response_format:
            kwargs["response_format"] = {"type": "json_object"}
        # For OpenRouter, turn OFF chain-of-thought reasoning. Models like Hy3
        # reason before answering by default, which is slow and bloats output —
        # we only need a JSON object, so disable it for a big latency win.
        if base_url and "openrouter.ai" in str(base_url):
            kwargs["extra_body"] = {"reasoning": {"enabled": False}}
        resp = client.chat.completions.create(**kwargs)
        return resp.choices[0].message.content

    try:
        text = _call(use_response_format=True)
    except Exception as e:
        # Some providers reject response_format ("INVALID_REQUEST_BODY" / mode
        # not supported). Retry once WITHOUT it, leaning on the system prompt.
        msg = str(e).lower()
        if "response_format" in msg or "invalid_request_body" in msg or "mode" in msg or "400" in msg:
            text = _call(use_response_format=False)
        else:
            raise
    return schema.model_validate_json(_extract_json(text))


def generate_structured(prompt: str, schema: Type[BaseModel], *, label: str = "",
                        temperature: float = TEMP_FACTUAL) -> BaseModel:
    """
    Try each configured provider in order and return the first parsed `schema`
    object. On any provider failure, log it and shift to the next provider.

    Raises RuntimeError if no provider is configured, or if every provider
    fails, so the calling agent can fall back to its offline heuristics.
    """
    providers = detect_providers()
    if not providers:
        raise RuntimeError("no LLM providers configured")

    # Live providers = configured AND not currently in cooldown.
    live = [p for p in providers if not _breaker_open(p)]
    if not live:
        # Everyone is on cooldown; go straight to offline without any network call.
        raise RuntimeError("all providers on cooldown (circuit breaker) -> offline")

    last_err = None
    for i, name in enumerate(live):
        try:
            if name == "OpenRouter":
                out = _openai_compatible_json(
                    prompt, schema,
                    api_key=os.getenv("OPENROUTER_API_KEY"),
                    base_url="https://openrouter.ai/api/v1",
                    model=os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
                    temperature=temperature,
                )
            elif name == "Gemini":
                out = _gemini_json(prompt, schema, temperature=temperature)
            elif name == "Groq":
                out = _openai_compatible_json(
                    prompt, schema,
                    api_key=os.getenv("GROQ_API_KEY"),
                    base_url="https://api.groq.com/openai/v1",
                    model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                    temperature=temperature,
                )
            else:  # OpenAI
                out = _openai_compatible_json(
                    prompt, schema,
                    api_key=os.getenv("OPENAI_API_KEY"),
                    base_url=None,
                    model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    temperature=temperature,
                )
            axis_log(f"[AXIS][CHAIN] {label}: {name} SUCCEEDED -- live AI used.")
            return out
        except Exception as e:
            last_err = e
            short = str(e).replace("\n", " ").strip()[:160]
            cd = _trip(name, e)  # open the breaker so we skip it next time
            nxt = live[i + 1] if i + 1 < len(live) else None
            if nxt:
                axis_log(f"[AXIS][CHAIN] {label}: {name} FAILED ({short}) "
                         f"-> disabled {cd}s, shifting to {nxt}...")
            else:
                axis_log(f"[AXIS][CHAIN] {label}: {name} FAILED ({short}) "
                         f"-> disabled {cd}s, no providers left, using offline engine.")

    raise RuntimeError(f"all providers failed: {last_err}")


# --- One-time startup announcement -------------------------------------------
_validated = detect_providers()
if _validated:
    axis_log(f"[AXIS][CHAIN] Validated agent AI providers (fallback order): "
          f"{' -> '.join(_validated)} -> Offline(deterministic)")
else:
    axis_log("[AXIS][CHAIN] No validated agent AI providers -> Offline(deterministic) only.")
