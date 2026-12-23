---
name: znakhar
description: Use when the user explicitly asks for Знахарь / znakhar / «задействуй Знахаря» / «спроси у Знахаря» / «погоняй Знахаря» — read-only research over practical experience of 21 AI/Tech & Business Telegram experts (tech + tech_business), with source_key citations, data_as_of, and honest gaps. Not for visual Telegram experts or VideoHub (expert-scout) and not for Reddit (reddit-search).
---

# Znakhar (Знахарь)

Read-only agentic research over **21 AI/Tech & Business Telegram experts**
(`tech` + `tech_business`). Unlike `expert-scout`, Znakhar deliberately excludes
visual channels, VideoHub, and owner lessons unless the user explicitly asks for
one of them. It searches iteratively, reads primary sources, and returns findings
with `source_key` citations, dates, and explicit gaps.

## When to use

Trigger only on explicit user phrases such as:

- "Знахарь", "znakhar", "задействуй Знахаря", "спроси у Знахаря",
  "погоняй Знахаря", "давай спросим у Знахаря", "что говорят ИИ-эксперты".

Do not trigger automatically for generic research. Do not confuse with:

- `expert-scout` — visual Telegram experts, VideoHub, and published owner lessons;
- `reddit-search` — Reddit/community discussions (currently offline/frozen);
- Panex (`panex ask`) — a ready digest over selected experts (currently offline/frozen).

## Invocation

On the Mac (Codex, Claude Code, Antigravity/`agy`, OpenCode, or terminal):

```bash
znakhar "<bounded question>"
```

If the command is missing from PATH, use `~/.local/bin/znakhar`. If the bridge
itself is missing or outdated, reinstall from the Experts Panel repo:

```bash
scripts/install_znakhar_skill.sh --with-shim
```

On the `aspire` VM, from anywhere:

```bash
/usr/local/bin/znakhar "<bounded question>"
```

Or directly from the repository checkout:

```bash
./scripts/znakhar.sh "<bounded question>"
```

`scripts/znakhar.sh` sets `EXPERT_SCOUT_AGENT=znakhar`, keeps run artifacts
under `EXPERT_SCOUT_RUNS_DIR` (default `output/znakhar_runs`), and delegates to
the hardened `scripts/expert_scout.sh` wrapper. On `aspire`, `/usr/local/bin/znakhar`
pins `EXPERT_SCOUT_MODEL=opencode-go/deepseek-v4.1-flash#high`. Engine
overrides for Znakhar are OpenCode-only (`EXPERT_SCOUT_ENGINE=glm|bunny`; `sol`
is rejected fail-closed with exit code 2); there is no automatic fallback.

A run takes roughly 15 seconds to a few minutes. If the harness asks for a
command timeout, allow up to 900 seconds; raise it with `EXPERT_SCOUT_TIMEOUT`
(seconds) when needed. Never open the corpus database directly and never call
the helper outside the sanctioned wrapper or the no-shell `scout` plugin tool.

## Expert scope

Default scope is **`scope="ai"`: all 21 channels in groups `tech` +
`tech_business`**. Visual channels, `video_hub`, and `lessons` are outside the
default and are added only on an explicit request for a named expert, group,
author, video, or owner lessons.

Do not silently broaden a narrow request. Group membership is resolved on the
VM; do not hardcode member IDs.

Use the research question already present in the conversation. If the user only
says "спроси у Знахаря" and there is no question in context, ask what to research.

## Differences from expert-scout

| | `expert-scout` | `znakhar` |
|---|---|---|
| Default scope | visual + video_hub + owner lessons | 21 AI experts (`tech` + `tech_business`) |
| Visual / VideoHub | included by default | excluded unless explicitly requested |
| Owner lessons | included by default | excluded unless explicitly requested |
| `matrix_map` | available | navigation-first for AI domains |
| Runs directory | `output/scout_runs/` | `output/znakhar_runs/` |

Both profiles use the same read-only `scout` helper and the same integrity gate.

## Query handling

- Keep the user's question; add facets only when the user asks for breadth.
- Prefer failure language ("tool calling error", "context overflow",
  "hallucinated CLI flag") together with the positive phrasing.
- Do not paste secrets, `.env`, tokens, or private project data into the query.
- Keep the question short: the agent performs its own decomposition and
  query reformulation.

## Result handling

- The answer is already curated: findings with `source_key` + dates,
  concrete techniques, gaps, and the corpus horizon (`data_as_of`).
- Author claims (`expert:msg`, or `expert:msg#cID` with `is_author=true`) and
  reader/community comments (`community`, `expert:msg#cID`) must stay distinct.
- An honest "в корпусе нет сигнала" is a valid result; never replace it with
  general knowledge.
- Exit codes: `0` — completed answer with verified reads/citations; `3` —
  missing final answer; `4` — incomplete or unverified evidence; `124` — engine
  timeout; other non-zero — operational failure. Report a partial answer or
  technical failure honestly, never as absence of signal.
- The wrapper runs `verify_citations.py` on every answer. On fixable `partial`
  findings (unread/incomplete keys, unverified quotes, `#c<id>` comments not
  opened) it performs one targeted auto-repair turn in the same session
  (`EXPERT_SCOUT_AUTO_REPAIR=1`). A warning means the final answer still failed
  integrity checks; do not present it as verified.
- Run artifacts live under `output/znakhar_runs/<timestamp>/`
  (`question.txt`, `events.jsonl`, `answer.md`, `integrity.json`, `meta.txt`).

## Response format in chat

Default layout for standalone research queries (adapt naturally when answering a narrow point or working inside an active project discussion):

1. one-sentence conclusion;
2. findings grouped by facet, each with `source_key` and post date;
3. consensus and explicit disagreement between experts;
4. author position vs community/reader comments, clearly labeled;
5. `data_as_of` and gaps/weak or outdated signal;
6. keep the agent's "what I searched" list when it helps verification.

## Safety boundaries

- Read-only: Znakhar never writes to the corpus or to the current project.
- Do not print secrets, tokens, `.env` contents, or raw database dumps.
- Do not modify the Experts Panel repository, deploy, restart services, or touch
  the corpus database to answer a question.
- Media is never opened or analyzed.
