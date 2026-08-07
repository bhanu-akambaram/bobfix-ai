"""
IBM webMethods Support Intelligence - Report Generator
Produces the STANDARD 9-SECTION INVESTIGATION REPORT (project baseline).

MANDATORY REPORT STRUCTURE — DO NOT REORDER, RENAME, ADD, OR REMOVE SECTIONS:
  1. Problem
  2. Findings from JIRAs
  3. Analysis
  4. Root Cause
  5. Existing Reference JIRAs
  6. Response for the Customer
  7. Details for Engineering Team if Qualified to Report
  8. Suggested Actions / Recommendations
  9. Final Recommendation

If data is unavailable for any section, the section is populated with "Not Available".

All outputs are derived entirely from JIRA live data and analysis results.
No recommendations or summaries are generated without first reading JIRA.
"""
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Section sentinel — used when data is genuinely unavailable
# ---------------------------------------------------------------------------
_NOT_AVAILABLE = "Not Available"

# ---------------------------------------------------------------------------
# Report header / footer constants
# ---------------------------------------------------------------------------
_LINE70 = "=" * 70
_HEADER = (
    _LINE70 + "\n"
    "IBM WEBMETHODS SUPPORT INTELLIGENCE -- INVESTIGATION REPORT\n"
    + _LINE70
)
_FOOTER = (
    _LINE70 + "\n"
    "IBM webMethods Support Intelligence -- IBM Bob Agent Mode + watsonx\n"
    + _LINE70
)

_SEP = "-" * 40


def _section(number: int, title: str, body: str) -> str:
    """Format a single numbered section."""
    return (
        f"\n{number}. {title}\n"
        f"{_SEP}\n"
        f"{body.strip() if body.strip() else _NOT_AVAILABLE}\n"
    )


# Default JIRA base URL — overridden at runtime by JiraConfig.base_url
_DEFAULT_JIRA_BASE = "https://ibm-middleware.atlassian.net"


class ReportGenerator:
    """
    JIRA-First Report Generator.
    Enforces the mandatory 9-section investigation report standard.
    Consumes a JiraInvestigation, AnalysisResult, and pipeline outputs
    to produce fully structured, evidence-based reports.
    """

    def __init__(self, jira_base_url: str = _DEFAULT_JIRA_BASE):
        self._jira_base = jira_base_url.rstrip("/")

    # ------------------------------------------------------------------
    # Public API — primary entry point
    # ------------------------------------------------------------------

    def generate_standard_report(
        self,
        investigation,      # JiraInvestigation
        issue,              # ExtractedIssue
        defects: list,      # [JiraDefect]
        knowledge_items: list,
        analysis,           # AnalysisResult
        reasoning,          # ReasoningOutput
        escalation,         # EscalationDecision
    ) -> str:
        """
        Generate the mandatory 9-section investigation report.
        This is the canonical output for every webMethods Support Intelligence investigation.
        Section order, titles, and numbering are immutable.
        """
        s1  = self._section_1_problem(investigation, issue)
        s2  = self._section_2_findings_from_jiras(investigation, defects, knowledge_items)
        s3  = self._section_3_analysis(investigation, issue, analysis, reasoning)
        s4  = self._section_4_root_cause(investigation, analysis, reasoning, knowledge_items)
        s5  = self._section_5_reference_jiras(defects, investigation)
        s6  = self._section_6_customer_response(investigation, issue, analysis, reasoning, escalation)
        s7  = self._section_7_engineering_details(investigation, issue, defects, knowledge_items,
                                                   analysis, reasoning, escalation)
        s8  = self._section_8_recommendations(analysis, escalation, reasoning)
        s9  = self._section_9_final_recommendation(investigation, analysis, escalation, reasoning)

        return (
            f"\n{_HEADER}\n"
            + s1 + s2 + s3 + s4 + s5 + s6 + s7 + s8 + s9
            + f"\n{_FOOTER}\n"
        )

    # ------------------------------------------------------------------
    # Legacy compatibility — still called by WMSupportReport.format_report()
    # All delegate to generate_standard_report or produce supplementary blocks.
    # ------------------------------------------------------------------

    def generate_executive_summary(self, investigation, issue, analysis, escalation, reasoning) -> str:
        """Executive summary block — surfaced within Section 3 (Analysis)."""
        jira_ref = f"JIRA: {investigation.jira_key}" if investigation.jira_key else "JIRA: N/A"
        product = issue.product or "IBM webMethods"
        status = investigation.status or escalation.classification
        confidence_pct = round(reasoning.confidence_score * 100, 1)
        escalate_str = (
            "⚠ Engineering escalation recommended"
            if escalation.escalate
            else "✓ Existing resolution available"
        )
        rca = (
            analysis.root_cause.confirmed_rca
            or analysis.root_cause.suspected_rca
            or _NOT_AVAILABLE
        )
        findings = "\n".join(f"  • {f}" for f in analysis.key_findings[:4]) or f"  {_NOT_AVAILABLE}"
        gap_count = len(analysis.information_gaps)
        gap_str = f"{gap_count} information gap(s) identified" if gap_count else "No critical gaps"

        return (
            f"EXECUTIVE SUMMARY\n"
            f"{'='*70}\n"
            f"Product:          {product}\n"
            f"Reference:        {jira_ref}\n"
            f"Current Status:   {status}\n"
            f"Escalation:       {escalate_str}\n"
            f"Confidence:       {confidence_pct}% ({analysis.confidence_scores.root_cause})\n"
            f"Information Gaps: {gap_str}\n"
            f"{'='*70}\n\n"
            f"KEY ISSUE\n{_SEP}\n{issue.normalized_summary}\n\n"
            f"KEY FINDINGS\n{_SEP}\n{findings}\n\n"
            f"ROOT CAUSE\n{_SEP}\n{rca}\n"
        )

    def generate_customer_report(self, investigation, issue, analysis, reasoning, escalation) -> str:
        """Customer-safe report — maps to Section 6 content."""
        return self._section_6_customer_response(
            investigation, issue, analysis, reasoning, escalation
        )

    def generate_engineering_report(
        self, investigation, issue, defects, knowledge_items, analysis, reasoning, escalation
    ) -> str:
        """Engineering report — maps to Section 7 content."""
        return self._section_7_engineering_details(
            investigation, issue, defects, knowledge_items, analysis, reasoning, escalation
        )

    def generate_information_gaps_section(self, analysis) -> str:
        """Information gaps — surfaced in Section 8."""
        if not analysis.information_gaps:
            return f"## Information Gaps\n{'='*70}\nNo critical information gaps identified.\n"
        gaps_str = "\n".join(f"  ☐ {g}" for g in analysis.information_gaps)
        quality = analysis.investigation_quality.quality_score
        return (
            f"## Information Gaps\n{'='*70}\n"
            f"Investigation Quality: {quality}\n\n"
            f"{gaps_str}\n"
        )

    def generate_confidence_assessment(self, analysis, reasoning) -> str:
        """Confidence assessment — surfaced in Section 9."""
        cs = analysis.confidence_scores
        pct = round(reasoning.confidence_score * 100, 1)
        return (
            f"## Confidence Assessment\n{'='*70}\n"
            f"Overall Confidence Score:  {pct}%\n"
            f"Root Cause Confidence:     {cs.root_cause}\n"
            f"Recommendation Confidence: {cs.recommendation}\n"
            f"Workaround Confidence:     {cs.workaround}\n"
            f"Risk Assessment Confidence:{cs.risk_assessment}\n\n"
            f"Confidence Basis:\n  {reasoning.confidence_explanation}\n"
        )

    # ------------------------------------------------------------------
    # Section builders — implement the 9-section mandatory template
    # ------------------------------------------------------------------

    def _section_1_problem(self, investigation, issue) -> str:
        """
        Section 1: Problem
        What is failing, who reported it, product/version/component context,
        error codes, failure patterns, and environment.
        """
        jira_ref = (
            f"JIRA Key:       {investigation.jira_key}\n"
            f"  Status:         {investigation.status or _NOT_AVAILABLE}\n"
            f"  Priority:       {investigation.priority or _NOT_AVAILABLE}\n"
            f"  Assignee:       {investigation.assignee or _NOT_AVAILABLE}\n"
            f"  Reporter:       {investigation.reporter or _NOT_AVAILABLE}\n"
            f"  Created:        {investigation.created[:10] if investigation.created else _NOT_AVAILABLE}\n"
            f"  Last Updated:   {investigation.updated[:10] if investigation.updated else _NOT_AVAILABLE}"
        ) if investigation.jira_key else f"JIRA Key:       {_NOT_AVAILABLE} (no key supplied — offline mode)"

        error_codes = ", ".join(issue.error_codes) if issue.error_codes else _NOT_AVAILABLE
        failure_patterns = ", ".join(issue.failure_patterns) if issue.failure_patterns else _NOT_AVAILABLE
        labels = ", ".join(investigation.labels) if investigation.labels else _NOT_AVAILABLE
        components = ", ".join(investigation.components) if investigation.components else _NOT_AVAILABLE

        # Sync status
        sync_note = ""
        if investigation.sync_status_message:
            sync_note = f"\n  Description Sync: {investigation.sync_status_message}"

        body = (
            f"Product:        {issue.product or _NOT_AVAILABLE}\n"
            f"  Component:      {issue.component or _NOT_AVAILABLE}\n"
            f"  Version:        {issue.version or _NOT_AVAILABLE}\n"
            f"  Environment:    {issue.environment or _NOT_AVAILABLE}\n"
            f"  Error Codes:    {error_codes}\n"
            f"  Failure Pattern:{failure_patterns}\n"
            f"  JIRA Labels:    {labels}\n"
            f"  JIRA Components:{components}\n"
            f"\n  {jira_ref}"
            f"{sync_note}\n\n"
            f"Problem Description:\n"
            f"  {issue.raw_description.strip()}"
        )
        return _section(1, "Problem", body)

    def _section_2_findings_from_jiras(self, investigation, defects, knowledge_items) -> str:
        """
        Section 2: Findings from JIRAs
        Live JIRA data: summary, description excerpt, comments, internal notes,
        changelog/history summary, linked issues, attachments.
        """
        # Live JIRA content
        if investigation.jira_key:
            jira_desc = (
                investigation.description[:600].strip()
                if investigation.description
                else _NOT_AVAILABLE
            )
            comments_str = (
                "\n".join(f"  • {c[:300]}" for c in investigation.comments[:5])
                or f"  {_NOT_AVAILABLE}"
            )
            internal_str = (
                "\n".join(f"  • {n[:300]}" for n in investigation.internal_notes[:3])
                or f"  {_NOT_AVAILABLE}"
            )
            attachments_str = (
                ", ".join(a.get("filename", "") for a in investigation.attachments[:5])
                or _NOT_AVAILABLE
            )
            linked_str = (
                "\n".join(
                    f"  • {li.key} [{li.link_type}]: {li.summary} ({li.status})"
                    for li in investigation.linked_issues[:5]
                ) or f"  {_NOT_AVAILABLE}"
            )
            history = investigation.history_summary or _NOT_AVAILABLE
            fix_versions = ", ".join(investigation.fix_versions) or _NOT_AVAILABLE
            resolution = investigation.resolution or _NOT_AVAILABLE

            live_block = (
                f"Live JIRA Data — {investigation.jira_key}:\n\n"
                f"  JIRA Summary:\n    {investigation.summary or _NOT_AVAILABLE}\n\n"
                f"  JIRA Description (excerpt):\n    {jira_desc}\n\n"
                f"  Fix Versions: {fix_versions}\n"
                f"  Resolution:   {resolution}\n\n"
                f"  Public Comments ({len(investigation.comments)}):\n{comments_str}\n\n"
                f"  Internal Notes ({len(investigation.internal_notes)}):\n{internal_str}\n\n"
                f"  Attachments:  {attachments_str}\n\n"
                f"  Linked Issues:\n{linked_str}\n\n"
                f"  Changelog / History Summary:\n    {history}\n"
            )
        else:
            live_block = (
                f"Live JIRA Data: {_NOT_AVAILABLE}\n"
                f"  Reason: No JIRA key supplied or JIRA credentials not configured.\n"
                f"  Action: Re-run with --jira-key <KEY> for live data retrieval.\n"
            )

        # Historical defects found via JQL search
        if defects:
            defect_rows = "\n".join(
                f"  • {d.key}: {d.summary[:80]} "
                f"[{d.status}] "
                + (f"| Fix: {', '.join(d.fix_versions[:2])}" if d.fix_versions else "| Fix: N/A")
                + f" | Relevance: {round(d.relevance_score * 100):.0f}%"
                for d in defects[:8]
            )
            defect_block = (
                f"\nHistorical Defect Search — {len(defects)} match(es) found:\n"
                f"{defect_rows}\n"
            )
        else:
            defect_block = f"\nHistorical Defect Search: {_NOT_AVAILABLE} — no matching defects found.\n"

        # Knowledge extracted from defects
        useful = [k for k in knowledge_items if k.is_useful()]
        if useful:
            knowledge_lines = "\n".join(
                f"  • [{k.defect_key}] "
                + (f"Root Cause: {k.root_cause[:150]}" if k.root_cause else "")
                + (f" | Fix: {k.fix_version}" if k.fix_version else "")
                for k in useful[:5]
            )
            knowledge_block = f"\nExtracted Knowledge ({len(useful)} defect(s) with RCA/fix data):\n{knowledge_lines}\n"
        else:
            knowledge_block = f"\nExtracted Knowledge: {_NOT_AVAILABLE} — no structured RCA or fix data found in matched defects.\n"

        body = live_block + defect_block + knowledge_block
        return _section(2, "Findings from JIRAs", body)

    def _section_3_analysis(self, investigation, issue, analysis, reasoning) -> str:
        """
        Section 3: Analysis
        Customer impact, technical impact, investigation quality, key findings,
        recurring pattern detection, confidence.
        """
        ci = analysis.customer_impact
        ti = analysis.technical_impact
        iq = analysis.investigation_quality

        findings = "\n".join(f"  • {f}" for f in analysis.key_findings) or f"  {_NOT_AVAILABLE}"
        components = "\n".join(f"  • {c}" for c in ti.affected_components) or f"  {_NOT_AVAILABLE}"
        dependencies = "\n".join(f"  • {d}" for d in ti.dependencies) or f"  {_NOT_AVAILABLE}"
        risks = "\n".join(f"  • {r}" for r in ti.risks + analysis.risks_and_blockers) or f"  {_NOT_AVAILABLE}"

        pattern_str = (
            f"YES — {reasoning.recurring_pattern_description}"
            if reasoning.recurring_pattern_detected
            else "No recurring pattern detected"
        )

        confidence_pct = round(reasoning.confidence_score * 100, 1)
        confidence_basis = reasoning.confidence_explanation or _NOT_AVAILABLE

        stale_line = ""
        if investigation.is_stale:
            stale_line = f"\n  ⚠ STALE TICKET: {investigation.stale_reason}"
        gap_line = ""
        if investigation.has_investigation_gap:
            gap_line = f"\n  ⚠ INVESTIGATION GAP: {investigation.investigation_gap_reason}"

        body = (
            f"Customer Impact:\n"
            f"  Impact Level:       {ci.impact_level}\n"
            f"  Production Impact:  {ci.production_impact or _NOT_AVAILABLE}\n"
            f"  User Impact:        {ci.user_impact or _NOT_AVAILABLE}\n"
            f"  Business Impact:    {ci.business_impact or _NOT_AVAILABLE}\n\n"
            f"Technical Impact:\n"
            f"  Affected Components:\n{components}\n"
            f"  Dependencies:\n{dependencies}\n\n"
            f"Investigation Quality: {iq.quality_score}\n"
            f"  Missing Logs:         {'Yes' if iq.missing_logs else 'No'}\n"
            f"  Missing Stack Trace:  {'Yes' if iq.missing_stack_trace else 'No'}\n"
            f"  Missing Reproducer:   {'Yes' if iq.missing_reproducer else 'No'}\n"
            f"  Missing Config:       {'Yes' if iq.missing_configuration else 'No'}\n"
            f"  Missing Thread Dump:  {'Yes' if iq.missing_thread_dump else 'No'}{stale_line}{gap_line}\n\n"
            f"Key Findings:\n{findings}\n\n"
            f"Recurring Pattern: {pattern_str}\n\n"
            f"Risks and Blockers:\n{risks}\n\n"
            f"Analysis Confidence: {confidence_pct}%\n"
            f"  Basis: {confidence_basis}"
        )
        return _section(3, "Analysis", body)

    def _section_4_root_cause(self, investigation, analysis, reasoning, knowledge_items) -> str:
        """
        Section 4: Root Cause
        Confirmed RCA, suspected RCA, supporting evidence, confidence level.
        """
        rca = analysis.root_cause
        confirmed = rca.confirmed_rca or _NOT_AVAILABLE
        suspected = rca.suspected_rca or reasoning.probable_root_cause or _NOT_AVAILABLE
        confidence = rca.rca_confidence

        evidence = "\n".join(f"  • {e}" for e in rca.rca_evidence) or f"  {_NOT_AVAILABLE}"

        # Workaround
        wa = analysis.workaround
        workaround = wa.existing_workaround or reasoning.workaround or _NOT_AVAILABLE
        temp_fixes = "\n".join(f"  • {t}" for t in wa.temporary_fixes) or f"  {_NOT_AVAILABLE}"
        config_changes = "\n".join(f"  • {c}" for c in wa.configuration_changes) or f"  {_NOT_AVAILABLE}"
        limitations = "\n".join(f"  • {l}" for l in wa.known_limitations) or f"  {_NOT_AVAILABLE}"

        body = (
            f"Confirmed Root Cause:\n"
            f"  {confirmed}\n\n"
            f"Suspected Root Cause:\n"
            f"  {suspected}\n\n"
            f"Root Cause Confidence: {confidence}\n\n"
            f"Supporting Evidence:\n{evidence}\n\n"
            f"Workaround:\n"
            f"  {workaround}\n\n"
            f"Temporary Fixes:\n{temp_fixes}\n\n"
            f"Configuration Changes:\n{config_changes}\n\n"
            f"Known Limitations:\n{limitations}\n"
            f"  Workaround Confidence: {wa.workaround_confidence}"
        )
        return _section(4, "Root Cause", body)

    def _section_5_reference_jiras(self, defects, investigation) -> str:
        """
        Section 5: Existing Reference JIRAs
        Full table of matched historical defects with status, fix versions, and relevance.
        """
        if not defects:
            body = (
                f"No reference JIRAs found matching this issue.\n"
                f"  Reason: No similar historical defects matched the extracted error codes,\n"
                f"  failure patterns, or component keywords in the configured JIRA projects."
            )
            return _section(5, "Existing Reference JIRAs", body)

        col_key = 16
        col_sum = 60
        col_sta = 14
        col_fix = 18
        col_rel = 10
        header = (
            f"  | {'Key':<{col_key}} | {'Summary':<{col_sum}} | {'Status':<{col_sta}} | "
            f"{'Fix Version':<{col_fix}} | {'Rel%':<{col_rel}} |\n"
            f"  |{'-'*(col_key+2)}|{'-'*(col_sum+2)}|{'-'*(col_sta+2)}|{'-'*(col_fix+2)}|{'-'*(col_rel+2)}|"
        )
        rows = "\n".join(
            f"  | {d.key:<{col_key}} | {d.summary[:col_sum]:<{col_sum}} | "
            f"{d.status:<{col_sta}} | "
            f"{(', '.join(d.fix_versions[:2]) or 'N/A'):<{col_fix}} | "
            f"{round(d.relevance_score * 100):<{col_rel}.0f} |"
            for d in defects[:10]
        )
        url_notes = "\n".join(
            f"  • {d.key}: {d.url}"
            for d in defects[:5]
        )

        # Parent / linked issues from the live investigation
        linked_str = ""
        if investigation.jira_key and (investigation.linked_issues or investigation.parent_key or investigation.child_keys):
            linked_parts = []
            if investigation.parent_key:
                linked_parts.append(f"  Parent: {investigation.parent_key}")
            if investigation.child_keys:
                linked_parts.append(f"  Children: {', '.join(investigation.child_keys)}")
            for li in investigation.linked_issues[:5]:
                linked_parts.append(
                    f"  • {li.key} [{li.link_type}]: {li.summary} ({li.status}) — {li.url}"
                )
            linked_str = "\n\nLinked / Related Issues from live JIRA:\n" + "\n".join(linked_parts)

        body = (
            f"Total matches: {len(defects)}\n\n"
            f"{header}\n{rows}\n\n"
            f"JIRA URLs:\n{url_notes}"
            f"{linked_str}"
        )
        return _section(5, "Existing Reference JIRAs", body)

    def _section_6_customer_response(self, investigation, issue, analysis, reasoning, escalation) -> str:
        """
        Section 6: Response for the Customer
        Customer-safe language only. No internal discussions, confidential details,
        or engineering-internal comments.
        """
        product = issue.product or "IBM webMethods"
        version = issue.version or "your current version"
        patterns = ", ".join(issue.failure_patterns) if issue.failure_patterns else "the reported issue"

        # Status
        if investigation.resolution in ("Fixed", "Done", "Resolved") and investigation.fix_versions:
            status_line = (
                f"A resolution is available. The issue has been fixed in "
                f"{', '.join(investigation.fix_versions)}."
            )
        elif escalation.escalate:
            status_line = (
                "Our Engineering team is currently investigating this issue. "
                "We will provide an update as soon as a resolution is confirmed."
            )
        else:
            status_line = (
                "A resolution path has been identified based on our analysis of similar cases."
            )

        # Workaround block
        wa = analysis.workaround
        workaround_text = wa.existing_workaround or reasoning.workaround
        if workaround_text:
            workaround_block = f"\nWorkaround:\n  {workaround_text}\n"
        else:
            workaround_block = "\nWorkaround: Not currently available.\n"

        # Fix version
        fix_versions = investigation.fix_versions or ([reasoning.fix_version] if reasoning.fix_version else [])
        if fix_versions:
            fix_block = f"\nFix Available In: {', '.join(fix_versions)}\n"
        else:
            fix_block = f"\nFix Version: {_NOT_AVAILABLE} — Engineering assessment in progress.\n"

        # Customer next steps (filter out internal/diagnostic items)
        next_steps = []
        if fix_versions:
            next_steps.append(
                f"Apply the available fix ({', '.join(fix_versions)}) in a "
                "non-production environment first, then promote to production."
            )
        for a in analysis.recommendations.immediate_actions[:3]:
            if not any(w in a.lower() for w in (
                "collect server log", "stack trace", "thread dump",
                "request reproduction", "internal",
            )):
                next_steps.append(a)
        if not next_steps:
            next_steps.append(escalation.recommended_next_action)
        next_steps_str = "\n".join(f"  {i+1}. {s}" for i, s in enumerate(next_steps))

        impact_level = analysis.customer_impact.impact_level

        body = (
            f"Dear Customer,\n\n"
            f"Thank you for contacting IBM Support. We have investigated the reported issue\n"
            f"with {product} (version: {version}) — {patterns}.\n\n"
            f"Current Status:\n"
            f"  {status_line}\n\n"
            f"Impact Assessment: {impact_level}\n"
            f"  {analysis.customer_impact.production_impact or _NOT_AVAILABLE}\n"
            f"  {analysis.customer_impact.user_impact or _NOT_AVAILABLE}\n"
            f"{workaround_block}"
            f"{fix_block}\n"
            f"Recommended Next Steps:\n{next_steps_str}\n\n"
            f"We will continue to keep you informed of progress. Please do not hesitate to\n"
            f"contact us if the situation changes or you require further clarification.\n\n"
            f"Kind regards,\nIBM webMethods Support Intelligence"
        )
        return _section(6, "Response for the Customer", body)

    def _section_7_engineering_details(
        self, investigation, issue, defects, knowledge_items, analysis, reasoning, escalation
    ) -> str:
        """
        Section 7: Details for Engineering Team if Qualified to Report
        Full technical detail — internal notes, changelog analysis, evidence,
        reproduction steps, testing requirements.
        Only populated when escalation.escalate is True OR a live JIRA ticket exists.
        """
        qualify = escalation.escalate or bool(investigation.jira_key)

        if not qualify:
            body = (
                f"Engineering Escalation Qualified: NO\n"
                f"  Classification: {escalation.classification}\n"
                f"  Justification:  {escalation.justification}\n\n"
                f"This issue does not currently qualify for Engineering team reporting.\n"
                f"Apply the available workaround/fix and monitor for recurrence.\n"
                f"Re-qualify for escalation if the issue persists after applying the known fix."
            )
            return _section(7, "Details for Engineering Team if Qualified to Report", body)

        jira_id = investigation.jira_key or _NOT_AVAILABLE
        product = issue.product or _NOT_AVAILABLE
        component = issue.component or _NOT_AVAILABLE
        confidence_pct = round(reasoning.confidence_score * 100, 1)
        escalate_str = (
            "YES — Engineering engagement required"
            if escalation.escalate
            else "NO — Existing resolution available"
        )
        priority = "P1 — Critical" if reasoning.confidence_score >= 0.8 else "P2 — High"

        # Changelog
        changelog_block = self._format_changelog_analysis(investigation)

        # Defect table
        col_key = 14
        col_sum = 55
        col_sta = 12
        col_fix = 14
        if defects:
            defect_header = (
                f"  | {'Key':<{col_key}} | {'Summary':<{col_sum}} | {'Status':<{col_sta}} | {'Fix Ver':<{col_fix}} |\n"
                f"  |{'-'*(col_key+2)}|{'-'*(col_sum+2)}|{'-'*(col_sta+2)}|{'-'*(col_fix+2)}|"
            )
            defect_rows = "\n".join(
                f"  | {d.key:<{col_key}} | {d.summary[:col_sum]:<{col_sum}} | "
                f"{d.status:<{col_sta}} | {(', '.join(d.fix_versions[:2]) or 'N/A'):<{col_fix}} |"
                for d in defects[:8]
            )
            defect_block = f"{defect_header}\n{defect_rows}"
        else:
            defect_block = f"  {_NOT_AVAILABLE} — no matching historical defects found."

        # Technical findings
        tech_findings = "\n".join(f"  • {f}" for f in analysis.key_findings) or f"  {_NOT_AVAILABLE}"

        # Root cause
        confirmed = analysis.root_cause.confirmed_rca or _NOT_AVAILABLE
        suspected = analysis.root_cause.suspected_rca or _NOT_AVAILABLE
        rca_conf = analysis.root_cause.rca_confidence

        # Evidence
        evidence_str = (
            "\n".join(f"  • {e}" for e in analysis.root_cause.rca_evidence)
            or f"  {_NOT_AVAILABLE}"
        )

        # Affected components / dependencies
        components_str = (
            "\n".join(f"  • {c}" for c in analysis.technical_impact.affected_components)
            or f"  {_NOT_AVAILABLE}"
        )
        deps_str = (
            "\n".join(f"  • {d}" for d in analysis.technical_impact.dependencies)
            or f"  {_NOT_AVAILABLE}"
        )

        # Risks
        risks_str = (
            "\n".join(f"  • {r}" for r in (analysis.technical_impact.risks + analysis.risks_and_blockers))
            or f"  {_NOT_AVAILABLE}"
        )

        # Workaround
        wa = analysis.workaround
        workaround_str = wa.existing_workaround or _NOT_AVAILABLE
        temp_fixes_str = "\n".join(f"  • {t}" for t in wa.temporary_fixes) or f"  {_NOT_AVAILABLE}"
        config_changes_str = "\n".join(f"  • {c}" for c in wa.configuration_changes) or f"  {_NOT_AVAILABLE}"
        limitations_str = "\n".join(f"  • {l}" for l in wa.known_limitations) or f"  {_NOT_AVAILABLE}"

        # Internal notes
        if investigation.internal_notes:
            internal_str = "\n\n".join(
                f"  [{i+1}] {n[:500]}"
                for i, n in enumerate(investigation.internal_notes[:5])
            )
        else:
            internal_str = f"  {_NOT_AVAILABLE} — no internal notes in JIRA ticket."

        # Linked issues
        linked_str = (
            "\n".join(
                f"  • {li.key} [{li.link_type}]: {li.summary} ({li.status})"
                for li in investigation.linked_issues[:6]
            ) or f"  {_NOT_AVAILABLE}"
        )

        # Open questions
        open_questions = self._derive_open_questions(investigation, analysis, defects)
        open_q_str = "\n".join(f"  ? {q}" for q in open_questions) or f"  {_NOT_AVAILABLE}"

        # Sync status
        sync_str = investigation.sync_status_message or _NOT_AVAILABLE

        body = (
            f"Engineering Escalation: {escalate_str}\n"
            f"Priority:               {priority}\n"
            f"Classification:         {escalation.classification}\n"
            f"Justification:          {escalation.justification}\n\n"
            f"JIRA Reference\n{_SEP}\n"
            f"  Key:          {jira_id}\n"
            f"  URL:          {self._jira_url(investigation)}\n"
            f"  Description Sync: {sync_str}\n\n"
            f"Issue Summary\n{_SEP}\n"
            f"  Summary:      {investigation.summary or issue.normalized_summary}\n"
            f"  Product:      {product}\n"
            f"  Component:    {component}\n"
            f"  Version:      {issue.version or _NOT_AVAILABLE}\n"
            f"  Environment:  {issue.environment or _NOT_AVAILABLE}\n"
            f"  Priority:     {investigation.priority or _NOT_AVAILABLE}\n"
            f"  Assignee:     {investigation.assignee or _NOT_AVAILABLE}\n"
            f"  Fix Versions: {', '.join(investigation.fix_versions) or _NOT_AVAILABLE}\n\n"
            f"Changelog Analysis\n{_SEP}\n{changelog_block}\n\n"
            f"Technical Findings\n{_SEP}\n{tech_findings}\n\n"
            f"Root Cause\n{_SEP}\n"
            f"  Confirmed RCA:  {confirmed}\n"
            f"  Suspected RCA:  {suspected}\n"
            f"  Confidence:     {rca_conf}\n\n"
            f"Evidence Collected\n{_SEP}\n{evidence_str}\n\n"
            f"Similar Defects ({len(defects)} found)\n{_SEP}\n{defect_block}\n\n"
            f"Affected Components\n{_SEP}\n{components_str}\n\n"
            f"Dependencies\n{_SEP}\n{deps_str}\n\n"
            f"Linked Issues\n{_SEP}\n{linked_str}\n\n"
            f"Risks and Blockers\n{_SEP}\n{risks_str}\n\n"
            f"Workaround Analysis\n{_SEP}\n"
            f"  Existing Workaround:   {workaround_str}\n"
            f"  Temporary Fixes:\n{temp_fixes_str}\n"
            f"  Configuration Changes:\n{config_changes_str}\n"
            f"  Known Limitations:\n{limitations_str}\n"
            f"  Workaround Confidence: {wa.workaround_confidence}\n\n"
            f"Internal Notes from JIRA\n{_SEP}\n{internal_str}\n\n"
            f"Reproduction Checklist\n{_SEP}\n"
            f"  [ ] Obtain full server logs from customer for the incident window\n"
            f"  [ ] Confirm exact product version and fix level\n"
            f"  [ ] Identify environment configuration (thread pool, memory, adapters)\n"
            f"  [ ] Reproduce on a clean instance with same configuration\n"
            f"  [ ] Capture heap dump / thread dump at time of failure (if applicable)\n"
            f"  [ ] Confirm whether issue is consistent or intermittent\n\n"
            f"Testing Requirements\n{_SEP}\n"
            f"  [ ] Regression test for {component} failure pattern\n"
            f"  [ ] Load test under production-equivalent conditions\n"
            f"  [ ] Integration test with all listed dependencies\n"
            f"  [ ] Negative test for error handling and recovery\n"
            f"  [ ] Smoke test post-fix deployment\n\n"
            f"Open Questions\n{_SEP}\n{open_q_str}\n\n"
            f"Analysis Confidence: {confidence_pct}%\n"
            f"  {reasoning.confidence_explanation or _NOT_AVAILABLE}"
        )
        return _section(7, "Details for Engineering Team if Qualified to Report", body)

    def _section_8_recommendations(self, analysis, escalation, reasoning) -> str:
        """
        Section 8: Suggested Actions / Recommendations
        Tiered: Immediate → Support → Engineering → Preventive.
        Includes information gaps.
        """
        rec = analysis.recommendations

        imm_str = (
            "\n".join(f"  {i+1}. {a}" for i, a in enumerate(rec.immediate_actions))
            or f"  {_NOT_AVAILABLE}"
        )
        sup_str = (
            "\n".join(f"  {i+1}. {a}" for i, a in enumerate(rec.support_actions))
            or f"  {_NOT_AVAILABLE}"
        )
        eng_str = (
            "\n".join(f"  {i+1}. {a}" for i, a in enumerate(rec.engineering_actions))
            or f"  {_NOT_AVAILABLE}"
        )
        prev_str = (
            "\n".join(f"  {i+1}. {a}" for i, a in enumerate(rec.preventive_actions))
            or f"  {_NOT_AVAILABLE}"
        )

        gaps_str = (
            "\n".join(f"  ☐ {g}" for g in analysis.information_gaps)
            or f"  {_NOT_AVAILABLE}"
        )

        quality = analysis.investigation_quality.quality_score

        body = (
            f"Immediate Actions:\n{imm_str}\n\n"
            f"Support Actions:\n{sup_str}\n\n"
            f"Engineering Actions:\n{eng_str}\n\n"
            f"Preventive Actions:\n{prev_str}\n\n"
            f"Information Gaps (Investigation Quality: {quality}):\n{gaps_str}"
        )
        return _section(8, "Suggested Actions / Recommendations", body)

    def _section_9_final_recommendation(self, investigation, analysis, escalation, reasoning) -> str:
        """
        Section 9: Final Recommendation
        Single authoritative recommendation: escalate vs. resolve, fix path,
        confidence score with label, and overall disposition.
        """
        confidence_pct = round(reasoning.confidence_score * 100, 1)

        # Confidence label
        if confidence_pct >= 90:
            conf_label = "STRONG — Strong historical evidence and matching records"
        elif confidence_pct >= 70:
            conf_label = "GOOD — Good evidence but some uncertainty"
        elif confidence_pct >= 50:
            conf_label = "LIMITED — Limited evidence available"
        else:
            conf_label = "INSUFFICIENT — Insufficient evidence — escalation recommended"

        escalate_str = (
            "YES — Engineering engagement recommended"
            if escalation.escalate
            else "NO — Existing resolution available"
        )

        # Fix path
        fix_versions = investigation.fix_versions or ([reasoning.fix_version] if reasoning.fix_version else [])
        if fix_versions:
            fix_path = f"Apply fix: {', '.join(fix_versions)}"
        else:
            fix_path = f"{_NOT_AVAILABLE} — Engineering must confirm fix path"

        # Top immediate action
        top_action = (
            analysis.recommendations.immediate_actions[0]
            if analysis.recommendations.immediate_actions
            else escalation.recommended_next_action
        )

        # Top risk
        all_risks = analysis.technical_impact.risks + analysis.risks_and_blockers
        top_risk = all_risks[0] if all_risks else _NOT_AVAILABLE

        # Reopen history signal
        reopen_note = ""
        if investigation.reopen_count > 0:
            reopen_note = (
                f"\n  ⚠ REOPEN WARNING: This issue has been reopened {investigation.reopen_count} "
                f"time(s) — previous fixes may have been incomplete."
            )

        body = (
            f"ESCALATE TO ENGINEERING:  {escalate_str}\n"
            f"Classification:           {escalation.classification}\n"
            f"Justification:            {escalation.justification}\n\n"
            f"Fix Path:                 {fix_path}\n"
            f"Recommended Next Action:  {top_action}\n\n"
            f"Top Risk:                 {top_risk}{reopen_note}\n\n"
            f"Confidence Score:         {confidence_pct}%\n"
            f"Confidence Level:         {conf_label}\n"
            f"Confidence Basis:         {reasoning.confidence_explanation or _NOT_AVAILABLE}\n\n"
            f"Overall Disposition:\n"
            f"  {escalation.recommended_next_action}"
        )
        return _section(9, "Final Recommendation", body)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _format_changelog_analysis(self, investigation) -> str:
        if not investigation.status_transitions and not investigation.changelog:
            return (
                "  No changelog data available — "
                "JIRA fetch may be offline or key not supplied."
            )

        lines = []
        lines.append(f"  Total Status Transitions: {len(investigation.status_transitions)}")
        lines.append(f"  Reopen Cycles:            {investigation.reopen_count}")
        lines.append(f"  Ownership Changes:        {investigation.owner_changes}")
        lines.append(f"  Escalation Events:        {investigation.escalation_events}")
        if investigation.days_in_current_status is not None:
            lines.append(
                f"  Days in Current Status:   {investigation.days_in_current_status:.0f} "
                f"(Status: {investigation.status})"
            )
        if investigation.total_active_days is not None:
            lines.append(f"  Total Days Open:          {investigation.total_active_days:.0f}")

        if investigation.status_transitions:
            lines.append("  Recent Status Transitions:")
            for t in investigation.status_transitions[-8:]:
                days_str = (
                    f" | spent {t.days_in_previous_status:.1f}d in '{t.from_status}'"
                    if t.days_in_previous_status is not None
                    else ""
                )
                lines.append(
                    f"    [{t.timestamp[:10]}] {t.from_status:20} → {t.to_status:20} "
                    f"by {t.author}{days_str}"
                )

        if investigation.is_stale or investigation.has_investigation_gap:
            if investigation.is_stale:
                lines.append(f"  ⚠ STALE: {investigation.stale_reason}")
            if investigation.has_investigation_gap:
                lines.append(f"  ⚠ INVESTIGATION GAP: {investigation.investigation_gap_reason}")

        return "\n".join(lines)

    def _derive_open_questions(self, investigation, analysis, defects) -> list:
        questions = []
        if analysis.investigation_quality.missing_reproducer:
            questions.append("Has the customer been able to reliably reproduce the issue?")
        if analysis.investigation_quality.missing_logs:
            questions.append("Are server logs for the incident period available?")
        if not investigation.fix_versions and not defects:
            questions.append("Is this a novel issue not previously reported in JIRA?")
        if investigation.reopen_count > 0:
            questions.append(
                f"Why was this ticket reopened {investigation.reopen_count} time(s)? "
                "Was the previous fix incomplete?"
            )
        if analysis.root_cause.rca_confidence == "Low":
            questions.append(
                "What is the confirmed root cause? Insufficient evidence currently."
            )
        if analysis.customer_impact.impact_level in ("Critical", "High"):
            questions.append(
                "What is the full business impact including affected transaction volumes?"
            )
        return questions

    def _jira_url(self, investigation) -> str:
        if not investigation.jira_key:
            return _NOT_AVAILABLE
        return f"{self._jira_base}/browse/{investigation.jira_key}"
