"""
IBM webMethods Support Intelligence - Module 4: watsonx Reasoning Engine
Uses IBM watsonx foundation models (Granite) to:
  - Correlate multiple Jira defects against the current issue
  - Identify recurring patterns
  - Generate probable root cause analysis
  - Recommend likely resolution
  - Estimate confidence score
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

from modules.feedback_store import FeedbackStore

logger = logging.getLogger(__name__)

# Module-level singleton — shared with productivity_assistant through import.
_feedback_store = FeedbackStore()


@dataclass
class ReasoningOutput:
    """Output from the watsonx Reasoning Engine."""
    probable_root_cause: str = ""
    resolution_recommendation: str = ""
    workaround: str = ""
    fix_version: str = ""
    recurring_pattern_detected: bool = False
    recurring_pattern_description: str = ""
    confidence_score: float = 0.0
    confidence_explanation: str = ""
    supporting_defects: list = field(default_factory=list)
    reasoning_trace: str = ""

    def to_dict(self) -> dict:
        return {
            "probable_root_cause": self.probable_root_cause,
            "resolution_recommendation": self.resolution_recommendation,
            "workaround": self.workaround,
            "fix_version": self.fix_version,
            "recurring_pattern_detected": self.recurring_pattern_detected,
            "recurring_pattern_description": self.recurring_pattern_description,
            # confidence_score is stored as 0-1 float; expose as pct for external consumers
            "confidence_pct": round(self.confidence_score * 100, 1),
            "confidence_score": self.confidence_score,
            "confidence_explanation": self.confidence_explanation,
            "supporting_defects": self.supporting_defects,
        }


class WatsonxReasoningEngine:
    """
    Module 4 - watsonx Reasoning Engine.
    Wraps ibm-watsonx-ai SDK and provides prompt-based reasoning
    with deterministic fallback when watsonx is unavailable.
    """

    def __init__(self, config):
        self._config = config
        self._model = None
        self._available = self._initialize()

    def _initialize(self) -> bool:
        """Attempt to initialise the watsonx model. Returns True on success."""
        if not self._config.api_key or not self._config.project_id:
            logger.warning(
                "WATSONX_API_KEY or WATSONX_PROJECT_ID not set — "
                "reasoning engine running in offline mode."
            )
            return False
        try:
            from ibm_watsonx_ai import Credentials
            from ibm_watsonx_ai.foundation_models import ModelInference

            credentials = Credentials(
                api_key=self._config.api_key,
                url=self._config.url,
            )
            self._model = ModelInference(
                model_id=self._config.model_id,
                credentials=credentials,
                project_id=self._config.project_id,
                params={
                    "max_new_tokens": self._config.max_new_tokens,
                    "temperature": self._config.temperature,
                    "stop_sequences": ["---"],
                },
            )
            logger.info("watsonx model initialised: %s", self._config.model_id)
            return True
        except ImportError:
            logger.warning("ibm-watsonx-ai SDK not installed — offline mode active.")
            return False
        except Exception as exc:
            logger.error("watsonx initialisation error: %s", exc)
            return False

    def generate_text(self, prompt: str) -> str:
        """Generate text from watsonx. Raises on failure."""
        if not self._available or not self._model:
            raise RuntimeError("watsonx not available")
        result = self._model.generate_text(prompt=prompt)
        return result if isinstance(result, str) else result.get("results", [{}])[0].get("generated_text", "")

    # ------------------------------------------------------------------
    # Primary reasoning method
    # ------------------------------------------------------------------

    def reason(
        self,
        issue,
        defects: list,
        knowledge_items: list,
    ) -> ReasoningOutput:
        """
        Correlate the current issue against historical Jira defects and
        extracted knowledge to produce a structured ReasoningOutput.
        """
        if self._available:
            try:
                return self._watsonx_reason(issue, defects, knowledge_items)
            except Exception as exc:
                logger.warning("watsonx reasoning failed, using heuristic: %s", exc)

        return self._heuristic_reason(issue, defects, knowledge_items)

    # ------------------------------------------------------------------
    # watsonx-based reasoning
    # ------------------------------------------------------------------

    def _watsonx_reason(self, issue, defects, knowledge_items) -> ReasoningOutput:
        defect_summaries = self._build_defect_context(defects, knowledge_items)

        # Inject prior engineer corrections for the same product as few-shot examples.
        correction_examples = _feedback_store.build_prompt_examples(
            product=issue.product or ""
        )
        correction_block = (
            f"\n{correction_examples}\n" if correction_examples else ""
        )

        prompt = f"""You are a Senior Software Engineering analyst specializing in webMethods products.
{correction_block}
Current Customer Issue:
{issue.normalized_summary}
Error Codes: {", ".join(issue.error_codes) or "None"}
Failure Patterns: {", ".join(issue.failure_patterns) or "None"}
Product: {issue.product or "Unknown"}
Component: {issue.component or "Unknown"}

Historical Jira Defects:
{defect_summaries}

Based on this evidence, provide a structured analysis.
Return ONLY the following fields (one per line):

Root Cause:
Resolution:
Workaround:
Fix Version:
Recurring Pattern:
Confidence Score (0-100):
Confidence Explanation:

Analysis:"""

        response = self.generate_text(prompt)
        output = self._parse_reasoning_response(response)
        output.supporting_defects = [d.key for d in defects[:5]]
        output.reasoning_trace = response[:1000]
        return output

    def _build_defect_context(self, defects: list, knowledge_items: list) -> str:
        knowledge_map = {k.defect_key: k for k in knowledge_items}
        lines = []
        for d in defects[:5]:
            k = knowledge_map.get(d.key)
            line = f"- {d.key}: {d.summary} [Status: {d.status}]"
            if d.fix_versions:
                line += f" [Fix: {', '.join(d.fix_versions)}]"
            if k and k.root_cause:
                line += f"\n  Root Cause: {k.root_cause[:200]}"
            if k and k.resolution:
                line += f"\n  Resolution: {k.resolution[:200]}"
            lines.append(line)
        return "\n".join(lines) if lines else "No historical defects found."

    def _parse_reasoning_response(self, text: str) -> ReasoningOutput:
        output = ReasoningOutput()
        field_map = {
            "root cause": "probable_root_cause",
            "resolution": "resolution_recommendation",
            "workaround": "workaround",
            "fix version": "fix_version",
            "recurring pattern": "_recurring_pattern_raw",
            "confidence score": "_confidence_raw",
            "confidence explanation": "confidence_explanation",
        }
        for line in text.splitlines():
            for label, attr in field_map.items():
                if line.lower().startswith(label + ":"):
                    value = line.split(":", 1)[-1].strip()
                    if attr == "_recurring_pattern_raw":
                        output.recurring_pattern_detected = value.lower() not in ("none", "no", "unknown", "")
                        if output.recurring_pattern_detected:
                            output.recurring_pattern_description = value
                    elif attr == "_confidence_raw":
                        try:
                            score = float(re.search(r"\d+(?:\.\d+)?", value).group())
                            output.confidence_score = score / 100.0
                        except (AttributeError, ValueError):
                            pass
                    else:
                        if value and value.lower() != "unknown":
                            setattr(output, attr, value)
        return output

    # ------------------------------------------------------------------
    # Heuristic fallback (no watsonx)
    # ------------------------------------------------------------------

    def _heuristic_reason(self, issue, defects: list, knowledge_items: list) -> ReasoningOutput:
        """
        Deterministic reasoning based on weighted evidence from extracted knowledge.
        Used when watsonx is unavailable or fails.
        """
        output = ReasoningOutput()
        output.supporting_defects = [d.key for d in defects[:5]]

        if not defects:
            output.confidence_score = 0.2
            output.confidence_explanation = "No historical defects found matching this issue."
            return output

        # Collect knowledge from resolved defects first, then unresolved
        resolved = [d for d in defects if d.resolution and d.fix_versions]
        all_defects = resolved + [d for d in defects if d not in resolved]

        knowledge_map = {k.defect_key: k for k in knowledge_items}
        for defect in all_defects[:5]:
            k = knowledge_map.get(defect.key)
            if not k:
                continue
            if k.root_cause and not output.probable_root_cause:
                output.probable_root_cause = k.root_cause
            if k.resolution and not output.resolution_recommendation:
                output.resolution_recommendation = k.resolution
            if k.workaround and not output.workaround:
                output.workaround = k.workaround
            if k.fix_version and not output.fix_version:
                output.fix_version = k.fix_version

        # Fallback summaries if knowledge was empty
        if not output.probable_root_cause and defects:
            output.probable_root_cause = (
                f"Based on {len(defects)} similar historical defect(s), the most likely cause "
                f"matches the pattern identified in {defects[0].key}: {defects[0].summary}"
            )

        # Detect recurring pattern: 3+ defects with same failure pattern
        if len(defects) >= 3:
            output.recurring_pattern_detected = True
            output.recurring_pattern_description = (
                f"{len(defects)} similar defects found — potential recurring product issue."
            )

        # Confidence scoring
        output.confidence_score, output.confidence_explanation = self._compute_confidence(
            issue, defects, knowledge_items
        )
        return output

    def _compute_confidence(self, issue, defects: list, knowledge_items: list):
        """
        Score confidence 0–1 based on number of signals:
        - High-relevance defects found
        - Error code matches
        - Resolved defects with fix versions
        - Extracted root cause/resolution
        """
        score = 0.0
        reasons = []

        high_relevance = [d for d in defects if d.relevance_score >= 0.7]
        if high_relevance:
            score += 0.35
            reasons.append(f"{len(high_relevance)} high-relevance historical defect(s) found")

        if issue.error_codes:
            score += 0.15
            reasons.append("Specific error code(s) extracted from problem description")

        resolved_with_fix = [d for d in defects if d.resolution and d.fix_versions]
        if resolved_with_fix:
            score += 0.25
            reasons.append(f"{len(resolved_with_fix)} resolved defect(s) with known fix version(s)")

        knowledge_with_rca = [k for k in knowledge_items if k.root_cause and k.resolution]
        if knowledge_with_rca:
            score += 0.25
            reasons.append(f"{len(knowledge_with_rca)} defect(s) with extracted RCA and resolution")

        confidence = min(score, 1.0)
        explanation = "; ".join(reasons) if reasons else "Limited evidence — insufficient historical matches."
        return confidence, explanation
