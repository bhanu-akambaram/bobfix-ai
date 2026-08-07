"""
webMethods Support Intelligence -- Live JIRA connectivity checker.
Run from the bobfix-ai/ directory:
    python check_jira.py
"""
import sys
import os

# Ensure stdout handles all characters on Windows console
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# Load .env before importing settings
_env_path = os.path.join(os.path.dirname(__file__), ".env")
try:
    from dotenv import load_dotenv
    loaded = load_dotenv(_env_path, override=True)
    print(f"[dotenv] .env loaded: {loaded}  (path: {_env_path})")
except ImportError:
    print("[dotenv] python-dotenv not installed -- reading from shell env only")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from config.settings import JiraConfig
import requests

cfg = JiraConfig()

# -- 1. Credential summary --------------------------------------------------
print()
print("=" * 55)
print("1. CREDENTIAL CHECK")
print("=" * 55)
print(f"  auth_mode    : {cfg.auth_mode}")
print(f"  is_configured: {cfg.is_configured}")
print(f"  base_url     : {cfg.base_url}")
print(f"  max_results  : {cfg.max_results}")
print(f"  projects     : {cfg.projects[:6]} ...")
pat_masked = (cfg.pat[:12] + "..." + cfg.pat[-6:]) if cfg.pat else "(empty)"
print(f"  PAT          : {pat_masked}")
print(f"  user_email   : {cfg.user_email!r}")
print(f"  api_token    : {'(set)' if cfg.api_token else '(empty)'}")

if not cfg.is_configured:
    print()
    print("  [FAIL] JIRA credentials NOT configured -- .env may not have loaded correctly.")
    sys.exit(1)

# -- 2. Build auth headers (mirrors JiraConnector._build_auth) --------------
headers = {"Accept": "application/json", "Content-Type": "application/json"}
auth = None
if cfg.auth_mode == "pat":
    headers["Authorization"] = f"Bearer {cfg.pat}"
    print(f"\n  Auth strategy: Bearer token (PAT mode)")
else:
    from requests.auth import HTTPBasicAuth
    auth = HTTPBasicAuth(cfg.user_email, cfg.api_token)
    print(f"\n  Auth strategy: Basic Auth (email + API token)")

# -- 3. Live JIRA ping -- /rest/api/3/myself --------------------------------
print()
print("=" * 55)
print("2. LIVE JIRA CONNECTIVITY  (/rest/api/3/myself)")
print("=" * 55)
url_myself = f"{cfg.base_url}/rest/api/3/myself"
try:
    r = requests.get(url_myself, headers=headers, auth=auth, timeout=15)
    print(f"  HTTP status  : {r.status_code}")
    if r.status_code == 200:
        me = r.json()
        print(f"  [OK] Authenticated as: {me.get('displayName')} ({me.get('emailAddress')})")
        print(f"  Account ID   : {me.get('accountId')}")
    elif r.status_code == 401:
        print("  [FAIL] HTTP 401 -- authentication failed. PAT may be expired.")
        print(f"  Response: {r.text[:300]}")
        sys.exit(1)
    elif r.status_code == 403:
        print("  [FAIL] HTTP 403 -- forbidden. Check Browse Project permissions.")
        print(f"  Response: {r.text[:300]}")
        sys.exit(1)
    else:
        print(f"  [WARN] Unexpected response: {r.text[:300]}")
except Exception as e:
    print(f"  [FAIL] Connection error: {e}")
    sys.exit(1)

# -- 4. Live JIRA search -- MWS jersey --------------------------------------
print()
print("=" * 55)
print("3. LIVE JIRA SEARCH  (MWS/IWHI/WB ~ jersey)")
print("=" * 55)
url_search = f"{cfg.base_url}/rest/api/3/search/jql"
jql = 'project in ("MWS","IWHI","WB","YAI","YAIC") AND text ~ "jersey" ORDER BY updated DESC'
params = {"jql": jql, "maxResults": 5, "fields": "summary,status,fixVersions,resolution"}
try:
    r2 = requests.get(url_search, headers=headers, auth=auth, params=params, timeout=15)
    print(f"  HTTP status  : {r2.status_code}")
    if r2.status_code == 200:
        data = r2.json()
        total = data.get("total", 0)
        issues = data.get("issues", [])
        print(f"  [OK] Search returned -- total matches: {total}")
        if issues:
            for iss in issues:
                fv = [v["name"] for v in iss["fields"].get("fixVersions", [])]
                st = iss["fields"].get("status", {}).get("name", "?")
                print(f"    > {iss['key']} [{st}] Fix:{fv or 'N/A'}")
                print(f"      {iss['fields'].get('summary','')[:80]}")
        else:
            print("    (no results for this query)")
    else:
        print(f"  [FAIL] Search error: {r2.status_code} -- {r2.text[:300]}")
except Exception as e:
    print(f"  [FAIL] Search error: {e}")

# -- 5. Broader search -- ClassNotFoundException ----------------------------
print()
print("=" * 55)
print("4. LIVE JIRA SEARCH  (MWS ~ ClassNotFoundException)")
print("=" * 55)
jql2 = 'project in ("MWS","IWHI","WB","YAI","YAIC") AND summary ~ "ClassNotFoundException" ORDER BY updated DESC'
params2 = {"jql": jql2, "maxResults": 5, "fields": "summary,status,fixVersions,resolution"}
try:
    r3 = requests.get(url_search, headers=headers, auth=auth, params=params2, timeout=15)
    print(f"  HTTP status  : {r3.status_code}")
    if r3.status_code == 200:
        data3 = r3.json()
        total3 = data3.get("total", 0)
        issues3 = data3.get("issues", [])
        print(f"  [OK] Search returned -- total matches: {total3}")
        if issues3:
            for iss in issues3:
                fv = [v["name"] for v in iss["fields"].get("fixVersions", [])]
                st = iss["fields"].get("status", {}).get("name", "?")
                print(f"    > {iss['key']} [{st}] Fix:{fv or 'N/A'}")
                print(f"      {iss['fields'].get('summary','')[:80]}")
        else:
            print("    (no results for this query)")
    else:
        print(f"  [FAIL] Search error: {r3.status_code} -- {r3.text[:300]}")
except Exception as e:
    print(f"  [FAIL] Search error: {e}")

print()
print("=" * 55)
print("Connectivity check complete.")
print("=" * 55)
