#!/usr/bin/env python3
"""
IBM webMethods Support Intelligence (BobFix AI) - Command Line Interface
JIRA-First: Analysis always starts with live JIRA data retrieval.

Usage:
    python cli.py "JDBC connections exhausted during peak load"
    python cli.py --jira-key WMIO-12345 "JDBC pool exhausted"
    python cli.py --jira-key WMIO-12345 --sync-description "Updated problem description"
    python cli.py --product "Integration Server" --version "10.5" "JDBC pool exhausted"
    python cli.py --json "SSL handshake failure on API Gateway"
    python cli.py --file problem.txt
    echo "error description" | python cli.py -
"""
import argparse
import json
import logging
import sys
import os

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

from bobfix import BobFixAI
from config.settings import AppConfig


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ibm-webmethods-jira-support-intelligence",
        description=(
            "IBM webMethods Support Intelligence (BobFix AI) — JIRA-First Engineering "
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
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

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

    # Configure
    config = AppConfig()
    config.log_level = args.log_level
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # Run JIRA-First analysis
    agent = BobFixAI(config)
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


if __name__ == "__main__":
    sys.exit(main())
