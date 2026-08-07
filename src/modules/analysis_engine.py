"""
IBM webMethods Support Intelligence - Analysis Engine
JIRA-First Analysis: Evaluates live JIRA investigation data to produce a
structured AnalysisResult covering:

  - Customer Impact  (production, user, business)
  - Technical Impact (components, dependencies, risks)
  - Investigation Quality (missing artefacts, gaps)
  - Root Cause Analysis (confirmed / suspected / confidence)
  - Workaround Discovery
  - Recommendation Engine (immediate / support / engineering / preventive)
  - Information Gap Detection
  - Confidence Scoring (root cause / recommendation / workaround / risk)
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Output data classes
# ---------------------------------------------------------------------------

@dataclass
class CustomerImpact:
    production_impact: str = ""
    user_impact: str = ""
    business_impact: str = ""
    impact_level: str = "Unknown"    # Critical / High / Medium / Low

    def to_dict(self) -> dict:
        return {
            "production_impact": self.production_impact,
            "user_impact": self.user_impact,
            "business_impact": self.business_impact,
            "impact_level": self.impact_level,
        }


@dataclass
class TechnicalImpact:
    affected_components: list = field(default_factory=list)
    dependencies: list = field(default_factory=list)
    risks: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "affected_components": self.affected_components,
            "dependencies": self.dependencies,
            "risks": self.risks,
        }


@dataclass
class InvestigationQuality:
    missing_logs: bool = False
    missing_thread_dump: bool = False
    missing_stack_trace: bool = False
    missing_configuration: bool = False
    missing_reproducer: bool = False
    missing_customer_impact: bool = False
    missing_environment_info: bool = False
    missing_diagnostics: bool = False
    quality_score: str = "Unknown"   # Good / Partial / Poor
    gaps: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "missing_logs": self.missing_logs,
            "missing_thread_dump": self.missing_thread_dump,
            "missing_stack_trace": self.missing_stack_trace,
            "missing_configuration": self.missing_configuration,
            "missing_reproducer": self.missing_reproducer,
            "missing_customer_impact": self.missing_customer_impact,
            "missing_environment_info": self.missing_environment_info,
            "missing_diagnostics": self.missing_diagnostics,
            "quality_score": self.quality_score,
            "gaps": self.gaps,
        }


@dataclass
class RootCauseAnalysis:
    confirmed_rca: str = ""
    suspected_rca: str = ""
    rca_confidence: str = "Low"      # High / Medium / Low
    rca_evidence: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "confirmed_rca": self.confirmed_rca,
            "suspected_rca": self.suspected_rca,
            "rca_confidence": self.rca_confidence,
            "rca_evidence": self.rca_evidence,
        }


@dataclass
class WorkaroundAnalysis:
    existing_workaround: str = ""
    temporary_fixes: list = field(default_factory=list)
    configuration_changes: list = field(default_factory=list)
    known_limitations: list = field(default_factory=list)
    workaround_confidence: str = "Low"  # High / Medium / Low

    def to_dict(self) -> dict:
        return {
            "existing_workaround": self.existing_workaround,
            "temporary_fixes": self.temporary_fixes,
            "configuration_changes": self.configuration_changes,
            "known_limitations": self.known_limitations,
            "workaround_confidence": self.workaround_confidence,
        }


@dataclass
class Recommendations:
    immediate_actions: list = field(default_factory=list)
    support_actions: list = field(default_factory=list)
    engineering_actions: list = field(default_factory=list)
    preventive_actions: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "immediate_actions": self.immediate_actions,
            "support_actions": self.support_actions,
            "engineering_actions": self.engineering_actions,
            "preventive_actions": self.preventive_actions,
        }


@dataclass
class ConfidenceScores:
    root_cause: str = "Low"          # High / Medium / Low
    recommendation: str = "Low"
    workaround: str = "Low"
    risk_assessment: str = "Low"

    def to_dict(self) -> dict:
        return {
            "root_cause": self.root_cause,
            "recommendation": self.recommendation,
            "workaround": self.workaround,
            "risk_assessment": self.risk_assessment,
        }


@dataclass
class AnalysisResult:
    """Complete JIRA-driven analysis output."""
    customer_impact: CustomerImpact = field(default_factory=CustomerImpact)
    technical_impact: TechnicalImpact = field(default_factory=TechnicalImpact)
    investigation_quality: InvestigationQuality = field(default_factory=InvestigationQuality)
    root_cause: RootCauseAnalysis = field(default_factory=RootCauseAnalysis)
    workaround: WorkaroundAnalysis = field(default_factory=WorkaroundAnalysis)
    recommendations: Recommendations = field(default_factory=Recommendations)
    confidence_scores: ConfidenceScores = field(default_factory=ConfidenceScores)
    information_gaps: list = field(default_factory=list)    # human-readable gap descriptions
    key_findings: list = field(default_factory=list)
    risks_and_blockers: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "customer_impact": self.customer_impact.to_dict(),
            "technical_impact": self.technical_impact.to_dict(),
            "investigation_quality": self.investigation_quality.to_dict(),
            "root_cause": self.root_cause.to_dict(),
            "workaround": self.workaround.to_dict(),
            "recommendations": self.recommendations.to_dict(),
            "confidence_scores": self.confidence_scores.to_dict(),
            "information_gaps": self.information_gaps,
            "key_findings": self.key_findings,
            "risks_and_blockers": self.risks_and_blockers,
        }


# ---------------------------------------------------------------------------
# AnalysisEngine
# ---------------------------------------------------------------------------

_LOG_INDICATORS = ("log", "server.log", "wrapper.log", "error.log", "trace", "diagnostic")
_DUMP_INDICATORS = ("thread dump", "threaddump", "jstack", "heap dump", "heapdump")
_STACK_INDICATORS = ("stacktrace", "stack trace", "at com.", "at java.", "exception:", "caused by:")
_CONFIG_INDICATORS = ("config", "configuration", "properties", "server.xml", "wrapper.conf")
_REPRODUCER_INDICATORS = ("reproduc", "steps to reproduce", "repro", "test case")
_IMPACT_INDICATORS = ("production", "prod", "users affected", "business impact", "customer impact")


class AnalysisEngine:
    """
    JIRA-First Analysis Engine.
    Consumes a JiraInvestigation + existing pipeline outputs to produce
    a fully structured AnalysisResult.
    """

    def analyse(
        self,
        investigation,           # JiraInvestigation
        issue,                   # ExtractedIssue
        defects: list,           # [JiraDefect]
        knowledge_items: list,   # [ExtractedKnowledge]
        reasoning_output,        # ReasoningOutput
        escalation_decision,     # EscalationDecision
    ) -> AnalysisResult:
        """Primary entry point — produces AnalysisResult from all available evidence."""
        logger.info(
            "AnalysisEngine.analyse: jira=%s | defects=%d | knowledge=%d",
            getattr(investigation, "jira_key", "N/A"), len(defects), len(knowledge_items),
        )
        result = AnalysisResult()

        result.customer_impact = self._assess_customer_impact(
            investigation, issue, defects
        )
        result.technical_impact = self._assess_technical_impact(
            investigation, issue, defects, knowledge_items
        )
        result.investigation_quality = self._assess_investigation_quality(
            investigation, issue
        )
        result.root_cause = self._analyse_root_cause(
            investigation, knowledge_items, reasoning_output, defects
        )
        result.workaround = self._discover_workaround(
            investigation, knowledge_items, reasoning_output
        )
        result.recommendations = self._build_recommendations(
            investigation, issue, result.root_cause, result.workaround,
            escalation_decision, result.investigation_quality
        )
        result.confidence_scores = self._compute_confidence_scores(
            result.root_cause, result.workaround, defects, knowledge_items,
            result.investigation_quality
        )
        result.information_gaps = self._compile_information_gaps(
            result.investigation_quality, investigation
        )
        result.key_findings = self._extract_key_findings(
            investigation, defects, knowledge_items, reasoning_output
        )
        result.risks_and_blockers = self._identify_risks(
            investigation, issue, result.investigation_quality, escalation_decision
        )

        logger.info(
            "AnalysisEngine.analyse complete: impact=%s | quality=%s | rca_confidence=%s | gaps=%d",
            result.customer_impact.impact_level,
            result.investigation_quality.quality_score,
            result.root_cause.rca_confidence,
            len(result.information_gaps),
        )
        return result

    # ------------------------------------------------------------------
    # Customer Impact
    # ------------------------------------------------------------------

    def _assess_customer_impact(self, investigation, issue, defects) -> CustomerImpact:
        ci = CustomerImpact()
        corpus = self._build_corpus(investigation, issue)

        # Production impact
        prod_signals = ("production", "prod env", "live system", "prod server",
                        "production outage", "service down", "unavailable")
        if any(s in corpus.lower() for s in prod_signals):
            ci.production_impact = "Production environment affected."
            ci.impact_level = "Critical"
        else:
            ci.production_impact = "Production impact not explicitly confirmed — verify with customer."
            ci.impact_level = "High"

        # User impact
        user_signals = ("users", "customers", "end users", "client", "transactions failing",
                        "cannot", "unable to", "blocked")
        if any(s in corpus.lower() for s in user_signals):
            ci.user_impact = "End users / transactions are being impacted."
        else:
            ci.user_impact = "User impact scope not specified — clarification recommended."

        # Business impact
        biz_signals = ("revenue", "sla", "compliance", "regulatory", "financial",
                       "critical business", "business critical")
        if any(s in corpus.lower() for s in biz_signals):
            ci.business_impact = "Business-critical operations affected. SLA / compliance risk present."
            ci.impact_level = "Critical"
        else:
            ci.business_impact = (
                "Business impact not fully quantified. "
                f"{len(defects)} historical defect(s) indicate a known issue pattern."
            )

        # Downgrade impact level if no production signal
        if ci.impact_level == "High" and defects:
            resolved = [d for d in defects if d.resolution and d.fix_versions]
            if resolved:
                ci.impact_level = "Medium"

        return ci

    # ------------------------------------------------------------------
    # Technical Impact
    # ------------------------------------------------------------------

    def _assess_technical_impact(
        self, investigation, issue, defects, knowledge_items
    ) -> TechnicalImpact:
        ti = TechnicalImpact()

        # Affected components — from JIRA + issue extraction
        components = list(investigation.components)
        if issue.component and issue.component not in components:
            components.append(issue.component)
        for d in defects[:5]:
            for c in d.components:
                if c not in components:
                    components.append(c)
        ti.affected_components = components or ["Unknown — component not specified in JIRA"]

        # Dependencies
        deps = []
        corpus = self._build_corpus(investigation, issue).lower()
        dep_map = {
            "jdbc": "Database / JDBC connection pool",
            "jms": "JMS / messaging broker",
            "ldap": "LDAP / Active Directory",
            "saml": "SAML / SSO identity provider",
            "ssl": "SSL/TLS certificate infrastructure",
            "kafka": "Apache Kafka",
            "mq": "IBM MQ",
            "rest": "REST upstream service",
            "soap": "SOAP/XML web service",
            "sftp": "SFTP server",
            "database": "Database server",
            "cluster": "Cluster / load balancer",
        }
        for kw, label in dep_map.items():
            if kw in corpus and label not in deps:
                deps.append(label)
        ti.dependencies = deps or ["No external dependencies detected"]

        # Risks
        risks = []
        if investigation.reopen_count > 0:
            risks.append(
                f"Issue reopened {investigation.reopen_count} time(s) — "
                "indicates incomplete resolution or recurring regression."
            )
        if investigation.is_stale:
            risks.append(f"Ticket is stale: {investigation.stale_reason}")
        if any(k.product_limitation for k in knowledge_items if k.product_limitation):
            risks.append("Known product limitation identified — workaround may be the only resolution path.")
        if len(defects) >= 3:
            risks.append(
                f"{len(defects)} similar defects found — potential product-wide recurring defect."
            )
        if not any(d.fix_versions for d in defects):
            risks.append("No fix version identified — resolution timeline is uncertain.")
        ti.risks = risks or ["No specific risks identified based on available evidence."]

        return ti

    # ------------------------------------------------------------------
    # Investigation Quality
    # ------------------------------------------------------------------

    def _assess_investigation_quality(self, investigation, issue) -> InvestigationQuality:
        iq = InvestigationQuality()
        corpus = self._build_investigation_corpus(investigation).lower()
        att_names = " ".join(a.get("filename", "").lower() for a in investigation.attachments)

        iq.missing_logs = not any(s in corpus or s in att_names for s in _LOG_INDICATORS)
        iq.missing_thread_dump = not any(s in corpus or s in att_names for s in _DUMP_INDICATORS)
        iq.missing_stack_trace = not any(s in corpus or s in att_names for s in _STACK_INDICATORS)
        iq.missing_configuration = not any(s in corpus or s in att_names for s in _CONFIG_INDICATORS)
        iq.missing_reproducer = not any(s in corpus for s in _REPRODUCER_INDICATORS)
        iq.missing_customer_impact = not any(s in corpus for s in _IMPACT_INDICATORS)
        # Environment info is considered present when the environment was explicitly stated
        # (i.e. NOT the default "On-Premise" fallback) OR when version/env keywords appear
        # in the investigation corpus.
        iq.missing_environment_info = not (
            (issue.environment and issue.environment != "On-Premise")
            or any(s in corpus for s in ("version", "fix level", "environment", "server"))
        )
        iq.missing_diagnostics = iq.missing_logs and iq.missing_thread_dump and iq.missing_stack_trace

        # Quality score
        missing_count = sum([
            iq.missing_logs, iq.missing_thread_dump, iq.missing_stack_trace,
            iq.missing_configuration, iq.missing_reproducer, iq.missing_customer_impact,
        ])
        if missing_count <= 1:
            iq.quality_score = "Good"
        elif missing_count <= 3:
            iq.quality_score = "Partial"
        else:
            iq.quality_score = "Poor"

        return iq

    # ------------------------------------------------------------------
    # Root Cause Analysis
    # ------------------------------------------------------------------

    def _analyse_root_cause(
        self, investigation, knowledge_items, reasoning_output, defects
    ) -> RootCauseAnalysis:
        rca = RootCauseAnalysis()

        # Confirmed RCA: comes from JIRA resolution notes or knowledge with fix version
        confirmed_sources = []
        for k in knowledge_items:
            if k.root_cause and k.fix_version:
                confirmed_sources.append(f"{k.defect_key}: {k.root_cause}")
        if investigation.resolution in ("Fixed", "Done", "Resolved") and confirmed_sources:
            rca.confirmed_rca = confirmed_sources[0]
            rca.rca_confidence = "High"
        elif confirmed_sources:
            rca.confirmed_rca = confirmed_sources[0]
            rca.rca_confidence = "Medium"

        # Suspected RCA: from reasoning engine
        if reasoning_output.probable_root_cause:
            rca.suspected_rca = reasoning_output.probable_root_cause

        # Evidence list
        evidence = []
        for d in defects[:5]:
            if d.fix_versions:
                evidence.append(f"{d.key} [{d.status}] — Fix: {', '.join(d.fix_versions)}")
            else:
                evidence.append(f"{d.key} [{d.status}] — No fix version")
        if investigation.resolution:
            evidence.append(f"JIRA {investigation.jira_key}: Resolution = {investigation.resolution}")
        rca.rca_evidence = evidence

        # Determine confidence level from numeric score
        score = reasoning_output.confidence_score
        if score >= 0.85:
            rca.rca_confidence = "High"
        elif score >= 0.60:
            rca.rca_confidence = "Medium"
        else:
            rca.rca_confidence = "Low"

        return rca

    # ------------------------------------------------------------------
    # Workaround Discovery
    # ------------------------------------------------------------------

    def _discover_workaround(
        self, investigation, knowledge_items, reasoning_output
    ) -> WorkaroundAnalysis:
        wa = WorkaroundAnalysis()

        # From knowledge extraction
        for k in knowledge_items:
            if k.workaround and not wa.existing_workaround:
                wa.existing_workaround = k.workaround
            if k.product_limitation:
                wa.known_limitations.append(k.product_limitation)

        # From reasoning engine
        if reasoning_output.workaround and not wa.existing_workaround:
            wa.existing_workaround = reasoning_output.workaround

        # Scan JIRA comments for temporary fix / config change hints
        corpus = " ".join(investigation.comments + investigation.internal_notes).lower()
        temp_fix_re = re.compile(
            r"(?:temporary fix|temp fix|quick fix|interim fix|workaround)[:\s]+([^\n.]{20,200})",
            re.IGNORECASE,
        )
        config_re = re.compile(
            r"(?:config(?:uration)?\s+change|set\s+\w+\s+to|increase|decrease|enable|disable)[:\s]+([^\n.]{20,150})",
            re.IGNORECASE,
        )
        for m in temp_fix_re.findall(" ".join(investigation.comments + investigation.internal_notes)):
            if m not in wa.temporary_fixes:
                wa.temporary_fixes.append(m.strip()[:200])
        for m in config_re.findall(" ".join(investigation.comments + investigation.internal_notes)):
            if m not in wa.configuration_changes:
                wa.configuration_changes.append(m.strip()[:200])

        # Confidence
        if wa.existing_workaround:
            wa.workaround_confidence = "High" if any(
                k.fix_version for k in knowledge_items
            ) else "Medium"
        elif wa.temporary_fixes or wa.configuration_changes:
            wa.workaround_confidence = "Medium"

        return wa

    # ------------------------------------------------------------------
    # Recommendation Engine
    # ------------------------------------------------------------------

    def _build_recommendations(
        self, investigation, issue, rca, workaround, escalation, iq
    ) -> Recommendations:
        rec = Recommendations()

        # Immediate actions
        if iq.missing_logs:
            rec.immediate_actions.append("Collect server logs for the incident time window.")
        if iq.missing_stack_trace:
            rec.immediate_actions.append("Obtain stack trace or exception details from customer.")
        if iq.missing_reproducer:
            rec.immediate_actions.append("Request reproduction steps and test case from customer.")
        if workaround.existing_workaround:
            rec.immediate_actions.append(
                f"Apply available workaround immediately: {workaround.existing_workaround[:200]}"
            )
        if not rec.immediate_actions:
            rec.immediate_actions.append(
                "Continue monitoring — no immediate blocker actions identified."
            )

        # Support actions
        rec.support_actions.append("Validate fix version applicability against customer environment.")
        rec.support_actions.append("Confirm exact product version and installed fix level.")
        if investigation.reopen_count > 0:
            rec.support_actions.append(
                f"Review previous reopen cycles ({investigation.reopen_count} total) "
                "to identify root cause of incomplete resolution."
            )
        if investigation.has_investigation_gap:
            rec.support_actions.append(
                f"Address investigation gap: {investigation.investigation_gap_reason}"
            )
        rec.support_actions.append(
            "Update JIRA ticket with latest customer status and investigation findings."
        )

        # Engineering actions
        if escalation.escalate:
            rec.engineering_actions.append(escalation.recommended_next_action)
            rec.engineering_actions.append(
                "Provide Engineering with all collected logs, stack traces, and reproducer."
            )
            if investigation.linked_issues:
                rec.engineering_actions.append(
                    f"Review {len(investigation.linked_issues)} linked issue(s) for related defects."
                )
        else:
            rec.engineering_actions.append(
                "Engineering escalation not required. Apply known fix and validate."
            )

        # Preventive actions
        rec.preventive_actions.append("Enable enhanced monitoring on affected component post-fix.")
        rec.preventive_actions.append("Add regression test coverage for this failure pattern.")
        if investigation.is_stale:
            rec.preventive_actions.append(
                "Implement ticket SLA enforcement to prevent stale investigations."
            )

        return rec

    # ------------------------------------------------------------------
    # Confidence Scoring
    # ------------------------------------------------------------------

    def _compute_confidence_scores(
        self, rca, workaround, defects, knowledge_items, iq
    ) -> ConfidenceScores:
        cs = ConfidenceScores()
        cs.root_cause = rca.rca_confidence
        cs.workaround = workaround.workaround_confidence

        # Recommendation confidence
        resolved_with_fix = [d for d in defects if d.resolution and d.fix_versions]
        if resolved_with_fix and rca.rca_confidence == "High":
            cs.recommendation = "High"
        elif resolved_with_fix or rca.rca_confidence == "Medium":
            cs.recommendation = "Medium"
        else:
            cs.recommendation = "Low"

        # Risk assessment confidence
        if iq.quality_score == "Good":
            cs.risk_assessment = "High"
        elif iq.quality_score == "Partial":
            cs.risk_assessment = "Medium"
        else:
            cs.risk_assessment = "Low"

        return cs

    # ------------------------------------------------------------------
    # Information Gaps
    # ------------------------------------------------------------------

    def _compile_information_gaps(self, iq, investigation) -> list:
        gaps = []
        if iq.missing_logs:
            gaps.append("Missing server/application logs for the incident period.")
        if iq.missing_thread_dump:
            gaps.append("Missing thread dump — required for concurrency/deadlock analysis.")
        if iq.missing_stack_trace:
            gaps.append("Missing stack trace — required for precise root cause identification.")
        if iq.missing_configuration:
            gaps.append("Missing configuration details (server.xml, wrapper.conf, adapter settings).")
        if iq.missing_reproducer:
            gaps.append("Missing reproducer / steps to reproduce the issue.")
        if iq.missing_customer_impact:
            gaps.append("Customer impact not quantified — request production/user impact statement.")
        if iq.missing_environment_info:
            gaps.append("Environment information incomplete — confirm product version, fix level, OS, JVM.")
        if iq.missing_diagnostics:
            gaps.append("No diagnostic artefacts collected — critical for Engineering investigation.")
        if investigation.attachments == [] and investigation.jira_key:
            gaps.append(
                f"JIRA {investigation.jira_key} has no attachments — "
                "attach logs and dumps directly to the ticket."
            )
        if investigation.has_investigation_gap:
            gaps.append(f"Investigation gap detected: {investigation.investigation_gap_reason}")
        return gaps

    # ------------------------------------------------------------------
    # Key Findings
    # ------------------------------------------------------------------

    def _extract_key_findings(self, investigation, defects, knowledge_items, reasoning) -> list:
        findings = []
        if investigation.jira_key and investigation.status:
            findings.append(
                f"JIRA {investigation.jira_key} is currently '{investigation.status}' "
                f"(Assignee: {investigation.assignee})."
            )
        if investigation.fix_versions:
            findings.append(f"Fix available in: {', '.join(investigation.fix_versions)}.")
        if investigation.reopen_count > 0:
            findings.append(
                f"Issue reopened {investigation.reopen_count} time(s) — "
                "incomplete resolution or regression pattern."
            )
        if defects:
            findings.append(
                f"{len(defects)} similar historical defect(s) identified; "
                f"top match: {defects[0].key} ({defects[0].summary[:80]})."
            )
        if reasoning.recurring_pattern_detected:
            findings.append(
                f"Recurring pattern: {reasoning.recurring_pattern_description}"
            )
        for k in knowledge_items[:3]:
            if k.root_cause:
                findings.append(f"RCA from {k.defect_key}: {k.root_cause[:200]}")
                break
        return findings

    # ------------------------------------------------------------------
    # Risks and Blockers
    # ------------------------------------------------------------------

    def _identify_risks(self, investigation, issue, iq, escalation) -> list:
        risks = []
        if investigation.is_stale:
            risks.append(f"STALE TICKET: {investigation.stale_reason}")
        if investigation.reopen_count >= 2:
            risks.append(
                f"HIGH REOPEN RATE: Issue reopened {investigation.reopen_count} times — "
                "suggests systemic root cause not yet addressed."
            )
        if iq.quality_score == "Poor":
            risks.append(
                "POOR INVESTIGATION QUALITY: Multiple diagnostic artefacts missing. "
                "Engineering investigation will be blocked."
            )
        if escalation.escalate and iq.missing_reproducer:
            risks.append(
                "ESCALATION BLOCKER: Cannot escalate to Engineering without a reproducer."
            )
        if investigation.escalation_events > 0:
            risks.append(
                f"ESCALATION HISTORY: {investigation.escalation_events} escalation event(s) "
                "detected in changelog — this is a high-visibility issue."
            )
        if not risks:
            risks.append("No critical blockers identified based on current evidence.")
        return risks

    # ------------------------------------------------------------------
    # Corpus helpers
    # ------------------------------------------------------------------

    def _build_corpus(self, investigation, issue) -> str:
        parts = [
            investigation.summary,
            investigation.description,
            issue.raw_description,
            " ".join(investigation.comments[:5]),
        ]
        return " ".join(p for p in parts if p)

    def _build_investigation_corpus(self, investigation) -> str:
        parts = [
            investigation.summary,
            investigation.description,
        ]
        parts.extend(investigation.comments)
        parts.extend(investigation.internal_notes)
        return " ".join(p for p in parts if p)
