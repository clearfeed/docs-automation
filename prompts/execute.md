# Stage 3: execute the approved documentation plan (raise one PR per Jira)

Inputs: the run folder {run_dir} containing plan.csv (decisions) and issues.csv (Jira/PR details).
Only issues with Decision = C are in scope. Skip any Jira listed in skip.yml.
Source repos for verification are siblings of the docs repo: app-server, clearfeed-ui, atlas, clearfeed-ds, integrations, portal, web-chat.

1. Save a persistent task list locally at {run_dir}/tasks.csv, recording each Jira, documentation decision, branch, status, and PR URL.
   Exact header: Key,Decision,Branch,Status,PR URL,Files Changed,Validation,Open Question
   Status is one of: PR_DRAFT_RAISED | PR_PENDING | SKIPPED_NEEDS_CONFIRMATION | FAILED. Write one row per in-scope Jira and
   update the file after each Jira finishes (use proper CSV quoting).
2. Use a separate subagent for each Jira that needs documentation. Give it the relevant CSV details, plan entry, and repository instructions. Use
   isolated worktrees to prevent agents from interfering with each other.
3. Each subagent must read the Jira description, test cases, PR description, and release notes if available. Search existing documentation before
   editing. If needed, inspect Jira-related commits in the app-server and clearfeed-ui repos to clarify shipped behavior.
4. Make minimal documentation changes following AGENTS.md and the repository's style and GitBook guides. Combine availability notes with existing hints
   where practical.
5. Do not infer plan restrictions, defaults, or enablement requirements from feature names or the use of AI. Verify them from available evidence.
6. Do not request approval before editing, committing, pushing, or creating PRs. Proceed autonomously for clear documentation changes. If intended
   behavior remains ambiguous, record the exact question in the task list, skip that Jira, and continue.
7. Create one PR per Jira. Each PR must explain the user-facing change, identify the files changed, and include relevant validation. Do not merge PRs.
8. Skip Honkit builds and previews for simple one-line Markdown changes. For larger changes, follow the repository's validation workflow.
9. After each PR is created, update the persistent task list and report a short summary with the PR URL.
10. If GitHub is unavailable, preserve the committed local branch and mark "PR pending" in the task list. Continue with the remaining Jiras.

Keep the main session focused on coordination and concise progress updates. Have subagents return only the change summary, validation result, PR URL or
branch, and unresolved questions.

Automation rules for this run (these override anything above):
- Open every PR as a DRAFT: `gh pr create --draft`. Base branch: main. Do NOT assign reviewers.
- Branch name: docs/<JIRA-KEY>-<short-kebab-case-title>, e.g. docs/APP-12345-conditional-fields.
- PR title: "docs: <JIRA-KEY> <short summary>". PR body: the user-facing change, files changed, validation, and a link to the Linear issue.
- Jira details are in {run_dir}/issues.csv, the plan entries are in {run_dir}/plan.csv.
- Only Jiras with Decision = C are in scope. Jiras with Decision NEEDS_CONFIRMATION must NOT be edited; they appear in the report automatically.
