"""
IBM webMethods Support Intelligence - Module 5: Escalation Advisor
Applies rule-based logic to determine whether Engineering escalation is required
and classifies the issue into a support disposition category.
"""
import logging
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

# Issue classification categories
CLASSIFICATION_CONFIG_ISSUE = "Configuration Issue"
CLASSIFICATION_CONSULTING = "Consulting Requirement"
CLASSIFICATION_CAPABILITY = "Product Capability Question"
CLASSIFICATION_LIMITATION = "Product Limitation"
CLASSIFICATION_DOC_GAP = "Documentation Gap"
CLASSIFICATION_DEFECT = "Product Defect"


@dataclass
class EscalationDecision:
    """Structured escalation recommendation."""
    escalate: bool
    classification: str
    justification: str
    recommended_next_action: str

    def to_dict(self) -> dict:
        return {
            "escalate": self.escalate,
            "classification": self.classification,
            "justification": self.justification,
            "recommended_next_action": self.recommended_next_action,
        }


class EscalationAdvisor:
    """
    Module 5 - Escalation Advisor.

    Decision logic (in priority order):

    1. Known fix exists + historical resolution → Do Not Escalate
    2. Product limitation confirmed → Do Not Escalate (product limitation)
    3. No similar defects, no known fix, reproducible pattern → Escalate
    4. Multiple customers / recurring pattern → Escalate
    5. Resolved but fix version unknown → Consult Engineering for patch info
    6. Configuration / documentation issue → No escalation
    """

    def __init__(self, confidence_threshold: float = 0.7):
        self.confidence_threshold = confidence_threshold

    def decide(
        self,
        reasoning_output,
        defects: list,
        knowledge_items: list,
        issue,
    ) -> EscalationDecision:
        """Evaluate all signals and return an EscalationDecision."""
        logger.info(
            "EscalationAdvisor.decide: defects=%d | confidence=%.2f | recurring=%s",
            len(defects), reasoning_output.confidence_score, reasoning_output.recurring_pattern_detected,
        )

        # 0. Consulting / product-capability question — answer without escalation
        if getattr(issue, "is_consulting_query", False):
            return EscalationDecision(
                escalate=False,
                classification=CLASSIFICATION_CAPABILITY,
                justification=(
                    "This query is a product capability question, not a defect report. "
                    "The requested features (automated reprocessing, bulk resubmission) are "
                    "natively supported across Integration Server, Trading Networks, MFT, and "
                    "webMethods.io. No Engineering escalation is required."
                ),
                recommended_next_action=(
                    "Share the IBM webMethods capability guidance with the customer. "
                    "Confirm the deployment model (On-Premise vs SaaS) and product version "
                    "to tailor configuration advice. Enable retry policies and direct the "
                    "operations team to MWS / webMethods.io Monitor for bulk resubmission."
                ),
            )

        has_known_fix = bool(reasoning_output.fix_version)
        has_resolution = bool(reasoning_output.resolution_recommendation)
        has_defects = len(defects) > 0
        high_confidence = reasoning_output.confidence_score >= self.confidence_threshold
        recurring = reasoning_output.recurring_pattern_detected
        resolved_defects = [d for d in defects if d.resolution and d.fix_versions]
        product_limitation_detected = any(
            k.product_limitation for k in knowledge_items if k.product_limitation
        )

        # 1. Recurring pattern → escalate first (overrides known fix; recurring warrants Engineering review)
        if recurring and len(defects) >= 3:
            return EscalationDecision(
                escalate=True,
                classification=CLASSIFICATION_DEFECT,
                justification=(
                    f"Recurring pattern detected across {len(defects)} historical defects. "
                    "Multiple customers appear to be affected by similar symptoms. "
                    "Proactive engineering assessment recommended."
                ),
                recommended_next_action=(
                    "Escalate to Engineering with full defect list, log samples, and reproduction steps. "
                    "Request root cause assessment and fix version commitment."
                ),
            )

        # 2. Known fix + resolution exists → no escalation
        if has_known_fix and has_resolution and resolved_defects:
            return EscalationDecision(
                escalate=False,
                classification=CLASSIFICATION_DEFECT,
                justification=(
                    f"A known fix ({reasoning_output.fix_version}) and historical resolution exist. "
                    f"{len(resolved_defects)} resolved defect(s) found with matching symptoms. "
                    "No new Engineering investigation required."
                ),
                recommended_next_action=(
                    f"Apply {reasoning_output.fix_version}. "
                    "Validate with regression tests. If issue persists after applying fix, re-evaluate escalation."
                ),
            )

        # 3. Product limitation confirmed
        if product_limitation_detected:
            limitation_note = next(k.product_limitation for k in knowledge_items if k.product_limitation)
            return EscalationDecision(
                escalate=False,
                classification=CLASSIFICATION_LIMITATION,
                justification=f"Issue is a known product limitation: {limitation_note[:300]}",
                recommended_next_action=(
                    "Inform customer of product limitation. Explore workarounds. "
                    "Raise enhancement request if business impact is significant."
                ),
            )

        # 4. No similar defects found → escalate for investigation
        if not has_defects:
            return EscalationDecision(
                escalate=True,
                classification=CLASSIFICATION_DEFECT,
                justification=(
                    "No similar historical defects found. Issue may be novel or unreported. "
                    "Engineering investigation required to establish root cause."
                ),
                recommended_next_action=(
                    "Collect complete logs, stack traces, and reproduction steps. "
                    "Open Engineering defect with full diagnostic package."
                ),
            )

        # 5. Defects found but no confirmed fix → conditional escalation
        if has_defects and not has_known_fix:
            return EscalationDecision(
                escalate=True,
                classification=CLASSIFICATION_DEFECT,
                justification=(
                    f"{len(defects)} similar defect(s) found but no confirmed fix version identified. "
                    "Engineering engagement needed to confirm resolution path."
                ),
                recommended_next_action=(
                    "Share matching Jira defect IDs with Engineering. "
                    "Request fix version confirmation and patch availability timeline."
                ),
            )

        # 6. Default: advisory only, no escalation
        return EscalationDecision(
            escalate=False,
            classification=CLASSIFICATION_DEFECT,
            justification=(
                "Historical evidence suggests a known issue with existing resolution. "
                "Confidence is sufficient to attempt resolution without Engineering engagement."
            ),
            recommended_next_action=(
                "Apply available workaround and monitor. "
                "Escalate only if issue persists after applying recommended resolution."
            ),
        )
