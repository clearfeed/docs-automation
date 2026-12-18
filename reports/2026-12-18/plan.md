# ClearFeed December 2026 (2026-12-18 report) — Documentation Gap Plan

Source: `reports/2026-12-18/issues.csv` (3 issues) · Repo: `new-docs`

**How this was produced:** I read all 3 issues, including Jira descriptions, PR descriptions and test cases, using the parsed dump in `reports/2026-12-18/work/jira_details.txt`. I grouped them into two clusters: Answer Agent Search Agent mode (APP-13504, APP-13546) and Answer Agent instruction length limits (APP-13424). For each cluster, I checked the shipped behavior in `app-server` and `clearfeed-ui`. Then I read the relevant docs pages (`clearfeed-ai/ai-agents/build-ai-agents.md`) and the changelog. With only 3 issues, I did the research inline without fan-out agents. This is a plan-only run, so no docs were edited.

## Key context that shapes the plan
1. **Changelog coverage:** None of the 3 issues appears in `changelog/clearfeed-release-changelog.md`. The latest section is "July 1 to December 11, 2026" (line 7). It has no mention of Search Agent mode or instruction length limits.
2. **External API / Super Admin:** APP-13504 adds `POST /super-admin/api/agents/search-agent-mode`. This is an internal Super Admin rollout API, so it is not customer docs. APP-13424 also enforces limits on external API and MCP `update_ai_agent` updates. Per-endpoint details belong in the separate api-docs repo.
3. **Contradictions:** I found no hard contradictions. `build-ai-agents.md:321` says Response generation allows up to 10,000 characters. That is still the default, but the line is now incomplete (see C-minor).
4. **"Quix" = Answer Agent.** `AiAgentType.QUIX` is the internal type for Answer Agents (`app-server/apps/app-server/src/ai-agents/constants/ai-agent.ts:17`). The docs never use the term "Quix".

## A. Jiras that DON'T need documentation (1)
### A1. External-API-endpoint changes → separate api-docs repo
None.

### A2. Bug fixes / perf / cosmetic
| Issue | Summary | Why no doc |
| --- | --- | --- |
| APP-13546 | Cloned Answer Agent tested with Search Agent mode on while Publish saved it off | Bug fix (clearfeed-ui#5441). Test now sends the source agent's saved `search_agent_mode_enabled` for clones (`clearfeed-ui/components/AiAgents/AiAgent/AnswerAgentEditor.tsx:308,316`; `PromptInterface/TestInterface.tsx:165`). There is no visual change, and cloning Answer Agents isn't documented anywhere (no "clon" hits under `clearfeed-ai/`). |

## B. Jiras that are ALREADY documented (0)
None.

## C. Jiras that NEED documentation (1)
### C1. ⚠️ CONTRADICTIONS — fix first
None.

### C2. New feature docs needed
None decided. See APP-13504 under NEEDS_CONFIRMATION below.

### C-minor. Smaller / partial gaps
| Issue | Feature | Where to add | In changelog? |
| --- | --- | --- | --- |
| APP-13424 | Answer Agent instruction length limits. **Agent description** has a fixed limit of 2,000 characters (previously 1,000, and the editor truncated input silently). **Restricted queries**, **Predefined answers**, **Answer lookup** and **Response generation** each default to 10,000 (previously 4,000/4,000/4,000/10,000). ClearFeed can raise these four sections to as much as 30,000 per account through the internal setting `AI_AGENT_INSTRUCTION_MAX_LENGTH`. The server checks lengths on create, Publish, Test and API/MCP updates. An error names the section, its character count and the maximum, and the draft is kept. Saved text that is now over a lowered limit is kept until you edit that section. | `clearfeed-ai/ai-agents/build-ai-agents.md` → "Instruction Structure". Replace line 321, which mentions only Response generation, with a short per-section limits table or list. Add one sentence: "To raise the limit for the four instruction sections, up to 30,000 characters, contact ClearFeed Support." Optionally add a changelog line. | No |

Evidence: `app-server/apps/app-server/src/ai-agents/ai-agent.service.ts:1851-1895` (2,000 fixed for `agent_definition`; account setting for the other sections; error text at 1892-1894); `app-server/apps/app-server/src/settings/defaults.ts:861-866` (account-only setting, not `availableToUI`); docs `clearfeed-ai/ai-agents/build-ai-agents.md:321`.

## NEEDS_CONFIRMATION (1)
| Issue | Feature | Question |
| --- | --- | --- |
| APP-13504 | New Answer Agents now default to **Search Agent mode** (`ai-agent.service.ts:1192-1193`; Test default `:3058-3061`). Existing agents keep their saved flag, and ClearFeed staff switch it on through a Super Admin API (`super-admin-api.controller.ts:978`). The mode runs a separate search runtime (`quix.service.ts:359-372`) and replaces the knowledge-base search tool with scoped search-agent tools (`tool.service.ts:412-418,468-498`). In the editor, `{{` lets admins reference specific **knowledge sources and tags** as well as tools. The hint reads: "Type {{ to reference tools, knowledge sources or tags. Source priority still controls when sources can be searched." Unavailable sources and tags are highlighted (`clearfeed-ui/components/AiAgents/AiAgent/PromptInterface/AgentInstructions/index.tsx:140-204,511-517`; `locales/en/ai-agent.json` → `knowledge_mentions`). The docs don't mention Search Agent mode or knowledge-source/tag references. "Reference tools with placeholders" (`build-ai-agents.md:325-342`) lists only tools, including `{{knowledge_base.search_knowledge_base}}`. | Should Search Agent mode be documented publicly now? It is the default only for **new** Answer Agents, and existing agents switch only when ClearFeed rolls it out. If yes: (1) Should the docs name the mode or describe only its visible effect, which is `{{` references to knowledge sources and tags in instructions? (2) In Search Agent mode, is `{{knowledge_base.search_knowledge_base}}` still a valid placeholder, or do source/tag references replace it? (3) Does the "How the Agent Uses Your Instructions" flow (`build-ai-agents.md:344-358`) still describe Search Agent mode accurately? (4) Can admins ask Support to switch an existing agent on or off? |

## Borderline — your call
| Issue | What it is | My default | If documented → where |
| --- | --- | --- | --- |
| APP-13424 | Whether to publish the ClearFeed-configurable override (up to 30,000) or only the default limits | C-minor: document the defaults and say "contact ClearFeed Support to raise the limit (up to 30,000)" | `clearfeed-ai/ai-agents/build-ai-agents.md` → Instruction Structure (replace line 321) |
| APP-13504 | Search Agent mode default for new Answer Agents, plus knowledge-source/tag references in instructions | NEEDS_CONFIRMATION. If confirmed, C (update section) | `clearfeed-ai/ai-agents/build-ai-agents.md` → "Reference tools with placeholders" (325-342), and possibly "How the Agent Uses Your Instructions" (344-358); changelog entry |
| APP-13546 | Clone Test/Publish mode consistency | A (bug fix) | n/a. Cloning isn't documented. |

## Suggested execution order
1. Get answers to the APP-13504 questions, then update "Reference tools with placeholders" to cover knowledge-source/tag references, and add a changelog entry.
2. APP-13424: update the instruction limits in "Instruction Structure" and optionally add a changelog line.
3. No action for APP-13546.

## Counts
- A (no doc): 1 · B (already documented): 0 · C (needs docs): 1 · NEEDS_CONFIRMATION: 1 · Total: 3
