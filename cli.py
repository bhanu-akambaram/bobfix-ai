#!/usr/bin/env python3
"""
IBM webMethods Support Intelligence - Command Line Interface
JIRA-First: Analysis always starts with live JIRA data retrieval.

Usage:
    python cli.py "JDBC connections exhausted during peak load"
    python cli.py --jira-key WMIO-12345 "JDBC pool exhausted"
    python cli.py --jira-key WMIO-12345 --sync-description "Updated problem description"
    python cli.py --product "Integration Server" --version "10.5" "JDBC pool exhausted"
    python cli.py --json "SSL handshake failure on API Gateway"
    python cli.py --file problem.txt
    echo "error description" | python cli.py -
    python cli.py --build-index                   # Embed all Jira defects into vector index
    python cli.py --build-index --index-projects WMIO,BOC  # Limit to specific projects
    python cli.py --feedback <session_id> "Corrected RCA text"  # Submit RCA correction
    python cli.py --feedback-stats                              # Show feedback loop statistics
"""
import argparse
import json
import logging
import os
import sys

# Windows console: force UTF-8 output so Unicode characters (arrows, etc.) don't crash
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass  # reconfigure not available on this Python build

# Load .env file before anything else so env vars are available to all modules.
# override=True ensures .env values always take effect even when the shell
# already has stale or empty versions of JIRA_* variables set.
_env_path = os.path.join(os.path.dirname(__file__), ".env")
try:
    from dotenv import load_dotenv
    load_dotenv(_env_path, override=True)
except ImportError:
    pass  # python-dotenv not installed -- env vars must be set in the shell

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from bobfix import WMSupportAI
from config.settings import AppConfig, JiraConfig
from config.logging_config import setup_logging


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ibm-webmethods-jira-support-intelligence",
        description=(
            "IBM webMethods Support Intelligence — JIRA-First Engineering "
            "Intelligence Agent for IBM webMethods. Always retrieves live JIRA data before analysis."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
    Examples:
      python cli.py "JDBC pool exhausted during peak load"
      python cli.py --jira-key WMIO-12345 "JDBC pool exhausted"
      python cli.py --jira-key WMIO-12345 --sync-description "Updated problem description"
      python cli.py --product "Integration Server" --version "10.5" "JDBC pool exhausted"
      python cli.py --json "SSL handshake failure on API Gateway"
      python cli.py --context "Stack: java.sql.SQLException at pool..." "DB connections failing"
      python cli.py --file problem.txt
      python cli.py --build-index
      python cli.py --build-index --index-projects WMIO,BOC
    """,
    )
    p.add_argument(
        "description",
        nargs="?",
        help="Problem description. Use '-' to read from stdin.",
    )
    p.add_argument(
        "--product", "-p",
        help="Hint: product name (e.g. 'Integration Server', 'API Gateway')",
    )
    p.add_argument(
        "--version", "-v",
        help="Hint: product version (e.g. '10.5', '10.15 Fix 12')",
    )
    p.add_argument(
        "--context", "-c",
        help="Additional context: error messages, stack traces, log snippets",
    )
    p.add_argument(
        "--file", "-f",
        help="Read problem description from a text file",
    )
    p.add_argument(
        "--jira-key", "-k",
        dest="jira_key",
        help="JIRA issue key to fetch live data for (e.g. WMIO-12345). "
             "Auto-detected from description if not supplied.",
    )
    p.add_argument(
        "--sync-description",
        action="store_true",
        dest="sync_description",
        help="Write the customer problem description back to the JIRA ticket (requires write PAT).",
    )
    p.add_argument(
        "--json", "-j",
        action="store_true",
        help="Output full report as JSON instead of formatted text",
    )
    p.add_argument(
        "--log-level",
        default="WARNING",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging verbosity (default: WARNING)",
    )

    # ------------------------------------------------------------------
    # Semantic index management
    # ------------------------------------------------------------------
    p.add_argument(
        "--build-index",
        action="store_true",
        dest="build_index",
        help=(
            "Build (or refresh) the semantic vector index by fetching Jira defects "
            "and embedding them. Requires valid Jira credentials in .env. "
            "Run this once after setup, then periodically to pick up new defects."
        ),
    )
    p.add_argument(
        "--index-projects",
        dest="index_projects",
        default=None,
        help=(
            "Comma-separated list of Jira project keys to index "
            "(default: all projects in JIRA_PROJECTS setting). "
            "Example: --index-projects WMIO,BOC,CAT"
        ),
    )
    p.add_argument(
        "--index-max-results",
        dest="index_max_results",
        type=int,
        default=500,
        help="Maximum number of defects to fetch per project when building the index (default: 500).",
    )

    # ------------------------------------------------------------------
    # Feedback loop
    # ------------------------------------------------------------------
    p.add_argument(
        "--feedback",
        dest="feedback",
        nargs=2,
        metavar=("SESSION_ID", "CORRECTED_RCA"),
        help=(
            "Submit an engineer correction for an RCA draft produced by a previous analysis run. "
            "SESSION_ID is printed at the bottom of every report. "
            "CORRECTED_RCA is the engineer's corrected root cause text (quote it). "
            "Example: python cli.py --feedback abc123def456 \"Root cause is a connection leak.\""
        ),
    )
    p.add_argument(
        "--feedback-stats",
        action="store_true",
        dest="feedback_stats",
        help="Display feedback loop statistics: total corrections, substantive count, product breakdown.",
    )
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Configure logging first so all subsequent messages honour the flag.
    # setup_logging() is the single call site — modules must not call basicConfig.
    setup_logging(level=args.log_level)
    config = AppConfig()
    config.log_level = args.log_level

    # ------------------------------------------------------------------
    # --feedback path: record an engineer RCA correction
    # ------------------------------------------------------------------
    if args.feedback:
        return _run_feedback(args)

    # ------------------------------------------------------------------
    # --feedback-stats path: display correction statistics
    # ------------------------------------------------------------------
    if args.feedback_stats:
        return _run_feedback_stats()

    # ------------------------------------------------------------------
    # --build-index path: fetch Jira defects and embed them
    # ------------------------------------------------------------------
    if args.build_index:
        return _run_build_index(args, config)

    # ------------------------------------------------------------------
    # Normal analysis path
    # ------------------------------------------------------------------

    # Resolve description from arg / file / stdin
    description = None
    if args.file:
        try:
            with open(args.file, encoding="utf-8") as f:
                description = f.read().strip()
        except OSError as e:
            print(f"ERROR: Cannot read file '{args.file}': {e}", file=sys.stderr)
            return 1
    elif args.description == "-" or (args.description is None and not sys.stdin.isatty()):
        description = sys.stdin.read().strip()
    elif args.description:
        description = args.description

    if not description:
        parser.print_help()
        return 1

    # Run JIRA-First analysis
    agent = WMSupportAI(config)
    try:
        report = agent.analyze(
            description=description,
            product=args.product,
            version=args.version,
            extra_context=args.context,
            jira_key=args.jira_key,
            sync_description=args.sync_description,
        )
    except Exception as exc:
        print(f"ERROR: Analysis failed: {exc}", file=sys.stderr)
        if args.log_level == "DEBUG":
            import traceback
            traceback.print_exc()
        return 1

    # Output
    if args.json:
        print(json.dumps(report.to_dict(), indent=2, default=str))
    else:
        print(report.format_report())

    return 0


def _run_feedback(args) -> int:
    """
    Record an engineer correction for a previous analysis session.

    Usage:
        python cli.py --feedback <session_id> "<corrected_rca>"
    """
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
    from modules.feedback_store import FeedbackStore

    session_id, corrected_rca = args.feedback
    store = FeedbackStore()

    # The session lives in memory per-process, so for cross-process corrections
    # we reconstruct a minimal session from the provided ID.
    # If the session doesn't exist yet, seed it so the correction is stored.
    session = store.get_session(session_id)
    if not session:
        # Cross-process: create a shell session with the provided ID so the
        # store can persist the correction keyed to it.
        from modules.feedback_store import FeedbackSession
        store._sessions[session_id] = FeedbackSession(
            session_id=session_id,
            product="",      # product context not available cross-process
            component="",
            failure_pattern="",
            original_rca="",
        )

    ok = store.record_correction(session_id, corrected_rca)
    if ok:
        stats = store.stats()
        print(f"\nCorrection recorded for session {session_id}.")
        print(f"Total corrections in store : {stats['total']}")
        print(f"Substantive corrections    : {stats['substantive']}")
        print(
            "\nThis correction will be surfaced as a few-shot example in future "
            "watsonx reasoning prompts for the same product."
        )
        return 0
    else:
        print(
            f"ERROR: Could not record correction for session '{session_id}'.\n"
            "Check the session ID (it appears at the bottom of every report).",
            file=sys.stderr,
        )
        return 1


def _run_feedback_stats() -> int:
    """Display feedback loop statistics."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
    from modules.feedback_store import FeedbackStore

    store = FeedbackStore()
    stats = store.stats()

    if stats["total"] == 0:
        print("No corrections recorded yet.")
        print(
            "Run an analysis, review the RCA in the report, then submit a correction with:\n"
            "  python cli.py --feedback <session_id> \"<corrected_rca>\""
        )
        return 0

    print("\nFEEDBACK LOOP STATISTICS")
    print("=" * 50)
    print(f"Total corrections     : {stats['total']}")
    print(f"Substantive (≥20 char): {stats['substantive']}")
    print(f"Last correction       : {stats['last_correction']}")
    print("\nBy product:")
    for product, count in sorted(stats["by_product"].items()):
        print(f"  {product:<35} {count}")
    print()
    return 0


def _run_build_index(args, config: AppConfig) -> int:
    """
    Fetch Jira defects and embed them into the semantic vector index.

    Steps
    -----
    1. Check Jira credentials are configured.
    2. Initialise SemanticSearchModule — bail if dependencies missing.
    3. For each configured project, run a broad JQL query to fetch recent defects.
    4. Call semantic.index_defects() to embed and upsert them.
    5. Print a summary.
    """
    from modules.jira_connector import JiraConnector
    from modules.semantic_search import SemanticSearchModule

    # Validate Jira credentials
    jira_config = config.jira
    if not jira_config.is_configured:
        print(
            "ERROR: Jira credentials are not configured.\n"
            "Set JIRA_PAT (for SAML SSO) or JIRA_USER_EMAIL + JIRA_API_TOKEN in .env.\n"
            "See SETUP.md for instructions.",
            file=sys.stderr,
        )
        return 1

    # Validate semantic dependencies
    semantic = SemanticSearchModule()
    if not semantic.is_available():
        print(
            "ERROR: Semantic search dependencies are not installed.\n"
            "Run: pip install chromadb sentence-transformers",
            file=sys.stderr,
        )
        return 1

    # Determine which projects to index
    projects = (
        [p.strip() for p in args.index_projects.split(",") if p.strip()]
        if args.index_projects
        else jira_config.projects
    )
    max_per_project = args.index_max_results

    print(f"Building semantic index …")
    print(f"  Projects     : {', '.join(projects)}")
    print(f"  Max per proj : {max_per_project}")
    print(f"  Index path   : {semantic._index_dir}")
    print(f"  Existing docs: {semantic.document_count()}")
    print()

    connector = JiraConnector(jira_config)
    total_indexed = 0
    total_fetched = 0

    for project in projects:
        jql = (
            f'project = "{project}" AND issuetype = Bug '
            f'ORDER BY updated DESC'
        )
        print(f"  Fetching {project} …", end=" ", flush=True)
        try:
            # Use the internal _execute_jql helper via a temporary override of max_results
            original_max = connector.config.max_results
            connector.config.max_results = max_per_project
            raw_issues = connector._execute_jql(jql)
            connector.config.max_results = original_max

            defects = [connector._parse_defect(r) for r in raw_issues]
            total_fetched += len(defects)
            print(f"fetched {len(defects)} defects.", end=" ")

            newly_indexed = semantic.index_defects(defects)
            total_indexed += newly_indexed
            print(f"Indexed {newly_indexed} new.")
        except Exception as exc:
            print(f"FAILED — {exc}")
            if args.log_level == "DEBUG":
                import traceback
                traceback.print_exc()

    print()
    print(f"Done.")
    print(f"  Defects fetched : {total_fetched}")
    print(f"  Newly indexed   : {total_indexed}")
    print(f"  Total in index  : {semantic.document_count()}")
    print()
    print("The semantic index is ready. Future analyses will use vector similarity search.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
