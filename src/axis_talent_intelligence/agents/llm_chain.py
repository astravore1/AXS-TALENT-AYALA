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
    """True when at least one CONFIGURED provider is out of cooldown.

    Correct now that _trip() keys the breaker by provider name. Previously the
    breaker was written as "LLM" while this read provider names, so it returned
    True even with the breaker open.
    """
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
    """Providers that are BOTH configured AND actually implemented below.

    This used to also report Gemini, Groq and OpenAI. Only OpenRouter and
    Gemini were ever implemented in generate_structured(), so a Groq- or
    OpenAI-only key made every agent take the "AI is available" branch and then
    fail without a network call -- a silent, permanent offline mode while the
    UI claimed AI was on.

    AXIS now standardises on OpenRouter (which fronts any upstream model), so
    detection reports exactly the one provider that can actually be called.
    Anything listed here MUST have a branch in generate_structured().
    """
    providers = []
    if _valid(os.getenv("OPENROUTER_API_KEY")) and HAS_OPENAI_SDK:
        providers.append("OpenRouter")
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
    timeout: int = None,
) -> BaseModel:
    if not HAS_OPENAI_SDK:
        raise RuntimeError("openai SDK not installed")
    # AXIS_LLM_TIMEOUT was dead config: _REQUEST_TIMEOUT was defined and never
    # referenced, so the client had NO timeout and a hung provider could block
    # a request indefinitely.
    client = OpenAI(api_key=api_key, base_url=base_url,
                    timeout=timeout or _REQUEST_TIMEOUT)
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

    # ROUND 3.4 -- breaker is keyed PER PROVIDER. It used to be a single global
    # "LLM" key, while providers_available() and /api/v1/system/status both
    # checked provider NAMES that were never written -- so the breaker could be
    # open while both reported healthy.
    open_now = [p for p in providers if _breaker_open(p)]
    if len(open_now) == len(providers):
        raise RuntimeError("LLM circuit breaker open -> offline engine")

    if "OpenRouter" in providers and HAS_OPENAI_SDK and not _breaker_open("OpenRouter"):
        try:
            out = _openai_compatible_json(
                prompt, schema,
                api_key=os.getenv("OPENROUTER_API_KEY"),
                base_url="https://openrouter.ai/api/v1",
                model=os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
                temperature=temperature,
                timeout=_REQUEST_TIMEOUT,
            )
            axis_log(f"[AXIS][CHAIN] {label}: OpenRouter SUCCEEDED.")
            _BREAKER.pop("OpenRouter", None)   # recovered
            return out
        except Exception as e:
            # Pass the REAL exception so _cooldown_seconds() can classify it.
            # _trip() used to be called with a hardcoded literal, which meant
            # the string match never saw "quota" or "429" and the 900 s / 60 s
            # cooldowns were unreachable -- everything got 15 s.
            cd = _trip("OpenRouter", e)
            axis_log(f"[AXIS][CHAIN] {label}: OpenRouter call failed ({e}); "
                     f"breaker open {cd}s.")

    # NOTE: the Gemini branch that used to sit here has been removed along with
    # Gemini detection. It ignored the `temperature` argument entirely, so an
    # OpenRouter failure silently falling over to Gemini reintroduced
    # non-deterministic grading (the readiness drift documented in README S18).
    # _gemini_json_call() is retained below, unused, if you ever re-enable it --
    # give it a temperature parameter first.

    raise RuntimeError("LLM call failed -> falling back to offline engine")
