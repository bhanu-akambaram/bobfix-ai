"""
IBM webMethods Support Intelligence - Feedback Loop
====================================================
Captures engineer corrections to AI-generated RCA drafts and surfaces the
accumulated correction history as few-shot examples inside the watsonx
reasoning prompt.  This closes the loop between investigation outputs and
prompt quality over time — without requiring model retraining.

Design
------
• Storage  : JSON Lines file  (.feedback/rca_feedback.jsonl)
             One record per line, append-only, human-readable.
• Schema   : Each record holds the original RCA, the engineer's corrected
             RCA, product/component context, and a timestamp.
• Prompt injection: The top-N most recent, high-quality corrections for the
             same product are prepended to the watsonx reasoning prompt as
             labelled examples ("Prior correction: …  Correct RCA: …").
• Quality filter: Only corrections where the engineer changed more than 20
             characters of the original text are treated as substantive and
             surfaced in future prompts.  Trivial edits (whitespace, typos)
             are stored but not injected.

Usage (standalone)
------------------
    from modules.feedback_store import FeedbackStore
    store = FeedbackStore()
    session_id = store.new_session(product="Integration Server",
                                   component="JDBC Layer",
                                   original_rca="Connection pool exhausted …")
    store.record_correction(session_id, corrected_rca="Root cause is …")
    examples = store.build_prompt_examples(product="Integration Server")
"""

import json
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_DEFAULT_STORE_DIR = os.path.join(
    os.path.dirname(__file__), "..", "..", ".feedback"
)
_FEEDBACK_FILE = "rca_feedback.jsonl"

# Minimum character-edit distance between original and corrected RCA for a
# correction to be considered substantive and surfaced in future prompts.
_MIN_SUBSTANTIVE_EDIT = 20

# Maximum number of few-shot examples injected per prompt to avoid token bloat.
_MAX_EXAMPLES_PER_PROMPT = 3


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

class FeedbackRecord:
    """
    One engineer correction captured by the feedback loop.

    Attributes
    ----------
    session_id      : Unique ID linking a FeedbackStore session to an analysis run.
    product         : webMethods product (e.g. "Integration Server").
    component       : Sub-component (e.g. "JDBC Layer").
    failure_pattern : Detected failure pattern string (may be empty).
    original_rca    : The RCA text produced by the AI/heuristic engine.
    corrected_rca   : The engineer's corrected version of the RCA.
    timestamp       : ISO-8601 UTC string recorded at correction time.
    is_substantive  : True when edit distance ≥ _MIN_SUBSTANTIVE_EDIT.
    """

    __slots__ = (
        "session_id", "product", "component", "failure_pattern",
        "original_rca", "corrected_rca", "timestamp", "is_substantive",
    )

    def __init__(
        self,
        session_id: str,
        product: str,
        component: str,
        failure_pattern: str,
        original_rca: str,
        corrected_rca: str,
        timestamp: str,
        is_substantive: bool,
    ):
        self.session_id = session_id
        self.product = product
        self.component = component
        self.failure_pattern = failure_pattern
        self.original_rca = original_rca
        self.corrected_rca = corrected_rca
        self.timestamp = timestamp
        self.is_substantive = is_substantive

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "product": self.product,
            "component": self.component,
            "failure_pattern": self.failure_pattern,
            "original_rca": self.original_rca,
            "corrected_rca": self.corrected_rca,
            "timestamp": self.timestamp,
            "is_substantive": self.is_substantive,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "FeedbackRecord":
        return cls(
            session_id=d.get("session_id", ""),
            product=d.get("product", ""),
            component=d.get("component", ""),
            failure_pattern=d.get("failure_pattern", ""),
            original_rca=d.get("original_rca", ""),
            corrected_rca=d.get("corrected_rca", ""),
            timestamp=d.get("timestamp", ""),
            is_substantive=d.get("is_substantive", False),
        )


# ---------------------------------------------------------------------------
# Session: in-memory state for a single analysis run
# ---------------------------------------------------------------------------

class FeedbackSession:
    """
    Lightweight in-memory object created at the start of every analysis run.
    Carries the original RCA draft so an engineer can correct it via the CLI
    or Bob Agent Mode after reviewing the report.
    """

    def __init__(self, session_id: str, product: str, component: str,
                 failure_pattern: str, original_rca: str):
        self.session_id = session_id
        self.product = product
        self.component = component
        self.failure_pattern = failure_pattern
        self.original_rca = original_rca
        self.corrected_rca: Optional[str] = None
        self.correction_recorded = False


# ---------------------------------------------------------------------------
# FeedbackStore
# ---------------------------------------------------------------------------

class FeedbackStore:
    """
    Persists engineer RCA corrections and provides them back to the watsonx
    reasoning prompt as labelled few-shot examples.

    Thread safety
    -------------
    Writes are append-only and serialised per-process.  Concurrent writes
    from separate processes are safe due to the atomic nature of POSIX
    append-mode file writes for small records; for production use, replace
    the JSONL file with a proper database.
    """

    def __init__(self, store_dir: Optional[str] = None):
        self._dir = Path(store_dir or _DEFAULT_STORE_DIR)
        self._file = self._dir / _FEEDBACK_FILE
        self._sessions: dict[str, FeedbackSession] = {}
        self._ensure_dir()

    # ------------------------------------------------------------------
    # Session lifecycle
    # ------------------------------------------------------------------

    def new_session(
        self,
        product: str,
        component: str,
        failure_pattern: str,
        original_rca: str,
    ) -> str:
        """
        Create a new session for an analysis run.  Returns the session_id
        which should be stored on the ProductivityOutput so it can be passed
        back with --feedback on the CLI.
        """
        session_id = str(uuid.uuid4())[:12]
        self._sessions[session_id] = FeedbackSession(
            session_id=session_id,
            product=product or "",
            component=component or "",
            failure_pattern=failure_pattern or "",
            original_rca=original_rca or "",
        )
        logger.debug("FeedbackStore: new session %s (%s / %s)", session_id, product, component)
        return session_id

    def get_session(self, session_id: str) -> Optional[FeedbackSession]:
        return self._sessions.get(session_id)

    # ------------------------------------------------------------------
    # Recording corrections
    # ------------------------------------------------------------------

    def record_correction(self, session_id: str, corrected_rca: str) -> bool:
        """
        Record an engineer's corrected RCA for the given session.

        Parameters
        ----------
        session_id    : The ID returned by new_session().
        corrected_rca : Engineer-provided corrected root cause text.

        Returns
        -------
        True if the correction was stored; False if the session was not found
        or the correction is empty.
        """
        if not corrected_rca or not corrected_rca.strip():
            logger.warning("FeedbackStore: empty correction for session %s — ignored.", session_id)
            return False

        session = self._sessions.get(session_id)
        if not session:
            logger.warning("FeedbackStore: unknown session_id '%s'.", session_id)
            return False

        if session.correction_recorded:
            logger.info("FeedbackStore: session %s already has a correction.", session_id)
            return False

        is_substantive = _edit_distance_exceeds(
            session.original_rca, corrected_rca, _MIN_SUBSTANTIVE_EDIT
        )

        record = FeedbackRecord(
            session_id=session_id,
            product=session.product,
            component=session.component,
            failure_pattern=session.failure_pattern,
            original_rca=session.original_rca,
            corrected_rca=corrected_rca.strip(),
            timestamp=datetime.now(timezone.utc).isoformat(),
            is_substantive=is_substantive,
        )

        session.corrected_rca = corrected_rca.strip()
        session.correction_recorded = True
        self._append_record(record)

        quality = "substantive" if is_substantive else "minor"
        logger.info(
            "FeedbackStore: correction recorded for session %s (%s, %s edit).",
            session_id, record.product, quality,
        )
        return True

    # ------------------------------------------------------------------
    # Prompt injection
    # ------------------------------------------------------------------

    def build_prompt_examples(self, product: str, max_examples: int = _MAX_EXAMPLES_PER_PROMPT) -> str:
        """
        Return a formatted block of few-shot correction examples for the
        given product, suitable for direct injection into a watsonx prompt.

        Only substantive corrections are included.  The most recent records
        are returned first.

        Returns an empty string when no matching substantive corrections exist.
        """
        records = self._load_records()
        matching = [
            r for r in reversed(records)
            if r.is_substantive and r.product.lower() == product.lower()
        ][:max_examples]

        if not matching:
            return ""

        lines = ["Prior engineer corrections for similar issues (use as guidance):\n"]
        for i, r in enumerate(matching, 1):
            lines.append(
                f"Correction {i} [{r.component} — {r.failure_pattern}]:\n"
                f"  AI Draft RCA:    {r.original_rca[:300]}\n"
                f"  Corrected RCA:   {r.corrected_rca[:300]}\n"
            )
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Statistics / reporting
    # ------------------------------------------------------------------

    def stats(self) -> dict:
        """
        Return a summary dict: total corrections, substantive count,
        product breakdown, and the date of the most recent correction.
        """
        records = self._load_records()
        if not records:
            return {
                "total": 0,
                "substantive": 0,
                "by_product": {},
                "last_correction": None,
            }

        by_product: dict[str, int] = {}
        for r in records:
            by_product[r.product] = by_product.get(r.product, 0) + 1

        substantive = sum(1 for r in records if r.is_substantive)
        last = max(r.timestamp for r in records)

        return {
            "total": len(records),
            "substantive": substantive,
            "by_product": by_product,
            "last_correction": last,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_dir(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)

    def _append_record(self, record: FeedbackRecord) -> None:
        try:
            with open(self._file, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record.to_dict(), ensure_ascii=False) + "\n")
        except OSError as exc:
            logger.error("FeedbackStore: failed to write record: %s", exc)

    def _load_records(self) -> list[FeedbackRecord]:
        if not self._file.exists():
            return []
        records = []
        try:
            with open(self._file, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        records.append(FeedbackRecord.from_dict(json.loads(line)))
                    except (json.JSONDecodeError, KeyError) as exc:
                        logger.warning("FeedbackStore: skipping malformed record: %s", exc)
        except OSError as exc:
            logger.error("FeedbackStore: failed to read store: %s", exc)
        return records


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _edit_distance_exceeds(original: str, corrected: str, threshold: int) -> bool:
    """
    Returns True if the number of characters that differ between original
    and corrected exceeds `threshold`.  Uses a simple length-difference +
    non-overlapping character comparison rather than a full Levenshtein
    distance to keep it dependency-free and O(n).
    """
    orig = (original or "").strip()
    corr = (corrected or "").strip()
    if abs(len(orig) - len(corr)) >= threshold:
        return True
    diff = sum(1 for a, b in zip(orig, corr) if a != b)
    diff += abs(len(orig) - len(corr))
    return diff >= threshold
