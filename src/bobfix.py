"""
IBM webMethods Support Intelligence - Main Orchestrator
JIRA-First Architecture:

  Required Flow:
    Ticket → Sync Problem Description to JIRA → Retrieve Live JIRA Data
           → Retrieve Full Changelog/History → Analyse → Generate Reports

  Never generate recommendations, workarounds, summaries, RCA, or status
  updates without first reading the latest JIRA data.
"""
import logging
import sys
import os
from dataclasses import dataclass, field
from typing import Optional

# Ensure src/ is on the path when running directly
sys.path.insert(0, os.path.dirname(__file__))

from config.settings import AppConfig
from modules.issue_understanding import IssueUnderstandingModule, ExtractedIssue
from modules.jira_connector import JiraConnector
from modules.jira_investigator import JiraInvestigator, JiraInvestigation
from modules.knowledge_extraction import KnowledgeExtractionModule
from modules.watsonx_engine import WatsonxReasoningEngine
from modules.escalation_advisor import EscalationAdvisor
from modules.productivity_assistant import ProductivityAssistantModule
from modules.analysis_engine import AnalysisEngine, AnalysisResult
from modules.report_generator import ReportGenerator
from modules.semantic_search import SemanticSearchModule, merge_jql_and_semantic

logger = logging.getLogger(__name__)


@dataclass
class WMSupportReport:
    """Complete output report from one webMethods Support Intelligence analysis run."""
    problem_summary: str
    issue: object                   # ExtractedIssue
    defects: list
    knowledge_items: list
    reasoning: object               # ReasoningOutput
    escalation: object              # EscalationDecision
    productivity: object            # ProductivityOutput
    # JIRA-First additions
    investigation: object = None    # JiraInvestigation (live JIRA data)
    analysis: object = None         # AnalysisResult   (JIRA-driven analysis)
    executive_summary: str = ""
    customer_report: str = ""
    engineering_report: str = ""
    information_gaps_section: str = ""
    confidence_assessment: str = ""

    def to_dict(self) -> dict:
        d = {
            "problem_summary": self.problem_summary,
            "product_information": self.issue.to_dict(),
            "similar_jira_defects": [d.to_dict() for d in self.defects],
            "historical_root_cause": self.reasoning.probable_root_cause,
            "supporting_evidence": {
                "defect_keys": self.reasoning.supporting_defects,
                "confidence_explanation": self.reasoning.confidence_explanation,
                "recurring_pattern": self.reasoning.recurring_pattern_description,
            },
            "existing_resolution": self.reasoning.resolution_recommendation,
            "workaround": self.reasoning.workaround,
            "fix_version": self.reasoning.fix_version,
            "recommended_next_action": self.escalation.recommended_next_action,
            "engineering_recommendation": self.escalation.to_dict(),
            "confidence_score": f"{round(self.reasoning.confidence_score * 100, 1)}%",
            "developer_artefacts": self.productivity.to_dict(),
            "customer_summary": self.productivity.customer_summary,
            "customer_response": self.productivity.customer_response,
            "sre_escalation_report": self.productivity.sre_escalation_report,
            "customer_response_email": self.productivity.customer_response_email,
            "engineering_bug_report": self.productivity.engineering_bug_report,
            # JIRA-First additions
            "executive_summary": self.executive_summary,
            "customer_report": self.customer_report,
            "engineering_report": self.engineering_report,
            "information_gaps": self.information_gaps_section,
            "confidence_assessment": self.confidence_assessment,
        }
        if self.investigation:
            d["jira_investigation"] = self.investigation.to_dict()
        if self.analysis:
            d["analysis_result"] = self.analysis.to_dict()
        return d

    def format_report(self) -> str:
        """
        Render the mandatory 9-section investigation report.
        Delegates to ReportGenerator.generate_standard_report() which enforces
        the immutable section structure:
          1. Problem
          2. Findings from JIRAs
          3. Analysis
          4. Root Cause
          5. Existing Reference JIRAs
          6. Response for the Customer
          7. Details for Engineering Team if Qualified to Report
          8. Suggested Actions / Recommendations
          9. Final Recommendation
        Appends a feedback prompt so the engineer knows how to submit corrections.
        """
        from modules.report_generator import ReportGenerator
        rg = ReportGenerator()
        report = rg.generate_standard_report(
            investigation=self.investigation,
            issue=self.issue,
            defects=self.defects,
            knowledge_items=self.knowledge_items,
            analysis=self.analysis,
            reasoning=self.reasoning,
            escalation=self.escalation,
        )

        # Append the feedback prompt if a session was opened for this run.
        session_id = getattr(self.productivity, "feedback_session_id", "")
        if session_id:
            report += (
                f"\n{'='*70}\n"
                f"FEEDBACK — RCA Correction\n"
                f"{'='*70}\n"
                f"Session ID : {session_id}\n\n"
                f"If the Root Cause above is incorrect or incomplete, submit a correction:\n"
                f"  python cli.py --feedback {session_id} \"<your corrected root cause>\"\n\n"
                f"Your correction will be stored and injected as a few-shot example into\n"
                f"future watsonx reasoning prompts for the same product, improving RCA\n"
                f"quality over time without requiring model retraining.\n"
                f"{'='*70}\n"
            )
        return report


class WMSupportAI:
    """
    IBM webMethods Support Intelligence — JIRA-First Engineering Intelligence Agent.

    JIRA-First Flow:
      Ticket → Sync Problem Description to JIRA
             → Retrieve Live JIRA Data (summary, description, comments, changelog)
             → Retrieve Full Changelog/History
             → Analyse (customer impact, technical impact, RCA, gaps)
             → Generate Reports (executive summary, customer report, engineering report)
    """

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig()

        # Initialise all modules
        self.issue_module = IssueUnderstandingModule()
        self.jira = JiraConnector(self.config.jira)
        self.investigator = JiraInvestigator(self.jira)
        self.watsonx = WatsonxReasoningEngine(self.config.watsonx)
        self.knowledge = KnowledgeExtractionModule(watsonx_client=self.watsonx)
        self.escalation = EscalationAdvisor(
            confidence_threshold=self.config.escalation_confidence_threshold
        )
        self.productivity = ProductivityAssistantModule(watsonx_client=self.watsonx)
        self.analysis_engine = AnalysisEngine()
        self.report_generator = ReportGenerator(
            jira_base_url=self.config.jira.base_url
        )
        self.semantic = SemanticSearchModule()
        if self.semantic.is_available():
            logger.info(
                "Semantic search available. Index contains %d documents.",
                self.semantic.document_count(),
            )
        else:
            logger.info("Semantic search unavailable (dependencies not installed).")

        logger.info("webMethods Support Intelligence initialised.")

    def analyze(
        self,
        description: str,
        product: Optional[str] = None,
        version: Optional[str] = None,
        extra_context: Optional[str] = None,
        jira_key: Optional[str] = None,
        sync_description: bool = False,
    ) -> WMSupportReport:
        """
        JIRA-First primary entry point.

        Flow:
          Step 0: Issue Understanding (product, component, patterns, error codes)
          Step 1: JIRA Sync & Live Data Retrieval (changelog, history, attachments)
          Step 2: JIRA Search (similar historical defects)
          Step 3: Knowledge Extraction
          Step 4: watsonx Reasoning
          Step 5: Escalation Decision
          Step 6: Developer Productivity artefacts
          Step 7: JIRA-Driven Analysis (customer/technical impact, gaps, confidence)
          Step 8: JIRA-Driven Report Generation (executive, customer, engineering)

        Parameters
        ----------
        description:       Free-form problem description from the customer.
        product:           Optional product hint.
        version:           Optional version hint.
        extra_context:     Stack traces, log snippets, etc.
        jira_key:          Optional JIRA key to fetch live ticket data (e.g. 'WMIO-12345').
        sync_description:  When True, write the customer description back to JIRA.
        """
        logger.info(
            "Starting JIRA-First analysis: %.100s ... | JIRA key: %s",
            description, jira_key or "N/A",
        )

        # ----------------------------------------------------------------
        # Step 0 — Issue Understanding
        # ----------------------------------------------------------------
        issue = self.issue_module.extract(description, product, version, extra_context)
        logger.info("Extracted issue: %s | %s", issue.product, issue.component)

        # ----------------------------------------------------------------
        # Step 1 — JIRA-First: Sync & Retrieve Live Data
        # ----------------------------------------------------------------
        # Auto-detect JIRA key from the description if not supplied
        if not jira_key:
            jira_key = self._extract_jira_key_from_text(description)
        if not jira_key and extra_context:
            jira_key = self._extract_jira_key_from_text(extra_context)

        investigation = self.investigator.investigate(
            jira_key=jira_key,
            customer_description=description,
            sync_description=sync_description,
        )
        logger.info(
            "JIRA investigation: key=%s | status=%s | synced=%s | stale=%s",
            investigation.jira_key, investigation.status,
            investigation.description_synced, investigation.is_stale,
        )

        # ----------------------------------------------------------------
        # Step 2 — Jira Search (similar historical defects)
        # ----------------------------------------------------------------
        defects = self.jira.search_defects(issue)
        logger.info("Found %d similar Jira defects via JQL.", len(defects))

        # ----------------------------------------------------------------
        # Step 2b — Semantic Search (vector similarity, runs when index exists)
        # ----------------------------------------------------------------
        semantic_hits = []
        if self.semantic.is_available() and self.semantic.index_is_populated():
            semantic_hits = self.semantic.search(issue.normalized_summary)
            logger.info(
                "Semantic search returned %d hits (before merge).", len(semantic_hits)
            )
            defects = merge_jql_and_semantic(
                defects, semantic_hits, issue,
                max_results=self.config.max_defects_to_analyze * 2,
            )
            logger.info(
                "Merged result set: %d defects (JQL + semantic).", len(defects)
            )
        else:
            if self.semantic.is_available():
                logger.info(
                    "Semantic index is empty — run with --build-index to populate it. "
                    "Falling back to JQL results only."
                )

        # ----------------------------------------------------------------
        # Step 3 — Knowledge Extraction
        # ----------------------------------------------------------------
        knowledge_items = self.knowledge.extract_from_many(
            defects[: self.config.max_defects_to_analyze]
        )
        logger.info("Extracted knowledge from %d defects.", len(knowledge_items))

        # ----------------------------------------------------------------
        # Step 4 — watsonx Reasoning
        # ----------------------------------------------------------------
        reasoning = self.watsonx.reason(issue, defects, knowledge_items)
        logger.info("Reasoning complete. Confidence: %.1f%%", reasoning.confidence_score * 100)

        # ----------------------------------------------------------------
        # Step 5 — Escalation Decision
        # ----------------------------------------------------------------
        escalation_decision = self.escalation.decide(reasoning, defects, knowledge_items, issue)
        logger.info(
            "Escalate: %s | Classification: %s",
            escalation_decision.escalate, escalation_decision.classification,
        )

        # ----------------------------------------------------------------
        # Step 6 — Developer Productivity artefacts
        # ----------------------------------------------------------------
        productivity_output = self.productivity.generate(
            issue, defects, knowledge_items, reasoning, escalation_decision
        )

        # ----------------------------------------------------------------
        # Step 7 — JIRA-Driven Analysis Engine
        # ----------------------------------------------------------------
        analysis_result = self.analysis_engine.analyse(
            investigation=investigation,
            issue=issue,
            defects=defects,
            knowledge_items=knowledge_items,
            reasoning_output=reasoning,
            escalation_decision=escalation_decision,
        )
        logger.info(
            "Analysis complete. Impact=%s | Gaps=%d | RCA confidence=%s",
            analysis_result.customer_impact.impact_level,
            len(analysis_result.information_gaps),
            analysis_result.root_cause.rca_confidence,
        )

        # ----------------------------------------------------------------
        # Step 8 — JIRA-Driven Report Generation
        # ----------------------------------------------------------------
        executive_summary = self.report_generator.generate_executive_summary(
            investigation, issue, analysis_result, escalation_decision, reasoning
        )
        customer_report = self.report_generator.generate_customer_report(
            investigation, issue, analysis_result, reasoning, escalation_decision
        )
        engineering_report = self.report_generator.generate_engineering_report(
            investigation, issue, defects, knowledge_items,
            analysis_result, reasoning, escalation_decision
        )
        info_gaps_section = self.report_generator.generate_information_gaps_section(
            analysis_result
        )
        confidence_assessment = self.report_generator.generate_confidence_assessment(
            analysis_result, reasoning
        )

        problem_summary = self._build_problem_summary(issue, defects, investigation)

        return WMSupportReport(
            problem_summary=problem_summary,
            issue=issue,
            defects=defects,
            knowledge_items=knowledge_items,
            reasoning=reasoning,
            escalation=escalation_decision,
            productivity=productivity_output,
            # JIRA-First additions
            investigation=investigation,
            analysis=analysis_result,
            executive_summary=executive_summary,
            customer_report=customer_report,
            engineering_report=engineering_report,
            information_gaps_section=info_gaps_section,
            confidence_assessment=confidence_assessment,
        )

    def _build_problem_summary(self, issue, defects: list, investigation=None) -> str:
        parts = []
        if investigation and investigation.jira_key:
            parts.append(f"[{investigation.jira_key}]")
        if issue.product:
            parts.append(issue.product)
        if issue.failure_patterns:
            parts.append(f"exhibits {', '.join(issue.failure_patterns)}")
        if issue.error_codes:
            parts.append(f"(Error: {', '.join(issue.error_codes[:2])})")
        if investigation and investigation.status:
            parts.append(f"| JIRA status: {investigation.status}")
        if defects:
            parts.append(f"— {len(defects)} similar historical defect(s) identified.")
        else:
            parts.append("— no similar historical defects found.")
        return " ".join(parts) if parts else issue.raw_description[:200]

    @staticmethod
    def _extract_jira_key_from_text(text: str) -> Optional[str]:
        """
        Auto-detect a JIRA key pattern (e.g. WMIO-12345, BOC-999) from free text.
        Returns the first match or None.
        """
        import re
        match = re.search(r"\b([A-Z]{2,8}-\d{1,8})\b", text)
        return match.group(1) if match else None

