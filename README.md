# IBM webMethods Support Intelligence

**Engineering Intelligence Agent for IBM webMethods**
*Powered by IBM Bob Agent Mode and watsonx*

---

## What Is IBM webMethods Support Intelligence?

IBM webMethods Support Intelligence is an AI-powered engineering intelligence agent
that helps developers and support engineers:

- **Find existing fixes** before engaging Product Engineering
- **Identify root causes** from historical Jira defects and live ticket data
- **Reduce investigation time** by surfacing relevant knowledge automatically
- **Generate RCA drafts** ready for engineering review
- **Determine escalation need** with evidence-based confidence scoring
- **Detect stale tickets and investigation gaps** via full changelog analysis
- **Search semantically** beyond keyword matching using an embedded vector index
- **Improve over time** through an engineer feedback loop injected into watsonx prompts

This is NOT a support chatbot. It is an **engineering productivity tool** built on
IBM Bob Agent Mode and watsonx.

---

## Architecture

```
Problem Description  +  JIRA Key (optional)
           │
           ▼
┌──────────────────────────────────────────────────────────────────────┐
│              WMSupportAI Orchestrator  (src/bobfix.py)               │
└──────┬───────────────────────────────────────────────────────────────┘
       │
  ┌────▼────────────────────────────────────────────┐
  │  Module 1: Issue Understanding                  │
  │  src/modules/issue_understanding.py             │
  │  • Product / Component / Version detection      │
  │  • Error code extraction                        │
  │  • Failure pattern recognition                  │
  └────┬────────────────────────────────────────────┘
       │ ExtractedIssue
  ┌────▼────────────────────────────────────────────┐
  │  Module 2: JIRA Investigator  ← JIRA-First      │
  │  src/modules/jira_investigator.py               │
  │  • Live full JIRA fetch (changelog, comments,   │
  │    internal notes, attachments, linked issues)  │
  │  • Description sync / validation                │
  │  • History analysis: reopen cycles, stale       │
  │    detection, investigation gaps, escalation    │
  │    events, ownership changes                    │
  └────┬────────────────────────────────────────────┘
       │ JiraInvestigation
  ┌────▼────────────────────────────────────────────┐
  │  Module 3: Jira Intelligence Connector          │
  │  src/modules/jira_connector.py                  │
  │  • Multi-strategy JQL search                    │
  │  • Relevance scoring                            │
  │  • Defect metadata retrieval                    │
  └────┬────────────────────────────────────────────┘
       │ [JiraDefect]
  ┌────▼────────────────────────────────────────────┐
  │  Module 4: Semantic Search  (optional)          │
  │  src/modules/semantic_search.py                 │
  │  • ChromaDB + sentence-transformers vector index│
  │  • Offline-first: all-MiniLM-L6-v2 (22 MB)     │
  │  • Merges with JQL results (0.6 keyword +       │
  │    0.4 semantic combined score)                 │
  └────┬────────────────────────────────────────────┘
       │ merged [JiraDefect]
  ┌────▼────────────────────────────────────────────┐
  │  Module 5: Knowledge Extraction                 │
  │  src/modules/knowledge_extraction.py            │
  │  • Root cause / resolution / workaround         │
  │  • Fix version extraction                       │
  │  • watsonx deep extraction (with fallback)      │
  └────┬────────────────────────────────────────────┘
       │ [ExtractedKnowledge]
  ┌────▼────────────────────────────────────────────┐
  │  Module 6: watsonx Reasoning Engine             │
  │  src/modules/watsonx_engine.py                  │
  │  • Pattern correlation                          │
  │  • Probable RCA generation                      │
  │  • Confidence scoring                           │
  │  • Feedback loop few-shot injection             │
  └────┬────────────────────────────────────────────┘
       │ ReasoningOutput
  ┌────▼────────────────────────────────────────────┐
  │  Module 7: Escalation Advisor                   │
  │  src/modules/escalation_advisor.py              │
  │  • Rule-based escalation decision               │
  │  • Issue classification                         │
  └────┬────────────────────────────────────────────┘
       │ EscalationDecision
  ┌────▼────────────────────────────────────────────┐
  │  Module 8: Analysis Engine  ← JIRA-First        │
  │  src/modules/analysis_engine.py                 │
  │  • Customer / Technical / Quality impact        │
  │  • Root cause analysis (confirmed + suspected)  │
  │  • Workaround discovery from JIRA comments      │
  │  • Tiered recommendation engine                 │
  │  • Information gap detection                    │
  │  • Confidence scoring (4-dimensional)           │
  └────┬────────────────────────────────────────────┘
       │ AnalysisResult
  ┌────▼────────────────────────────────────────────┐
  │  Module 9: Report Generator                     │
  │  src/modules/report_generator.py                │
  │  • Mandatory 9-section investigation report     │
  │  • Fully evidence-driven from JIRA data         │
  └────┬────────────────────────────────────────────┘
       │
  ┌────▼────────────────────────────────────────────┐
  │  Module 10: Developer Productivity              │
  │  src/modules/productivity_assistant.py          │
  │  • Investigation summary                        │
  │  • RCA draft                                    │
  │  • Regression test suggestions                  │
  │  • Validation checklist                         │
  └────┬────────────────────────────────────────────┘
       │
  ┌────▼────────────────────────────────────────────┐
  │  Feedback Store  (continuous improvement)       │
  │  src/modules/feedback_store.py                  │
  │  • Captures engineer RCA corrections            │
  │  • Injects few-shot examples into watsonx       │
  │  • Stored in .feedback/rca_feedback.jsonl       │
  └─────────────────────────────────────────────────┘
               │
      WMSupportReport (9-section structured report)
```

---

## Quick Start

### 1. Install Dependencies

```bash
cd ibm-webmethods-jira-support-intelligence
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your Jira API token and watsonx credentials
```

**Minimum required** (for live Jira search):
```
JIRA_USER_EMAIL=your.email@ibm.com
JIRA_API_TOKEN=your_jira_api_token
```

**Optional** (enables watsonx AI reasoning):
```
WATSONX_API_KEY=your_api_key
WATSONX_PROJECT_ID=your_project_id
```

> webMethods Support Intelligence runs in **offline mode** without credentials — all modules
> except live Jira search work via heuristic reasoning.

### 3. Run Analysis

```bash
# Basic usage
python cli.py "Integration Server JDBC connections exhausted during peak load"

# With product and version hints
python cli.py --product "Integration Server" --version "10.5" "JDBC pool exhausted"

# With a specific Jira ticket key (JIRA-First mode — fetches full live data)
python cli.py --jira-key WMIO-12345 "JDBC pool exhausted"

# Sync customer description back to Jira ticket (requires write PAT)
python cli.py --jira-key WMIO-12345 --sync-description "Updated problem description"

# With additional context (stack trace, error messages)
python cli.py --context "[JDBC.0001] Connection unavailable in pool" "DB connections failing"

# JSON output (for integration)
python cli.py --json "SSL handshake failure on API Gateway"

# Read from file
python cli.py --file problem.txt

# Read from stdin
echo "JDBC pool exhausted" | python cli.py -
```

### 4. Build the Semantic Index (Optional)

Enables vector similarity search beyond keyword JQL. Run once after setup, then periodically.

```bash
# Build index from all configured Jira projects
python cli.py --build-index

# Limit to specific projects
python cli.py --build-index --index-projects WMIO,BOC,CAT

# Control how many defects are fetched per project (default: 500)
python cli.py --build-index --index-max-results 200
```

### 5. Submit RCA Corrections (Feedback Loop)

Every report includes a session ID. Use it to submit engineer corrections that improve
future watsonx reasoning prompts.

```bash
# Submit a correction
python cli.py --feedback abc123def456 "Root cause is a connection leak in the JDBC pool adapter."

# View feedback statistics
python cli.py --feedback-stats
```

---

## Bob Agent Mode

A dedicated **IBM webMethods Support Intelligence** Bob mode is registered in
`.bob/custom_modes.yaml` (slug: `ibm-webmethods-support-intelligence`).

Switch to it in the mode picker to activate the full engineering intelligence persona. The mode:
- Understands the 10-module JIRA-First architecture
- Knows the webMethods Jira source (`https://ibm-middleware.atlassian.net`)
- Generates structured reports in the mandatory 9-section format
- Applies escalation rules with justification
- Produces confidence scores with evidence explanation

---

## Supported Products

| Product | Jira Project | Key Components |
|---|---|---|
| Integration Server | WMIO, WME | JDBC Layer, JMS, HTTP Transport, Flow Engine, Adapters |
| API Gateway | AGW | Policy Enforcement, OAuth, Rate Limiting |
| Universal Messaging | UM | Channels, Queues, Clustering |
| Managed File Transfer | MFTM | SFTP, FTPS, Transfer Engine |
| Trading Networks | TN | BizDoc, Partner Routing, EDI/AS2 |
| My webMethods Server | MWS | Task Engine, Process Engine |
| Microservices Runtime | WMIO | Container, Kubernetes, Spring Boot |

---

## Running Tests

```bash
# Using pytest (recommended)
python -m pytest tests/ -v

# Using unittest
python -m unittest tests/test_bobfix.py -v
```

Tests run entirely offline — Jira and watsonx are mocked.

---

## Project Structure

```
ibm-webmethods-jira-support-intelligence/
├── cli.py                              # Command-line entry point
├── requirements.txt                    # Python dependencies
├── .env.example                        # Environment variable template
├── .bob/                               # Bob workspace config
│   ├── custom_modes.yaml               # IBM Bob mode definition
│   └── mcp.json                        # Jira MCP server config
├── src/
│   ├── bobfix.py                       # Main orchestrator (WMSupportAI)
│   ├── config/
│   │   ├── settings.py                 # Centralised configuration
│   │   └── logging_config.py           # Logging setup
│   └── modules/
│       ├── issue_understanding.py      # Module 1 — Issue extraction
│       ├── jira_investigator.py        # Module 2 — Live JIRA + changelog analysis
│       ├── jira_connector.py           # Module 3 — JQL search + defect retrieval
│       ├── semantic_search.py          # Module 4 — ChromaDB vector search
│       ├── knowledge_extraction.py     # Module 5 — Knowledge mining
│       ├── watsonx_engine.py           # Module 6 — AI reasoning
│       ├── escalation_advisor.py       # Module 7 — Escalation rules
│       ├── analysis_engine.py          # Module 8 — JIRA-driven analysis
│       ├── report_generator.py         # Module 9 — 9-section report builder
│       ├── productivity_assistant.py   # Module 10 — Dev artefacts
│       └── feedback_store.py           # Feedback loop — RCA correction store
├── semantic_index/                     # ChromaDB vector index (auto-created)
├── .feedback/                          # Engineer RCA corrections (auto-created)
│   └── rca_feedback.jsonl
└── tests/
    └── test_bobfix.py                  # Full test suite (offline)
```

---

## Report Format — Mandatory 9-Section Standard

Every investigation produces the **mandatory 9-section report**. Section order,
titles, and numbering are immutable. Sections are populated with "Not Available"
when data cannot be retrieved.

```
======================================================================
IBM WEBMETHODS SUPPORT INTELLIGENCE -- INVESTIGATION REPORT
======================================================================

1. Problem
   Product, Component, Version, Environment, Error Codes, Failure Pattern,
   JIRA identity (key, status, priority, assignee), Problem Description.
   Description sync status (validated / synced / mismatch).

2. Findings from JIRAs
   Live JIRA data: summary, description excerpt, comments, internal notes,
   changelog/history, attachments, linked issues, fix versions, resolution.
   Historical defect search results and extracted knowledge (RCA/fix data).

3. Analysis
   Customer Impact (level, production, user, business).
   Technical Impact (components, dependencies).
   Investigation Quality (missing artefacts, quality score: Good/Partial/Poor).
   Key Findings, Recurring Pattern, Risks and Blockers, Confidence.
   Stale ticket and investigation gap warnings.

4. Root Cause
   Confirmed RCA, Suspected RCA, Confidence level, Evidence.
   Workaround, Temporary Fixes, Configuration Changes, Known Limitations.

5. Existing Reference JIRAs
   Full table of matched historical defects with status, fix versions,
   relevance scores, and JIRA URLs. Linked / parent / child issues.

6. Response for the Customer
   Customer-safe language only. No internal notes or confidential details.
   Status, Impact, Workaround, Fix Version, Next Steps.

7. Details for Engineering Team if Qualified to Report
   Full technical detail: changelog analysis, evidence, defect table,
   workaround analysis, internal JIRA notes, reproduction checklist,
   testing requirements, open questions.
   Only populated when escalation is warranted or a live JIRA key exists.

8. Suggested Actions / Recommendations
   Tiered: Immediate → Support → Engineering → Preventive.
   Information Gaps with Investigation Quality score.

9. Final Recommendation
   Escalate Yes/No, Classification, Fix Path, Top Risk,
   Confidence Score with label and basis, Overall Disposition.
```

---

## Confidence Score Levels

| Score | Level | Meaning |
|---|---|---|
| 90–100% | STRONG | Strong historical evidence and matching records |
| 70–89% | GOOD | Good evidence but some uncertainty |
| 50–69% | LIMITED | Limited evidence available |
| Below 50% | INSUFFICIENT | Insufficient evidence — escalation recommended |

---

## Escalation Rules

| Condition | Decision |
|---|---|
| Known fix + historical resolution exist | Do Not Escalate |
| Product limitation confirmed | Do Not Escalate |
| No similar defects found | Escalate |
| Defects found but no fix version | Escalate |
| Recurring pattern (3+ defects) | Escalate |

---

## Semantic Search

The system includes an optional **vector similarity search layer** built on
ChromaDB and `sentence-transformers/all-MiniLM-L6-v2` (22 MB, fully offline
after the first download). When the index is populated, every query runs both
JQL keyword search and semantic search, then merges and re-ranks results using
a combined score (60% keyword relevance + 40% semantic similarity).

Enable it by running `python cli.py --build-index` after installation.
If `chromadb` and `sentence-transformers` are not installed, the system falls
back to JQL-only search automatically.

---

## Feedback Loop

After reviewing a report, engineers can submit corrections to the AI-generated
RCA draft using `python cli.py --feedback <session_id> "<corrected_rca>"`.
Substantive corrections (≥ 20 characters changed) are stored in
`.feedback/rca_feedback.jsonl` and injected as few-shot examples into future
watsonx reasoning prompts for the same product, improving accuracy over time
without retraining.

---

*IBM webMethods Support Intelligence — IBM Bob Agent Mode + watsonx*
