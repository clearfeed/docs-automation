#!/usr/bin/env python3
"""Weekly docs automation: collect Released issues from the previous Linear cycle (skipping ones with a doc PR already) -> plan (document-jiras) -> draft PRs -> dated report.

  python run_weekly.py --limit 5                 # test: plan only, 5 issues, NO PRs
  python run_weekly.py                           # plan only, Released issues from the previous Linear cycle
  python run_weekly.py --execute                 # also raise one DRAFT PR per issue that needs docs
  python run_weekly.py --skip-collect --week 2026-12-18     # rerun later stages on an existing folder

Everything for a run lands in reports/<run-date>/ :
  issues.csv / issues.json   collected Linear issues + merged source PRs
  plan.md / plan.csv         document-jiras plan (A no doc, B already documented, C needs docs, NEEDS_CONFIRMATION)
  tasks.csv                  execute-stage task list (branch, status, PR URL)   [only with --execute]
  pr_status.csv              one row per issue that needs docs, with PR status
  <run-date>.csv / .md       FINAL REPORT: every issue, link, PR raised or not (and why), PR link + description

Needs: LINEAR_API_KEY (.env or env), `gh` logged in, `claude` CLI logged in / ANTHROPIC_API_KEY.
"""
import argparse, csv, datetime, json, os, re, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DOCS_REPO = "new-docs"
# Read-only code references the AI may scan to verify what actually changed.
CODE_REPOS = ["app-server", "clearfeed-ui", "atlas", "clearfeed-ds", "integrations", "portal", "web-chat"]
DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")

PLAN_PROMPT = """\
Follow the workflow in .skills-global/document-jiras/SKILL.md (read it first) for the issue CSV at:
  {issues_csv}

Constraints for this automated run:
- This is a PLAN ONLY run. Do NOT edit any docs, do NOT create branches or PRs.
- There is no human to answer questions. Never use AskUserQuestion. Put every borderline item in the report's
  "Borderline" section with your default decision, and mark the CSV Borderline column "yes".
- If the intended behavior is genuinely ambiguous or the evidence conflicts (the skill's "blocked-pending-confirmation"),
  use Decision NEEDS_CONFIRMATION and write the exact question in Notes.
- The current directory is the docs repo. These sibling repos are available READ-ONLY as source code, use them to
  verify what each change actually does (do not rely only on PR descriptions): {repos}

Write two files:
1. {plan_md}  - the markdown report in the skill's template.
2. {plan_csv} - one row per issue with EXACT header:
   Key,Title,Decision,Group,Doc Action,Doc File,Evidence,Borderline,Notes
   Decision: A (no doc needed) | B (already documented) | C (needs documentation) | NEEDS_CONFIRMATION
   Group: the skill's sub-group (e.g. A1, A2, C1 contradiction, C2, C-minor)
   Doc Action: for C only - 'new page' | 'update section' | 'fix contradiction' | 'changelog'; else empty
   Doc File: the doc path to add/change (C) or where it is already documented (B); else empty
   Evidence: file:line evidence from docs and/or source code
   Borderline: yes/no
   Notes: reason for the decision; for NEEDS_CONFIRMATION the exact question
   Every Key in the input CSV must appear exactly once. Use proper CSV quoting.
When done, reply with only the A/B/C/NEEDS_CONFIRMATION counts.
"""


def run(cmd, **kw):
    print("+", " ".join(cmd)[:300], file=sys.stderr)
    return subprocess.run(cmd, **kw)


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def norm_decision(v):
    v = (v or "").strip().upper()
    if v.startswith("NEEDS"):
        return "NEEDS_CONFIRMATION"
    return v[:1] or "?"


def previous_run_start(current):
    """started_at of the most recent COMPLETED earlier run (has its <date>.csv report)."""
    best = None
    rdir = os.path.join(ROOT, "reports")
    for name in sorted(os.listdir(rdir)) if os.path.isdir(rdir) else []:
        if name == current or not DATE_DIR.match(name):
            continue
        meta = os.path.join(rdir, name, "run.json")
        if os.path.exists(os.path.join(rdir, name, f"{name}.csv")) and os.path.exists(meta):
            best = json.load(open(meta, encoding="utf-8")).get("started_at")
    return best


def claude_cmd(allowed, repos, extra_dirs, model):
    claude = shutil.which("claude") or sys.exit("claude CLI not found on PATH")
    cmd = [claude, "-p", "--permission-mode", "acceptEdits", "--allowedTools", allowed]  # prompt goes on stdin
    for r in repos:
        cmd += ["--add-dir", os.path.join(ROOT, r)]
    for d in extra_dirs:
        cmd += ["--add-dir", d]
    if model:
        cmd += ["--model", model]
    return cmd


def gh_pr_info(url):
    out = subprocess.run(["gh", "pr", "view", url, "--json", "title,body,files,isDraft,state"],
                         capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0:
        return {}
    return json.loads(out.stdout)


def build_report(out, run_date):
    issues = json.load(open(os.path.join(out, "issues.json"), encoding="utf-8"))
    plan = {r["Key"]: r for r in read_csv(os.path.join(out, "plan.csv"))}
    tasks = {r["Key"]: r for r in read_csv(os.path.join(out, "tasks.csv"))}
    executed = os.path.exists(os.path.join(out, "tasks.csv"))
    rows = []
    for it in issues:
        key = it["key"]
        row = {"Run Date": run_date, "Key": key, "Title": it.get("title", ""), "Linear URL": it.get("url", ""),
               "Source PRs": " ".join(p["url"] for p in it.get("prs", [])),
               "Decision": "", "Doc PR Raised": "no", "Reason Not Raised": "", "Doc PR URL": "", "Doc PR Title": "",
               "Doc PR Description": "", "Branch": "", "Files Changed": "", "Validation": "", "Open Question": ""}
        p, t = plan.get(key), tasks.get(key)
        if "error" in it:
            row["Decision"], row["Reason Not Raised"] = "ERROR", f"collect failed: {it['error']}"
        elif it.get("skip_reason"):
            row["Decision"], row["Reason Not Raised"] = "SKIPPED", it["skip_reason"]
        elif not p:
            row["Decision"], row["Reason Not Raised"] = "NOT_PLANNED", "not in plan (no merged source PRs, or plan step incomplete)"
        else:
            d = norm_decision(p.get("Decision"))
            row["Decision"] = d
            notes = (p.get("Notes") or "").strip()
            if d == "A":
                row["Reason Not Raised"] = "No documentation needed: " + notes
            elif d == "B":
                row["Reason Not Raised"] = f"Already documented in {p.get('Doc File') or '?'}: {notes}"
            elif d == "NEEDS_CONFIRMATION":
                row["Reason Not Raised"], row["Open Question"] = "Needs confirmation (see Open Question)", notes
            elif d == "C":
                if not executed:
                    row["Reason Not Raised"] = "PR step not run (plan-only run)"
                elif not t:
                    row["Reason Not Raised"] = "Execute step produced no task row for this issue"
                else:
                    row["Branch"] = t.get("Branch", "")
                    row["Files Changed"] = t.get("Files Changed", "")
                    row["Validation"] = t.get("Validation", "")
                    row["Open Question"] = t.get("Open Question", "")
                    url = (t.get("PR URL") or "").strip()
                    if url:
                        info = gh_pr_info(url)
                        row.update({"Doc PR Raised": "yes (draft)" if info.get("isDraft", True) else "yes",
                                    "Doc PR URL": url, "Doc PR Title": info.get("title", ""),
                                    "Doc PR Description": info.get("body", "")})
                        if not row["Files Changed"]:
                            row["Files Changed"] = ", ".join(f["path"] for f in info.get("files", []))
                    else:
                        st = t.get("Status", "")
                        row["Reason Not Raised"] = {
                            "PR_PENDING": "PR pending: GitHub unavailable, local branch kept",
                            "SKIPPED_NEEDS_CONFIRMATION": "Skipped: needs confirmation (see Open Question)",
                        }.get(st, f"{st or 'no status'}: PR not created")
        rows.append(row)

    cols = list(rows[0].keys()) if rows else []
    path_csv = os.path.join(out, f"{run_date}.csv")
    with open(path_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)

    # pr_status.csv: one row per issue that needed docs
    with open(os.path.join(out, "pr_status.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Run Date", "Key", "Title", "Branch", "PR URL", "PR Status", "Reason"])
        for r in rows:
            if r["Decision"] == "C":
                w.writerow([run_date, r["Key"], r["Title"], r["Branch"], r["Doc PR URL"],
                            r["Doc PR Raised"] if r["Doc PR URL"] else "NOT_RAISED", r["Reason Not Raised"]])

    counts = {}
    for r in rows:
        counts[r["Decision"]] = counts.get(r["Decision"], 0) + 1
    raised = sum(1 for r in rows if r["Doc PR URL"])
    md = [f"# Docs report {run_date}", "",
          f"{len(rows)} issues fetched · decisions: {counts} · doc PRs raised: {raised}", ""]
    for r in rows:
        md.append(f"## [{r['Key']}]({r['Linear URL']}) {r['Title']}")
        md.append(f"- Decision: **{r['Decision']}**")
        if r["Source PRs"]:
            md.append(f"- Source PRs: {r['Source PRs']}")
        if r["Doc PR URL"]:
            md.append(f"- Doc PR: {r['Doc PR URL']} ({r['Doc PR Raised']}) on `{r['Branch']}`")
            md.append(f"- Files: {r['Files Changed']}")
            if r["Validation"]:
                md.append(f"- Validation: {r['Validation']}")
        else:
            md.append(f"- PR not raised: {r['Reason Not Raised']}")
        if r["Open Question"]:
            md.append(f"- Open question: {r['Open Question']}")
        md.append("")
    open(os.path.join(out, f"{run_date}.md"), "w", encoding="utf-8").write("\n".join(md))
    return counts, raised, path_csv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since-days", type=int, help="override: releases completed in the last N days")
    ap.add_argument("--since-last-run", action="store_true", help="old behaviour: releases completed since the previous run started")
    ap.add_argument("--teams", help="only these Linear team keys for the previous-cycle window (default: all)")
    ap.add_argument("--limit", type=int, help="only process the first N issues (testing)")
    ap.add_argument("--execute", action="store_true", help="raise one DRAFT PR per issue that needs docs")
    ap.add_argument("--skip-collect", action="store_true")
    ap.add_argument("--week", help="report folder name (default: today's date, YYYY-MM-DD)")
    ap.add_argument("--refresh-repos", action="store_true", help="git pull --ff-only each local repo first (CI clones fresh)")
    ap.add_argument("--model", help="claude model for the plan/execute steps")
    a = ap.parse_args()

    run_date = a.week or datetime.date.today().isoformat()
    out = os.path.join(ROOT, "reports", run_date)
    os.makedirs(out, exist_ok=True)
    issues_csv = os.path.join(out, "issues.csv")
    plan_md, plan_csv = os.path.join(out, "plan.md"), os.path.join(out, "plan.csv")
    started = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

    if a.refresh_repos:
        for r in [DOCS_REPO] + CODE_REPOS:
            if os.path.isdir(os.path.join(ROOT, r, ".git")):
                run(["git", "-C", os.path.join(ROOT, r), "pull", "--ff-only"])

    # 1. collect: issues from Linear releases completed since the previous run
    if not a.skip_collect:
        if a.since_days:
            window = ["--since-days", str(a.since_days)]
        elif a.since_last_run:
            prev = previous_run_start(run_date)
            window = ["--since", prev] if prev else ["--since-days", "7"]
        else:  # default: Released issues of each team's previous Linear cycle
            window = ["--previous-cycle"] + (["--teams", a.teams] if a.teams else [])
        print(f"collect window: {' '.join(window)}", file=sys.stderr)
        cmd = [sys.executable, os.path.join(ROOT, "collect.py"), *window,
               "--out", os.path.join(out, "issues.json"), "--csv-out", issues_csv]
        if a.limit:
            cmd += ["--limit", str(a.limit)]
        if run(cmd, cwd=ROOT).returncode != 0:
            sys.exit("collect step failed")
        json.dump({"started_at": started, "window": window}, open(os.path.join(out, "run.json"), "w"))
    if not os.path.exists(issues_csv):
        sys.exit(f"{issues_csv} missing")
    if len(read_csv(issues_csv)) == 0:
        print("No issues to document this run.")
        plan_rows = []
    else:
        # 2. plan (headless Claude from the docs repo; other repos read-only)
        repos = [r for r in CODE_REPOS if os.path.isdir(os.path.join(ROOT, r))]
        prompt = PLAN_PROMPT.format(issues_csv=issues_csv, plan_md=plan_md, plan_csv=plan_csv,
                                    repos=", ".join(os.path.join(ROOT, r) for r in repos))
        cmd = claude_cmd("Read,Grep,Glob,Write,Agent,Bash(python:*),Bash(python3:*)", repos,
                         [os.path.join(ROOT, "reports")], a.model)
        res = run(cmd, cwd=os.path.join(ROOT, DOCS_REPO), input=prompt, capture_output=True, text=True, encoding="utf-8")
        print(res.stdout)
        if res.returncode != 0 or not os.path.exists(plan_csv):
            print(res.stderr, file=sys.stderr)
            sys.exit("plan step failed or plan.csv not written")
        plan_rows = read_csv(plan_csv)

        # 3. execute: one draft PR per issue that needs docs
        need_docs = [r for r in plan_rows if norm_decision(r.get("Decision")) == "C"]
        if a.execute and need_docs:
            prompt = open(os.path.join(ROOT, "prompts", "execute.md"), encoding="utf-8").read().replace("{run_dir}", out)
            cmd = claude_cmd("Read,Grep,Glob,Write,Edit,Agent,Bash(git:*),Bash(gh:*),Bash(python:*),Bash(python3:*),"
                             "Bash(npm:*),Bash(npx:*),Bash(mkdir:*),Bash(ls:*)", repos, [os.path.join(ROOT, "reports")], a.model)
            res = run(cmd, cwd=os.path.join(ROOT, DOCS_REPO), input=prompt, capture_output=True, text=True,
                      encoding="utf-8", timeout=3 * 3600)
            print(res.stdout)
            if res.returncode != 0:
                print(res.stderr, file=sys.stderr)
                print("WARNING: execute step exited non-zero; report will show what tasks.csv recorded.", file=sys.stderr)
        elif a.execute:
            print("Execute: no issues need docs this run.")

    # 4. final report
    counts, raised, path = build_report(out, run_date)
    print(f"\nRun {run_date}: {counts} · doc PRs raised: {raised}\nReport: {path}")


if __name__ == "__main__":
    main()
