# IBM webMethods Support Intelligence — webMethods Support Intelligence

**Engineering Intelligence Agent for IBM webMethods**
*Powered by IBM Bob Agent Mode and watsonx*

---

## What Is IBM webMethods Support Intelligence?

IBM webMethods Support Intelligence is an AI-powered engineering intelligence agent
that helps developers and support engineers:

- **Find existing fixes** before engaging Product Engineering
- **Identify root causes** from historical Jira defects
- **Reduce investigation time** by surfacing relevant knowledge automatically
- **Generate RCA drafts** ready for engineering review
- **Determine escalation need** with evidence-based confidence scoring

This is NOT a support chatbot. It is an **engineering productivity tool** built on
IBM Bob Agent Mode and watsonx.

---

## Architecture

```
Problem Description
       │
       ▼
┌─────────────────────────────────────────────────────────┐
│               webMethods Support Intelligence Orchestrator                    │
│                  (src/bobfix.py)                        │
└────────────┬────────────────────────────────────────────┘
             │
    ┌────────▼────────────────────────────────────┐
    │  Module 1: Issue Understanding              │
    │  src/modules/issue_understanding.py         │
    │  • Product / Component / Version detection  │
    │  • Error code extraction                    │
    │  • Failure pattern recognition              │
    └────────┬────────────────────────────────────┘
             │ ExtractedIssue
    ┌────────▼────────────────────────────────────┐
    │  Module 2: Jira Intelligence Connector      │
    │  src/modules/jira_connector.py              │
    │  • Multi-strategy JQL search                │
    │  • Relevance scoring                        │
    │  • Defect metadata retrieval                │
    └────────┬────────────────────────────────────┘
             │ [JiraDefect]
    ┌────────▼────────────────────────────────────┐
    │  Module 3: Knowledge Extraction             │
    │  src/modules/knowledge_extraction.py        │
    │  • Root cause / resolution / workaround     │
    │  • Fix version extraction                   │
    │  • watsonx deep extraction (with fallback)  │
    └────────┬────────────────────────────────────┘
             │ [ExtractedKnowledge]
    ┌────────▼────────────────────────────────────┐
    │  Module 4: watsonx Reasoning Engine         │
    │  src/modules/watsonx_engine.py              │
    │  • Pattern correlation                      │
    │  • Probable RCA generation                  │
    │  • Confidence scoring                       │
    └────────┬────────────────────────────────────┘
             │ ReasoningOutput
    ┌────────▼────────────────────────────────────┐
    │  Module 5: Escalation Advisor               │
    │  src/modules/escalation_advisor.py          │
    │  • Rule-based escalation decision           │
    │  • Issue classification                     │
    └────────┬────────────────────────────────────┘
             │ EscalationDecision
    ┌────────▼────────────────────────────────────┐
    │  Module 6: Developer Productivity           │
    │  src/modules/productivity_assistant.py      │
    │  • Investigation summary                    │
    │  • RCA draft                                │
    │  • Regression test suggestions              │
    │  • Validation checklist                     │
    └─────────────────────────────────────────────┘
             │
       webMethods Support IntelligenceReport (structured + formatted)
```

---

## Quick Start

### 1. Install Dependencies

```bash
cd bobfix-ai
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

> webMethods Support Intelligence runs in **offline mode** without credentials — all modules except live Jira search work via heuristic reasoning.

### 3. Run Analysis

```bash
# Basic usage
python cli.py "Integration Server JDBC connections exhausted during peak load"

# With product and version hints
python cli.py --product "Integration Server" --version "10.5" "JDBC pool exhausted"

# With additional context (stack trace, error messages)
python cli.py --context "[JDBC.0001] Connection unavailable in pool" "DB connections failing"

# JSON output (for integration)
python cli.py --json "SSL handshake failure on API Gateway"

# Read from file
python cli.py --file problem.txt

# Read from stdin
echo "JDBC pool exhausted" | python cli.py -
```

---

## Bob Agent Mode

A dedicated **IBM webMethods Support Intelligence — webMethods Support Intelligence** Bob mode is registered in
`.bob/custom_modes.yaml` (slug: `ibm-webmethods-support-intelligence`).

Switch to it in the mode picker to activate the full engineering intelligence persona. The mode:
- Understands the 6-module architecture
- Knows the webMethods Jira source (`https://ibm-middleware.atlassian.net`)
- Generates structured reports in the webMethods Support Intelligence format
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
# From the project root
python -m unittest bobfix-ai/tests/test_bobfix.py -v

# Or with pytest (if installed)
cd bobfix-ai && python -m pytest tests/ -v
```

Tests run entirely offline — Jira and watsonx are mocked.

---

## Project Structure

```
bobfix-ai/
├── cli.py                          # Command-line entry point
├── requirements.txt                # Python dependencies
├── .env.example                    # Environment variable template
├── .bob/                           # Bob workspace config
├── src/
│   ├── bobfix.py                   # Main orchestrator + webMethods Support IntelligenceReport
│   ├── config/
│   │   └── settings.py             # Centralised configuration
│   └── modules/
│       ├── issue_understanding.py  # Module 1 - Issue extraction
│       ├── jira_connector.py       # Module 2 - Jira search
│       ├── knowledge_extraction.py # Module 3 - Knowledge mining
│       ├── watsonx_engine.py       # Module 4 - AI reasoning
│       ├── escalation_advisor.py   # Module 5 - Escalation rules
│       └── productivity_assistant.py # Module 6 - Dev artefacts
└── tests/
    └── test_bobfix.py              # Full test suite (offline)
```

---

## Report Format — Project Standard (Mandatory)

Every investigation produces the **mandatory 9-section report**. Section order,
titles, and numbering are immutable. Sections are populated with "Not Available"
when data cannot be retrieved.

```
======================================================================
IBM WEBMETHODS SUPPORT INTELLIGENCE — INVESTIGATION REPORT
======================================================================

1. Problem
   Product, Component, Version, Environment, Error Codes, Failure Pattern,
   JIRA identity (key, status, priority, assignee), Problem Description.

2. Findings from JIRAs
   Live JIRA data: summary, description excerpt, comments, internal notes,
   changelog/history, attachments, linked issues.
   Historical defect search results and extracted knowledge (RCA/fix data).

3. Analysis
   Customer Impact (level, production, user, business).
   Technical Impact (components, dependencies).
   Investigation Quality (missing artefacts).
   Key Findings, Recurring Pattern, Risks and Blockers, Confidence.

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

*IBM webMethods Support Intelligence — IBM Bob Agent Mode + watsonx*
