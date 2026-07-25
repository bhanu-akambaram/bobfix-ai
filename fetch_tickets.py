"""Fetch and display key JIRA tickets for MWS jersey/ClassNotFoundException analysis."""
import sys, io, os
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, "src")

from dotenv import load_dotenv
load_dotenv(".env", override=True)
import requests
from requests.auth import HTTPBasicAuth

base  = "https://ibm-middleware.atlassian.net"
auth  = HTTPBasicAuth(os.environ["JIRA_USER_EMAIL"], os.environ["JIRA_API_TOKEN"])
hdrs  = {"Accept": "application/json"}
FIELDS = "summary,status,resolution,fixVersions,description,comment,labels,components,priority,versions"

KEYS = ["MWS-39680", "MWS-28336", "MWS-37671", "MWS-39264"]


def extract_text(node):
    if not node: return ""
    if isinstance(node, str): return node
    if node.get("type") == "text": return node.get("text", "")
    return " ".join(extract_text(c) for c in node.get("content", []) if c)


for key in KEYS:
    r = requests.get(
        f"{base}/rest/api/3/issue/{key}", auth=auth, headers=hdrs,
        params={"fields": FIELDS}, timeout=15
    )
    if r.status_code != 200:
        print(f"[SKIP] {key} -- HTTP {r.status_code}")
        continue

    d      = r.json()["fields"]
    fv     = [v["name"] for v in d.get("fixVersions", [])]
    av     = [v["name"] for v in d.get("versions", [])]
    res    = (d.get("resolution") or {}).get("name", "None")
    status = d.get("status", {}).get("name", "?")
    pri    = d.get("priority", {}).get("name", "?")
    labels = d.get("labels", [])
    comps  = [c["name"] for c in d.get("components", [])]
    cmts   = d.get("comment", {}).get("comments", [])
    summ   = d.get("summary", "")
    desc   = extract_text(d.get("description"))

    print()
    print("=" * 70)
    print(f"  {key}  |  {status}  |  Res: {res}  |  Pri: {pri}")
    print(f"  Summary        : {summ}")
    print(f"  Fix Versions   : {fv}")
    print(f"  Affect Versions: {av}")
    print(f"  Labels         : {labels}")
    print(f"  Components     : {comps}")
    print(f"  Description (excerpt):")
    for line in desc[:700].split(" ")[:80]:
        pass  # just use slice below
    for ln in (desc[:700]).splitlines()[:10]:
        print(f"    {ln}")
    if len(desc) > 700:
        print(f"    ... [{len(desc)} chars total]")

    if cmts:
        print(f"  Comments ({len(cmts)} total) -- last 3:")
        for c in cmts[-3:]:
            author = (c.get("author") or {}).get("displayName", "?")
            ts     = c.get("created", "")[:10]
            body   = extract_text(c.get("body"))
            print(f"    [{ts}] {author}:")
            print(f"      {body[:300]}")
    print("=" * 70)
