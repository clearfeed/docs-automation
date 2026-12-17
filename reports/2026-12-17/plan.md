# ClearFeed December 2026 (report 2026-12-17) — Documentation Gap Plan

Source: `reports/2026-12-17/issues.csv` (3 issues) · Repo: `new-docs`

**How this was produced:** Parsed all 3 issues with `parse_jira_csv.py`. I read each Jira description, the test cases, and the PR descriptions, then checked the shipped behavior in the `app-server` source. I searched the docs and the changelog for existing coverage and read the matching sections. With only 3 issues, I did the research inline instead of handing it to research agents. Clusters: (1) Delete API / web app Delete for API replies, (2) weekly digest reliability (two issues).

## Key context that shapes the plan
1. The changelog section "July 1 to December 11, 2026" already announces the Delete API (`changelog/clearfeed-release-changelog.md:163`). The changelog does not mention the digest fixes, and they don't need an entry because they're bug and performance fixes.
2. The per-endpoint external API reference is in a separate `api-docs` repo (`docs.clearfeed.ai/api/reference`). This repo already has a conceptual section for the Delete API, including the `force` rules.
3. 0 contradictions found.

## A. Jiras that DON'T need documentation (2)
### A1. External-API-endpoint changes → separate api-docs repo
None. APP-13166 is in B because the in-repo conceptual page already covers it.

### A2. Bug fixes / perf / cosmetic
| Issue | Summary | Why no doc |
|---|---|---|
| **APP-13335** | Weekly digest still sends when one Cube query fails | Reliability bug fix: `Promise.allSettled`, one retry after 30 s, and Sentry logging. The only user-visible change is a fallback line, "**<metric>** could not be loaded for this digest" (`app-server/apps/app-server/src/public/digest.hbs:37`), which appears instead of a false 0. That's an error state, not a feature. Borderline. |
| APP-13301 | Prevent the ticket-only monitored-channel count from blocking weekly digest delivery | Performance fix only: a new `Topics.hasTicket` Cube dimension (an EXISTS subquery). PR #9763 reports the same counts before and after. No change in behavior. |

> Borderline items are bolded and listed again in the Borderline section.

## B. Jiras that are ALREADY documented (1)
| Issue | Feature | Documented in (file) |
|---|---|---|
| APP-13166 | Delete API for request messages (`DELETE /v1/rest/requests/:id/message/:messageId`, `force` for admin deletes of others' messages), plus Web App **Delete** for replies posted through the API | `clearfeed-helpdesk/interfaces/api-and-mcp.md:37-46` (endpoint, `force=true` rule, `post_as_bot`, limits, deleted-message text); `clearfeed-helpdesk/interfaces/clearfeed-webapp.md:348` (Web App Delete on API replies: the owner deletes their own, admins delete others'); changelog `changelog/clearfeed-release-changelog.md:163`. The source matches the docs: `app-server/apps/app-server/src/external-api/request/request-operations.service.ts:199-228` (`force` defaults to false, non-admin + force → 403, force recorded in the audit log). Documented in docs PR #365 (commit 3aa62fe). |

## C. Jiras that NEED documentation (0)
### C1. ⚠️ CONTRADICTIONS — fix first
None.
### C2. New feature docs needed
None.
### C-minor. Smaller / partial gaps
None.

## Borderline — your call
| Issue | What it is | My default | If documented → where |
|---|---|---|---|
| APP-13335 | When one digest metric fails to load, the Slack and email digests now show "**<metric>** could not be loaded for this digest" instead of the metric line (or a 0). If every metric fails, no digest is sent. | A (bug fix / error state) | Add one sentence to `clearfeed-helpdesk/digests.md` near the example digest (~line 120), saying that a metric that can't be loaded appears as "could not be loaded" instead of a number. |

## Suggested execution order
1. No doc work required.
2. Optional: if you move APP-13335 to C, add the one-line note to `clearfeed-helpdesk/digests.md`.

## Counts
- A (no doc): 2 · B (already documented): 1 · C (needs docs): 0 · NEEDS_CONFIRMATION: 0 · Total: 3
