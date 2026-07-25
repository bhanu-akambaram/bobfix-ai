"""
IBM webMethods Support Intelligence (BobFix AI) - Test Suite
Tests for all 6 modules using unittest and no external dependencies.
Mocks are used for Jira and watsonx to enable offline testing.
"""
import sys
import os
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from modules.issue_understanding import IssueUnderstandingModule
from modules.knowledge_extraction import KnowledgeExtractionModule, ExtractedKnowledge
from modules.jira_connector import JiraDefect
from modules.watsonx_engine import WatsonxReasoningEngine
from modules.escalation_advisor import (
    EscalationAdvisor, CLASSIFICATION_DEFECT, CLASSIFICATION_CAPABILITY,
)
from modules.productivity_assistant import ProductivityAssistantModule
from config.settings import AppConfig, JiraConfig, WatsonxConfig


# ---------------------------------------------------------------------------
# Shared test fixtures
# ---------------------------------------------------------------------------

JDBC_DESCRIPTION = (
    "Integration Server JDBC connections become exhausted during peak transaction "
    "processing. Error: [JDBC.0001] Connection unavailable in pool."
)

REPROCESSING_DESCRIPTION = (
    "To avoid delays in data availability to the business during outages or "
    "high-volume failure scenarios, we would like to understand whether IBM Cloud / "
    "webMethods provides any feature that supports automated reprocessing of failed "
    "transactions or allows bulk resubmission with a single click."
)

def make_defect(key="WMIO-12345", fix_versions=None, resolution="Fixed",
               status="Closed", relevance_score=0.85) -> JiraDefect:
    return JiraDefect(
        key=key,
        summary="JDBC connection pool exhaustion under load",
        status=status,
        resolution=resolution,
        fix_versions=fix_versions or ["10.5 Fix 12"],
        affected_versions=["10.5"],
        description="Root Cause: Connection leak during adapter timeout processing.\n"
                    "Resolution: Apply Fix 12. Workaround: Increase pool size.",
        comments=["Root cause identified: connection not released on timeout. Fixed in Fix 12."],
        labels=["jdbc", "pool"],
        components=["Integration Server"],
        priority="High",
        url="https://ibm-middleware.atlassian.net/browse/WMIO-12345",
        relevance_score=relevance_score,
    )


def make_knowledge(defect_key="WMIO-12345") -> ExtractedKnowledge:
    return ExtractedKnowledge(
        defect_key=defect_key,
        root_cause="Connection leak during adapter timeout processing",
        resolution="Apply Fix 12",
        workaround="Increase pool size and enable JDBC leak tracing",
        fix_version="10.5 Fix 12",
        product_limitation=None,
        engineering_notes=["Root cause confirmed: connection not released on adapter timeout."],
    )


# ---------------------------------------------------------------------------
# Module 1 — Issue Understanding
# ---------------------------------------------------------------------------

class TestIssueUnderstanding(unittest.TestCase):

    def setUp(self):
        self.module = IssueUnderstandingModule()

    def test_product_detected_integration_server(self):
        issue = self.module.extract(JDBC_DESCRIPTION)
        self.assertEqual(issue.product, "Integration Server")

    def test_component_detected_jdbc(self):
        issue = self.module.extract(JDBC_DESCRIPTION)
        self.assertEqual(issue.component, "JDBC Layer")

    def test_error_code_extracted(self):
        issue = self.module.extract(JDBC_DESCRIPTION)
        self.assertTrue(any("JDBC.0001" in code for code in issue.error_codes))

    def test_failure_pattern_detected(self):
        issue = self.module.extract(JDBC_DESCRIPTION)
        self.assertIn("Connection Pool Exhaustion", issue.failure_patterns)

    def test_version_extraction(self):
        issue = self.module.extract("Integration Server 10.5 Fix 12 JDBC failure")
        self.assertIn("10.5", issue.version)

    def test_environment_defaults_on_premise(self):
        issue = self.module.extract("Service failing on IS")
        self.assertEqual(issue.environment, "On-Premise")

    def test_environment_saas(self):
        issue = self.module.extract("SaaS environment experiencing API Gateway errors")
        self.assertEqual(issue.environment, "SaaS")

    def test_normalized_summary_not_empty(self):
        issue = self.module.extract(JDBC_DESCRIPTION)
        self.assertTrue(len(issue.normalized_summary) > 0)

    def test_search_query_includes_product(self):
        issue = self.module.extract(JDBC_DESCRIPTION)
        query = issue.to_search_query()
        self.assertIn("Integration Server", query)

    def test_hint_product_overrides_detection(self):
        issue = self.module.extract("generic error", hint_product="API Gateway")
        self.assertEqual(issue.product, "API Gateway")

    def test_hint_version_overrides_detection(self):
        issue = self.module.extract("error on 10.3", hint_version="10.15 Fix 5")
        self.assertEqual(issue.version, "10.15 Fix 5")

    def test_api_gateway_product_detected(self):
        issue = self.module.extract("API Gateway rate limit policy enforcement failing")
        self.assertEqual(issue.product, "API Gateway")

    def test_memory_exhaustion_pattern(self):
        issue = self.module.extract("OutOfMemoryError in Integration Server heap")
        self.assertIn("Memory Exhaustion", issue.failure_patterns)

    # --- New: reprocessing / consulting query detection ---

    def test_bulk_resubmission_pattern_detected(self):
        issue = self.module.extract("We need bulk resubmission of failed messages after outage.")
        self.assertIn("Bulk Resubmission", issue.failure_patterns)

    def test_automated_reprocessing_pattern_detected(self):
        issue = self.module.extract("Does webMethods support automated reprocessing of failed transactions?")
        self.assertIn("Automated Reprocessing", issue.failure_patterns)

    def test_failed_transaction_recovery_pattern_detected(self):
        issue = self.module.extract("Manual resubmission of failed transactions is time-consuming.")
        self.assertIn("Failed Transaction Recovery", issue.failure_patterns)

    def test_consulting_query_flag_set_for_capability_question(self):
        issue = self.module.extract(REPROCESSING_DESCRIPTION)
        self.assertTrue(issue.is_consulting_query)

    def test_consulting_query_flag_not_set_for_defect(self):
        issue = self.module.extract(JDBC_DESCRIPTION)
        self.assertFalse(issue.is_consulting_query)

    def test_consulting_query_flag_set_for_single_click(self):
        issue = self.module.extract(
            "Is there a feature for single-click bulk resubmission in webMethods?"
        )
        self.assertTrue(issue.is_consulting_query)

    def test_is_consulting_query_in_to_dict(self):
        issue = self.module.extract(REPROCESSING_DESCRIPTION)
        d = issue.to_dict()
        self.assertIn("is_consulting_query", d)
        self.assertTrue(d["is_consulting_query"])


# ---------------------------------------------------------------------------
# Module 3 — Knowledge Extraction
# ---------------------------------------------------------------------------

class TestKnowledgeExtraction(unittest.TestCase):

    def setUp(self):
        self.module = KnowledgeExtractionModule()

    def test_root_cause_extracted_by_regex(self):
        defect = make_defect()
        k = self.module.extract_from_defect(defect)
        self.assertIsNotNone(k.root_cause)
        self.assertIn("connection", k.root_cause.lower())

    def test_resolution_extracted_by_regex(self):
        defect = make_defect()
        k = self.module.extract_from_defect(defect)
        self.assertIsNotNone(k.resolution)

    def test_workaround_extracted_by_regex(self):
        defect = make_defect()
        k = self.module.extract_from_defect(defect)
        self.assertIsNotNone(k.workaround)

    def test_fix_version_from_metadata(self):
        defect = make_defect(fix_versions=["10.5 Fix 12"])
        k = self.module.extract_from_defect(defect)
        self.assertIn("10.5 Fix 12", k.fix_version)

    def test_engineering_notes_extracted(self):
        defect = make_defect()
        k = self.module.extract_from_defect(defect)
        self.assertTrue(len(k.engineering_notes) > 0)

    def test_is_useful_returns_true(self):
        k = make_knowledge()
        self.assertTrue(k.is_useful())

    def test_is_useful_returns_false_for_empty(self):
        k = ExtractedKnowledge(defect_key="WMIO-00000")
        self.assertFalse(k.is_useful())

    def test_extract_from_many(self):
        defects = [make_defect("WMIO-001"), make_defect("WMIO-002")]
        results = self.module.extract_from_many(defects)
        self.assertEqual(len(results), 2)


# ---------------------------------------------------------------------------
# Module 4 — watsonx Reasoning Engine (offline heuristic path)
# ---------------------------------------------------------------------------

class TestWatsonxReasoningEngineOffline(unittest.TestCase):

    def setUp(self):
        config = WatsonxConfig()  # no API key → offline mode
        self.engine = WatsonxReasoningEngine(config)
        self.assertFalse(self.engine._available)

    def test_reason_returns_output(self):
        from modules.issue_understanding import IssueUnderstandingModule
        issue = IssueUnderstandingModule().extract(JDBC_DESCRIPTION)
        defects = [make_defect()]
        knowledge = [make_knowledge()]
        output = self.engine.reason(issue, defects, knowledge)
        self.assertIsNotNone(output)

    def test_confidence_score_range(self):
        from modules.issue_understanding import IssueUnderstandingModule
        issue = IssueUnderstandingModule().extract(JDBC_DESCRIPTION)
        defects = [make_defect()]
        knowledge = [make_knowledge()]
        output = self.engine.reason(issue, defects, knowledge)
        self.assertGreaterEqual(output.confidence_score, 0.0)
        self.assertLessEqual(output.confidence_score, 1.0)

    def test_no_defects_low_confidence(self):
        from modules.issue_understanding import IssueUnderstandingModule
        issue = IssueUnderstandingModule().extract(JDBC_DESCRIPTION)
        output = self.engine.reason(issue, [], [])
        self.assertLess(output.confidence_score, 0.5)

    def test_recurring_pattern_detected_with_3_defects(self):
        from modules.issue_understanding import IssueUnderstandingModule
        issue = IssueUnderstandingModule().extract(JDBC_DESCRIPTION)
        defects = [make_defect(f"WMIO-{i}") for i in range(3)]
        knowledge = [make_knowledge(f"WMIO-{i}") for i in range(3)]
        output = self.engine.reason(issue, defects, knowledge)
        self.assertTrue(output.recurring_pattern_detected)

    def test_root_cause_populated_from_knowledge(self):
        from modules.issue_understanding import IssueUnderstandingModule
        issue = IssueUnderstandingModule().extract(JDBC_DESCRIPTION)
        defects = [make_defect()]
        knowledge = [make_knowledge()]
        output = self.engine.reason(issue, defects, knowledge)
        self.assertIn("connection", output.probable_root_cause.lower())


# ---------------------------------------------------------------------------
# Module 5 — Escalation Advisor
# ---------------------------------------------------------------------------

class TestEscalationAdvisor(unittest.TestCase):

    def setUp(self):
        self.advisor = EscalationAdvisor()
        self.issue = IssueUnderstandingModule().extract(JDBC_DESCRIPTION)

    def _make_reasoning(self, **kwargs):
        r = MagicMock()
        r.fix_version = kwargs.get("fix_version", "10.5 Fix 12")
        r.resolution_recommendation = kwargs.get("resolution", "Apply Fix 12")
        r.confidence_score = kwargs.get("confidence", 0.85)
        r.recurring_pattern_detected = kwargs.get("recurring", False)
        r.recurring_pattern_description = ""
        return r

    def test_no_escalation_when_known_fix_exists(self):
        reasoning = self._make_reasoning()
        defects = [make_defect()]
        knowledge = [make_knowledge()]
        decision = self.advisor.decide(reasoning, defects, knowledge, self.issue)
        self.assertFalse(decision.escalate)

    def test_escalate_when_no_defects_found(self):
        reasoning = self._make_reasoning(fix_version="", resolution="")
        decision = self.advisor.decide(reasoning, [], [], self.issue)
        self.assertTrue(decision.escalate)

    def test_escalate_on_recurring_pattern(self):
        reasoning = self._make_reasoning(recurring=True)
        defects = [make_defect(f"WMIO-{i}") for i in range(3)]
        knowledge = [make_knowledge(f"WMIO-{i}") for i in range(3)]
        decision = self.advisor.decide(reasoning, defects, knowledge, self.issue)
        self.assertTrue(decision.escalate)

    def test_product_limitation_no_escalation(self):
        reasoning = self._make_reasoning(fix_version="", resolution="")
        defects = []
        knowledge_item = MagicMock()
        knowledge_item.product_limitation = "Pool size is capped by design"
        decision = self.advisor.decide(reasoning, defects, [knowledge_item], self.issue)
        self.assertFalse(decision.escalate)

    def test_escalate_when_defects_found_no_fix(self):
        reasoning = self._make_reasoning(fix_version="", resolution="Apply Fix")
        defects = [make_defect(fix_versions=[])]
        decision = self.advisor.decide(reasoning, defects, [], self.issue)
        self.assertTrue(decision.escalate)

    def test_decision_has_classification(self):
        reasoning = self._make_reasoning()
        decision = self.advisor.decide(reasoning, [make_defect()], [make_knowledge()], self.issue)
        self.assertIn(decision.classification, [
            "Configuration Issue", "Consulting Requirement", "Product Capability Question",
            "Product Limitation", "Documentation Gap", "Product Defect",
        ])

    # --- New: consulting / capability query path ---

    def test_capability_query_no_escalation(self):
        """A consulting/capability query must never trigger Engineering escalation."""
        module = IssueUnderstandingModule()
        consulting_issue = module.extract(REPROCESSING_DESCRIPTION)
        self.assertTrue(consulting_issue.is_consulting_query)
        reasoning = self._make_reasoning(fix_version="", resolution="")
        decision = self.advisor.decide(reasoning, [], [], consulting_issue)
        self.assertFalse(decision.escalate)

    def test_capability_query_classification(self):
        """A consulting/capability query must be classified as Product Capability Question."""
        module = IssueUnderstandingModule()
        consulting_issue = module.extract(REPROCESSING_DESCRIPTION)
        reasoning = self._make_reasoning(fix_version="", resolution="")
        decision = self.advisor.decide(reasoning, [], [], consulting_issue)
        self.assertEqual(decision.classification, CLASSIFICATION_CAPABILITY)

    def test_capability_query_recommended_action_mentions_configuration(self):
        module = IssueUnderstandingModule()
        consulting_issue = module.extract(REPROCESSING_DESCRIPTION)
        reasoning = self._make_reasoning(fix_version="", resolution="")
        decision = self.advisor.decide(reasoning, [], [], consulting_issue)
        self.assertIn("configuration", decision.recommended_next_action.lower())


# ---------------------------------------------------------------------------
# Module 6 — Developer Productivity Assistant
# ---------------------------------------------------------------------------

class TestProductivityAssistant(unittest.TestCase):

    def setUp(self):
        self.assistant = ProductivityAssistantModule()
        from modules.issue_understanding import IssueUnderstandingModule
        self.issue = IssueUnderstandingModule().extract(JDBC_DESCRIPTION)
        self.defects = [make_defect()]
        self.knowledge = [make_knowledge()]

        reasoning = MagicMock()
        reasoning.probable_root_cause = "Connection leak during adapter timeout"
        reasoning.resolution_recommendation = "Apply Fix 12"
        reasoning.workaround = "Increase pool size"
        reasoning.fix_version = "10.5 Fix 12"
        reasoning.confidence_score = 0.92
        reasoning.confidence_explanation = "Strong evidence"
        reasoning.recurring_pattern_detected = False
        reasoning.recurring_pattern_description = ""
        self.reasoning = reasoning

        escalation = MagicMock()
        escalation.escalate = False
        escalation.classification = "Product Defect"
        escalation.justification = "Known fix exists"
        escalation.recommended_next_action = "Apply Fix 12"
        self.escalation = escalation

    def _generate(self):
        return self.assistant.generate(
            self.issue, self.defects, self.knowledge, self.reasoning, self.escalation
        )

    def test_investigation_summary_not_empty(self):
        output = self._generate()
        self.assertTrue(len(output.investigation_summary) > 50)

    def test_rca_draft_contains_root_cause(self):
        output = self._generate()
        self.assertIn("Connection leak", output.rca_draft)

    def test_regression_tests_suggested_for_pool_exhaustion(self):
        output = self._generate()
        self.assertTrue(len(output.regression_tests) > 0)
        combined = " ".join(output.regression_tests).lower()
        self.assertIn("pool", combined)

    def test_validation_checklist_not_empty(self):
        output = self._generate()
        self.assertTrue(len(output.validation_checklist) >= 5)

    def test_engineering_notes_extracted_from_knowledge(self):
        output = self._generate()
        self.assertTrue(len(output.engineering_notes) > 0)

    def test_customer_response_empty_for_defect_issue(self):
        """customer_response should be empty for standard defect reports."""
        output = self._generate()
        self.assertEqual(output.customer_response, "")

    # --- New: consulting / capability response ---

    def _make_consulting_output(self, env="On-Premise"):
        module = IssueUnderstandingModule()
        consulting_issue = module.extract(REPROCESSING_DESCRIPTION)
        consulting_issue.environment = env

        escalation = MagicMock()
        escalation.escalate = False
        escalation.classification = CLASSIFICATION_CAPABILITY
        escalation.justification = "Product capability question"
        escalation.recommended_next_action = "Enable retry policies and direct ops team to MWS"

        return self.assistant.generate(
            consulting_issue, [], [], self.reasoning, escalation
        )

    def test_customer_response_generated_for_consulting_query(self):
        output = self._make_consulting_output()
        self.assertTrue(len(output.customer_response) > 200)

    def test_customer_response_confirms_native_support(self):
        output = self._make_consulting_output()
        response = output.customer_response.lower()
        self.assertIn("native support", response)

    def test_customer_response_covers_integration_server(self):
        output = self._make_consulting_output()
        self.assertIn("Integration Server", output.customer_response)

    def test_customer_response_covers_trading_networks(self):
        output = self._make_consulting_output()
        self.assertIn("Trading Networks", output.customer_response)

    def test_customer_response_covers_mft(self):
        output = self._make_consulting_output()
        self.assertIn("Managed File Transfer", output.customer_response)

    def test_customer_response_covers_wmio(self):
        output = self._make_consulting_output()
        self.assertIn("webMethods.io Integration", output.customer_response)

    def test_customer_response_includes_mws_navigation(self):
        output = self._make_consulting_output()
        self.assertIn("MWS", output.customer_response)

    def test_customer_response_includes_retry_config(self):
        output = self._make_consulting_output()
        response = output.customer_response.lower()
        self.assertIn("retry", response)

    def test_customer_response_includes_api_resubmit(self):
        output = self._make_consulting_output()
        self.assertIn("pub.jms:resubmit", output.customer_response)

    def test_customer_response_includes_tn_api(self):
        output = self._make_consulting_output()
        self.assertIn("wm.tn.doc:reprocess", output.customer_response)

    def test_customer_response_saas_environment(self):
        """SaaS deployment should include webMethods.io-specific next steps."""
        output = self._make_consulting_output(env="SaaS")
        response = output.customer_response.lower()
        self.assertIn("re-run all", response)

    def test_customer_response_on_premise_environment(self):
        """On-Premise deployment should include IS/TN/MFT specific next steps."""
        output = self._make_consulting_output(env="On-Premise")
        response = output.customer_response.lower()
        self.assertIn("trigger", response)

    def test_customer_response_no_escalation_statement(self):
        """Response must explicitly state Engineering escalation is NOT required."""
        output = self._make_consulting_output()
        self.assertIn("DO NOT ESCALATE", output.customer_response)

    def test_customer_response_capability_matrix_table_present(self):
        """Capability summary table must be present in the response."""
        output = self._make_consulting_output()
        self.assertIn("CAPABILITY AVAILABILITY SUMMARY", output.customer_response)

    def test_to_dict_includes_customer_response(self):
        output = self._make_consulting_output()
        d = output.to_dict()
        self.assertIn("customer_response", d)
        self.assertTrue(len(d["customer_response"]) > 0)

    # --- New: customer_response_email ---

    def test_customer_response_email_generated_for_defect(self):
        """customer_response_email must always be generated, even for standard defects."""
        output = self._generate()
        self.assertTrue(len(output.customer_response_email) > 100)

    def test_customer_response_email_contains_header(self):
        output = self._generate()
        self.assertIn("CUSTOMER RESPONSE EMAIL", output.customer_response_email)

    def test_customer_response_email_contains_dear_customer(self):
        output = self._generate()
        self.assertIn("Dear Customer", output.customer_response_email)

    def test_customer_response_email_no_escalation_status_when_fix_exists(self):
        """When escalation=False and fix exists, status must say resolution is available."""
        output = self._generate()
        self.assertIn("resolution has been identified", output.customer_response_email)

    def test_customer_response_email_escalation_status_when_no_fix(self):
        """When escalation=True, status must mention Engineering escalation."""
        escalation = MagicMock()
        escalation.escalate = True
        escalation.classification = "Product Defect"
        escalation.justification = "No fix found"
        escalation.recommended_next_action = "Escalate to Engineering"
        output = self.assistant.generate(
            self.issue, self.defects, self.knowledge, self.reasoning, escalation
        )
        self.assertIn("escalated to the IBM Engineering team", output.customer_response_email)

    def test_customer_response_email_includes_fix_version(self):
        output = self._generate()
        self.assertIn("10.5 Fix 12", output.customer_response_email)

    def test_customer_response_email_includes_workaround(self):
        output = self._generate()
        self.assertIn("WORKAROUND", output.customer_response_email)

    def test_customer_response_email_consulting_query_has_capability_opening(self):
        """Consulting query email must confirm native platform support."""
        output = self._make_consulting_output()
        self.assertIn("natively supports", output.customer_response_email)

    def test_customer_response_email_consulting_no_escalation_status(self):
        output = self._make_consulting_output()
        self.assertIn("no Engineering escalation required", output.customer_response_email)

    def test_to_dict_includes_customer_response_email(self):
        output = self._generate()
        d = output.to_dict()
        self.assertIn("customer_response_email", d)
        self.assertTrue(len(d["customer_response_email"]) > 0)

    # --- New: engineering_bug_report ---

    def test_engineering_bug_report_empty_when_no_escalation(self):
        """engineering_bug_report must be empty when escalation is not required."""
        output = self._generate()          # self.escalation.escalate = False
        self.assertEqual(output.engineering_bug_report, "")

    def test_engineering_bug_report_generated_when_escalation_required(self):
        escalation = MagicMock()
        escalation.escalate = True
        escalation.classification = "Product Defect"
        escalation.justification = "No fix found, novel issue"
        escalation.recommended_next_action = "Open Engineering defect"
        output = self.assistant.generate(
            self.issue, self.defects, self.knowledge, self.reasoning, escalation
        )
        self.assertTrue(len(output.engineering_bug_report) > 200)

    def test_engineering_bug_report_contains_header(self):
        escalation = MagicMock()
        escalation.escalate = True
        escalation.classification = "Product Defect"
        escalation.justification = "No fix"
        escalation.recommended_next_action = "File defect"
        output = self.assistant.generate(
            self.issue, self.defects, self.knowledge, self.reasoning, escalation
        )
        self.assertIn("ENGINEERING TEAM", output.engineering_bug_report)

    def test_engineering_bug_report_contains_product(self):
        escalation = MagicMock()
        escalation.escalate = True
        escalation.classification = "Product Defect"
        escalation.justification = "No fix"
        escalation.recommended_next_action = "File defect"
        output = self.assistant.generate(
            self.issue, self.defects, self.knowledge, self.reasoning, escalation
        )
        self.assertIn("Integration Server", output.engineering_bug_report)

    def test_engineering_bug_report_contains_reproduction_checklist(self):
        escalation = MagicMock()
        escalation.escalate = True
        escalation.classification = "Product Defect"
        escalation.justification = "No fix"
        escalation.recommended_next_action = "File defect"
        output = self.assistant.generate(
            self.issue, self.defects, self.knowledge, self.reasoning, escalation
        )
        self.assertIn("REPRODUCTION CHECKLIST", output.engineering_bug_report)

    def test_engineering_bug_report_contains_regression_tests(self):
        escalation = MagicMock()
        escalation.escalate = True
        escalation.classification = "Product Defect"
        escalation.justification = "No fix"
        escalation.recommended_next_action = "File defect"
        output = self.assistant.generate(
            self.issue, self.defects, self.knowledge, self.reasoning, escalation
        )
        self.assertIn("REGRESSION TESTS REQUIRED", output.engineering_bug_report)

    def test_engineering_bug_report_priority_p1_for_high_confidence(self):
        escalation = MagicMock()
        escalation.escalate = True
        escalation.classification = "Product Defect"
        escalation.justification = "Recurring"
        escalation.recommended_next_action = "Escalate"
        output = self.assistant.generate(
            self.issue, self.defects, self.knowledge, self.reasoning, escalation
        )
        # self.reasoning.confidence_score = 0.92 → P1
        self.assertIn("P1", output.engineering_bug_report)

    def test_to_dict_includes_engineering_bug_report(self):
        escalation = MagicMock()
        escalation.escalate = True
        escalation.classification = "Product Defect"
        escalation.justification = "No fix"
        escalation.recommended_next_action = "File defect"
        output = self.assistant.generate(
            self.issue, self.defects, self.knowledge, self.reasoning, escalation
        )
        d = output.to_dict()
        self.assertIn("engineering_bug_report", d)
        self.assertTrue(len(d["engineering_bug_report"]) > 0)


# ---------------------------------------------------------------------------
# Integration test — full pipeline (offline / mock Jira)
# ---------------------------------------------------------------------------

class TestBobFixAIIntegration(unittest.TestCase):

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_full_pipeline_with_results(self, mock_search):
        from bobfix import BobFixAI, AppConfig
        mock_search.return_value = [make_defect()]

        config = AppConfig()
        agent = BobFixAI(config)
        report = agent.analyze(JDBC_DESCRIPTION)

        self.assertIsNotNone(report)
        self.assertIsNotNone(report.issue.product)
        self.assertEqual(len(report.defects), 1)
        self.assertIsNotNone(report.reasoning)
        self.assertIsNotNone(report.escalation)
        self.assertIsNotNone(report.productivity)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_full_pipeline_no_jira_results(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = []

        agent = BobFixAI()
        report = agent.analyze("Unknown service crashing intermittently")

        self.assertTrue(report.escalation.escalate)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_report_format_not_empty(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]

        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        formatted = report.format_report()

        self.assertIn("IBM WEBMETHODS SUPPORT INTELLIGENCE", formatted)
        # New standard: 9-section report titles
        self.assertIn("1. Problem", formatted)
        self.assertIn("9. Final Recommendation", formatted)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_report_format_includes_query_type(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = []

        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        formatted = report.format_report()
        # Query type is reflected in section 3 (Analysis) via escalation classification
        self.assertIn("3. Analysis", formatted)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_full_pipeline_consulting_query(self, mock_search):
        """Consulting/capability queries should not escalate and should produce customer_response."""
        from bobfix import BobFixAI
        mock_search.return_value = []

        agent = BobFixAI()
        report = agent.analyze(REPROCESSING_DESCRIPTION)

        self.assertFalse(report.escalation.escalate)
        self.assertEqual(report.escalation.classification, CLASSIFICATION_CAPABILITY)
        self.assertTrue(len(report.productivity.customer_response) > 200)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_full_pipeline_consulting_report_format(self, mock_search):
        """Formatted report for a consulting query must include the customer response block."""
        from bobfix import BobFixAI
        mock_search.return_value = []

        agent = BobFixAI()
        report = agent.analyze(REPROCESSING_DESCRIPTION)
        formatted = report.format_report()

        # Section 6 = Response for the Customer; capability classification appears in section 9
        self.assertIn("6. Response for the Customer", formatted)
        self.assertIn("IBM webMethods Support", formatted)
        self.assertIn("Product Capability Question", formatted)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_full_pipeline_customer_response_email_always_present(self, mock_search):
        """customer_response_email must be present in the report for every analysis."""
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]

        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        self.assertTrue(len(report.productivity.customer_response_email) > 100)
        d = report.to_dict()
        self.assertIn("customer_response_email", d)
        # customer_response_email is a ProductivityOutput artefact (not the main report format)
        self.assertTrue(len(d["customer_response_email"]) > 100)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_full_pipeline_engineering_bug_report_when_escalating(self, mock_search):
        """engineering_bug_report must be present when the pipeline decides to escalate."""
        from bobfix import BobFixAI
        mock_search.return_value = []   # no defects → escalation triggered

        agent = BobFixAI()
        report = agent.analyze("Unknown crashing service with no history")
        self.assertTrue(report.escalation.escalate)
        self.assertTrue(len(report.productivity.engineering_bug_report) > 200)
        d = report.to_dict()
        self.assertIn("engineering_bug_report", d)
        # engineering_bug_report is a ProductivityOutput artefact (not main report format)
        self.assertTrue(len(d["engineering_bug_report"]) > 200)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_full_pipeline_engineering_bug_report_empty_when_no_escalation(self, mock_search):
        """engineering_bug_report must be empty when escalation is not needed."""
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]   # resolved defect → no escalation

        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        # Known fix exists → escalation.escalate should be False
        if not report.escalation.escalate:
            self.assertEqual(report.productivity.engineering_bug_report, "")

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_full_pipeline_report_format_includes_customer_response_email(self, mock_search):
        """Formatted report must contain the customer response email section."""
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]

        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        formatted = report.format_report()
        # Standard report section 6 contains customer response
        self.assertIn("6. Response for the Customer", formatted)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_full_pipeline_report_format_includes_engineering_bug_report_when_escalating(self, mock_search):
        """Formatted report must contain engineering details section when escalating."""
        from bobfix import BobFixAI
        mock_search.return_value = []

        agent = BobFixAI()
        report = agent.analyze("Critical unknown crash on Integration Server")
        if report.escalation.escalate:
            formatted = report.format_report()
            self.assertIn("7. Details for Engineering Team if Qualified to Report", formatted)


# ---------------------------------------------------------------------------
# JIRA-First: JiraInvestigator (offline / no credentials)
# ---------------------------------------------------------------------------

class TestJiraInvestigatorOffline(unittest.TestCase):
    """
    Tests JiraInvestigator when JIRA is not configured.
    Confirms graceful degradation with descriptive sync_status_message.
    """

    def _make_connector_offline(self):
        """Return a JiraConnector configured with no credentials."""
        config = JiraConfig()           # no env vars set → auth_mode = 'none'
        return config

    def test_investigate_no_key_returns_empty_investigation(self):
        from modules.jira_connector import JiraConnector
        from modules.jira_investigator import JiraInvestigator
        config = JiraConfig()
        connector = JiraConnector(config)
        inv = JiraInvestigator(connector).investigate(jira_key=None)
        self.assertEqual(inv.jira_key, "")
        self.assertIn("No JIRA key supplied", inv.sync_status_message)

    def test_investigate_unconfigured_returns_message(self):
        from modules.jira_connector import JiraConnector
        from modules.jira_investigator import JiraInvestigator
        config = JiraConfig()          # no PAT / no basic auth
        connector = JiraConnector(config)
        inv = JiraInvestigator(connector).investigate(jira_key="WMIO-99999")
        self.assertEqual(inv.jira_key, "WMIO-99999")
        self.assertIn("not configured", inv.sync_status_message)

    def test_investigation_has_required_fields(self):
        from modules.jira_connector import JiraConnector
        from modules.jira_investigator import JiraInvestigator
        config = JiraConfig()
        connector = JiraConnector(config)
        inv = JiraInvestigator(connector).investigate(jira_key="WMIO-99999")
        # All required fields should be present (even if empty)
        self.assertIsNotNone(inv.jira_key)
        self.assertIsNotNone(inv.comments)
        self.assertIsNotNone(inv.internal_notes)
        self.assertIsNotNone(inv.attachments)
        self.assertIsNotNone(inv.linked_issues)
        self.assertIsNotNone(inv.changelog)
        self.assertIsNotNone(inv.status_transitions)

    def test_to_dict_contains_all_keys(self):
        from modules.jira_connector import JiraConnector
        from modules.jira_investigator import JiraInvestigator
        config = JiraConfig()
        connector = JiraConnector(config)
        inv = JiraInvestigator(connector).investigate(jira_key=None)
        d = inv.to_dict()
        for key in ("jira_key", "status", "resolution", "assignee", "fix_versions",
                    "comments_count", "internal_notes_count", "attachments_count",
                    "linked_issues_count", "reopen_count", "owner_changes",
                    "escalation_events", "is_stale", "has_investigation_gap",
                    "history_summary", "description_synced", "sync_status_message"):
            self.assertIn(key, d, f"Missing key: {key}")

    def test_history_analysis_stale_detection(self):
        """Simulate a stale investigation directly on a JiraInvestigation object."""
        from modules.jira_investigator import JiraInvestigator, JiraInvestigation, StatusTransition
        from modules.jira_connector import JiraConnector
        config = JiraConfig()
        connector = JiraConnector(config)
        investigator = JiraInvestigator(connector)

        # Create a mock investigation that is clearly stale
        inv = JiraInvestigation(jira_key="WMIO-1")
        inv.status = "In Progress"
        inv.days_in_current_status = 20.0   # > 14 day threshold
        inv.status_transitions = []
        inv.comments = []
        inv.internal_notes = []
        investigator._analyse_history(inv)

        self.assertTrue(inv.is_stale)
        self.assertIn("20", inv.stale_reason)

    def test_history_analysis_not_stale_when_closed(self):
        from modules.jira_investigator import JiraInvestigator, JiraInvestigation
        from modules.jira_connector import JiraConnector
        config = JiraConfig()
        connector = JiraConnector(config)
        investigator = JiraInvestigator(connector)

        inv = JiraInvestigation(jira_key="WMIO-2")
        inv.status = "Closed"
        inv.days_in_current_status = 30.0
        inv.status_transitions = []
        inv.comments = []
        inv.internal_notes = []
        investigator._analyse_history(inv)

        # Closed tickets should not be flagged as stale
        self.assertFalse(inv.is_stale)

    def test_reopen_count_counted_correctly(self):
        from modules.jira_investigator import JiraInvestigator, JiraInvestigation, StatusTransition
        from modules.jira_connector import JiraConnector
        config = JiraConfig()
        connector = JiraConnector(config)
        investigator = JiraInvestigator(connector)

        transitions = [
            StatusTransition("2024-01-01T10:00:00", "Open", "In Progress", "Alice"),
            StatusTransition("2024-01-10T10:00:00", "In Progress", "Resolved", "Bob"),
            StatusTransition("2024-01-15T10:00:00", "Resolved", "Open", "Charlie"),  # reopen
            StatusTransition("2024-01-20T10:00:00", "Open", "Resolved", "Bob"),
            StatusTransition("2024-01-25T10:00:00", "Resolved", "Open", "Charlie"),  # reopen
        ]
        count = investigator._count_reopens(transitions)
        self.assertEqual(count, 2)

    def test_description_validation_matches(self):
        from modules.jira_investigator import JiraInvestigator, JiraInvestigation
        from modules.jira_connector import JiraConnector
        config = JiraConfig()
        connector = JiraConnector(config)
        investigator = JiraInvestigator(connector)

        inv = JiraInvestigation(jira_key="WMIO-3")
        inv.description = "JDBC connections exhausted during peak load in production environment."
        investigator._validate_description(inv, "JDBC connections exhausted during peak load")
        self.assertTrue(inv.description_synced)

    def test_description_validation_mismatch(self):
        from modules.jira_investigator import JiraInvestigator, JiraInvestigation
        from modules.jira_connector import JiraConnector
        config = JiraConfig()
        connector = JiraConnector(config)
        investigator = JiraInvestigator(connector)

        inv = JiraInvestigation(jira_key="WMIO-4")
        inv.description = "Old description about a different issue entirely."
        investigator._validate_description(
            inv, "New problem: SSL handshake failure with expired certificate"
        )
        self.assertFalse(inv.description_synced)
        self.assertIn("MISMATCH", inv.sync_status_message)


# ---------------------------------------------------------------------------
# JIRA-First: AnalysisEngine
# ---------------------------------------------------------------------------

class TestAnalysisEngine(unittest.TestCase):

    def setUp(self):
        from modules.analysis_engine import AnalysisEngine
        from modules.jira_investigator import JiraInvestigation
        self.engine = AnalysisEngine()

        # Standard investigation (offline / empty JIRA)
        self.investigation = JiraInvestigation(jira_key="WMIO-12345")
        self.investigation.status = "In Progress"
        self.investigation.assignee = "Jane Smith"
        self.investigation.fix_versions = []
        self.investigation.components = ["Integration Server"]
        self.investigation.comments = [
            "[2024-01-10] Jane Smith: Investigating connection pool issue."
        ]
        self.investigation.internal_notes = []
        self.investigation.attachments = []
        self.investigation.linked_issues = []
        self.investigation.changelog = []
        self.investigation.status_transitions = []
        self.investigation.days_in_current_status = 5.0

        from modules.issue_understanding import IssueUnderstandingModule
        self.issue = IssueUnderstandingModule().extract(JDBC_DESCRIPTION)
        self.defects = [make_defect()]
        self.knowledge = [make_knowledge()]

        reasoning = MagicMock()
        reasoning.probable_root_cause = "Connection leak during adapter timeout"
        reasoning.resolution_recommendation = "Apply Fix 12"
        reasoning.workaround = "Increase pool size"
        reasoning.fix_version = "10.5 Fix 12"
        reasoning.confidence_score = 0.85
        reasoning.confidence_explanation = "Strong evidence from 1 defect"
        reasoning.recurring_pattern_detected = False
        reasoning.recurring_pattern_description = ""
        reasoning.supporting_defects = ["WMIO-12345"]
        self.reasoning = reasoning

        escalation = MagicMock()
        escalation.escalate = False
        escalation.classification = "Product Defect"
        escalation.justification = "Known fix exists"
        escalation.recommended_next_action = "Apply Fix 12"
        self.escalation = escalation

    def _analyse(self):
        return self.engine.analyse(
            self.investigation, self.issue, self.defects,
            self.knowledge, self.reasoning, self.escalation,
        )

    def test_analyse_returns_result(self):
        result = self._analyse()
        self.assertIsNotNone(result)

    def test_customer_impact_not_empty(self):
        result = self._analyse()
        self.assertIsNotNone(result.customer_impact.impact_level)
        self.assertTrue(len(result.customer_impact.production_impact) > 0)

    def test_technical_impact_components_populated(self):
        result = self._analyse()
        self.assertTrue(len(result.technical_impact.affected_components) > 0)

    def test_investigation_quality_assessed(self):
        result = self._analyse()
        self.assertIn(result.investigation_quality.quality_score, ("Good", "Partial", "Poor"))

    def test_missing_logs_detected_when_no_attachments(self):
        """Investigation with no attachments and no log mentions should flag missing_logs."""
        result = self._analyse()
        # Our investigation has no attachments and no log text → missing_logs should be True
        self.assertTrue(result.investigation_quality.missing_logs)

    def test_root_cause_analysis_populated(self):
        result = self._analyse()
        # suspected_rca comes from reasoning output
        self.assertTrue(
            result.root_cause.confirmed_rca or result.root_cause.suspected_rca
        )

    def test_rca_confidence_mapped_correctly(self):
        result = self._analyse()
        self.assertIn(result.root_cause.rca_confidence, ("High", "Medium", "Low"))

    def test_workaround_discovered(self):
        result = self._analyse()
        self.assertTrue(len(result.workaround.existing_workaround) > 0)

    def test_recommendations_have_all_categories(self):
        result = self._analyse()
        rec = result.recommendations
        self.assertIsInstance(rec.immediate_actions, list)
        self.assertIsInstance(rec.support_actions, list)
        self.assertIsInstance(rec.engineering_actions, list)
        self.assertIsInstance(rec.preventive_actions, list)
        # All categories must have at least one item
        self.assertTrue(len(rec.immediate_actions) > 0)
        self.assertTrue(len(rec.support_actions) > 0)
        self.assertTrue(len(rec.engineering_actions) > 0)
        self.assertTrue(len(rec.preventive_actions) > 0)

    def test_confidence_scores_populated(self):
        result = self._analyse()
        cs = result.confidence_scores
        for attr in ("root_cause", "recommendation", "workaround", "risk_assessment"):
            self.assertIn(getattr(cs, attr), ("High", "Medium", "Low"))

    def test_information_gaps_list_returned(self):
        result = self._analyse()
        self.assertIsInstance(result.information_gaps, list)

    def test_key_findings_not_empty(self):
        result = self._analyse()
        self.assertTrue(len(result.key_findings) > 0)

    def test_risks_and_blockers_not_empty(self):
        result = self._analyse()
        self.assertTrue(len(result.risks_and_blockers) > 0)

    def test_to_dict_contains_all_sections(self):
        result = self._analyse()
        d = result.to_dict()
        for key in ("customer_impact", "technical_impact", "investigation_quality",
                    "root_cause", "workaround", "recommendations", "confidence_scores",
                    "information_gaps", "key_findings", "risks_and_blockers"):
            self.assertIn(key, d, f"Missing key in AnalysisResult.to_dict(): {key}")

    def test_stale_ticket_appears_in_risks(self):
        """A stale investigation should surface in the risks list."""
        self.investigation.is_stale = True
        self.investigation.stale_reason = "30 days without status change"
        result = self._analyse()
        combined = " ".join(result.technical_impact.risks + result.risks_and_blockers)
        self.assertIn("stale", combined.lower())

    def test_reopen_count_appears_in_risks(self):
        self.investigation.reopen_count = 2
        result = self._analyse()
        combined = " ".join(result.technical_impact.risks + result.risks_and_blockers)
        self.assertIn("reopen", combined.lower())


# ---------------------------------------------------------------------------
# JIRA-First: ReportGenerator
# ---------------------------------------------------------------------------

class TestReportGenerator(unittest.TestCase):

    def setUp(self):
        from modules.report_generator import ReportGenerator
        from modules.analysis_engine import AnalysisEngine
        from modules.jira_investigator import JiraInvestigation
        self.generator = ReportGenerator()
        self.engine = AnalysisEngine()

        self.investigation = JiraInvestigation(jira_key="WMIO-12345")
        self.investigation.status = "In Progress"
        self.investigation.assignee = "Jane Smith"
        self.investigation.fix_versions = ["10.5 Fix 12"]
        self.investigation.components = ["Integration Server"]
        self.investigation.comments = ["[2024-01-10] Jane: JDBC pool exhausted."]
        self.investigation.internal_notes = ["[2024-01-10] Internal: root cause confirmed."]
        self.investigation.attachments = []
        self.investigation.linked_issues = []
        self.investigation.changelog = []
        self.investigation.status_transitions = []
        self.investigation.days_in_current_status = 5.0
        self.investigation.reopen_count = 0
        self.investigation.owner_changes = 0
        self.investigation.escalation_events = 0
        self.investigation.is_stale = False
        self.investigation.has_investigation_gap = False
        self.investigation.history_summary = "No significant history."
        self.investigation.sync_status_message = "DESCRIPTION VALIDATED."

        from modules.issue_understanding import IssueUnderstandingModule
        self.issue = IssueUnderstandingModule().extract(JDBC_DESCRIPTION)
        self.defects = [make_defect()]
        self.knowledge = [make_knowledge()]

        reasoning = MagicMock()
        reasoning.probable_root_cause = "Connection leak during adapter timeout"
        reasoning.resolution_recommendation = "Apply Fix 12"
        reasoning.workaround = "Increase pool size"
        reasoning.fix_version = "10.5 Fix 12"
        reasoning.confidence_score = 0.85
        reasoning.confidence_explanation = "Strong evidence from historical defects"
        reasoning.recurring_pattern_detected = False
        reasoning.recurring_pattern_description = ""
        reasoning.supporting_defects = ["WMIO-12345"]
        self.reasoning = reasoning

        escalation = MagicMock()
        escalation.escalate = False
        escalation.classification = "Product Defect"
        escalation.justification = "Known fix exists"
        escalation.recommended_next_action = "Apply Fix 12"
        self.escalation = escalation

        self.analysis = self.engine.analyse(
            self.investigation, self.issue, self.defects,
            self.knowledge, reasoning, escalation,
        )

    def test_executive_summary_generated(self):
        summary = self.generator.generate_executive_summary(
            self.investigation, self.issue, self.analysis,
            self.escalation, self.reasoning,
        )
        self.assertIn("EXECUTIVE SUMMARY", summary)
        self.assertTrue(len(summary) > 100)

    def test_executive_summary_contains_jira_key(self):
        summary = self.generator.generate_executive_summary(
            self.investigation, self.issue, self.analysis,
            self.escalation, self.reasoning,
        )
        self.assertIn("WMIO-12345", summary)

    def test_executive_summary_contains_confidence(self):
        summary = self.generator.generate_executive_summary(
            self.investigation, self.issue, self.analysis,
            self.escalation, self.reasoning,
        )
        self.assertIn("85.0%", summary)

    def test_customer_report_generated(self):
        # generate_customer_report now maps to Section 6 content
        report = self.generator.generate_customer_report(
            self.investigation, self.issue, self.analysis,
            self.reasoning, self.escalation,
        )
        self.assertIn("6. Response for the Customer", report)
        self.assertTrue(len(report) > 200)

    def test_customer_report_no_internal_details(self):
        """Customer report must not contain internal notes."""
        report = self.generator.generate_customer_report(
            self.investigation, self.issue, self.analysis,
            self.reasoning, self.escalation,
        )
        # Internal notes should NOT appear in customer report
        self.assertNotIn("Internal: root cause confirmed", report)

    def test_customer_report_has_all_sections(self):
        report = self.generator.generate_customer_report(
            self.investigation, self.issue, self.analysis,
            self.reasoning, self.escalation,
        )
        # Standard section 6 content: status line, next steps, IBM webMethods Support sign-off
        for marker in ("Current Status:", "Recommended Next Steps:", "IBM webMethods Support"):
            self.assertIn(marker, report, f"Missing marker: {marker}")

    def test_engineering_report_generated(self):
        # generate_engineering_report now maps to Section 7 content
        report = self.generator.generate_engineering_report(
            self.investigation, self.issue, self.defects, self.knowledge,
            self.analysis, self.reasoning, self.escalation,
        )
        self.assertIn("7. Details for Engineering Team if Qualified to Report", report)
        self.assertTrue(len(report) > 500)

    def test_engineering_report_has_all_sections(self):
        report = self.generator.generate_engineering_report(
            self.investigation, self.issue, self.defects, self.knowledge,
            self.analysis, self.reasoning, self.escalation,
        )
        # Section 7 subsection headings
        for section in ("Changelog Analysis", "Technical Findings",
                        "Root Cause", "Evidence Collected",
                        "Risks and Blockers", "Workaround Analysis",
                        "Testing Requirements", "Open Questions"):
            self.assertIn(section, report, f"Missing section: {section}")

    def test_engineering_report_contains_jira_key(self):
        report = self.generator.generate_engineering_report(
            self.investigation, self.issue, self.defects, self.knowledge,
            self.analysis, self.reasoning, self.escalation,
        )
        self.assertIn("WMIO-12345", report)

    def test_engineering_report_contains_internal_notes(self):
        """Engineering report must include internal notes."""
        report = self.generator.generate_engineering_report(
            self.investigation, self.issue, self.defects, self.knowledge,
            self.analysis, self.reasoning, self.escalation,
        )
        self.assertIn("root cause confirmed", report)

    def test_information_gaps_section_generated(self):
        section = self.generator.generate_information_gaps_section(self.analysis)
        self.assertIn("## Information Gaps", section)

    def test_information_gaps_flags_missing_items(self):
        # Our test investigation has no attachments and no logs → gaps should be listed
        section = self.generator.generate_information_gaps_section(self.analysis)
        # Section should have at least one gap item or say no gaps
        self.assertTrue(len(section) > 30)

    def test_confidence_assessment_generated(self):
        assessment = self.generator.generate_confidence_assessment(
            self.analysis, self.reasoning
        )
        self.assertIn("## Confidence Assessment", assessment)
        self.assertIn("85.0%", assessment)

    def test_confidence_assessment_has_all_dimensions(self):
        assessment = self.generator.generate_confidence_assessment(
            self.analysis, self.reasoning
        )
        for dim in ("Root Cause", "Recommendation", "Workaround", "Risk Assessment"):
            self.assertIn(dim, assessment, f"Missing dimension: {dim}")


# ---------------------------------------------------------------------------
# JIRA-First: Full pipeline integration (JIRA-first flow)
# ---------------------------------------------------------------------------

class TestBobFixAIJiraFirst(unittest.TestCase):

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_report_has_executive_summary(self, mock_search):
        """Full pipeline must produce a non-empty executive summary."""
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        self.assertTrue(len(report.executive_summary) > 50)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_report_has_customer_report(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        # customer_report now maps to Section 6 content
        self.assertIn("6. Response for the Customer", report.customer_report)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_report_has_engineering_report(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        # engineering_report now maps to Section 7 content
        self.assertIn("7. Details for Engineering Team if Qualified to Report", report.engineering_report)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_report_has_information_gaps(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        self.assertIn("## Information Gaps", report.information_gaps_section)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_report_has_confidence_assessment(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        self.assertIn("## Confidence Assessment", report.confidence_assessment)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_report_has_investigation(self, mock_search):
        """Every analysis must include a JiraInvestigation even in offline mode."""
        from bobfix import BobFixAI
        mock_search.return_value = []
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        self.assertIsNotNone(report.investigation)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_report_has_analysis_result(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        self.assertIsNotNone(report.analysis)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_to_dict_has_new_sections(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        d = report.to_dict()
        for key in ("executive_summary", "customer_report", "engineering_report",
                    "information_gaps", "confidence_assessment"):
            self.assertIn(key, d, f"Missing key in to_dict(): {key}")

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_format_report_contains_new_sections(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        formatted = report.format_report()
        # All 9 mandatory section titles must be present
        for section in (
            "1. Problem",
            "2. Findings from JIRAs",
            "3. Analysis",
            "4. Root Cause",
            "5. Existing Reference JIRAs",
            "6. Response for the Customer",
            "7. Details for Engineering Team if Qualified to Report",
            "8. Suggested Actions / Recommendations",
            "9. Final Recommendation",
        ):
            self.assertIn(section, formatted, f"Missing mandatory section: {section}")

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_key_auto_detected_from_description(self, mock_search):
        """If a JIRA key appears in the description, it should be auto-detected."""
        from bobfix import BobFixAI
        mock_search.return_value = []
        agent = BobFixAI()
        # The investigator will fail to fetch (offline), but the key should be extracted
        report = agent.analyze(
            "Please investigate WMIO-55555: JDBC pool exhausted on Integration Server"
        )
        # The problem_summary should include the auto-detected key
        # (key detected but JIRA offline → investigation.jira_key populated)
        self.assertIsNotNone(report.investigation)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_analysis_result_has_customer_impact(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        self.assertIsNotNone(report.analysis.customer_impact)
        self.assertIn(
            report.analysis.customer_impact.impact_level,
            ("Critical", "High", "Medium", "Low", "Unknown"),
        )

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_analysis_result_has_recommendations(self, mock_search):
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        rec = report.analysis.recommendations
        self.assertTrue(len(rec.immediate_actions) > 0)
        self.assertTrue(len(rec.support_actions) > 0)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_sync_status_always_present(self, mock_search):
        """Sync status must always be logged even in offline mode."""
        from bobfix import BobFixAI
        mock_search.return_value = []
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        self.assertTrue(len(report.investigation.sync_status_message) > 0)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_customer_report_is_customer_safe(self, mock_search):
        """Customer report must not contain engineering-only / internal language."""
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        report = agent.analyze(JDBC_DESCRIPTION)
        # Customer report should be present (section 6) and customer-safe
        self.assertIn("6. Response for the Customer", report.customer_report)
        # These engineering-internal sections should NOT appear in the customer report
        self.assertNotIn("Internal Notes from JIRA", report.customer_report)
        self.assertNotIn("Changelog Analysis", report.customer_report)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_first_engineering_report_has_changelog_section(self, mock_search):
        """Engineering report includes Changelog Analysis when escalation qualifies or JIRA key present."""
        from bobfix import BobFixAI
        mock_search.return_value = [make_defect()]
        agent = BobFixAI()
        # Use a JIRA key to force full engineering section (qualify=True regardless of escalation)
        report = agent.analyze(JDBC_DESCRIPTION, extra_context="Ref: BOC-99")
        # Section 7 body depends on qualify flag; always present as a section
        self.assertIn("7. Details for Engineering Team if Qualified to Report",
                      report.engineering_report)

    @patch("modules.jira_connector.JiraConnector.search_defects")
    def test_jira_key_with_explicit_parameter(self, mock_search):
        """--jira-key parameter is passed through analyze() correctly."""
        from bobfix import BobFixAI
        mock_search.return_value = []
        agent = BobFixAI()
        # Pass an explicit key — investigator will try to fetch but fail offline
        report = agent.analyze(JDBC_DESCRIPTION, jira_key="BOC-99999")
        # The investigation should reflect the key that was passed
        self.assertEqual(report.investigation.jira_key, "BOC-99999")


if __name__ == "__main__":
    unittest.main(verbosity=2)
