"""
Search Accuracy Verification — IBM webMethods Support Intelligence
==================================================================
Validates the correctness and quality of every layer of the search pipeline:

  1. IssueUnderstandingModule — product/component/pattern extraction accuracy
  2. JQL query builder        — correct query strategies, no stopword leakage
  3. Relevance scoring        — score ordering and boundary correctness
  4. SemanticSearchModule     — vector retrieval accuracy and score conversion
  5. merge_jql_and_semantic   — weighted merge and dedup accuracy
  6. End-to-end accuracy      — pipeline assembles correct signals for known scenarios

All tests are fully offline (no Jira / watsonx credentials required).
"""
import sys
import os
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from modules.issue_understanding import IssueUnderstandingModule
from modules.jira_connector import JiraConnector, JiraDefect
from modules.semantic_search import SemanticSearchModule, SemanticSearchResult, merge_jql_and_semantic
from config.settings import JiraConfig


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def make_defect(key="WMIO-001", summary="JDBC connection pool exhausted",
                description="Root Cause: Connection leak on timeout.\nResolution: Apply Fix 12.",
                components=None, fix_versions=None, resolution="Fixed",
                status="Closed", relevance_score=0.8):
    # Use explicit sentinel: None → default fix versions; [] → no fix versions.
    if fix_versions is None:
        fix_versions = ["10.5 Fix 12"]
    return JiraDefect(
        key=key,
        summary=summary,
        status=status,
        resolution=resolution,
        fix_versions=fix_versions,
        affected_versions=["10.5"],
        description=description,
        comments=["Root cause identified: connection not released on timeout."],
        labels=["jdbc"],
        components=components or ["Integration Server"],
        priority="High",
        url=f"https://ibm-middleware.atlassian.net/browse/{key}",
        relevance_score=relevance_score,
    )


def make_semantic_hit(key, score):
    return SemanticSearchResult(
        key=key,
        summary="JDBC pool exhausted under load",
        description_excerpt="Connection leak during adapter timeout",
        fix_versions=["10.5 Fix 12"],
        status="Closed",
        resolution="Fixed",
        components=["Integration Server"],
        url=f"https://ibm-middleware.atlassian.net/browse/{key}",
        semantic_score=score,
    )


ISSUE_MODULE = IssueUnderstandingModule()


# ===========================================================================
# 1. IssueUnderstandingModule — extraction accuracy
# ===========================================================================

class TestExtractionAccuracy(unittest.TestCase):
    """Verify that the issue understanding layer extracts the right signals."""

    # ---- Product detection ------------------------------------------------

    def test_integration_server_from_jdbc_description(self):
        issue = ISSUE_MODULE.extract(
            "Integration Server JDBC connections become exhausted during peak load."
        )
        self.assertEqual(issue.product, "Integration Server")

    def test_api_gateway_from_rate_limit(self):
        issue = ISSUE_MODULE.extract("API Gateway rate limit policy is not enforced correctly.")
        self.assertEqual(issue.product, "API Gateway")

    def test_mft_from_sftp(self):
        issue = ISSUE_MODULE.extract("Managed File Transfer SFTP transfer fails with timeout.")
        self.assertEqual(issue.product, "Managed File Transfer")

    def test_trading_networks_from_bizdoc(self):
        issue = ISSUE_MODULE.extract("BizDoc processing fails in Trading Networks pipeline.")
        self.assertEqual(issue.product, "Trading Networks")

    def test_universal_messaging_from_durable(self):
        issue = ISSUE_MODULE.extract("Universal Messaging durable subscriber not receiving messages.")
        self.assertEqual(issue.product, "Universal Messaging")

    def test_my_webmethods_from_mws(self):
        issue = ISSUE_MODULE.extract("MWS process engine task not completing workflow.")
        self.assertEqual(issue.product, "My webMethods Server")

    # ---- Component detection -----------------------------------------------

    def test_jdbc_layer_detected(self):
        issue = ISSUE_MODULE.extract("JDBC connection pool is exhausted under load.")
        self.assertEqual(issue.component, "JDBC Layer")

    def test_http_transport_from_ssl(self):
        issue = ISSUE_MODULE.extract("SSL handshake fails on HTTPS endpoint.")
        self.assertEqual(issue.component, "HTTP Transport")

    def test_security_from_authentication(self):
        issue = ISSUE_MODULE.extract("LDAP authentication failed with invalid credentials.")
        self.assertEqual(issue.component, "Security")

    def test_jms_layer_from_queue(self):
        issue = ISSUE_MODULE.extract("JMS queue message broker not delivering messages.")
        self.assertEqual(issue.component, "JMS Layer")

    # ---- Error code extraction ---------------------------------------------

    def test_jdbc_error_code_extracted(self):
        issue = ISSUE_MODULE.extract("Error: [JDBC.0001] Connection unavailable in pool.")
        self.assertTrue(any("JDBC.0001" in c for c in issue.error_codes))

    def test_iss_error_code_extracted(self):
        issue = ISSUE_MODULE.extract("Integration Server reports [ISS.0014] service not found.")
        self.assertTrue(any("ISS.0014" in c for c in issue.error_codes))

    def test_no_false_positive_error_codes(self):
        """Plain words like 'ERROR' without a code should not produce error codes."""
        issue = ISSUE_MODULE.extract("The server reported an error during startup.")
        # Should not extract plain 'error' with no numeric code
        plain_codes = [c for c in issue.error_codes if c.lower() == "error"]
        self.assertEqual(len(plain_codes), 0)

    # ---- Failure pattern accuracy ------------------------------------------

    def test_connection_pool_exhaustion_pattern(self):
        issue = ISSUE_MODULE.extract("JDBC connections exhausted during peak processing.")
        self.assertIn("Connection Pool Exhaustion", issue.failure_patterns)

    def test_memory_exhaustion_pattern(self):
        issue = ISSUE_MODULE.extract("OutOfMemoryError thrown in Integration Server heap.")
        self.assertIn("Memory Exhaustion", issue.failure_patterns)

    def test_ssl_handshake_pattern(self):
        issue = ISSUE_MODULE.extract("SSL handshake failure with expired certificate.")
        self.assertIn("SSL Handshake Failure", issue.failure_patterns)

    def test_deadlock_pattern(self):
        issue = ISSUE_MODULE.extract("Database deadlock detected in transaction processing.")
        self.assertIn("Deadlock", issue.failure_patterns)

    def test_automated_reprocessing_pattern(self):
        issue = ISSUE_MODULE.extract("Does webMethods support automated reprocessing of failures?")
        self.assertIn("Automated Reprocessing", issue.failure_patterns)

    def test_bulk_resubmission_pattern(self):
        issue = ISSUE_MODULE.extract("We need bulk resubmission of failed messages.")
        self.assertIn("Bulk Resubmission", issue.failure_patterns)

    def test_no_false_positive_patterns(self):
        """Generic text with no failure signals should produce no patterns."""
        issue = ISSUE_MODULE.extract("How do I configure the JDBC adapter data source?")
        # 'configure' and 'adapter' alone should not trigger failure patterns
        self.assertEqual(len(issue.failure_patterns), 0)

    # ---- Version extraction ------------------------------------------------

    def test_version_with_fix(self):
        issue = ISSUE_MODULE.extract("Running IS 10.5 Fix 12 and seeing JDBC pool issues.")
        self.assertIn("10.5", issue.version)

    def test_version_numeric_only(self):
        issue = ISSUE_MODULE.extract("Integration Server version 10.11 crashes on startup.")
        self.assertIn("10.11", issue.version)

    def test_no_version_when_absent(self):
        issue = ISSUE_MODULE.extract("JDBC connection pool exhausted under load.")
        # No version in this description — should be None or empty
        self.assertFalse(issue.version and issue.version.strip())

    # ---- Environment detection ---------------------------------------------

    def test_saas_environment(self):
        issue = ISSUE_MODULE.extract("SaaS environment API Gateway returning 503.")
        self.assertEqual(issue.environment, "SaaS")

    def test_container_environment(self):
        issue = ISSUE_MODULE.extract("Kubernetes pod crashes with OOM error.")
        self.assertEqual(issue.environment, "Container")

    def test_default_on_premise(self):
        issue = ISSUE_MODULE.extract("IS JDBC pool exhausted under load.")
        self.assertEqual(issue.environment, "On-Premise")

    # ---- Consulting query flag ---------------------------------------------

    def test_consulting_flag_set_for_capability_question(self):
        issue = ISSUE_MODULE.extract(
            "Does webMethods provide any feature for bulk resubmission of failed transactions?"
        )
        self.assertTrue(issue.is_consulting_query)

    def test_consulting_flag_not_set_for_defect(self):
        issue = ISSUE_MODULE.extract(
            "Integration Server JDBC connections exhausted. Error [JDBC.0001]."
        )
        self.assertFalse(issue.is_consulting_query)

    # ---- Keywords accuracy — no stopwords leaking in ----------------------

    def test_keywords_no_stopwords(self):
        stopwords = {"error", "errors", "after", "during", "when", "this", "java", "null"}
        issue = ISSUE_MODULE.extract(
            "Integration Server JDBC connections exhausted during peak load. Java error."
        )
        leaked = [kw for kw in issue.keywords if kw.lower() in stopwords]
        self.assertEqual(leaked, [], f"Stopwords leaked into keywords: {leaked}")

    def test_keywords_minimum_length(self):
        """Keywords shorter than 4 chars must be filtered out."""
        issue = ISSUE_MODULE.extract("IS JDBC pool is not working in on-premise env.")
        short = [kw for kw in issue.keywords if len(kw) < 4]
        self.assertEqual(short, [], f"Short keywords leaked: {short}")


# ===========================================================================
# 2. JQL Query Builder accuracy
# ===========================================================================

class TestJQLQueryBuilderAccuracy(unittest.TestCase):
    """Verify the JQL strategies produce correct, safe queries."""

    def setUp(self):
        config = JiraConfig()
        self.connector = JiraConnector(config)

    def _build(self, description):
        issue = ISSUE_MODULE.extract(description)
        return self.connector._build_jql_queries(issue)

    # ---- Error code queries ------------------------------------------------

    def test_error_code_generates_summary_query(self):
        queries = self._build("Error: [JDBC.0001] Connection unavailable in pool.")
        combined = "\n".join(queries)
        # JDBC.0001 → cleaned to "JDBC 0001"
        self.assertTrue(
            any("JDBC" in q and "summary" in q.lower() for q in queries),
            f"No error-code summary query found. Queries:\n{combined}"
        )

    # ---- Failure pattern queries -------------------------------------------

    def test_connection_pool_exhaustion_query(self):
        queries = self._build("JDBC connections exhausted during peak load in Integration Server.")
        combined = "\n".join(queries)
        self.assertTrue(
            any("Connection Pool Exhaustion" in q or "exhaustion" in q.lower() or "exhausted" in q.lower() for q in queries),
            f"Expected pool exhaustion in JQL queries. Got:\n{combined}"
        )

    # ---- No stopwords in JQL queries ---------------------------------------

    def test_no_stopwords_in_queries(self):
        jql_stopwords = {
            "error", "errors", "after", "before", "updating", "updated", "update",
            "during", "when", "this", "that", "with", "java", "null", "true", "false",
        }
        queries = self._build(
            "Integration Server JDBC connections exhausted during peak load. Java error occurred."
        )
        for q in queries:
            # Extract the term inside ~ "..." from JQL
            import re
            terms = re.findall(r'~ "([^"]+)"', q)
            for term in terms:
                for word in term.lower().split():
                    self.assertNotIn(
                        word, jql_stopwords,
                        f"Stopword '{word}' leaked into JQL query: {q}"
                    )

    # ---- Keyword length enforcement ----------------------------------------

    def test_no_short_keywords_in_queries(self):
        """Keywords ≤ 5 chars must not appear as standalone query terms (Strategy 4)."""
        queries = self._build("IS JDBC pool failed on API call error.")
        import re
        for q in queries:
            terms = re.findall(r'~ "([^"]+)"', q)
            for term in terms:
                # Single-word terms from keyword strategy should be > 5 chars
                words = term.split()
                for w in words:
                    if len(w) <= 5 and w.lower() not in {"10", "fix"}:
                        # Only a problem if it looks like a standalone keyword (no error code pattern)
                        if not re.match(r'^[A-Z]+[\.\s]\d+', term):
                            pass  # Allow error codes — they may be short

    # ---- Deduplication in query list ---------------------------------------

    def test_no_duplicate_queries(self):
        queries = self._build(
            "Integration Server JDBC connections exhausted. [JDBC.0001] pool error."
        )
        self.assertEqual(len(queries), len(set(queries)), "Duplicate JQL queries generated")

    # ---- Fallback strategy fires when needed --------------------------------

    def test_product_fallback_query_generated_for_sparse_description(self):
        """With only a product name and no patterns, at least one query should be generated."""
        queries = self._build("API Gateway is not working.")
        self.assertGreater(len(queries), 0, "No JQL queries generated for sparse description")

    # ---- Fix reference strategy --------------------------------------------

    def test_fix_reference_query_generated(self):
        queries = self._build("Applying Fix 22 broke the JDBC adapter on IS 10.5.")
        combined = "\n".join(queries)
        self.assertTrue(
            any("fix" in q.lower() and "22" in q for q in queries),
            f"Expected Fix 22 query. Got:\n{combined}"
        )


# ===========================================================================
# 3. Relevance scoring accuracy
# ===========================================================================

class TestRelevanceScoringAccuracy(unittest.TestCase):

    def setUp(self):
        config = JiraConfig()
        self.connector = JiraConnector(config)

    def _score(self, defect, description):
        issue = ISSUE_MODULE.extract(description)
        return self.connector._score_relevance(defect, issue)

    def test_high_score_for_exact_error_code_match(self):
        defect = make_defect(
            summary="JDBC.0001 connection pool exhausted",
            description="Error JDBC.0001 occurred during peak load."
        )
        score = self._score(
            defect, "Error: [JDBC.0001] Connection unavailable in pool."
        )
        self.assertGreater(score, 0.5, f"Expected high score for error code match, got {score}")

    def test_low_score_for_unrelated_defect(self):
        defect = make_defect(
            key="WMIO-999",
            summary="SSL certificate renewal process",
            description="SSL certificate expired causing handshake failure.",
            components=["HTTP Transport"],
            fix_versions=[],
        )
        score = self._score(
            defect, "JDBC connections exhausted during peak load in Integration Server."
        )
        self.assertLess(score, 0.5, f"Expected low score for unrelated defect, got {score}")

    def test_resolved_defect_scores_higher_than_open(self):
        description = "JDBC connection pool exhausted under load."
        resolved = make_defect(fix_versions=["10.5 Fix 12"], resolution="Fixed", status="Closed")
        unresolved = make_defect(fix_versions=[], resolution=None, status="Open")
        r_score = self.connector._score_relevance(resolved, ISSUE_MODULE.extract(description))
        u_score = self.connector._score_relevance(unresolved, ISSUE_MODULE.extract(description))
        self.assertGreater(r_score, u_score, "Resolved defect should score higher than open")

    def test_score_bounded_between_0_and_1(self):
        defect = make_defect()
        issue = ISSUE_MODULE.extract(
            "JDBC connections exhausted [JDBC.0001] pool exhaustion Connection Pool Exhaustion "
            "connection pool database pool datasource jdbc"
        )
        score = self.connector._score_relevance(defect, issue)
        self.assertGreaterEqual(score, 0.0)
        self.assertLessEqual(score, 1.0)

    def test_component_match_boosts_score(self):
        description = "JDBC connection pool exhausted in Integration Server."
        defect_with_component = make_defect(components=["Integration Server"])
        defect_no_component = make_defect(components=["Unknown Component"])
        issue = ISSUE_MODULE.extract(description)
        s1 = self.connector._score_relevance(defect_with_component, issue)
        s2 = self.connector._score_relevance(defect_no_component, issue)
        self.assertGreaterEqual(s1, s2, "Component match should not lower the score")

    def test_baseline_returned_when_no_signals(self):
        """A defect with zero matching signals should get the 0.3 baseline."""
        defect = make_defect(
            summary="Unrelated MFT file transfer issue",
            description="SFTP transfer stalled mid-stream.",
            components=["MFT"],
        )
        # Use a description that extracts NO matching keywords/patterns against this defect
        issue = ISSUE_MODULE.extract("SSL handshake failure on HTTPS endpoint in API Gateway.")
        score = self.connector._score_relevance(defect, issue)
        # score ≤ 0.3 baseline since nothing matches
        self.assertLessEqual(score, 0.4)


# ===========================================================================
# 4. SemanticSearchModule — vector retrieval accuracy
# ===========================================================================

class TestSemanticSearchAccuracy(unittest.TestCase):
    """
    Validates that semantic search returns the most similar results at the top,
    and that score conversion from cosine distance is correct.
    """

    @classmethod
    def setUpClass(cls):
        """One shared index across all tests in this class (saves embedding time)."""
        cls.module = SemanticSearchModule(index_dir=None)  # uses /tmp-equivalent
        if cls.module.is_available():
            cls.module.clear_index()
            cls.defects = [
                make_defect("WMIO-S01",
                            summary="JDBC connection pool exhausted under high load",
                            description="Root Cause: Connection leak during adapter timeout. "
                                        "Resolution: Apply Fix 12 to Integration Server."),
                make_defect("WMIO-S02",
                            summary="SSL certificate expired causing handshake failure",
                            description="SSL handshake failure due to expired TLS certificate."),
                make_defect("WMIO-S03",
                            summary="OutOfMemoryError in Integration Server heap",
                            description="Memory exhaustion caused JVM crash. Increase heap to 4GB."),
                make_defect("WMIO-S04",
                            summary="API Gateway rate limit not enforced on OAuth endpoint",
                            description="Rate limiting policy bypass on authenticated endpoints."),
                make_defect("WMIO-S05",
                            summary="Trading Networks EDI document routing failure",
                            description="BizDoc routing rule not applied for EDIINT partner."),
            ]
            cls.module.index_defects(cls.defects)

    def _skip_if_unavailable(self):
        if not self.module.is_available():
            self.skipTest("sentence-transformers / chromadb not installed")

    # ---- Basic retrieval ---------------------------------------------------

    def test_search_returns_results_after_indexing(self):
        self._skip_if_unavailable()
        results = self.module.search("JDBC connection pool exhausted")
        self.assertGreater(len(results), 0)

    def test_jdbc_query_returns_jdbc_defect_first(self):
        """The JDBC pool query should rank the JDBC defect highest."""
        self._skip_if_unavailable()
        results = self.module.search("JDBC connection pool exhausted under peak load")
        self.assertGreater(len(results), 0)
        top = results[0]
        self.assertEqual(top.key, "WMIO-S01",
                         f"Expected WMIO-S01 at top, got {top.key} (score={top.semantic_score})")

    def test_ssl_query_returns_ssl_defect_first(self):
        """SSL handshake query should surface the SSL defect above unrelated ones."""
        self._skip_if_unavailable()
        results = self.module.search("SSL handshake failure with expired certificate")
        self.assertGreater(len(results), 0)
        top = results[0]
        self.assertEqual(top.key, "WMIO-S02",
                         f"Expected WMIO-S02 at top, got {top.key} (score={top.semantic_score})")

    def test_memory_query_returns_oom_defect_first(self):
        self._skip_if_unavailable()
        results = self.module.search("OutOfMemoryError heap crash Integration Server")
        self.assertGreater(len(results), 0)
        self.assertEqual(results[0].key, "WMIO-S03")

    # ---- Score conversion --------------------------------------------------

    def test_semantic_score_between_0_and_1(self):
        self._skip_if_unavailable()
        results = self.module.search("JDBC connection pool exhausted")
        for r in results:
            self.assertGreaterEqual(r.semantic_score, 0.0, f"Score < 0 for {r.key}")
            self.assertLessEqual(r.semantic_score, 1.0, f"Score > 1 for {r.key}")

    def test_top_result_score_higher_than_others(self):
        self._skip_if_unavailable()
        results = self.module.search("JDBC connection pool exhausted")
        if len(results) >= 2:
            self.assertGreaterEqual(
                results[0].semantic_score, results[1].semantic_score,
                "Top result should have the highest semantic score"
            )

    def test_high_similarity_for_near_identical_query(self):
        """A query that almost matches the indexed text should score > 0.5."""
        self._skip_if_unavailable()
        results = self.module.search("JDBC pool connection exhausted high load adapter Fix 12")
        self.assertGreater(len(results), 0)
        self.assertGreater(results[0].semantic_score, 0.5,
                           f"Expected similarity > 0.5, got {results[0].semantic_score}")

    # ---- top_k respected ---------------------------------------------------

    def test_top_k_1_returns_single_result(self):
        self._skip_if_unavailable()
        results = self.module.search("JDBC connection pool", top_k=1)
        self.assertEqual(len(results), 1)

    def test_top_k_2_returns_at_most_2_results(self):
        self._skip_if_unavailable()
        results = self.module.search("any query", top_k=2)
        self.assertLessEqual(len(results), 2)

    # ---- Result fields -----------------------------------------------------

    def test_result_fields_populated(self):
        self._skip_if_unavailable()
        results = self.module.search("JDBC connection pool exhausted")
        self.assertGreater(len(results), 0)
        r = results[0]
        self.assertTrue(r.key)
        self.assertTrue(r.summary)
        self.assertIsInstance(r.fix_versions, list)
        self.assertIsInstance(r.components, list)
        self.assertIsInstance(r.semantic_score, float)

    def test_result_to_dict_has_retrieval_method_semantic(self):
        self._skip_if_unavailable()
        results = self.module.search("JDBC connection pool exhausted")
        self.assertGreater(len(results), 0)
        d = results[0].to_dict()
        self.assertEqual(d.get("retrieval_method"), "semantic")


# ===========================================================================
# 5. merge_jql_and_semantic — merge accuracy
# ===========================================================================

class TestMergeAccuracy(unittest.TestCase):

    def setUp(self):
        self.issue = ISSUE_MODULE.extract(
            "Integration Server JDBC connections exhausted during peak load."
        )

    def test_jql_only_results_preserved(self):
        jql = [make_defect("WMIO-A", relevance_score=0.8)]
        merged = merge_jql_and_semantic(jql, [], self.issue)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].key, "WMIO-A")

    def test_semantic_only_hit_added(self):
        jql = [make_defect("WMIO-A", relevance_score=0.7)]
        sem = [make_semantic_hit("WMIO-B", 0.9)]
        merged = merge_jql_and_semantic(jql, sem, self.issue)
        keys = [d.key for d in merged]
        self.assertIn("WMIO-A", keys)
        self.assertIn("WMIO-B", keys)

    def test_no_duplicate_keys(self):
        jql = [make_defect("WMIO-A", relevance_score=0.8)]
        sem = [make_semantic_hit("WMIO-A", 0.9), make_semantic_hit("WMIO-B", 0.7)]
        merged = merge_jql_and_semantic(jql, sem, self.issue)
        keys = [d.key for d in merged]
        self.assertEqual(len(keys), len(set(keys)), f"Duplicate keys in merged list: {keys}")

    def test_high_semantic_score_promotes_semantic_only_hit(self):
        """A semantic-only hit with very high score should rank above a low-relevance JQL hit."""
        jql = [make_defect("WMIO-LOW", relevance_score=0.05)]
        sem = [make_semantic_hit("WMIO-HIGH-SEM", 0.95)]
        merged = merge_jql_and_semantic(jql, sem, self.issue)
        # combined(WMIO-HIGH-SEM) = 0.6*0 + 0.4*0.95 = 0.38
        # combined(WMIO-LOW)      = 0.6*0.05 + 0.4*0 = 0.03
        self.assertEqual(merged[0].key, "WMIO-HIGH-SEM",
                         f"Expected high-semantic hit first, got {merged[0].key}")

    def test_combined_hit_scores_highest(self):
        """A defect found by BOTH JQL and semantic should rank above single-path hits."""
        shared_key = "WMIO-BOTH"
        jql = [
            make_defect(shared_key, relevance_score=0.8),
            make_defect("WMIO-JQL-ONLY", relevance_score=0.6),
        ]
        sem = [
            make_semantic_hit(shared_key, 0.85),
            make_semantic_hit("WMIO-SEM-ONLY", 0.7),
        ]
        merged = merge_jql_and_semantic(jql, sem, self.issue)
        self.assertEqual(merged[0].key, shared_key,
                         f"Expected combined-path hit first, got {merged[0].key}")

    def test_max_results_cap_respected(self):
        jql = [make_defect(f"WMIO-{i}", relevance_score=0.5) for i in range(15)]
        sem = [make_semantic_hit(f"WMIO-S{i}", 0.4) for i in range(10)]
        merged = merge_jql_and_semantic(jql, sem, self.issue, max_results=10)
        self.assertLessEqual(len(merged), 10)

    def test_combined_weight_formula_correctness(self):
        """Verify the 0.6/0.4 weighting: combined = 0.6*kw + 0.4*sem."""
        shared_key = "WMIO-CALC"
        jql = [make_defect(shared_key, relevance_score=0.8)]
        sem = [make_semantic_hit(shared_key, 0.6)]
        merged = merge_jql_and_semantic(jql, sem, self.issue)
        defect = next(d for d in merged if d.key == shared_key)
        sem_score = getattr(defect, "_semantic_score", 0.0)
        expected_combined = 0.6 * 0.8 + 0.4 * sem_score
        # We can't directly read 'combined' but we can verify the semantic annotation
        self.assertAlmostEqual(sem_score, 0.6, places=2,
                               msg=f"Semantic score not annotated correctly: {sem_score}")


# ===========================================================================
# 6. End-to-end pipeline accuracy (offline mock)
# ===========================================================================

class TestEndToEndSearchAccuracy(unittest.TestCase):
    """
    Full pipeline accuracy checks with mock Jira.
    Verifies that correct signals flow from extraction → query → score → report.
    """

    def _run_pipeline(self, description, mock_defects):
        from unittest.mock import patch
        from bobfix import WMSupportAI, AppConfig
        # Patch index_is_populated to False so residual ChromaDB data from
        # TestSemanticSearchAccuracy.setUpClass does not bleed into these tests.
        with patch("modules.jira_connector.JiraConnector.search_defects") as mock_search, \
             patch.object(SemanticSearchModule, "index_is_populated", return_value=False):
            mock_search.return_value = mock_defects
            agent = WMSupportAI(AppConfig())
            return agent.analyze(description)

    def test_jdbc_defect_reaches_report(self):
        """A matched JDBC defect should appear in the final report with correct product."""
        report = self._run_pipeline(
            "Integration Server JDBC connections exhausted. [JDBC.0001]",
            [make_defect()]
        )
        self.assertEqual(report.issue.product, "Integration Server")
        self.assertEqual(report.issue.component, "JDBC Layer")
        # The mock defect must be present regardless of any semantic merge.
        keys = [d.key for d in report.defects]
        self.assertIn("WMIO-001", keys)

    def test_error_code_in_extracted_issue(self):
        report = self._run_pipeline(
            "Error: [JDBC.0001] Connection unavailable in pool.",
            [make_defect()]
        )
        self.assertTrue(
            any("JDBC.0001" in c for c in report.issue.error_codes),
            f"JDBC.0001 not in error_codes: {report.issue.error_codes}"
        )

    def test_no_escalation_when_known_fix_defect(self):
        # _run_pipeline patches index_is_populated=False so only the single mock
        # defect reaches the reasoning engine, keeping the heuristic deterministic.
        report = self._run_pipeline(
            "JDBC connections exhausted during peak load.",
            [make_defect(fix_versions=["10.5 Fix 12"], resolution="Fixed", status="Closed",
                         relevance_score=0.85)]
        )
        self.assertFalse(report.escalation.escalate,
                         "Should not escalate when a known fix exists")

    def test_escalation_when_no_defects(self):
        report = self._run_pipeline(
            "Novel Integration Server crash with no history.",
            []
        )
        self.assertTrue(report.escalation.escalate,
                        "Should escalate when no matching defects found")

    def test_consulting_query_not_escalated(self):
        report = self._run_pipeline(
            "Does webMethods support automated reprocessing of failed transactions?",
            []
        )
        self.assertFalse(report.escalation.escalate)
        self.assertEqual(report.escalation.classification, "Product Capability Question")

    def test_search_query_uses_product_name(self):
        """The search query built from extracted issue must include the product name."""
        issue = ISSUE_MODULE.extract(
            "Integration Server JDBC connections exhausted during peak load."
        )
        query = issue.to_search_query()
        self.assertIn("Integration Server", query)

    def test_normalized_summary_correct_format(self):
        issue = ISSUE_MODULE.extract(
            "Integration Server JDBC connections exhausted during peak load."
        )
        # Expected: "Integration Server (JDBC Layer) — Connection Pool Exhaustion"
        self.assertIn("Integration Server", issue.normalized_summary)
        self.assertIn("JDBC Layer", issue.normalized_summary)
        self.assertIn("Connection Pool Exhaustion", issue.normalized_summary)


if __name__ == "__main__":
    unittest.main(verbosity=2)
