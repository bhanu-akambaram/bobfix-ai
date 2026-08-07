"""
IBM webMethods Support Intelligence - JIRA Investigation Module
JIRA-First: Every analysis begins here.

Responsibilities:
  1. Sync / validate problem description to JIRA (if a JIRA key is supplied)
  2. Retrieve full live JIRA data: summary, description, comments, internal notes,
     attachments metadata, linked issues, parent/child issues, fix versions,
     resolution notes, assignee, labels, status, status history, full changelog
  3. Analyse changelog / history: status transitions, ownership changes,
     reopen cycles, escalation patterns, stale detection, investigation gaps
  4. Return a JiraInvestigation dataclass consumed by the analysis engine
"""
import logging
import re
import requests as _requests
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class ChangelogEntry:
    """A single changelog event from JIRA expand=changelog."""
    created: str
    author: str
    field_name: str
    from_value: str
    to_value: str


@dataclass
class StatusTransition:
    """Derived from changelog — one status change."""
    timestamp: str
    from_status: str
    to_status: str
    author: str
    days_in_previous_status: Optional[float] = None


@dataclass
class LinkedIssue:
    key: str
    summary: str
    status: str
    link_type: str
    url: str


@dataclass
class JiraInvestigation:
    """
    Complete live JIRA investigation snapshot for one ticket.
    Populated by JiraInvestigator.investigate().
    """
    # ---- identity ----
    jira_key: str
    summary: str = ""
    description: str = ""
    status: str = ""
    resolution: Optional[str] = None
    priority: str = ""
    assignee: str = ""
    reporter: str = ""
    created: str = ""
    updated: str = ""
    labels: list = field(default_factory=list)
    components: list = field(default_factory=list)
    fix_versions: list = field(default_factory=list)
    affected_versions: list = field(default_factory=list)

    # ---- content ----
    comments: list = field(default_factory=list)          # list[str]  — public + internal
    internal_notes: list = field(default_factory=list)    # list[str]  — internal/restricted
    attachments: list = field(default_factory=list)       # list[dict] — name, size, mime
    linked_issues: list = field(default_factory=list)     # list[LinkedIssue]
    parent_key: Optional[str] = None
    child_keys: list = field(default_factory=list)

    # ---- changelog / history ----
    changelog: list = field(default_factory=list)         # list[ChangelogEntry]
    status_transitions: list = field(default_factory=list)  # list[StatusTransition]
    reopen_count: int = 0
    owner_changes: int = 0
    escalation_events: int = 0
    days_in_current_status: Optional[float] = None
    total_active_days: Optional[float] = None

    # ---- sync metadata ----
    description_synced: bool = False
    sync_status_message: str = ""

    # ---- history analysis results ----
    is_stale: bool = False
    has_investigation_gap: bool = False
    stale_reason: str = ""
    investigation_gap_reason: str = ""
    history_summary: str = ""

    def to_dict(self) -> dict:
        return {
            "jira_key": self.jira_key,
            "summary": self.summary,
            "status": self.status,
            "resolution": self.resolution,
            "priority": self.priority,
            "assignee": self.assignee,
            "fix_versions": self.fix_versions,
            "labels": self.labels,
            "components": self.components,
            "comments_count": len(self.comments),
            "internal_notes_count": len(self.internal_notes),
            "attachments_count": len(self.attachments),
            "linked_issues_count": len(self.linked_issues),
            "reopen_count": self.reopen_count,
            "owner_changes": self.owner_changes,
            "escalation_events": self.escalation_events,
            "days_in_current_status": self.days_in_current_status,
            "is_stale": self.is_stale,
            "has_investigation_gap": self.has_investigation_gap,
            "history_summary": self.history_summary,
            "description_synced": self.description_synced,
            "sync_status_message": self.sync_status_message,
        }


# ---------------------------------------------------------------------------
# JiraInvestigator
# ---------------------------------------------------------------------------

class JiraInvestigator:
    """
    JIRA-First investigation engine.
    Uses the existing JiraConnector transport layer but adds:
      - Full changelog retrieval (expand=changelog)
      - Description sync / validation
      - History analysis (stale, gaps, reopens, escalations)
    """

    # Number of days without a status change before a ticket is considered stale
    STALE_THRESHOLD_DAYS = 14
    # Number of days in "In Progress" / "Under Investigation" without a comment
    INVESTIGATION_GAP_DAYS = 7

    def __init__(self, jira_connector):
        """
        jira_connector: an initialised JiraConnector instance (provides _get, base, headers, auth)
        """
        self._jira = jira_connector
        self._base = jira_connector.base

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def investigate(
        self,
        jira_key: str,
        customer_description: Optional[str] = None,
        sync_description: bool = False,
    ) -> JiraInvestigation:
        """
        Primary entry point.  Fetches all JIRA data for jira_key, optionally
        syncs the customer description, analyses history, and returns a
        JiraInvestigation.

        If jira_key is None or JIRA is not configured, returns an empty
        JiraInvestigation with a descriptive sync_status_message so the
        caller can continue with offline/heuristic analysis.
        """
        if not jira_key:
            inv = JiraInvestigation(jira_key="")
            inv.sync_status_message = "No JIRA key supplied — offline analysis only."
            return inv

        if not self._jira.config.is_configured:
            inv = JiraInvestigation(jira_key=jira_key)
            inv.sync_status_message = (
                "JIRA credentials not configured — live data unavailable. "
                "Set JIRA_PAT or JIRA_USER_EMAIL + JIRA_API_TOKEN."
            )
            logger.warning(inv.sync_status_message)
            return inv

        try:
            raw = self._fetch_full_issue(jira_key)
        except Exception as exc:
            inv = JiraInvestigation(jira_key=jira_key)
            inv.sync_status_message = f"JIRA fetch failed for {jira_key}: {exc}"
            logger.error(inv.sync_status_message)
            return inv

        inv = self._parse_investigation(jira_key, raw)

        # --- Step 2: Description sync ---
        if customer_description and sync_description:
            self._sync_description(inv, jira_key, customer_description)
        elif customer_description:
            self._validate_description(inv, customer_description)

        # --- Step 3: History analysis ---
        self._analyse_history(inv)

        logger.info(
            "JIRA investigation complete for %s | status=%s | stale=%s | gaps=%s",
            jira_key, inv.status, inv.is_stale, inv.has_investigation_gap,
        )
        return inv

    # ------------------------------------------------------------------
    # JIRA REST fetch
    # ------------------------------------------------------------------

    def _fetch_full_issue(self, key: str) -> dict:
        """Fetch issue with full changelog and all standard fields."""
        url = f"{self._base}/rest/api/3/issue/{key}"
        params = {
            "expand": "changelog,renderedFields,names",
            "fields": (
                "summary,description,status,resolution,priority,assignee,reporter,"
                "created,updated,labels,components,fixVersions,versions,comment,"
                "attachment,issuelinks,parent,subtasks,issuetype"
            ),
        }
        resp = self._jira._get(url, params=params)
        return resp.json()

    def _fetch_linked_issue_summary(self, key: str) -> dict:
        """Light fetch for a linked issue — just summary and status."""
        try:
            url = f"{self._base}/rest/api/3/issue/{key}"
            resp = self._jira._get(url, params={"fields": "summary,status"})
            data = resp.json()
            fields = data.get("fields", {})
            return {
                "summary": fields.get("summary", ""),
                "status": fields.get("status", {}).get("name", ""),
            }
        except Exception:
            return {"summary": "", "status": "Unknown"}

    # ------------------------------------------------------------------
    # Parsing
    # ------------------------------------------------------------------

    def _parse_investigation(self, key: str, raw: dict) -> JiraInvestigation:
        fields = raw.get("fields", {})
        inv = JiraInvestigation(jira_key=key)

        inv.summary = fields.get("summary", "")
        inv.description = self._jira._extract_text(fields.get("description"))
        inv.status = fields.get("status", {}).get("name", "")
        resolution_obj = fields.get("resolution")
        inv.resolution = resolution_obj["name"] if resolution_obj else None
        priority_obj = fields.get("priority")
        inv.priority = priority_obj["name"] if priority_obj else ""
        assignee_obj = fields.get("assignee")
        inv.assignee = assignee_obj["displayName"] if assignee_obj else "Unassigned"
        reporter_obj = fields.get("reporter")
        inv.reporter = reporter_obj["displayName"] if reporter_obj else ""
        inv.created = fields.get("created", "")
        inv.updated = fields.get("updated", "")
        inv.labels = fields.get("labels", [])
        inv.components = [c["name"] for c in fields.get("components", [])]
        inv.fix_versions = [v["name"] for v in fields.get("fixVersions", [])]
        inv.affected_versions = [v["name"] for v in fields.get("versions", [])]

        # --- Comments (all, including internal/restricted) ---
        comment_data = fields.get("comment", {}).get("comments", [])
        all_comments = []
        internal_notes = []
        for c in comment_data:
            text = self._jira._extract_text(c.get("body"))
            visibility = c.get("visibility", {})
            is_internal = bool(visibility and visibility.get("value") in (
                "Service Desk Team", "Service Management", "internal", "staff"
            ))
            if text:
                author_name = (c.get("author") or {}).get("displayName", "Unknown")
                # Preserve the full ISO timestamp so _days_since_latest_comment()
                # can compute an accurate sub-day delta; display portion is [:10]
                created_ts = c.get("created", "")
                formatted = f"[{created_ts[:10]}] {author_name}: {text[:800]}"
                if is_internal:
                    internal_notes.append(formatted)
                else:
                    all_comments.append(formatted)
        inv.comments = all_comments
        inv.internal_notes = internal_notes

        # --- Attachments ---
        inv.attachments = [
            {
                "filename": a.get("filename", ""),
                "size": a.get("size", 0),
                "mimeType": a.get("mimeType", ""),
                "created": a.get("created", "")[:10],
            }
            for a in fields.get("attachment", [])
        ]

        # --- Linked issues ---
        linked = []
        for link in fields.get("issuelinks", []):
            link_type = link.get("type", {}).get("name", "")
            for direction in ("inwardIssue", "outwardIssue"):
                li = link.get(direction)
                if li:
                    li_key = li["key"]
                    li_fields = li.get("fields", {})
                    linked.append(LinkedIssue(
                        key=li_key,
                        summary=li_fields.get("summary", ""),
                        status=li_fields.get("status", {}).get("name", ""),
                        link_type=link_type,
                        url=f"{self._base}/browse/{li_key}",
                    ))
        inv.linked_issues = linked

        # --- Parent / children ---
        parent = fields.get("parent")
        if parent:
            inv.parent_key = parent["key"]
        inv.child_keys = [s["key"] for s in fields.get("subtasks", [])]

        # --- Changelog ---
        changelog_data = raw.get("changelog", {}).get("histories", [])
        inv.changelog = self._parse_changelog(changelog_data)
        inv.status_transitions = self._derive_status_transitions(changelog_data)

        # --- Computed metrics ---
        inv.reopen_count = self._count_reopens(inv.status_transitions)
        inv.owner_changes = self._count_owner_changes(inv.changelog)
        inv.escalation_events = self._count_escalation_events(inv.changelog)
        inv.days_in_current_status = self._days_since_last_transition(inv.status_transitions)
        inv.total_active_days = self._total_active_days(inv.created)

        return inv

    def _parse_changelog(self, histories: list) -> list:
        entries = []
        for h in histories:
            author = (h.get("author") or {}).get("displayName", "Unknown")
            created = h.get("created", "")
            for item in h.get("items", []):
                entries.append(ChangelogEntry(
                    created=created,
                    author=author,
                    field_name=item.get("field", ""),
                    from_value=item.get("fromString") or "",
                    to_value=item.get("toString") or "",
                ))
        return entries

    def _derive_status_transitions(self, histories: list) -> list:
        transitions = []
        for h in histories:
            author = (h.get("author") or {}).get("displayName", "Unknown")
            created = h.get("created", "")
            for item in h.get("items", []):
                if item.get("field") == "status":
                    transitions.append(StatusTransition(
                        timestamp=created,
                        from_status=item.get("fromString") or "",
                        to_status=item.get("toString") or "",
                        author=author,
                    ))
        # Enrich with time-in-previous-status
        for i, t in enumerate(transitions):
            if i > 0:
                try:
                    prev_ts = datetime.fromisoformat(
                        transitions[i - 1].timestamp.rstrip("Z")
                    ).replace(tzinfo=timezone.utc)
                    curr_ts = datetime.fromisoformat(
                        t.timestamp.rstrip("Z")
                    ).replace(tzinfo=timezone.utc)
                    delta = (curr_ts - prev_ts).total_seconds() / 86400
                    t.days_in_previous_status = round(delta, 1)
                except (ValueError, TypeError):
                    pass
        return transitions

    # ------------------------------------------------------------------
    # Computed history metrics
    # ------------------------------------------------------------------

    def _count_reopens(self, transitions: list) -> int:
        return sum(
            1 for t in transitions
            if t.to_status.lower() in ("open", "reopened", "in progress", "under investigation")
            and t.from_status.lower() in ("resolved", "closed", "fixed", "done", "won't fix")
        )

    def _count_owner_changes(self, changelog: list) -> int:
        return sum(1 for e in changelog if e.field_name.lower() == "assignee")

    def _count_escalation_events(self, changelog: list) -> int:
        escalation_words = ("escalat", "sev1", "sev 1", "priority 1", "critical")
        count = 0
        for e in changelog:
            combined = (e.to_value + e.from_value).lower()
            if any(w in combined for w in escalation_words):
                count += 1
        return count

    def _days_since_last_transition(self, transitions: list) -> Optional[float]:
        if not transitions:
            return None
        try:
            last_ts = datetime.fromisoformat(
                transitions[-1].timestamp.rstrip("Z")
            ).replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            return round((now - last_ts).total_seconds() / 86400, 1)
        except (ValueError, TypeError):
            return None

    def _total_active_days(self, created: str) -> Optional[float]:
        if not created:
            return None
        try:
            created_dt = datetime.fromisoformat(
                created.rstrip("Z")
            ).replace(tzinfo=timezone.utc)
            return round((datetime.now(timezone.utc) - created_dt).total_seconds() / 86400, 1)
        except (ValueError, TypeError):
            return None

    # ------------------------------------------------------------------
    # Description sync / validation
    # ------------------------------------------------------------------

    def _validate_description(self, inv: JiraInvestigation, customer_description: str) -> None:
        """
        Compare customer description to what is in JIRA.
        Log and flag differences without writing back.
        """
        jira_desc_lower = inv.description.lower().strip()
        customer_lower = customer_description.lower().strip()

        # Use a simple containment heuristic (first 200 chars are unique enough)
        key_phrase = customer_lower[:200]
        if key_phrase and key_phrase not in jira_desc_lower:
            inv.description_synced = False
            inv.sync_status_message = (
                f"DESCRIPTION MISMATCH detected on {inv.jira_key}: "
                "Customer description differs from JIRA. "
                "Consider running with --sync-description to update JIRA."
            )
            logger.warning(inv.sync_status_message)
        else:
            inv.description_synced = True
            inv.sync_status_message = (
                f"DESCRIPTION VALIDATED: JIRA {inv.jira_key} description matches customer input."
            )
            logger.info(inv.sync_status_message)

    def _sync_description(
        self, inv: JiraInvestigation, key: str, customer_description: str
    ) -> None:
        """
        Write the customer description back to JIRA as an appended note.
        Uses JIRA REST API PUT /rest/api/3/issue/{key}.
        Gracefully degrades if the write fails (read-only PAT or permission issue).
        """
        self._validate_description(inv, customer_description)
        if inv.description_synced:
            # Already in sync — no write needed
            return

        url = f"{self._base}/rest/api/3/issue/{key}"
        body = {
            "fields": {
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": inv.description}],
                        },
                        {
                            "type": "paragraph",
                            "content": [
                                {
                                    "type": "text",
                                    "text": (
                                        f"\n--- webMethods Support Intelligence: Customer Problem Description ---\n"
                                        f"{customer_description}"
                                    ),
                                }
                            ],
                        },
                    ],
                }
            }
        }
        try:
            resp = _requests.put(
                url,
                auth=self._jira.auth,
                headers=self._jira.headers,
                json=body,
                timeout=30,
            )
            if resp.status_code in (200, 204):
                inv.description_synced = True
                inv.sync_status_message = (
                    f"DESCRIPTION SYNCED: JIRA {key} updated with latest customer description."
                )
                logger.info(inv.sync_status_message)
            else:
                inv.sync_status_message = (
                    f"DESCRIPTION SYNC SKIPPED: JIRA {key} returned HTTP {resp.status_code}. "
                    "PAT may be read-only. Description validated locally."
                )
                logger.warning(inv.sync_status_message)
        except Exception as exc:
            inv.sync_status_message = (
                f"DESCRIPTION SYNC FAILED for {key}: {exc}. "
                "Analysis continues with locally validated description."
            )
            logger.error(inv.sync_status_message)

    # ------------------------------------------------------------------
    # History analysis
    # ------------------------------------------------------------------

    def _analyse_history(self, inv: JiraInvestigation) -> None:
        """
        Analyse the parsed changelog and populate:
          - is_stale / stale_reason
          - has_investigation_gap / investigation_gap_reason
          - history_summary
        """
        days_stale = inv.days_in_current_status or 0
        in_active_status = inv.status.lower() in (
            "open", "in progress", "under investigation",
            "assigned", "investigating", "waiting for fix",
        )

        # Stale detection
        if in_active_status and days_stale >= self.STALE_THRESHOLD_DAYS:
            inv.is_stale = True
            inv.stale_reason = (
                f"Ticket has been in '{inv.status}' for {days_stale:.0f} days "
                f"(threshold: {self.STALE_THRESHOLD_DAYS} days) without a status change."
            )

        # Investigation gap: "In Progress" / "Under Investigation" for > threshold with no recent comment
        if in_active_status and days_stale >= self.INVESTIGATION_GAP_DAYS:
            latest_comment_days = self._days_since_latest_comment(inv.comments + inv.internal_notes)
            if latest_comment_days is None or latest_comment_days > self.INVESTIGATION_GAP_DAYS:
                inv.has_investigation_gap = True
                gap_days_str = (
                    f"{latest_comment_days:.0f} days ago"
                    if latest_comment_days is not None
                    else "no comments found"
                )
                inv.investigation_gap_reason = (
                    f"No comment or update in the last {self.INVESTIGATION_GAP_DAYS} days "
                    f"while ticket is '{inv.status}' (last comment: {gap_days_str})."
                )

        # Build history narrative
        lines = []
        if inv.status_transitions:
            lines.append(f"Status Transitions ({len(inv.status_transitions)} total):")
            for t in inv.status_transitions[-5:]:
                days_str = f" (spent {t.days_in_previous_status:.1f}d in prev status)" if t.days_in_previous_status else ""
                lines.append(
                    f"  [{t.timestamp[:10]}] {t.from_status} → {t.to_status} "
                    f"by {t.author}{days_str}"
                )
        if inv.reopen_count:
            lines.append(f"Reopen Cycles: {inv.reopen_count}")
        if inv.owner_changes:
            lines.append(f"Ownership Changes: {inv.owner_changes}")
        if inv.escalation_events:
            lines.append(f"Escalation Events: {inv.escalation_events}")
        if inv.is_stale:
            lines.append(f"⚠ STALE: {inv.stale_reason}")
        if inv.has_investigation_gap:
            lines.append(f"⚠ INVESTIGATION GAP: {inv.investigation_gap_reason}")

        inv.history_summary = "\n".join(lines) if lines else "No significant history events detected."

    # Matches the "[YYYY-MM-DD]" date prefix in formatted comment strings.
    _COMMENT_DATE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2})\]")

    def _days_since_latest_comment(self, comments: list) -> Optional[float]:
        """
        Parse the most recent comment date from formatted "[YYYY-MM-DD] Author: ..."
        strings and return how many days ago it was (UTC-based).
        """
        latest = None
        for c in comments:
            m = self._COMMENT_DATE_RE.match(c)
            if m:
                try:
                    # Parse as UTC midnight; sub-day accuracy is not available
                    # since only the date portion is embedded in the display string.
                    dt = datetime.strptime(m.group(1), "%Y-%m-%d").replace(
                        tzinfo=timezone.utc
                    )
                    if latest is None or dt > latest:
                        latest = dt
                except ValueError:
                    pass
        if latest is None:
            return None
        return round((datetime.now(timezone.utc) - latest).total_seconds() / 86400, 1)
