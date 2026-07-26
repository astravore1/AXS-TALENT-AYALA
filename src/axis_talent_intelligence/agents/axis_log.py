"""
File logger for AXIS agent/provider logs.

All the "[AXIS]..." lines that used to print to the terminal are routed here
instead, so the terminal stays quiet and you get a timestamped, searchable,
size-capped log file you can grep.

Defaults
--------
- Writes to  axis.log  next to this file.
  Override the location with the AXIS_LOG_FILE environment variable.
- Rotates at ~2 MB, keeping 5 old files (axis.log.1 ... axis.log.5), so it
  never grows without bound.
- Does NOT propagate to the root logger, so nothing leaks back to the terminal.
  If you also want the lines echoed to the terminal, set AXIS_LOG_CONSOLE=1.

Usage
-----
    from axis_log import axis_log
    axis_log("[AXIS][CHAIN] OpenRouter FAILED (...) -> using offline engine...")

Then tail / search it:
    tail -f axis.log
    grep FAILED axis.log
"""

import os
import logging
from pathlib import Path
from logging.handlers import RotatingFileHandler

_default_path = Path(__file__).resolve().parent / "axis.log"
_log_path = Path(os.getenv("AXIS_LOG_FILE", str(_default_path)))

logger = logging.getLogger("axis")
logger.setLevel(logging.INFO)
logger.propagate = False  # keep AXIS lines OFF the terminal / root logger

if not logger.handlers:
    _file = RotatingFileHandler(
        _log_path, maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    _file.setFormatter(logging.Formatter("%(asctime)s | %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.addHandler(_file)

    # Opt-in: also echo to the terminal if you want both.
    if os.getenv("AXIS_LOG_CONSOLE") == "1":
        _console = logging.StreamHandler()
        _console.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(_console)


def axis_log(message: str) -> None:
    """Write one AXIS log line to the file (and terminal if AXIS_LOG_CONSOLE=1)."""
    logger.info(message)


# --- Third-party error capture -------------------------------------------------
# CrewAI / openai / litellm log their own tracebacks (429 quota, 503 overload)
# to the ROOT logger, which spams the terminal. Route those to a SEPARATE file so
# axis.log stays a clean narrative and the terminal stays readable. They remain
# fully searchable in axis_errors.log.
#   Set AXIS_ERRORS_CONSOLE=1 to also see them in the terminal (old behaviour).
_err_path = Path(os.getenv("AXIS_ERROR_FILE", str(_default_path.parent / "axis_errors.log")))

def install_error_capture() -> None:
    root = logging.getLogger()
    if any(getattr(h, "_axis_errors", False) for h in root.handlers):
        return  # already installed
    handler = RotatingFileHandler(_err_path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(name)s | %(levelname)s | %(message)s",
                                           "%Y-%m-%d %H:%M:%S"))
    handler.setLevel(logging.WARNING)
    handler._axis_errors = True
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    if os.getenv("AXIS_ERRORS_CONSOLE") != "1":
        # Silence ONLY the noisy third-party loggers on the terminal; the file
        # handler above still records everything they emit. Uvicorn's own logs
        # (startup, errors) are left alone so you can still see the server work.
        for noisy in ("crewai", "crewai.flow.runtime", "LiteLLM", "litellm", "httpx", "root"):
            lg = logging.getLogger(noisy) if noisy != "root" else logging.getLogger()
            lg.setLevel(logging.WARNING)
        # Route third-party records to the file only: stop them reaching the
        # root StreamHandler by filtering that handler, not disabling it.
        class _DropThirdParty(logging.Filter):
            _NOISY = ("crewai", "litellm", "LiteLLM", "httpx", "google", "openai")
            def filter(self, record):
                return not any(record.name.startswith(n) for n in self._NOISY)
        for h in root.handlers:
            if isinstance(h, logging.StreamHandler) and not getattr(h, "_axis_errors", False):
                h.addFilter(_DropThirdParty())
