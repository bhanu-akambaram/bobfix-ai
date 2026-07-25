"""
IBM webMethods Support Intelligence (BobFix AI) - Module 1: Issue Understanding
Extracts structured information from a free-form problem description using
NLP keyword matching and pattern recognition against the webMethods product taxonomy.
"""
import re
import logging
from dataclasses import dataclass, field
from typing import Optional

from config.settings import PRODUCT_KEYWORD_MAP, COMPONENT_KEYWORD_MAP

logger = logging.getLogger(__name__)


@dataclass
class ExtractedIssue:
    """Structured representation of a customer-reported problem."""
    raw_description: str
    product: Optional[str] = None
    component: Optional[str] = None
    version: Optional[str] = None
    environment: Optional[str] = None
    error_codes: list = field(default_factory=list)
    error_messages: list = field(default_factory=list)
    failure_patterns: list = field(default_factory=list)
    keywords: list = field(default_factory=list)
    normalized_summary: str = ""
    is_consulting_query: bool = False   # True when the input is a capability/how-to question

    def to_search_query(self) -> str:
        """Build a Jira JQL-friendly keyword string from extracted fields."""
        parts = []
        if self.product:
            parts.append(self.product)
        if self.component:
            parts.append(self.component)
        parts.extend(self.error_codes)
        parts.extend(self.keywords[:5])
        return " ".join(parts)

    def to_dict(self) -> dict:
        return {
            "product": self.product,
            "component": self.component,
            "version": self.version,
            "environment": self.environment,
            "error_codes": self.error_codes,
            "error_messages": self.error_messages,
            "failure_patterns": self.failure_patterns,
            "keywords": self.keywords,
            "normalized_summary": self.normalized_summary,
            "is_consulting_query": self.is_consulting_query,
        }


# Version number patterns: 10.5, 10.5.0.6, 10.15 Fix 12, Fix22, etc.
_VERSION_RE = re.compile(
    r"\b(\d{1,2}\.\d{1,2}(?:\.\d{1,2})*(?:\s+Fix\s+\d+)?|Fix\s*\d+)\b", re.IGNORECASE
)

# Error code patterns: [JDBC.0001], [ISS.0014], ERROR-1234, ORA-12154, etc.
_ERROR_CODE_RE = re.compile(
    r"(\[[\w.]+\d+\]|[A-Z]{2,6}[-_]\d{3,6}|ERROR\s*[:\-]\s*\d+)", re.IGNORECASE
)

# Environment indicators
_ENV_MAP = {
    "saas": "SaaS",
    "cloud": "Cloud",
    "on-premise": "On-Premise",
    "on premise": "On-Premise",
    "hybrid": "Hybrid",
    "docker": "Container",
    "kubernetes": "Container",
    "k8s": "Container",
    "container": "Container",
}

# Failure pattern keywords mapped to normalised labels
_FAILURE_PATTERNS = {
    "pool exhausted": "Connection Pool Exhaustion",
    "pool exhaustion": "Connection Pool Exhaustion",
    "connections exhausted": "Connection Pool Exhaustion",
    "connection exhausted": "Connection Pool Exhaustion",
    "exhausted during": "Connection Pool Exhaustion",
    "unavailable in pool": "Connection Pool Exhaustion",
    "connection leak": "Connection Leak",
    "out of memory": "Memory Exhaustion",
    "outofmemoryerror": "Memory Exhaustion",
    "deadlock": "Deadlock",
    "timeout": "Timeout",
    "npe": "Null Pointer Exception",
    "nullpointerexception": "Null Pointer Exception",
    "classcastexception": "Type Cast Error",
    "ssl handshake": "SSL Handshake Failure",
    "certificate": "Certificate Issue",
    "authentication failed": "Authentication Failure",
    "authorization": "Authorization Failure",
    "500": "Internal Server Error",
    "503": "Service Unavailable",
    "classnotfoundexception": "ClassNotFound",
    "classnotfound": "ClassNotFound",
    "nosuchmethod": "Missing Method",
    "stack overflow": "Stack Overflow",
    "infinite loop": "Infinite Loop",
    "high cpu": "High CPU",
    "cpu spike": "High CPU",
    "memory leak": "Memory Leak",
    "hang": "Process Hang",
    "freeze": "Process Hang",
    "crash": "Crash",
    "restart": "Unexpected Restart",
    "unable to load class": "ClassNotFound",
    "startup failure": "Startup Failure",
    "fail to start": "Startup Failure",
    "fails to start": "Startup Failure",
    "server not starting": "Startup Failure",
    # --- Transaction reprocessing / recovery patterns ---
    "failed transaction": "Failed Transaction Recovery",
    "failed transactions": "Failed Transaction Recovery",
    "bulk resubmit": "Bulk Resubmission",
    "bulk resubmission": "Bulk Resubmission",
    "bulk replay": "Bulk Resubmission",
    "resubmit": "Bulk Resubmission",
    "resubmission": "Bulk Resubmission",
    "reprocess": "Automated Reprocessing",
    "reprocessing": "Automated Reprocessing",
    "automated retry": "Automated Reprocessing",
    "auto retry": "Automated Reprocessing",
    "dead letter": "Dead Letter Queue",
    "dead-letter": "Dead Letter Queue",
    "error queue": "Dead Letter Queue",
    "message replay": "Bulk Resubmission",
    "replay failed": "Bulk Resubmission",
    "recovery time": "Failed Transaction Recovery",
    "manual resubmission": "Failed Transaction Recovery",
    "outage recovery": "Failed Transaction Recovery",
}

# Consulting / product-capability request indicators — these phrases signal a
# "how do I do X" question rather than a defect report.
_CONSULTING_SIGNALS = [
    "does ibm", "does webmethods", "does integration server", "does wmio",
    "is there a feature", "is there an option", "is there a way",
    "does it support", "supports automated", "support bulk",
    "provide any feature", "provides any feature",
    "single click", "single-click",
    "how to resubmit", "how to reprocess", "how to retry",
    "automated reprocessing", "automated retry", "auto reprocess",
    "bulk resubmit", "bulk resubmission", "bulk replay",
    "understand whether", "would like to understand",
    "capability", "capabilities",
]


class IssueUnderstandingModule:
    """
    Module 1 - Issue Understanding.
    Accepts a raw problem description and produces a structured ExtractedIssue.
    """

    def extract(
        self,
        description: str,
        hint_product: Optional[str] = None,
        hint_version: Optional[str] = None,
        extra_context: Optional[str] = None,
    ) -> ExtractedIssue:
        """
        Main entry point. Combines the description with any optional hints
        (error message, stack trace snippet) and extracts structured fields.
        """
        full_text = description
        if extra_context:
            full_text = f"{description}\n{extra_context}"

        lower = full_text.lower()

        product = hint_product or self._detect_product(lower)
        component = self._detect_component(lower)
        version = hint_version or self._extract_version(full_text)
        environment = self._detect_environment(lower)
        error_codes = self._extract_error_codes(full_text)
        error_messages = self._extract_error_messages(full_text)
        failure_patterns = self._detect_failure_patterns(lower)
        keywords = self._extract_keywords(lower, product, component)
        is_consulting = self._detect_consulting_query(lower)

        normalized_summary = self._normalize_summary(
            description, product, component, failure_patterns
        )

        issue = ExtractedIssue(
            raw_description=description,
            product=product,
            component=component,
            version=version,
            environment=environment,
            error_codes=error_codes,
            error_messages=error_messages,
            failure_patterns=failure_patterns,
            keywords=keywords,
            normalized_summary=normalized_summary,
            is_consulting_query=is_consulting,
        )
        logger.debug("Extracted issue: %s", issue.to_dict())
        return issue

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _detect_consulting_query(self, text: str) -> bool:
        """Return True when the description is a capability/how-to question, not a defect."""
        return any(signal in text for signal in _CONSULTING_SIGNALS)

    def _detect_product(self, text: str) -> Optional[str]:
        for product, keywords in PRODUCT_KEYWORD_MAP.items():
            if any(kw in text for kw in keywords):
                return product
        return None

    def _detect_component(self, text: str) -> Optional[str]:
        for component, keywords in COMPONENT_KEYWORD_MAP.items():
            if any(kw in text for kw in keywords):
                return component
        return None

    def _extract_version(self, text: str) -> Optional[str]:
        match = _VERSION_RE.search(text)
        return match.group(1) if match else None

    def _detect_environment(self, text: str) -> Optional[str]:
        for keyword, label in _ENV_MAP.items():
            if keyword in text:
                return label
        return "On-Premise"  # Default assumption for webMethods

    def _extract_error_codes(self, text: str) -> list:
        return list(dict.fromkeys(_ERROR_CODE_RE.findall(text)))

    def _extract_error_messages(self, text: str) -> list:
        lines = text.splitlines()
        return [l.strip() for l in lines if "error" in l.lower() or "exception" in l.lower()][:5]

    def _detect_failure_patterns(self, text: str) -> list:
        found = []
        for keyword, label in _FAILURE_PATTERNS.items():
            if keyword in text and label not in found:
                found.append(label)
        return found

    def _extract_keywords(self, text: str, product: Optional[str], component: Optional[str]) -> list:
        # Expanded stopword list — prevents generic words from dominating JQL queries.
        stopwords = {
            "the", "a", "an", "is", "in", "on", "at", "to", "for", "of",
            "and", "or", "with", "during", "when", "this", "that", "are",
            "was", "not", "from", "by", "be", "it", "as", "i", "we",
            "have", "has", "had", "will", "can", "could", "would", "should",
            "after", "before", "upon", "into", "onto", "over", "than", "then",
            "error", "errors", "fail", "fails", "failed", "failure",
            "update", "updated", "updating", "startup", "start",
            "java", "lang", "null", "true", "false", "none",
        }
        words = re.findall(r"\b[a-z][a-z0-9_]{3,}\b", text)
        keywords = [w for w in words if w not in stopwords]
        # Deduplicate while preserving order
        seen = set()
        unique = []
        for w in keywords:
            if w not in seen:
                seen.add(w)
                unique.append(w)
        return unique[:20]

    def _normalize_summary(
        self,
        description: str,
        product: Optional[str],
        component: Optional[str],
        patterns: list,
    ) -> str:
        parts = []
        if product:
            parts.append(product)
        if component:
            parts.append(f"({component})")
        if patterns:
            parts.append("—")
            parts.append(", ".join(patterns))
        else:
            # Fall back to truncated description
            parts.append("—")
            parts.append(description[:120].strip())
        return " ".join(parts)
