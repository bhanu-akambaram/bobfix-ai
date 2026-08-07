"""
IBM webMethods Support Intelligence - Module 3: Knowledge Extraction
Extracts structured engineering knowledge (root cause, resolution, workaround,
fix version, product limitation) from Jira defect text using watsonx foundation models
with deterministic regex fallbacks for offline/cost-controlled scenarios.
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class ExtractedKnowledge:
    """Structured engineering knowledge extracted from a single Jira defect."""
    defect_key: str
    root_cause: Optional[str] = None
    resolution: Optional[str] = None
    workaround: Optional[str] = None
    fix_version: Optional[str] = None
    product_limitation: Optional[str] = None
    engineering_notes: list = field(default_factory=list)
    extraction_method: str = "regex"   # "regex" | "watsonx"

    def is_useful(self) -> bool:
        """Returns True if at least one meaningful field was extracted."""
        return any([
            self.root_cause, self.resolution, self.workaround,
            self.fix_version, self.product_limitation,
        ])

    def to_dict(self) -> dict:
        return {
            "defect_key": self.defect_key,
            "root_cause": self.root_cause,
            "resolution": self.resolution,
            "workaround": self.workaround,
            "fix_version": self.fix_version,
            "product_limitation": self.product_limitation,
            "engineering_notes": self.engineering_notes,
            "extraction_method": self.extraction_method,
        }


# Regex patterns for section extraction from Jira descriptions and comments
_SECTION_PATTERNS = {
    "root_cause": re.compile(
        r"(?:root\s*cause|cause|reason|why)[:\s]+(.+?)(?:\n\n|\n(?=[A-Z])|$)",
        re.IGNORECASE | re.DOTALL,
    ),
    "resolution": re.compile(
        r"(?:resolution|fix|resolved\s*by|solution)[:\s]+(.+?)(?:\n\n|\n(?=[A-Z])|$)",
        re.IGNORECASE | re.DOTALL,
    ),
    "workaround": re.compile(
        r"(?:workaround|interim\s*solution|temporary\s*fix)[:\s]+(.+?)(?:\n\n|\n(?=[A-Z])|$)",
        re.IGNORECASE | re.DOTALL,
    ),
    "fix_version": re.compile(
        r"(?:fix(?:ed)?\s+in|available\s+in|released\s+in|fix\s+version)[:\s]+"
        r"((?:\d{1,2}\.\d{1,2}[\w.\s]*)+)",
        re.IGNORECASE,
    ),
    "product_limitation": re.compile(
        r"(?:limitation|product\s+limitation|by\s+design|known\s+limitation)[:\s]+(.+?)(?:\n\n|$)",
        re.IGNORECASE | re.DOTALL,
    ),
}

_FIX_VERSION_INLINE_RE = re.compile(
    r"\b(?:fix\s+\d+|patch\s+\d+|\d{1,2}\.\d{1,2}(?:\.\d{1,2})+(?:\s+fix\s+\d+)?)\b",
    re.IGNORECASE,
)


class KnowledgeExtractionModule:
    """
    Module 3 - Knowledge Extraction.
    Combines regex-based extraction (fast, free) with optional watsonx-powered
    deep extraction for richer insights.
    """

    def __init__(self, watsonx_client=None):
        """
        watsonx_client: Optional pre-initialised WatsonxReasoningEngine instance.
        If None, extraction falls back to regex only.
        """
        self._watsonx = watsonx_client

    def extract_from_defect(self, defect) -> ExtractedKnowledge:
        """
        Extract knowledge from a JiraDefect. Tries watsonx first if available,
        falls back to regex extraction.
        """
        full_text = self._build_corpus(defect)
        knowledge = self._regex_extract(defect.key, full_text)

        # Jira metadata fix versions take precedence over regex extraction
        if defect.fix_versions:
            knowledge.fix_version = ", ".join(defect.fix_versions)

        # Attempt watsonx deep extraction if available and regex was incomplete
        if self._watsonx and not knowledge.is_useful():
            try:
                ai_knowledge = self._watsonx_extract(defect.key, full_text[:3000])
                knowledge = self._merge(knowledge, ai_knowledge)
                knowledge.extraction_method = "watsonx"
            except Exception as exc:
                logger.warning("watsonx extraction failed for %s: %s", defect.key, exc)

        # Pull engineering notes from high-value comments
        knowledge.engineering_notes = self._extract_engineering_notes(defect.comments)

        logger.debug("Extracted knowledge for %s: %s", defect.key, knowledge.to_dict())
        return knowledge

    def extract_from_many(self, defects: list) -> list[ExtractedKnowledge]:
        """Extract knowledge from a list of defects."""
        logger.info("KnowledgeExtraction.extract_from_many: processing %d defects.", len(defects))
        results = [self.extract_from_defect(d) for d in defects]
        useful = sum(1 for r in results if r.is_useful())
        logger.info(
            "KnowledgeExtraction.extract_from_many complete: %d/%d yielded useful knowledge.",
            useful, len(results),
        )
        return results

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_corpus(self, defect) -> str:
        """Assemble all text from a defect into a single corpus."""
        parts = [defect.summary, defect.description or ""]
        parts.extend(defect.comments[:5])
        return "\n\n".join(parts)

    def _regex_extract(self, key: str, text: str) -> ExtractedKnowledge:
        knowledge = ExtractedKnowledge(defect_key=key)

        for field_name, pattern in _SECTION_PATTERNS.items():
            match = pattern.search(text)
            if match:
                value = match.group(1).strip()
                value = re.sub(r"\s+", " ", value)[:500]
                setattr(knowledge, field_name, value)

        # If no fix_version found via section pattern, scan inline
        if not knowledge.fix_version:
            inline_matches = _FIX_VERSION_INLINE_RE.findall(text)
            if inline_matches:
                knowledge.fix_version = ", ".join(dict.fromkeys(inline_matches[:3]))

        return knowledge

    def _watsonx_extract(self, key: str, text: str) -> ExtractedKnowledge:
        """
        Use watsonx to extract structured knowledge from Jira text.
        The prompt instructs the model to return key: value pairs.
        """
        prompt = f"""Extract engineering knowledge from the following Jira defect text.
Return ONLY the following fields (one per line). If a field is unknown, write "Unknown".

Root Cause:
Resolution:
Workaround:
Fix Version:
Product Limitation:

Jira text:
{text}

Extracted:"""

        response_text = self._watsonx.generate_text(prompt)
        return self._parse_structured_response(key, response_text)

    def _parse_structured_response(self, key: str, text: str) -> ExtractedKnowledge:
        knowledge = ExtractedKnowledge(defect_key=key, extraction_method="watsonx")
        field_map = {
            "root cause": "root_cause",
            "resolution": "resolution",
            "workaround": "workaround",
            "fix version": "fix_version",
            "product limitation": "product_limitation",
        }
        for line in text.splitlines():
            for label, attr in field_map.items():
                if line.lower().startswith(label + ":"):
                    value = line.split(":", 1)[-1].strip()
                    if value and value.lower() != "unknown":
                        setattr(knowledge, attr, value)
        return knowledge

    def _extract_engineering_notes(self, comments: list[str]) -> list[str]:
        """
        Pull comments that contain high-signal engineering language.
        """
        engineering_signals = [
            "root cause", "code change", "fixed in", "fix applied",
            "patch", "confirmed", "reproduced", "not reproducible",
            "workaround", "limitation", "by design", "engineering",
        ]
        notes = []
        for comment in comments:
            lower = comment.lower()
            if any(sig in lower for sig in engineering_signals):
                notes.append(comment[:600])
            if len(notes) >= 5:
                break
        return notes

    def _merge(self, base: ExtractedKnowledge, supplement: ExtractedKnowledge) -> ExtractedKnowledge:
        """Merge supplement into base, only filling gaps."""
        for attr in ["root_cause", "resolution", "workaround", "fix_version", "product_limitation"]:
            if not getattr(base, attr) and getattr(supplement, attr):
                setattr(base, attr, getattr(supplement, attr))
        return base
