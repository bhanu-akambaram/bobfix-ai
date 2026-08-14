"""
IBM webMethods Support Intelligence - Module 2: Jira Intelligence Connector
Searches IBM webMethods Jira for defects that match the extracted issue.
Provides semantic keyword search across summaries, descriptions, and comments.

Authentication:
  PAT mode   (SAML SSO)  — Authorization: Bearer <JIRA_PAT>
  Basic mode (non-SSO)   — Authorization: Basic base64(email:api_token)
  None       (offline)   — all Jira calls skipped, returns empty list
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Optional
import requests
from requests.auth import HTTPBasicAuth, AuthBase

from config.settings import JiraConfig
from modules.issue_understanding import ExtractedIssue

logger = logging.getLogger(__name__)


@dataclass
class JiraDefect:
    """Normalised representation of a single Jira issue."""
    key: str
    summary: str
    status: str
    resolution: Optional[str]
    fix_versions: list
    affected_versions: list
    description: str
    comments: list
    labels: list
    components: list
    priority: str
    url: str
    relevance_score: float = 0.0

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "summary": self.summary,
            "status": self.status,
            "resolution": self.resolution,
            "fix_versions": self.fix_versions,
            "affected_versions": self.affected_versions,
            "description": self.description[:500] if self.description else "",
            "comments_count": len(self.comments),
            "labels": self.labels,
            "components": self.components,
            "priority": self.priority,
            "url": self.url,
            "relevance_score": round(self.relevance_score, 3),
        }


class JiraConnector:
    """
    Module 2 - Jira Intelligence Connector.
    Searches Jira using keyword-based JQL, retrieves defect details,
    and ranks results by relevance against the extracted issue.
    """

    def __init__(self, config: JiraConfig):
        self.config = config
        self.base = config.base_url.rstrip("/")
        self.auth, self.headers = self._build_auth(config)
        logger.info("Jira auth mode: %s | base: %s", config.auth_mode, self.base)

    @staticmethod
    def _build_auth(config: JiraConfig):
        """
        Build auth object and headers based on configured auth mode.

        PAT  (SAML SSO):  Bearer token in Authorization header.
                          Atlassian Cloud with SAML enforces SSO for browser logins
                          but the REST API accepts a PAT issued from within the
                          authenticated browser session — no SAML redirect required.
        Basic (non-SSO):  HTTPBasicAuth with email + API token.
        None (offline):   No credentials — requests will be skipped by search_defects.
        """
        base_headers = {"Accept": "application/json", "Content-Type": "application/json"}

        if config.auth_mode == "pat":
            # Bearer token — SAML-compatible, no SSO redirect triggered
            headers = {**base_headers, "Authorization": f"Bearer {config.pat}"}
            return None, headers     # auth=None; token is in the header itself

        if config.auth_mode == "basic":
            return HTTPBasicAuth(config.user_email, config.api_token), base_headers

        # offline / no credentials
        return None, base_headers

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def search_defects(self, issue: ExtractedIssue) -> list[JiraDefect]:
        """
        Primary search method. Runs multiple JQL strategies and deduplicates results.
        Returns defects sorted by relevance score descending.
        Returns empty list immediately when no credentials are configured.
        """
        if not self.config.is_configured:
            logger.warning(
                "Jira credentials not configured (set JIRA_PAT for SAML, or "
                "JIRA_USER_EMAIL + JIRA_API_TOKEN for Basic Auth). Running offline."
            )
            return []

        queries = self._build_jql_queries(issue)
        seen_keys: set[str] = set()
        defects: list[JiraDefect] = []

        for jql in queries:
            try:
                results = self._execute_jql(jql)
                for raw in results:
                    key = raw["key"]
                    if key not in seen_keys:
                        seen_keys.add(key)
                        defect = self._parse_defect(raw)
                        defect.relevance_score = self._score_relevance(defect, issue)
                        defects.append(defect)
            except Exception as exc:
                logger.warning("JQL search failed for query '%s': %s", jql[:80], exc)

        defects.sort(key=lambda d: d.relevance_score, reverse=True)
        return defects[: self.config.max_results]

    def get_defect(self, key: str) -> Optional[JiraDefect]:
        """Fetch a single defect by key."""
        url = f"{self.base}/rest/api/3/issue/{key}"
        try:
            resp = self._get(url, params={"expand": "renderedFields,names,changelog"})
            return self._parse_defect(resp.json())
        except Exception as exc:
            logger.error("Failed to fetch defect %s: %s", key, exc)
            return None

    # ------------------------------------------------------------------
    # JQL query builder
    # ------------------------------------------------------------------

    # Stopwords that must never be used as JQL search terms — they are too
    # generic and return thousands of unrelated results.
    _JQL_STOPWORDS = frozenset({
        "error", "errors", "after", "before", "updating", "updated", "update",
        "during", "when", "this", "that", "with", "from", "into", "have",
        "will", "been", "some", "also", "only", "then", "than", "they",
        "their", "there", "these", "those", "which", "while", "where",
        "what", "null", "true", "false", "none", "java", "lang",
    })

    def _build_jql_queries(self, issue: ExtractedIssue) -> list[str]:
        """Build multiple complementary JQL queries for broad coverage."""
        projects_clause = self._projects_clause()
        queries = []
        seen_queries: set[str] = set()

        def _add(q: str) -> None:
            if q not in seen_queries:
                seen_queries.add(q)
                queries.append(q)

        # Strategy 1: error codes — summary search (highest precision)
        for code in issue.error_codes[:3]:
            clean = code.replace("[", "").replace("]", "").replace(".", " ").strip()
            if clean and clean.lower() not in self._JQL_STOPWORDS:
                _add(
                    'project in (%s) AND summary ~ "%s" ORDER BY updated DESC'
                    % (projects_clause, clean)
                )

        # Strategy 2: failure patterns — summary search
        for pattern in issue.failure_patterns[:2]:
            if pattern.lower() not in self._JQL_STOPWORDS:
                _add(
                    'project in (%s) AND summary ~ "%s" ORDER BY updated DESC'
                    % (projects_clause, pattern)
                )

        # Strategy 3: component keyword — summary search
        if issue.component:
            _add(
                'project in (%s) AND summary ~ "%s" ORDER BY updated DESC'
                % (projects_clause, issue.component)
            )

        # Strategy 4: high-value keywords — summary search
        # BUG FIX: use a proper stopword set; require length > 5 to avoid
        # generic 5-letter words like "error", "after", "java".
        for kw in issue.keywords[:5]:
            if len(kw) > 5 and kw.lower() not in self._JQL_STOPWORDS:
                _add(
                    'project in (%s) AND summary ~ "%s" ORDER BY updated DESC'
                    % (projects_clause, kw)
                )

        # Strategy 5: full-text search across description + comments using the
        # most discriminating keyword pair (failure pattern + product/component).
        # This catches tickets where the error appears in description/comments
        # but not the summary — the most common case for log-based issues.
        text_terms = []
        for pattern in issue.failure_patterns[:1]:
            text_terms.append(pattern)
        for kw in issue.keywords:
            if len(kw) > 6 and kw.lower() not in self._JQL_STOPWORDS:
                text_terms.append(kw)
                if len(text_terms) >= 2:
                    break
        if text_terms:
            _add(
                'project in (%s) AND text ~ "%s" ORDER BY updated DESC'
                % (projects_clause, " ".join(text_terms[:2]))
            )

        # Strategy 6: fix-level keyword — catches "Fix22", "Fix 22" in summaries/descriptions.
        # Extract version/fix references from the raw description directly.
        fix_refs = re.findall(r'\bfix\s*\d+\b', issue.raw_description, re.IGNORECASE)
        for ref in list(dict.fromkeys(r.strip() for r in fix_refs))[:2]:
            _add(
                'project in (%s) AND text ~ "%s" ORDER BY updated DESC'
                % (projects_clause, ref)
            )

        # Strategy 7: product name — summary search (broad fallback)
        # Use the last token of the product name when other strategies produced < 2 queries.
        # The last token avoids single-letter / pronoun prefixes like "My" in
        # "My webMethods Server" while keeping meaningful words like "Gateway".
        if issue.product and len(queries) < 2:
            tokens = issue.product.split()
            prod_short = tokens[-1] if len(tokens) > 1 else tokens[0]
            if prod_short.lower() not in self._JQL_STOPWORDS and len(prod_short) > 3:
                _add(
                    'project in (%s) AND summary ~ "%s" ORDER BY updated DESC'
                    % (projects_clause, prod_short)
                )

        return queries

    def _projects_clause(self) -> str:
        return ", ".join(f'"{p}"' for p in self.config.projects)

    # ------------------------------------------------------------------
    # Jira REST helpers
    # ------------------------------------------------------------------

    def _execute_jql(self, jql: str) -> list[dict]:
        # Atlassian deprecated /rest/api/3/search (CHANGE-2046) — use /rest/api/3/search/jql
        url = "%s/rest/api/3/search/jql" % self.base
        params = {
            "jql": jql,
            "maxResults": self.config.max_results,
            "fields": "summary,status,resolution,fixVersions,versions,description,"
                      "comment,labels,components,priority,issuetype",
        }
        resp = self._get(url, params=params)
        return resp.json().get("issues", [])

    def _get(self, url: str, params: Optional[dict] = None) -> requests.Response:
        resp = requests.get(
            url,
            auth=self.auth,          # None for PAT mode (token is in headers)
            headers=self.headers,    # Contains Authorization: Bearer <pat> for PAT mode
            params=params,
            timeout=30,
        )
        if resp.status_code == 401:
            mode = self.config.auth_mode
            hint = (
                "Check JIRA_PAT is valid and not expired."
                if mode == "pat"
                else "Check JIRA_USER_EMAIL and JIRA_API_TOKEN are correct."
            )
            raise PermissionError(
                f"Jira authentication failed (HTTP 401). Auth mode: {mode}. {hint}"
            )
        if resp.status_code == 403:
            raise PermissionError(
                f"Jira access forbidden (HTTP 403). "
                "Verify your account has Browse Projects permission for the searched project keys."
            )
        resp.raise_for_status()
        return resp

    # ------------------------------------------------------------------
    # Parsing
    # ------------------------------------------------------------------

    def _parse_defect(self, raw: dict) -> JiraDefect:
        fields = raw.get("fields", {})
        key = raw["key"]

        fix_versions = [v["name"] for v in fields.get("fixVersions", [])]
        affected_versions = [v["name"] for v in fields.get("versions", [])]
        components = [c["name"] for c in fields.get("components", [])]
        labels = fields.get("labels", [])

        description = self._extract_text(fields.get("description"))
        comments = self._extract_comments(fields.get("comment", {}).get("comments", []))

        resolution_obj = fields.get("resolution")
        resolution = resolution_obj["name"] if resolution_obj else None

        return JiraDefect(
            key=key,
            summary=fields.get("summary", ""),
            status=fields.get("status", {}).get("name", ""),
            resolution=resolution,
            fix_versions=fix_versions,
            affected_versions=affected_versions,
            description=description,
            comments=comments,
            labels=labels,
            components=components,
            priority=fields.get("priority", {}).get("name", ""),
            url=f"{self.base}/browse/{key}",
        )

    def _extract_text(self, adf_node: Optional[dict]) -> str:
        """Recursively extract plain text from Atlassian Document Format."""
        if not adf_node:
            return ""
        if isinstance(adf_node, str):
            return adf_node
        if adf_node.get("type") == "text":
            return adf_node.get("text", "")
        parts = [self._extract_text(child) for child in adf_node.get("content", [])]
        return " ".join(p for p in parts if p).strip()

    def _extract_comments(self, comments: list) -> list[str]:
        result = []
        for c in comments:
            text = self._extract_text(c.get("body"))
            if text:
                result.append(text[:800])
        return result

    # ------------------------------------------------------------------
    # Relevance scoring
    # ------------------------------------------------------------------

    def _score_relevance(self, defect: JiraDefect, issue: ExtractedIssue) -> float:
        """
        Compute a 0–1 relevance score by counting keyword hits in the defect's
        summary, description, and comments against the extracted issue fields.
        """
        haystack = " ".join([
            defect.summary.lower(),
            defect.description.lower(),
            " ".join(c.lower() for c in defect.comments[:3]),
        ])

        hits = 0
        total_signals = 0

        # Error code exact match → high weight
        for code in issue.error_codes:
            total_signals += 3
            if code.lower().replace("[", "").replace("]", "") in haystack:
                hits += 3

        # Failure pattern match → medium weight
        for pattern in issue.failure_patterns:
            total_signals += 2
            if pattern.lower() in haystack:
                hits += 2

        # Keyword match → low weight
        for kw in issue.keywords[:10]:
            total_signals += 1
            if kw in haystack:
                hits += 1

        # Component match bonus
        if issue.component and issue.component.lower() in haystack:
            hits += 2
            total_signals += 2

        # Resolved defects with fix versions score slightly higher.
        # Always add to total_signals (regardless of fix_versions) so that a
        # defect WITH fix versions receives a genuine score boost rather than
        # the +1/+1 cancel-out that occurs when both numerator and denominator
        # grow by the same amount.
        total_signals += 1
        if defect.fix_versions:
            hits += 1

        if total_signals == 0:
            return 0.3  # Baseline for keyword-matched results
        return min(hits / total_signals, 1.0)
