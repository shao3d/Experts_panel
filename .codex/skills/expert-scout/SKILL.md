---
name: expert-scout
description: Use when the user explicitly asks to involve Scout / expert-scout / «Скаут» / «задействуй Скаута» / «сырой поиск по экспертам» for read-only search over 5 visual/CG Telegram channels, VideoHub (curated AI-video workflows, verbatim VISUAL prompts, settings, and credit budgets), and published owner lessons (lesson:*) by default. Runs the no-shell scout and returns findings with source_key citations and honest gaps. Not for Reddit (reddit-search) and not for the Panex digest (panex ask).
---

# Expert Scout

Read-only agentic search over visual Telegram experts, VideoHub, and published owner lessons by default.
Unlike Panex (a ready compact digest) and `reddit-search` (community sentiment),
Scout iteratively searches the corpus, reads primary sources, and returns
findings with `source_key` citations and explicit gaps.

## When to use

Trigger only on explicit user phrases such as:

- "Скаут", "expert-scout", "задействуй Скаута", "погоняй Скаута", "давай спросим у Скаута",
  "сырой поиск по экспертам", "посмотри по корпусу экспертов".

Do not trigger automatically for generic research. Do not confuse with:

- `znakhar` — 21 AI/Tech & Business Telegram experts (`tech` + `tech_business`, without visual/VideoHub/lessons);
- `reddit-search` — Reddit/community discussions (currently offline/frozen);
- Panex (`panex ask`) — a ready digest over selected experts (currently offline/frozen).

## Invocation

On the Mac (Codex, Claude Code, Antigravity/`agy`, OpenCode, or terminal):

```bash
expert-scout "<bounded question>"
```

If the command is missing from PATH, use `~/.local/bin/expert-scout`. If the
bridge itself is missing or outdated, reinstall from the Experts Panel repo:

```bash
scripts/install_expert_scout_skill.sh --with-shim
```

On the `aspire` VM, from anywhere (recommended — applies the server model):

```bash
/usr/local/bin/expert-scout "<bounded question>"
```

Or directly from `/srv/bh/Experts_panel` (uses `EXPERT_SCOUT_MODEL` if set):

```bash
./scripts/expert_scout.sh "<bounded question>"
```

On `aspire`, `/usr/local/bin/expert-scout` configures the active headless OpenCode model (`opencode-go/deepseek-v4.1-flash#high` via `EXPERT_SCOUT_MODEL`); `scripts/expert_scout.sh` defaults to Command Code GLM-5.3 Flash (`commandcode/z-ai/glm-5.3-flash`) if invoked without that override. Engine overrides for explicit comparison: `EXPERT_SCOUT_ENGINE=sol` (Codex GPT-6.1-Sol low/Fast) and `EXPERT_SCOUT_ENGINE=bunny`; there is no automatic fallback. Runtime SSOT: `docs/guides/expert-scout.md`.

A run takes roughly 15 seconds to a few minutes. If the harness asks for a
command timeout, allow up to 900 seconds; raise it with `EXPERT_SCOUT_TIMEOUT`
(seconds) when needed. Never open the corpus database directly and never call
the helper outside the sanctioned wrapper or the no-shell `scout` plugin tool.

## Expert scope

Default scope is **visual Telegram channels plus VideoHub plus published owner lessons**, including an ordinary
"давай спросим у Скаута" or "по визуалам" request. No extra scope confirmation
is needed. The VM agent uses unified `search` with `scope=default` (one embedding
covering `visual` and `video_hub` separately, plus `lessons` FTS matches and a
compact `lessons.toc` of all published owner lessons); VideoHub is not a member
of the canonical visual group.

Keep explicit scope requests: a named expert, tech/tech_business, only Telegram,
only VideoHub (including `--author` / `--cell` filters), only experts, only owner
lessons (`lessons` / `lesson_search`), a specific video, or the whole corpus
overrides the default.
Do not silently broaden such requests. Group membership is resolved on the VM;
do not hardcode member IDs or translate the default into visual-only search.

Use the research question already present in the conversation. If the user only
says "спросим у Скаута" and there is no question in context, ask what to research.

## Query handling

- Keep the user's question; add facets only when the user asks for breadth.
- Prefer failure language ("camera drift", "lost branding", "wake stops",
  "invented angles") together with the positive phrasing.
- Do not paste secrets, `.env`, tokens, or private project data into the query.
- Keep the question short: the scout agent performs its own facet decomposition
  and query reformulation.

## Result handling

- The scout answer is already curated: findings with `source_key` + dates,
  concrete techniques, gaps, and the list of queries it ran.
- Fit presentation and follow-up analysis to the current conversation goal while
  keeping corpus claims strictly grounded in the cited sources (never invent
  unsupported expert claims).
- Preserve `source_key` values so the user can ask follow-ups.
- Label `lesson:<id>` findings as Андрей's project lessons, not outside expert advice.
- An honest "в корпусе нет сигнала" is a valid result; never replace it with
  general knowledge.
- Exit codes: `0` — completed answer with verified reads/citations; `3` — missing final answer; `4` — incomplete or unverified evidence; `124` — engine timeout; other non-zero — operational failure. Report a partial answer or technical failure honestly, never as absence of signal.
- Every run checks source existence, completed full reads, locally cited verbatim quotations and tool loops. On fixable `partial` findings (unread/incomplete keys, mismatched quotes), the OpenCode wrapper performs one targeted auto-repair turn in the same session (`EXPERT_SCOUT_AUTO_REPAIR=1`). A warning means the final answer still failed integrity checks; do not present it as a verified result. This check does not prove semantic correctness. Runtime details: `docs/guides/expert-scout.md`.
- Run artifacts live on `aspire` under `/srv/bh/Experts_panel/output/scout_runs/<timestamp>/`
  (`question.txt`, `events.jsonl`, `answer.md`, `integrity.json`, `meta.txt`).

## Response format in chat

Default layout for standalone research queries (adapt naturally when answering a narrow point or working inside an active project discussion):

1. one-sentence conclusion;
2. findings grouped by facet, each with `source_key` and date;
3. concrete techniques / fields / caveats when present;
4. gaps, weak or outdated signal;
5. keep the scout's "what I searched" list when it helps verification.

## Safety boundaries

- Read-only: Scout never writes to the corpus or to the current project.
- Do not print secrets, tokens, `.env` contents, or raw database dumps.
- Do not modify the Experts Panel repository, deploy, restart services, or touch
  the corpus database to answer a question.
- Media is never opened or analyzed.
