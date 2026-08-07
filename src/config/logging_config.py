"""
IBM webMethods Support Intelligence - Centralised Logging Configuration

Single call-site for all logging setup.  Modules must NOT call
logging.basicConfig() themselves — they only do:

    import logging
    logger = logging.getLogger(__name__)

and then call setup_logging() once at process start (from cli.py).

Handlers
--------
Console (stderr) : Always enabled.  Level controlled by the log_level argument.
File (rotating)  : Enabled when LOG_FILE env var is set or log_dir is provided.
                   Rotates at 10 MB, keeps 5 backups.
                   File always logs at DEBUG so full traces are available.

Format
------
    2025-01-15 10:23:45 [INFO ] src.modules.jira_connector: Jira auth mode: pat
"""
import logging
import logging.handlers
import os
import sys
from typing import Optional

_LOG_FORMAT = "%(asctime)s [%(levelname)-5s] %(name)s: %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Noisy third-party loggers that clutter output at DEBUG level
_QUIET_LOGGERS = (
    "urllib3",
    "requests",
    "chromadb",
    "sentence_transformers",
    "huggingface_hub",
)


def setup_logging(
    level: str = "WARNING",
    log_dir: Optional[str] = None,
    log_filename: str = "bobfix.log",
) -> None:
    """
    Configure the root logger once for the whole process.

    Parameters
    ----------
    level       : Console log level string — DEBUG / INFO / WARNING / ERROR.
                  Reads LOG_LEVEL env var as fallback, then defaults to WARNING.
    log_dir     : Directory for the rotating log file.  When None, checks the
                  LOG_DIR env var.  When still None, file logging is disabled.
    log_filename: Name of the log file inside log_dir (default: bobfix.log).
    """
    # Resolve effective level — CLI arg wins, then env, then default
    effective_level_str = (level or os.getenv("LOG_LEVEL", "WARNING")).upper()
    effective_level = getattr(logging, effective_level_str, logging.WARNING)

    root = logging.getLogger()
    # Idempotent: if handlers already attached, replace them so the caller's
    # level preference is always respected (handles test re-use).
    root.handlers.clear()
    root.setLevel(logging.DEBUG)   # root captures everything; handlers filter

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    # ── Console handler ──────────────────────────────────────────────────────
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(effective_level)
    console.setFormatter(formatter)
    root.addHandler(console)

    # ── Rotating file handler (optional) ────────────────────────────────────
    resolved_log_dir = log_dir or os.getenv("LOG_DIR")
    if resolved_log_dir:
        os.makedirs(resolved_log_dir, exist_ok=True)
        log_path = os.path.join(resolved_log_dir, log_filename)
        file_handler = logging.handlers.RotatingFileHandler(
            log_path,
            maxBytes=10 * 1024 * 1024,   # 10 MB
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)   # always capture full detail to file
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    # ── Silence noisy third-party loggers at WARNING unless user chose DEBUG ─
    if effective_level > logging.DEBUG:
        for name in _QUIET_LOGGERS:
            logging.getLogger(name).setLevel(logging.WARNING)
