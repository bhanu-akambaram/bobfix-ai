"""
webMethods Support Intelligence - Configuration Settings
Centralizes all environment-driven configuration.

Authentication modes (mutually exclusive, PAT takes priority):
  SAML SSO orgs  ->  Set JIRA_PAT  (Personal Access Token — Bearer header)
  Non-SSO orgs   ->  Set JIRA_USER_EMAIL + JIRA_API_TOKEN (Basic Auth)

How to generate a Jira PAT (works with SAML):
  1. Log into https://ibm-middleware.atlassian.net via your SSO/SAML browser session
  2. Click your avatar -> Manage account -> Security
  3. Under "API tokens" click "Create API token"
  4. Label it "webMethods Support Intelligence", copy the token value
  5. Set JIRA_PAT=<token> in your .env file
  Note: Do NOT set JIRA_USER_EMAIL or JIRA_API_TOKEN when using PAT mode.
"""
import os
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class JiraConfig:
    # BUG FIX: use field(default_factory=...) so os.getenv() is called at
    # *instantiation* time, not at module-import time.  Without this, the
    # module-level default values are frozen before cli.py's dotenv.load_dotenv()
    # has had a chance to populate the environment, so credentials are always "".
    base_url: str = field(default_factory=lambda: os.getenv("JIRA_BASE_URL", "https://ibm-middleware.atlassian.net"))
    # --- SAML / SSO auth (Bearer token — preferred for SAML-enabled orgs) ---
    pat: str = field(default_factory=lambda: os.getenv("JIRA_PAT", ""))
    # --- Basic auth (email + API token — for non-SSO orgs only) ---
    user_email: str = field(default_factory=lambda: os.getenv("JIRA_USER_EMAIL", ""))
    api_token: str = field(default_factory=lambda: os.getenv("JIRA_API_TOKEN", ""))
    max_results: int = field(default_factory=lambda: int(os.getenv("JIRA_MAX_RESULTS", "20")))
    projects: list = field(default_factory=lambda: os.getenv(
        "JIRA_PROJECTS", "BOC,BOCII,BICI,IWHI,WB,CAT,CATI,OTN,MWS,YAI,YAIC,NUM,PIE,PIEI,CCE,RGHSUM,SUM,SBP"
    ).split(","))

    @property
    def auth_mode(self) -> str:
        """
        Returns 'pat', 'basic', or 'none'.
        PAT takes priority — it is required for SAML-enforced Atlassian Cloud orgs.
        If both PAT and Basic credentials are set, PAT wins and a warning is logged
        so the operator can clean up their .env file.
        """
        import logging as _log
        if self.pat:
            if self.user_email and self.api_token:
                _log.getLogger(__name__).warning(
                    "Both JIRA_PAT and Basic-auth credentials (JIRA_USER_EMAIL + "
                    "JIRA_API_TOKEN) are set. Using PAT (SAML-compatible Bearer mode). "
                    "Remove JIRA_USER_EMAIL and JIRA_API_TOKEN from .env to silence this warning."
                )
            return "pat"
        if self.user_email and self.api_token:
            return "basic"
        return "none"

    @property
    def is_configured(self) -> bool:
        return self.auth_mode != "none"


@dataclass
class WatsonxConfig:
    # Same fix: defer os.getenv() to instantiation time via default_factory.
    api_key: str = field(default_factory=lambda: os.getenv("WATSONX_API_KEY", ""))
    project_id: str = field(default_factory=lambda: os.getenv("WATSONX_PROJECT_ID", ""))
    url: str = field(default_factory=lambda: os.getenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com"))
    model_id: str = field(default_factory=lambda: os.getenv("WATSONX_MODEL_ID", "ibm/granite-13b-instruct-v2"))
    max_new_tokens: int = field(default_factory=lambda: int(os.getenv("WATSONX_MAX_TOKENS", "1024")))
    temperature: float = field(default_factory=lambda: float(os.getenv("WATSONX_TEMPERATURE", "0.1")))


@dataclass
class AppConfig:
    jira: JiraConfig = field(default_factory=JiraConfig)
    watsonx: WatsonxConfig = field(default_factory=WatsonxConfig)
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))
    similarity_threshold: float = field(default_factory=lambda: float(os.getenv("SIMILARITY_THRESHOLD", "0.6")))
    max_defects_to_analyze: int = field(default_factory=lambda: int(os.getenv("MAX_DEFECTS_TO_ANALYZE", "10")))
    escalation_confidence_threshold: float = field(default_factory=lambda: float(
        os.getenv("ESCALATION_CONFIDENCE_THRESHOLD", "0.7")
    ))


# Product keyword map for component extraction.
# ORDER MATTERS — first match wins.  More specific / less ambiguous products
# must appear before products whose keywords are substrings of common words.
# "My webMethods Server" is listed before "Microservices Runtime" so that
# "mws", "portal", "task engine" are matched first.
# BUG FIX: "container" and "docker"/"kubernetes" are NOT reliable MWS signals;
# they must not shadow MWS detection when "mws" or "socialbpm" is present.
PRODUCT_KEYWORD_MAP = {
    "My webMethods Server": ["my webmethods server", "mws", "task engine",
                             "process engine", "portal", "socialbpm", "social bpm",
                             "mwsbundlewebappprovider", "mws fix"],
    "Integration Server": ["integration server", "wm is", "jdbc", "adapter",
                           "service invocation", "flow service", "trigger", "jms"],
    "API Gateway": ["api gateway", "apigw", "api management", "oauth", "policy enforcement",
                    "rate limit", "api key"],
    "Universal Messaging": ["universal messaging", "nsp://", "durable subscriber",
                            "um cluster"],
    "Managed File Transfer": ["managed file transfer", "mft", "activetransfer",
                              "file transfer", "sftp", "ftps"],
    "Trading Networks": ["trading networks", "bizdoc", "partner", "ediint",
                         "as2", "edi", "document routing"],
    "Microservices Runtime": ["microservices runtime", "msr", "spring boot",
                              "kubernetes", "docker"],
}

COMPONENT_KEYWORD_MAP = {
    "JDBC Layer": ["jdbc", "connection pool", "database pool", "pool exhausted",
                   "connection leak", "datasource"],
    "JMS Layer": ["jms", "messaging", "queue", "topic", "message broker"],
    "HTTP Transport": ["http", "https", "ssl", "tls", "certificate", "transport"],
    "Flow Engine": ["flow service", "flow step", "invoke", "branch", "sequence"],
    "Security": ["authentication", "authorization", "saml", "oauth", "ldap", "acl"],
    "Clustering": ["cluster", "replication", "failover", "load balance", "session"],
    "Adapter Framework": ["adapter", "wm adapter", "resource", "connection factory"],
}
