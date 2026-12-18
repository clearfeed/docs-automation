#!/usr/bin/env python3
"""Collect Linear issues + linked GitHub PR details into issues.json.

Usage:
  python collect.py --since-days 7 --csv-out issues.csv     # weekly: issues in Linear releases completed in the last 7 days
  python collect.py --csv linear-export.csv [--limit 10]    # keys from a manual Linear export
  python collect.py --keys APP-12549,APP-12753

Outputs issues.json (full detail) and, with --csv-out, a CSV in the column format the
document-jiras skill expects: Key,Title,Description,Test Cases,PR Description (+ Parent, Assignee, URL).

Needs LINEAR_API_KEY (env or .env in the current folder) and a logged-in `gh`.
No third-party packages required.
"""
import argparse, csv, datetime, json, os, re, subprocess, sys, time, urllib.request

DOCS_SLUG = "clearfeed/new-docs"
SKIP_REPOS = {"new-docs"}  # doc PRs get linked to Linear issues; ignore them
PR_URL = re.compile(r"https://github\.com/([^/]+)/([^/]+)/pull/(\d+)")

QUERY = """
query($id: String!) {
  issue(id: $id) {
    identifier title description url
    parent { identifier title }
    state { name }
    assignee { name email }
    labels { nodes { name } }
    attachments { nodes { url title sourceType } }
  }
}
"""


def load_env(path=".env"):
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def gql(key, query, variables):
    req = urllib.request.Request(
        "https://api.linear.app/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.load(r)
    if body.get("errors"):
        raise RuntimeError(body["errors"][0].get("message", str(body["errors"])))
    return body["data"]


def linear(key, variables):
    return gql(key, QUERY, variables)["issue"]


RELEASES_Q = """
query($after: String) {
  releases(first: 50, after: $after, orderBy: createdAt) {
    nodes { id name completedAt pipeline { name } stage { type } }
    pageInfo { hasNextPage endCursor }
  }
}"""
RELEASE_ISSUES_Q = """
query($id: String!, $after: String) {
  release(id: $id) {
    issues(first: 100, after: $after) {
      nodes { identifier }
      pageInfo { hasNextPage endCursor }
    }
  }
}"""


CYCLES_Q = """
query($after: String) {
  cycles(first: 50, after: $after, filter: { isPrevious: { eq: true } }) {
    nodes { id number name startsAt endsAt team { key } }
    pageInfo { hasNextPage endCursor }
  }
}"""
CYCLE_ISSUES_Q = """
query($id: String!, $after: String, $status: String!) {
  cycle(id: $id) {
    issues(first: 100, after: $after, filter: { state: { name: { eq: $status } } }) {
      nodes { identifier }
      pageInfo { hasNextPage endCursor }
    }
  }
}"""


def keys_from_previous_cycle(key, teams=None, status="Released"):
    """Issues in the given status (default Released) from each team's previous cycle (Linear's isPrevious filter)."""
    cycles, after = [], None
    while True:
        d = gql(key, CYCLES_Q, {"after": after})["cycles"]
        cycles += d["nodes"]
        if not d["pageInfo"]["hasNextPage"]:
            break
        after = d["pageInfo"]["endCursor"]
    keys = []
    for c in cycles:
        if teams and c["team"]["key"] not in teams:
            continue
        print(f"cycle: {c['team']['key']} #{c['number']} {c['startsAt'][:10]} -> {c['endsAt'][:10]}", file=sys.stderr)
        after = None
        while True:
            d = gql(key, CYCLE_ISSUES_Q, {"id": c["id"], "after": after, "status": status})["cycle"]["issues"]
            keys += [n["identifier"] for n in d["nodes"]]
            if not d["pageInfo"]["hasNextPage"]:
                break
            after = d["pageInfo"]["endCursor"]
    return list(dict.fromkeys(keys))


def load_doc_prs():
    """All PRs in the docs repo (one call). Used to skip issues whose doc PR was already raised."""
    out = subprocess.run(
        ["gh", "pr", "list", "-R", DOCS_SLUG, "--state", "all", "--limit", "2000",
         "--json", "number,title,state,url,headRefName"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if out.returncode != 0:
        sys.exit(f"could not list PRs in {DOCS_SLUG} (needed to avoid duplicates): {out.stderr.strip()}")
    return json.loads(out.stdout)


def existing_doc_pr(key, doc_prs):
    """An OPEN or MERGED docs PR that mentions this issue key in its title or branch (closed-unmerged ones don't count)."""
    pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(key)}(?!\d)", re.I)
    for pr in doc_prs:
        if pr["state"] in ("OPEN", "MERGED") and (pat.search(pr["title"] or "") or pat.search(pr["headRefName"] or "")):
            return pr
    return None


def parse_dt(v):
    d = datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def keys_from_releases(key, cutoff):
    """Issue keys from Linear releases that reached a completed stage after `cutoff` (aware datetime)."""
    rels, after = [], None
    while True:
        d = gql(key, RELEASES_Q, {"after": after})["releases"]
        rels += d["nodes"]
        if not d["pageInfo"]["hasNextPage"] or len(rels) >= 200:
            break
        after = d["pageInfo"]["endCursor"]
    keys = []
    for r in rels:
        if r["stage"]["type"] != "completed" or not r["completedAt"]:
            continue
        if parse_dt(r["completedAt"]) < cutoff:
            continue
        print(f"release: {r['pipeline']['name']} / {r['name']} (completed {r['completedAt']})", file=sys.stderr)
        after = None
        while True:
            d = gql(key, RELEASE_ISSUES_Q, {"id": r["id"], "after": after})["release"]["issues"]
            keys += [n["identifier"] for n in d["nodes"]]
            if not d["pageInfo"]["hasNextPage"]:
                break
            after = d["pageInfo"]["endCursor"]
    return list(dict.fromkeys(keys))  # dedupe, keep order


TEST_HDR = re.compile(r"^#{1,6}\s*.*\b(test|testing|verification|qa)\b.*$", re.I | re.M)


def test_section(body):
    """Pull the 'Test plan / Testing' section out of a PR body, if there is one."""
    m = TEST_HDR.search(body or "")
    if not m:
        return ""
    rest = body[m.end():]
    nxt = re.search(r"^#{1,6}\s", rest, re.M)
    return (rest[: nxt.start()] if nxt else rest).strip()


def write_csv(results, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Key", "Title", "Description", "Test Cases", "PR Description", "Parent", "Assignee", "URL"])
        for r in results:
            if "error" in r or r.get("skip_reason"):
                continue
            prs = r["prs"]
            pr_desc = "\n\n".join(f"### {p['repo']}#{p['number']}: {p['title']}\n{p.get('body') or ''}" for p in prs)
            tests = "\n\n".join(t for t in (test_section(p.get("body")) for p in prs) if t)
            parent = r.get("parent")
            w.writerow([
                r["key"], r["title"], r["description"], tests, pr_desc,
                f"{parent['identifier']} {parent['title']}" if parent else "",
                (r["assignee"] or {}).get("name", ""), r["url"],
            ])


def gh_pr(url):
    out = subprocess.run(
        ["gh", "pr", "view", url, "--json",
         "number,title,body,state,mergedAt,author,baseRefName,files,url"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if out.returncode != 0:
        return {"url": url, "error": out.stderr.strip()}
    pr = json.loads(out.stdout)
    pr["files"] = [f["path"] for f in pr.get("files", [])]
    pr["author"] = (pr.get("author") or {}).get("login")
    return pr


def load_skip(path=None):
    path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "skip.json")
    if not os.path.exists(path):
        return {"keys": [], "text_patterns": []}
    return json.load(open(path, encoding="utf-8"))


def skip_reason(issue, rules):
    if issue["identifier"] in rules.get("keys", []):
        return "skip list: key listed in skip.json"
    hay = " | ".join([issue["title"] or "", (issue.get("parent") or {}).get("title", "")]
                     + [l["name"] for l in issue["labels"]["nodes"]])
    for pat in rules.get("text_patterns", []):
        if re.search(pat, hay):
            return f"skip list: matches {pat}"
    return None


def keys_from_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    col = next((c for c in rows[0] if c.strip().lower() in ("id", "identifier", "key")), None)
    if not col:
        sys.exit(f"No ID column found. Columns are: {list(rows[0])}")
    return [r[col].strip() for r in rows if r[col].strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    ap.add_argument("--keys")
    ap.add_argument("--since-days", type=int, help="use Linear releases completed in the last N days")
    ap.add_argument("--since", help="use Linear releases completed after this ISO datetime (e.g. the previous run's start)")
    ap.add_argument("--previous-cycle", action="store_true", help="use issues in status Released from each team's previous Linear cycle")
    ap.add_argument("--status", default="Released", help="with --previous-cycle: workflow status name to take (default: Released)")
    ap.add_argument("--teams", help="with --previous-cycle: only these team keys, comma separated (default: all)")
    ap.add_argument("--no-dedupe", action="store_true", help="don't skip issues that already have a docs PR")
    ap.add_argument("--csv-out", help="also write a document-jiras-format CSV here")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", default="issues.json")
    a = ap.parse_args()

    load_env()
    key = os.environ.get("LINEAR_API_KEY")
    if not key:
        sys.exit("LINEAR_API_KEY not set (put it in .env or export it).")

    if a.keys:
        keys = a.keys.split(",")
    elif a.csv:
        keys = keys_from_csv(a.csv)
    elif a.previous_cycle:
        keys = keys_from_previous_cycle(key, set(a.teams.split(",")) if a.teams else None, a.status)
        print(f"{len(keys)} '{a.status}' issues in the previous cycle", file=sys.stderr)
    elif a.since or a.since_days:
        cutoff = parse_dt(a.since) if a.since else datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=a.since_days)
        keys = keys_from_releases(key, cutoff)
        print(f"{len(keys)} issues in releases completed after {cutoff.isoformat()}", file=sys.stderr)
    else:
        sys.exit("Give --previous-cycle, --since, --since-days, --csv or --keys")
    rules = load_skip()
    doc_prs = [] if a.no_dedupe else load_doc_prs()
    if a.limit:
        keys = keys[: a.limit]

    results = []
    for i, k in enumerate(keys, 1):
        print(f"[{i}/{len(keys)}] {k}", file=sys.stderr)
        try:
            issue = linear(key, {"id": k})
        except Exception as e:
            results.append({"key": k, "error": f"linear: {e}"})
            continue
        if not issue:
            results.append({"key": k, "error": "issue not found"})
            continue

        reason = skip_reason(issue, rules)
        if not reason:
            dup = existing_doc_pr(issue["identifier"], doc_prs)
            if dup:
                reason = f"doc PR already raised: {dup['url']} ({dup['state']})"
        if reason:
            results.append({"key": issue["identifier"], "title": issue["title"], "description": "",
                            "url": issue["url"], "assignee": issue["assignee"], "parent": issue.get("parent"),
                            "labels": [l["name"] for l in issue["labels"]["nodes"]],
                            "prs": [], "skipped_prs": [], "skip_reason": reason})
            continue
        prs, skipped = [], []
        seen = set()
        for att in issue["attachments"]["nodes"]:
            m = PR_URL.search(att.get("url") or "")
            if not m or m.group(0) in seen:
                continue
            seen.add(m.group(0))
            org, repo, num = m.groups()
            if repo in SKIP_REPOS:
                skipped.append({"url": m.group(0), "reason": "docs repo"})
                continue
            pr = gh_pr(m.group(0))
            pr["repo"] = f"{org}/{repo}"
            if pr.get("state") != "MERGED":
                skipped.append({"url": m.group(0), "reason": f"state={pr.get('state', pr.get('error'))}"})
                continue
            prs.append(pr)

        results.append({
            "key": issue["identifier"],
            "title": issue["title"],
            "description": issue["description"] or "",
            "url": issue["url"],
            "assignee": issue["assignee"],
            "parent": issue.get("parent"),
            "labels": [l["name"] for l in issue["labels"]["nodes"]],
            "prs": prs,
            "skipped_prs": skipped,
        })
        time.sleep(0.2)

    json.dump(results, open(a.out, "w", encoding="utf-8"), indent=2)
    if a.csv_out:
        write_csv(results, a.csv_out)
    ok = sum(1 for r in results if "error" not in r)
    no_pr = sum(1 for r in results if "error" not in r and not r["prs"])
    print(f"Wrote {a.out}: {ok}/{len(results)} issues ok, {no_pr} with no merged PRs.", file=sys.stderr)


if __name__ == "__main__":
    main()