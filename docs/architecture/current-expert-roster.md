# Current Expert Roster

**Status:** Active roster reference
**Last updated:** 2026-12-15; host state: 2026-12-15

> **2026-11-28:** the panel is not deployed. The "Oracle production" paths and
> the API host below describe the previous deployment. The live corpus on
> `aspire` is `/srv/bh/Experts_panel/backend/data/experts.db`.

This file documents the intended active expert roster and the places that must
stay in sync when experts are added, removed, or regrouped. For live production
claims, verify the production API/Oracle SQLite; a git push alone does not update
the mounted SQLite database.

---

## Source of Truth

| Layer | Source |
|-------|--------|
| UI groups, display names, and sort order | `frontend/src/config/expertConfig.ts` |
| Canonical agent/Scout groups (`AGENT_CONTEXT_EXPERT_GROUPS`: 11 `tech` + 10 `tech_business` + 5 `visual`, disjoint base groups; `resolve_expert_scope("ai")` = 21 AI channels for Znakhar) | `backend/src/expert_groups.py` |
| Runtime expert list and stats | `expert_metadata` + related rows in SQLite |
| Local SQLite path | `backend/data/experts.db` |
| Former Oracle production SQLite path (offline) | `/home/ubuntu/apps/experts-panel/data/experts.db` on the terminated VM, mounted at `/app/data/experts.db` in `panel` |

Important: a normal `git push` updates code, frontend and Reddit search, but it
does **not** update production SQLite. The standard data release runs
`./scripts/update_production_db.sh` from the Oracle VM `dev` checkout; see
`docs/operations.md`.

> API-хост `expa.beyondhorizon.dev` указывал на production Oracle VM (деплой
> через `.github/workflows/deploy-oracle.yml`); с 2026-10-28 хост терминирован
> и API offline. Устаревшая инфраструктура Fly.io удалена 24.08.2026:
> `fly releases` / `fly status` в этом документе больше не используются.

The `Tech` (11), `Tech & Business` (10), and `Visual` (5) tables below are
verified against `AGENT_CONTEXT_EXPERT_GROUPS` in `backend/src/expert_groups.py`:
the base groups are a disjoint partition, and Znakhar's `resolve_expert_scope("ai")`
is exactly `tech` + `tech_business` (21 channels, no visual/`video_hub`/lessons).

---

## Active UI Groups

These are frontend groups. Some backend `display_name` values differ; the UI label below is the effective sidebar label after `expertConfig.ts` mapping.

Agent-facing selection uses these UI labels as the preferred human names.
`Панэкс` / `experts_panel_researcher` translates UI labels and obvious Russian
spellings to backend `expert_id` values before calling the Agent Context CLI.

### Tech

| expert_id | UI label | Telegram channel |
|-----------|----------|------------------|
| `ai_architect` | AI_Arch | `the_ai_architect` |
| `neuraldeep` | Kovalskii | `neuraldeep` |
| `ilia_izmailov` | Ilia | `ilia_izmailov` |
| `polyakov` | Polyakov | `countwithsasha` |
| `etechlead` | Etechlead | `etechlead` |
| `rodion_mostovoy` | Rodion | `ai_driven` |
| `glebkudr` | Glebkudr | `gleb_pro_ai` |
| `ostrikov` | Ostrikov | `aostrikov_ai_agents` |
| `pashazloy` | PashaZloy | `evilfreelancer` |
| `sergei_notevskii` | Notevskii | `sergeinotevskii` |
| `deksden_notes` | DEKSDEN | `deksden_notes` |

### Tech & Business

| expert_id | UI label | Telegram channel |
|-----------|----------|------------------|
| `ai_grabli` | AI_Grabli | `oestick` |
| `refat` | Refat | `nobilix` |
| `akimov` | Akimov | `ai_product` |
| `llm_under_hood` | Rinat | `llm_under_hood` |
| `elkornacio` | Elkornacio | `elkornacio` |
| `doronin` | Doronin | `kdoronin_blog` |
| `air_ai` | Air | `airforai` |
| `silicbag` | SilicBag | `prompt_design` |
| `kornish` | Kornishev | `NGI_ru` |
| `aimasters_me` | Aimasters | `aimastersme` |

### Visual

Visual production group: generative image/video/audio content, not coding or
RAG. Admitted as `limited_scope` after passport + matrix preflight; they fill
the previously empty `creative_multimodal` taxonomy area.

| expert_id | UI label | Telegram channel |
|-----------|----------|------------------|
| `strangedalle` | Molodca | `strangedalle` |
| `acidcrunch` | AcidCrunch | `AcidCrunch` |
| `cgevent` | Tsyptsyn | `cgevent` |
| `neyrograph` | Neyrograph | `neyr0graph` |
| `iideyalogiya` | Romanenko | `iideyalogiya` |

### Knowledge Hub

| expert_id | UI label | Runtime role |
|-----------|----------|--------------|
| `video_hub` | Video_Hub | Isolated video sidecar, not a Telegram-sync expert |

---

## Removed Experts

| expert_id | Display name | Channel | Removed from |
|-----------|--------------|---------|--------------|
| `mkarpov` | MKarpov | `todo2go` | UI config, local DB, production DB |
| `vlad_kooklev` | Kooklev | `prod1337` | `expert_groups.py`, UI config, `aspire` DB (inactive since 2026-05-22; removed 2026-12-15) |

`mkarpov` was removed from the active system on 2026-04-27. Historical reports may still contain old benchmark rows such as `mkarpov: 166`; treat those as dated snapshots, not current roster truth.

---

## Verification Commands

Live corpus on `aspire`:

```bash
sqlite3 backend/data/experts.db "SELECT expert_id FROM expert_metadata ORDER BY expert_id;"
sqlite3 backend/data/experts.db "SELECT COUNT(*) FROM expert_metadata WHERE expert_id='mkarpov' OR channel_username='todo2go';"
backend/.venv/bin/python backend/scripts/expert_scout.py experts --json
```

### Historical Verification Commands (Oracle VM — offline since 2026-10-28)

Production API (бывшая Oracle VM, деплой через `.github/workflows/deploy-oracle.yml` — неактивно):

```bash
curl -sS https://expa.beyondhorizon.dev/api/v1/experts
curl -sS https://expa.beyondhorizon.dev/health
```

Production checkout и health на VM:

```bash
# на VM, production checkout `app` (не редактировать)
cd ~/apps/experts-panel/app && git log -1 --oneline
sudo docker compose -f ~/apps/experts-panel/docker-compose.vm.yml ps
curl -sfS http://127.0.0.1:8000/health
```

Frontend bundle sanity check:

```bash
curl -sS https://expa.beyondhorizon.dev/ -o /tmp/experts-panel-index.html
# Fetch the referenced /assets/index-*.js and verify:
# - pashazloy/PashaZloy is present
# - mkarpov/MKarpov is absent
```
