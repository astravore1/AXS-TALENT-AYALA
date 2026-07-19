"""
Shared LLM chain for the AXIS agents.

Routing
-------
AXIS runs on OpenRouter ONLY. There is exactly one hop:

        OpenRouter  ->  (raise -> caller uses its deterministic offline engine)

OpenRouter is itself a router across many upstream models, so the old
Gemini -> Groq -> OpenAI ladder was redundant: switching models is now a matter
of changing OPENROUTER_MODEL, not adding another SDK and another key.

OpenRouter only counts if OPENROUTER_API_KEY is a REAL key. Placeholders such as
"your-openrouter-key-here" or "replace" are treated as NOT configured, in which
case every agent runs its offline heuristics and nothing hits the network.

The circuit breaker still applies: once the call fails, OpenRouter is skipped
for a cooldown window (length depends on WHY it failed) instead of being retried
for every candidate.

All logging goes to the AXIS log, never the UI.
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


def providers_available() -> bool:
    """
    True if at least one configured provider is OUT of cooldown right now.

    Purely local (no network call, no cost). Callers use this to decide whether
    a previously-degraded result is worth recomputing: if every provider is
    still on cooldown, retrying would just burn time and land on the offline
    path again, so there's no point.
    """
    return any(not _breaker_open(p) for p in detect_providers())

# Keys that are placeholders / not real credentials.
_PLACEHOLDERS = {
    "", "replace", "changeme", "none", "null",
    "your-openrouter-key-here", "your-api-key-here", "your-key-here",
    "sk-or-v1-...", "sk-proj-...",
}


def _valid(key) -> bool:
    """A key is usable only if it exists and is not a known placeholder."""
    return bool(key) and str(key).strip().lower() not in _PLACEHOLDERS


# --- SDK availability ---------------------------------------------------------
try:
    # OpenRouter speaks the OpenAI wire format, so the openai>=1.x SDK is the
    # only client AXIS needs. google-genai is no longer a dependency.
    from openai import OpenAI
    HAS_OPENAI_SDK = True
except ImportError:
    HAS_OPENAI_SDK = False


def detect_providers() -> List[str]:
    """
    ["OpenRouter"] if it has a real key and the SDK is installed, else [].

    Still returns a LIST so every existing call site keeps working unchanged.
    An empty list means "offline deterministic only".
    """
    if HAS_OPENAI_SDK and _valid(os.getenv("OPENROUTER_API_KEY")):
        return ["OpenRouter"]
    return []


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


# --- Structured (JSON) call ---------------------------------------------------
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
    Call OpenRouter and return the parsed `schema` object.

    Raises RuntimeError if OpenRouter is unconfigured, in cooldown, or the call
    fails, so the calling agent falls back to its deterministic offline engine.
    """
    if not detect_providers():
        raise RuntimeError("OpenRouter not configured (set OPENROUTER_API_KEY) -> offline")

    if _breaker_open("OpenRouter"):
        # Still cooling down from a recent failure. Go straight to the offline
        # engine rather than paying the timeout again for a known-bad provider.
        raise RuntimeError("OpenRouter on cooldown (circuit breaker) -> offline")

    try:
        out = _openai_compatible_json(
            prompt, schema,
            api_key=os.getenv("OPENROUTER_API_KEY"),
            base_url="https://openrouter.ai/api/v1",
            model=os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
            temperature=temperature,
        )
        axis_log(f"[AXIS][CHAIN] {label}: OpenRouter SUCCEEDED -- live AI used.")
        return out
    except Exception as e:
        short = str(e).replace("\n", " ").strip()[:160]
        cd = _trip("OpenRouter", e)
        axis_log(f"[AXIS][CHAIN] {label}: OpenRouter FAILED ({short}) "
                 f"-> disabled {cd}s, using offline engine. "
                 f"To switch models, change OPENROUTER_MODEL.")
        raise RuntimeError(f"OpenRouter failed: {e}")


# --- One-time startup announcement -------------------------------------------
_validated = detect_providers()
if _validated:
    axis_log(f"[AXIS][CHAIN] Agent AI routing: OpenRouter "
             f"({os.getenv('OPENROUTER_MODEL', 'openai/gpt-4o-mini')}) "
             f"-> Offline(deterministic)")
else:
    axis_log("[AXIS][CHAIN] OPENROUTER_API_KEY not set -> Offline(deterministic) only.")
