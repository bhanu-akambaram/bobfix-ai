# webMethods Support Intelligence — Installation & Setup Guide

**IBM webMethods Support Intelligence — Engineering Intelligence Agent**

---

## Prerequisites

| Requirement | Minimum Version | Notes |
|---|---|---|
| Python | 3.9+ | Python 3.11 recommended |
| pip | 21+ | Bundled with Python 3.9+ |
| Internet access | — | Required for live Jira search and watsonx AI |
| Jira API token | — | Atlassian Cloud account with project access |
| IBM watsonx credentials | — | Optional — heuristic mode works without it |

---

## 1. Clone / Download the Project

```bash
git clone <repository-url>
cd ibm-webmethods-jira-support-intelligence
```

Or, if you already have the folder, `cd` into it:

```bash
cd path/to/ibm-webmethods-jira-support-intelligence
```

---

## 2. Create a Virtual Environment (Recommended)

Using a virtual environment keeps dependencies isolated from your system Python.

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> If you see an execution-policy error on Windows, run:
> `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` once, then retry.

---

## 3. Install Python Dependencies

```bash
pip install -r requirements.txt
```

This installs:

| Package | Purpose |
|---|---|
| `requests>=2.31.0` | Jira REST API calls |
| `python-dotenv>=1.0.0` | Loads `.env` credentials at runtime |
| `ibm-watsonx-ai>=0.2.6` | IBM watsonx AI SDK *(optional — AI reasoning)* |
| `chromadb>=0.4.22` | Vector store for semantic search *(optional)* |
| `sentence-transformers>=2.6.0` | Embedding model for semantic search *(optional)* |
| `pytest>=7.0.0` | Test runner *(dev only)* |

> **Offline mode:** If `ibm-watsonx-ai` fails to install (network restrictions, etc.),
> remove it from `requirements.txt`. webMethods Support Intelligence will fall back to heuristic reasoning
> automatically — all modules except watsonx AI still operate fully.
>
> **Semantic search:** `chromadb` and `sentence-transformers` are also optional. Remove them
> from `requirements.txt` if not needed. The system falls back to JQL-only search automatically.

---

## 4. Configure Credentials

### 4a. Copy the environment template

```bash
# macOS / Linux
cp .env.example .env

# Windows (PowerShell)
Copy-Item .env.example .env
```

### 4b. Edit `.env` with your credentials

Open `.env` in any text editor. Two Jira authentication modes are supported — **use only one**:

---

#### Mode A — Personal Access Token (PAT) · *Recommended for IBM SAML SSO orgs*

IBM's Atlassian Cloud enforces SAML SSO for browser logins. The REST API accepts a
**Personal Access Token (PAT)** issued inside an authenticated browser session.

**Steps to generate your PAT:**
1. Open [https://ibm-middleware.atlassian.net](https://ibm-middleware.atlassian.net) in your browser
2. Log in using **"Log in with SAML"** (IBM w3 credentials)
3. Click your **profile avatar** (top-right) → **Manage account**
4. Go to the **Security** tab
5. Under **"API tokens"** click **"Create API token"**
6. Enter label: `webMethods Support Intelligence` → click **Create**
7. **Copy the token value immediately** (shown only once)
8. Paste it into `.env`:

```dotenv
JIRA_PAT=<your-token-here>

# Leave these blank when using PAT mode:
JIRA_USER_EMAIL=
JIRA_API_TOKEN=
```

---

#### Mode B — Basic Auth · *Non-SSO / API token only*

Only use this if your Atlassian org does **not** enforce SAML SSO.

```dotenv
JIRA_PAT=

JIRA_USER_EMAIL=your.email@ibm.com
JIRA_API_TOKEN=<your-api-token-here>
```

---

#### Jira General Settings

```dotenv
JIRA_BASE_URL=https://ibm-middleware.atlassian.net
JIRA_MAX_RESULTS=20

# Comma-separated list of Jira project keys to search
JIRA_PROJECTS=BOC,BOCII,BICI,IWHI,WB,CAT,CATI,OTN,MWS,YAI,YAIC,NUM,PIE,PIEI,CCE,RGHSUM,SUM,SBP
```

---

#### watsonx AI Configuration (Optional)

Enables AI-powered pattern correlation, RCA generation, and confidence scoring.
Without these, webMethods Support Intelligence uses heuristic reasoning — still fully functional.

```dotenv
WATSONX_API_KEY=<your-api-key>
WATSONX_PROJECT_ID=<your-project-id>
WATSONX_URL=https://us-south.ml.cloud.ibm.com
WATSONX_MODEL_ID=ibm/granite-13b-instruct-v2
WATSONX_MAX_TOKENS=1024
WATSONX_TEMPERATURE=0.1
```

> To get watsonx credentials: log into [IBM Cloud](https://cloud.ibm.com),
> open your **watsonx.ai** instance, and copy the API key and Project ID
> from the project settings page.

---

#### Application Tuning (Optional)

```dotenv
LOG_LEVEL=INFO                          # DEBUG | INFO | WARNING | ERROR
SIMILARITY_THRESHOLD=0.6                # 0.0–1.0 — lower = more results
MAX_DEFECTS_TO_ANALYZE=10               # Historical defects analysed per query
ESCALATION_CONFIDENCE_THRESHOLD=0.7    # Below this → escalation recommended
SEMANTIC_INDEX_PATH=./semantic_index    # Override default vector index location
```

---

## 5. Verify Installation

Run the built-in test suite (fully offline — Jira and watsonx are mocked):

```bash
# Full suite (recommended) — 254 tests
python -m pytest tests/ -v

# Functional tests only
python -m pytest tests/test_bobfix.py -v

# Search accuracy verification only
python -m pytest tests/test_search_accuracy.py -v
```

All 254 tests should pass. No credentials are required.

### What the tests cover

| File | Coverage | Tests |
|---|---|---|
| `test_bobfix.py` | All 10 modules, full pipeline, JIRA-First flow, semantic search, feedback loop | 186 |
| `test_search_accuracy.py` | Layer-by-layer search accuracy: extraction, JQL builder, relevance scoring, semantic retrieval, merge logic, end-to-end | 68 |

---

## 6. Run Your First Analysis

```bash
# Minimal — problem description only
python cli.py "Integration Server JDBC connections exhausted during peak load"

# With product and version hints
python cli.py --product "Integration Server" --version "10.5" "JDBC pool exhausted"

# With a specific Jira ticket key (JIRA-First: fetches full live ticket data)
python cli.py --jira-key WMIO-12345 "JDBC pool exhausted"

# Sync customer description back to Jira (requires write PAT)
python cli.py --jira-key WMIO-12345 --sync-description "Updated problem description"

# With extra context (stack trace, error messages)
python cli.py --context "[JDBC.0001] Connection unavailable in pool" "DB connections failing"

# JSON output (for programmatic use / downstream tooling)
python cli.py --json "SSL handshake failure on API Gateway"

# Read problem description from a file
python cli.py --file problem.txt

# Read problem description from stdin
echo "JDBC pool exhausted" | python cli.py -
```

---

## 7. Build the Semantic Vector Index (Optional)

The semantic index enables vector similarity search beyond keyword JQL matching.
It uses `sentence-transformers/all-MiniLM-L6-v2` (22 MB, downloaded once to
`~/.cache/huggingface`, then fully offline).

```bash
# Build index from all configured Jira projects (see JIRA_PROJECTS in .env)
python cli.py --build-index

# Limit to specific projects
python cli.py --build-index --index-projects WMIO,BOC,CAT

# Limit number of defects fetched per project (default: 500)
python cli.py --build-index --index-max-results 200
```

The index is stored in `./semantic_index/` (SQLite-backed ChromaDB). Re-run
`--build-index` periodically to pick up new defects. Already-indexed tickets
are skipped automatically (upsert behaviour).

> **Fallback:** If `chromadb` or `sentence-transformers` are not installed, the
> system falls back to JQL-only search automatically — no configuration change needed.

---

## 8. Feedback Loop (Continuous Improvement)

Every report includes a **session ID** printed at the bottom. Use it to submit
engineer corrections to the AI-generated RCA draft after reviewing the report.
Substantive corrections are stored in `.feedback/rca_feedback.jsonl` and injected
as few-shot examples into future watsonx reasoning prompts for the same product.

```bash
# Submit a correction (quote the corrected RCA)
python cli.py --feedback abc123def456 "Root cause is a connection leak in the JDBC pool adapter."

# View correction statistics
python cli.py --feedback-stats
```

Corrections with fewer than 20 characters of change are stored but not injected
into prompts (treated as minor edits / typo fixes).

---

## 9. Bob Agent Mode (IBM Bob Integration)

webMethods Support Intelligence ships with a dedicated **IBM Bob** mode registered in `.bob/custom_modes.yaml`.

**To activate:**
1. Open IBM Bob in your editor
2. Open the **mode picker**
3. Select **"IBM webMethods Support Intelligence"**

The mode understands the 10-module JIRA-First architecture, applies escalation rules,
and generates structured 9-section investigation reports in webMethods Support Intelligence format.

---

## 10. MCP Server Setup (Bob + Jira Integration)

The Jira MCP server allows Bob to query Jira directly during agent sessions.

### Prerequisites

- `mcp-atlassian` installed:
  ```bash
  pip install mcp-atlassian
  ```
- Bob workspace config at `.bob/mcp.json` (already included)

### Configure `.bob/mcp.json`

The file is pre-configured. Update the credentials section:

```json
{
  "mcpServers": {
    "jira-middleware": {
      "command": "mcp-atlassian",
      "args": [
        "--jira-url", "https://ibm-middleware.atlassian.net",
        "--jira-projects-filter", "BICI,BOCII,CATI,PIEI,BOC,CAT,IWHI,PIE,WB,YAI,YAIC,MWS,NUM,OTN,CCE,SUM,SBP",
        "--read-only"
      ],
      "env": {
        "JIRA_URL": "https://ibm-middleware.atlassian.net",
        "JIRA_USERNAME": "your.email@ibm.com",
        "JIRA_API_TOKEN": "<your-api-token>"
      }
    }
  }
}
```

> Replace `your.email@ibm.com` and `<your-api-token>` with your actual credentials.
> The `command` path may need to be the full path to `mcp-atlassian.exe` on Windows
> (e.g. `C:\Users\<name>\AppData\Local\Programs\Python\Python311\Scripts\mcp-atlassian.exe`).

---

## 11. Project Structure

```
ibm-webmethods-jira-support-intelligence/
├── cli.py                              # Command-line entry point
├── requirements.txt                    # Python dependencies
├── .env.example                        # Environment variable template
├── SETUP.md                            # This file
├── README.md                           # Project overview and architecture
├── .bob/
│   ├── custom_modes.yaml               # IBM Bob mode definition
│   └── mcp.json                        # Jira MCP server config
├── src/
│   ├── bobfix.py                       # Main orchestrator (WMSupportAI)
│   ├── config/
│   │   ├── settings.py                 # Centralised configuration + product/component maps
│   │   └── logging_config.py           # Logging setup
│   └── modules/
│       ├── issue_understanding.py      # Module 1 — Issue extraction
│       ├── jira_investigator.py        # Module 2 — Live JIRA + changelog analysis
│       ├── jira_connector.py           # Module 3 — 7-strategy JQL search + relevance scoring
│       ├── semantic_search.py          # Module 4 — ChromaDB vector search
│       ├── knowledge_extraction.py     # Module 5 — Knowledge mining
│       ├── watsonx_engine.py           # Module 6 — AI reasoning
│       ├── escalation_advisor.py       # Module 7 — Escalation rules + classification
│       ├── analysis_engine.py          # Module 8 — JIRA-driven analysis
│       ├── report_generator.py         # Module 9 — 9-section report builder
│       ├── productivity_assistant.py   # Module 10 — Dev artefacts + customer response email
│       └── feedback_store.py           # Feedback loop — RCA correction store
├── semantic_index/                     # ChromaDB vector index (auto-created)
├── .feedback/                          # Engineer RCA corrections (auto-created)
│   └── rca_feedback.jsonl
└── tests/
    ├── test_bobfix.py                  # Functional test suite — all 10 modules (186 tests)
    └── test_search_accuracy.py         # Search accuracy verification suite (68 tests)
```

---

## Troubleshooting

### `ModuleNotFoundError: No module named 'dotenv'`
Run `pip install python-dotenv` or confirm your virtual environment is activated.

### `Jira authentication failed` / `401 Unauthorized`
- Confirm your PAT or API token is correct and not expired.
- If your org uses SAML SSO, use **Mode A (PAT)** — Basic Auth will not work.
- Check that `JIRA_PAT` is set and `JIRA_USER_EMAIL` / `JIRA_API_TOKEN` are left blank (Mode A).

### Analysis runs in offline mode unexpectedly
- Run `python -c "from dotenv import dotenv_values; print(dotenv_values('.env'))"` from the
  project folder to verify `.env` is being loaded.
- Make sure `.env` exists (not just `.env.example`).

### `UnicodeEncodeError` on Windows terminal
The CLI auto-configures UTF-8 output on Windows. If the error persists,
set the console code page: `chcp 65001` before running.

### `ibm-watsonx-ai` install fails
This package is optional. Remove it from `requirements.txt` and re-run
`pip install -r requirements.txt`. webMethods Support Intelligence falls back to heuristic mode automatically.

### `chromadb` or `sentence-transformers` install fails
Both are optional. Remove them from `requirements.txt`. The system will use
JQL-only search — all other features remain fully functional.

### `--build-index` exits with "Semantic search dependencies not installed"
Ensure `chromadb` and `sentence-transformers` are installed:
```bash
pip install chromadb sentence-transformers
```

### Tests fail with import errors
Ensure you run pytest from the project root directory:
```bash
cd ibm-webmethods-jira-support-intelligence
python -m pytest tests/ -v
```

### `ModuleNotFoundError: No module named 'pytest'`
```bash
pip install pytest
```
Or install all dev dependencies at once: `pip install -r requirements.txt`

### Semantic index has stale data from a test run
The `semantic_index/` directory is created and populated by tests. To reset it:
```bash
# Remove and let --build-index repopulate from live Jira
rm -rf semantic_index/

# Or rebuild from live Jira
python cli.py --build-index
```

---

*IBM webMethods Support Intelligence — IBM Bob Agent Mode + watsonx*
