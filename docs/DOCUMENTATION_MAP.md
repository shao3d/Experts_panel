# Карта Документации

Status: Active
Last updated: 2026-12-14

Это навигационный слой проекта Experts Panel. Он должен отвечать на вопрос
"куда смотреть?", а не пересказывать содержимое всех документов.

## Новый Чат

В новом чате по проекту начинай так:

1. Открой этот файл.
2. Выбери маршрут по таблице ниже.
3. Читай только нужные SSOT-документы.
4. Для текущего статуса, деплоя, CLI и БД проверяй код/команды, а не память.
5. Если в `docs/plans/` есть свежий `*-starter.md`, прочитай его перед работой: это handoff-промт
   активной задачи (онбординг + конкретный следующий шаг), актуальнее общей навигации.
   Если `*-starter.md` там нет — активного handoff'а нет; завершённые starter'ы лежат
   в `docs/archive/` и как текущее состояние не читаются.

## Быстрые Маршруты

| Задача | Сначала читать | Потом, если нужно |
| --- | --- | --- |
| VideoHub: продолжить онбординг JOEY по приоритету (что сделано, очередь, окружение, команды), 2026-11-30 | `docs/plans/2026-11-30-videohub-ingest-continuation-starter.md` | `output/video_admission/PROBE_REPORT_2026-11-30.md`, `output/video_ingest/yb0RWQ0mbXg/INGEST.md`, `docs/guides/video-hub-operator.md` |
| VideoHub / TG-визуалы: полный цикл пополнения базы в связке `Neon High` + `dsh-worker` (разведка 0.0a, пробация 0.0b, TG-гейт, Stage 2 по чанкам, аудит/ремонт), 2026-11-30 | `.agents/skills/videohub-dsh-worker/SKILL.md` | Обвязка воркера: `/usr/local/bin/dsh-worker`; SSOT: `docs/guides/video-hub-operator.md`, `docs/architecture/expert-admission-control.md` §16, `docs/guides/add-expert.md` |
| Reddit Search V2: почему отказывал, что внедрено и выкачено 18.10.2026 (dsh-движок всех ролей, фазы A–C, точность сравнений; замеры и открытые хвосты) | `docs/roadmap/2026-10-18-reddit-search-v2-fix-plan.md` | Причина в коде: `backend/src/services/reddit_evidence.py`, `reddit_synthesis_contract.py`; исходный аудит: `docs/quality/2026-10-02-reddit-v2-audit.md` |
| Reddit: какие каналы сбора существуют вне OAuth-поиска (Arctic Shift, PullPush, Brave, Exa, дампы) и что из этого мертво, 2026-10-18 | `docs/research/2026-10-18-reddit-retrieval-channels.md` | План и замер по каналам: `docs/roadmap/2026-10-18-reddit-search-v2-fix-plan.md` (раздел 0.5) |
| VideoHub: октябрьская волна (пробация 47 роликов, онбординг LOUE/0trU/5HYY, батч-ремонт 604 кадров Stage 1), 2026-10-19 | `docs/quality/2026-10-19-video-hub-october-wave-and-frame-repair.md` | Вердикты: `output/video_admission/admission_log.json` + `output/video_admission/PROBE_REPORT_2026-10-17.md`; порядок и процедуры: `docs/guides/video-hub-operator.md`, `docs/architecture/expert-admission-control.md` §16; актуальный watchlist: `docs/roadmap/video-hub-scaling.md` |
| VideoHub: полный онбординг JOEY `LOUEH3DzLro` (Claude skills v2, staging; независимая перепроверка и ремонт кадров 1016), 2026-10-17 | `docs/quality/2026-10-17-loueh3dzlro-onboarding-report.md` | `docs/guides/video-hub-operator.md` (шаги 0.1a–0.4), `output/video_ingest/LOUEH3DzLro/segments.json` (разметка), `output/video_admission/admission_log.json` (запись LOUEH3DzLro); гейт: `docs/architecture/expert-admission-control.md` §16 |
| Скаут: переключение дефолт-движка на GLM-5.3 Flash, чек-лист ответов и Sol-инцидент, 2026-10-12 | `docs/quality/2026-10-12-scout-glm-switch.md` | `docs/guides/expert-scout.md` (SSOT рантайма), `docs/guides/scout-web.md` (веб-контур); стенд: `backend/scripts/benchmark_scout_models.py` |
| Скаут: миграция плагина и рантайма на OpenCode 2, 2026-10-14 | `docs/quality/2026-10-14-opencode-v2-scout-migration.md` | `docs/guides/expert-scout.md` (SSOT рантайма: V2-плагин, `codemode: false`, маркер `turn.completed`); `scripts/expert_scout_mcp.ts` (MCP-адаптер sol) |
| VideoHub: приёмка JOEY higgsfield `sVib0X-PvsY` и ремонт `scope`-метаданных корпуса (4 ролика), 2026-10-11 | `docs/quality/2026-10-11-higgsfield-onboarding-and-scope-repair.md` | `docs/guides/video-hub-operator.md` (шаг 0.4: объявление `scope` и проверка `videos`), `docs/architecture/video-hub-service.md` (`coverage` semantics), `docs/video-hub-index.md` |
| VideoHub: ремонт и приёмка JOEY Claude skills `4TXaAnittHs`, 2026-10-10 | `docs/quality/2026-10-10-joey-skills-review.md` | `docs/guides/video-hub-operator.md`; исправленные экранные инструкции, canonical receipt и проверки Скаута |
| VideoHub: ремонт, приёмка и выпуск JOEY Director `5dWgZDka3Ww`, 2026-10-09 | `docs/quality/2026-10-09-joey-director-repair.md` | `docs/guides/video-hub-operator.md`; visual sync и drift через Codex — в отчёте |
| VideoHub: ремонт, приёмка и выпуск JOEY Genjutsu `yNMPr6oBozg`, 2026-10-09 | `docs/quality/2026-10-09-joey-genjutsu-repair.md` | `docs/guides/video-hub-operator.md`; пределы подтверждений и visual drift через Codex — в отчёте |
| Visual drift 2026-10-08: MiMo quota, разовый ручной разбор Sol и выпуск результатов | `docs/quality/2026-10-08-visual-drift-repair.md` | Текущий автоматический рантайм: `docs/guides/drift-analysis.md` |
| VideoHub: независимая приёмка и выпуск JOEY `fMU7Ku8ma4A`, 2026-10-08 | `docs/quality/2026-10-08-joey-video-repair.md` | `docs/guides/video-hub-operator.md`; исторический отчёт MiMo: `docs/archive/2026-10-08-joey-mimo-self-review.md` |
| VideoHub: ремонт тройки MiMo и привязки цитат в списках Скаута, 2026-10-04 (`CAWnlOJbSX4`, `xZx5940qoKE`, `0d8pqU8JRrY`) | `docs/quality/2026-10-04-mimo-trio-repair.md` | Исходный self-review: `docs/archive/2026-10-04-mimo-trio-self-review.md`; handoff: `docs/archive/2026-10-03-videohub-trio-onboarding-starter.md`; процедура: `docs/guides/video-hub-operator.md` |
| Ремонт общего CI: независимые от корпуса Scout-тесты и честный итог, 2026-10-02 | `docs/quality/2026-10-02-ci-repair.md` | `docs/operations.md` (общий CI); `docs/guides/expert-scout.md` (отдельный поисковый стенд) |
| Yapper: онбординг музыкального клипа `mbEo8tn2BZA`, проверка конвейера и Скаута, 2026-10-02 | `docs/quality/2026-10-02-yapper-music-video-onboarding.md` | `docs/guides/video-hub-operator.md`; статус приёмки и выпуска — в отчёте |
| Scout: ремонт надёжности, компактные карточки и проверка лишних чтений, 2026-10-02 | `docs/quality/2026-10-02-scout-reliability-fixes.md` | `docs/guides/expert-scout.md`; статус локальных проверок и ограничения исторического baseline — в отчёте |
| **VideoHub и Скаут: Dan опубликован, стенд обновлён; проверки и ограничения** | `docs/quality/2026-09-30-videohub-scout-fixes.md` | `docs/guides/video-hub-operator.md`, `docs/guides/expert-scout.md`; история передачи: `docs/archive/2026-09-30-videohub-scout-handoff-starter.md` |
| **Тройка MiMo: разметка отремонтирована, проверена и промоутирована в production, 2026-10-02 (AgUATWAOaKY, cCDn0Z6AdmM, FJfMTvZvX7w)** | `docs/quality/2026-10-02-mimo-video-onboarding-review.md` | `output/video_review/2026-10-02/REVIEW.md` (исходный handoff); `docs/roadmap/video-hub-scaling.md`, `docs/video-hub-index.md`; гейт: `docs/architecture/expert-admission-control.md` §16 |
| **Завершено: ввод free-roam тройки (3I2jj6HA3p0, yUiTmO8AjJc, 6dNnvhoR3YY) в VideoHub, 2026-09-29** | `docs/roadmap/video-hub-scaling.md` (watchlist), `docs/video-hub-index.md` | `docs/archive/2026-09-29-videohub-free-roam-trio-starter.md` (история); гейт: `docs/architecture/expert-admission-control.md` §16 |
| **Завершено: ввод H8WDehuVams + reFzEtCG_m8 в VideoHub, 2026-09-29** | `docs/roadmap/video-hub-scaling.md` (watchlist), `docs/video-hub-index.md` | `docs/archive/2026-09-29-videohub-two-videos-ingest-starter.md` (история); гейт: `docs/architecture/expert-admission-control.md` §16 |
| **Завершено: admission Visual (neyrograph, iideyalogiya) — limited_scope, 2026-09-15** | `docs/architecture/current-expert-roster.md`, `docs/architecture/expert-admission-control.md` | `docs/archive/2026-09-15-neyrograph-admission-starter.md` (§7, история) |
| Что улучшать дальше / статус обзора | `docs/roadmap/2026-09-system-review.md` | `docs/architecture/pipeline.md` для фазы 5b (citation verification) |
| Общая архитектура / pipeline | `docs/architecture/pipeline.md` | `backend/CLAUDE.md` |
| Retrieval / Embs&Keys / FTS5 | `docs/architecture/super-passport-search.md` | `docs/archive/hybrid_retrieval_plan.md` как историю |
| Панэкс как пользователь/оператор | `docs/guides/panex-usage.md` | `panex guide` |
| Панэкс API / CLI / subagent | `docs/architecture/agent-context-api.md` | agent files ниже |
| Новый эксперт / матрица знаний | `docs/architecture/expert-admission-control.md` | `output/expert_admission/admission_manifest.json` |
| Текущий roster экспертов | `docs/architecture/current-expert-roster.md` | `frontend/src/config/expertConfig.ts`, `expert_metadata` |
| Добавить/удалить эксперта | `docs/guides/add-expert.md` | `scripts/add_new_expert.sh`, `scripts/update_production_db.sh` |
| Drift analysis / выбор модели headless OpenCode | `docs/guides/drift-analysis.md` | drift scripts in `backend/scripts/` |
| Video Hub | `docs/architecture/video-hub-service.md` | `docs/guides/video-hub-operator.md`, `docs/video-hub-index.md` (авто-индекс корпуса) |
| VideoHub: что дальше / кандидаты на ingest (watchlist) | `docs/roadmap/video-hub-scaling.md` (раздел «Кандидаты на ingest») | SSOT решений: `output/video_admission/admission_log.json`; журнал проб и сканов: `output/video_admission/candidate_probe_journal.json`; матрица: `output/video_admission/video_matrix/video_matrix.md` |
| VideoHub: наведение порядка по автору JOEY (лейбл, два журнала, очередь из 5 одобренных), 2026-10-24 | `docs/plans/2026-10-24-joey-author-cleanup-starter.md` | аудит канала: `output/video_admission/JOEY_CHANNEL_AUDIT_2026-10-24.md`; журналы: `output/video_admission/admission_log.json`, `output/video_admission/candidate_probe_journal.json`; процедуры: `docs/guides/video-hub-operator.md` |
| VideoHub Knowledge Matrix (гейт до ingest, gap-scoped) | `docs/architecture/expert-admission-control.md` (§16 VideoHub Sidecar Admission) | чек-лист 0.0b и шаг 0.4 в `docs/guides/video-hub-operator.md`, `output/video_admission/admission_log.json`, `output/video_admission/video_matrix/video_matrix.md` (слияние новых видео на `aspire`: `/usr/local/bin/bh-matrix-merge.py --video-id <id> --apply`; полная `build_video_matrix.py` — только в `--output-dir <tmp>` для инспекции); история решения: `docs/archive/2026-09-20-videohub-knowledge-matrix-proposal.md` |
| Reddit sidecar | `docs/architecture/reddit-service.md` | service code under `services/reddit-proxy/` |
| Ревью качества Reddit V2 и предложения по моделям, 2026-10-02 | `docs/quality/2026-10-02-reddit-v2-audit.md` | Воспроизведённые дефекты evidence, свежести и контекста; live smoke и ограничения сравнения с Sol 6.1 low |
| Reddit V2: контекст, цитаты и финальные исправления надёжности, 2026-10-02 | `docs/quality/2026-10-02-reddit-v2-evidence-fixes.md` | 20 вопросов + 6 повторов: финальный контракт синтеза принят; Gemini сохранён, широкий эксперимент с судьёй отклонён; runtime SSOT — `docs/architecture/reddit-service.md` |
| Agent-facing Reddit API + CLI + Codex skill | `docs/architecture/reddit-service.md` (разделы "Agent-facing API", "CLI-граница") | `.codex/skills/reddit-search/`, `scripts/install_reddit_search_skill.sh`, handoff-история: `docs/archive/2026-08-29-reddit-search-agent-api-handoff.md` |
| Generic Reddit Search client | `docs/guides/reddit-search-generic-client.md` | `clients/reddit-search-generic/`, `scripts/build_reddit_search_generic_client.sh` |
| Знахарь (`znakhar`): ИИ-поиск по 22 каналам `tech + tech_business`, `matrix_map`, `comment_search`, `comments_fts` | `docs/guides/expert-scout.md` (раздел «Знахарь (`znakhar`) — контур по 22 ИИ-каналам») | `.opencode/agents/znakhar.md`, `scripts/znakhar.sh`, `.codex/skills/znakhar/`, `scripts/install_znakhar_skill.sh`, `backend/scripts/maintenance/migrate_comments_fts.py`, `backend/src/expert_comment_authors.py` |
| Agentic read-only поиск по корпусу (Expert Scout) | `docs/guides/expert-scout.md` | `backend/scripts/expert_scout.py` (experts/matrix_map/videos/lessons/search/comment_search/lesson_search/digest/show; `--scope default\|ai`, VideoHub `--author`/`--cell`; `show --min-comment-chars`/`--comment-ids`), `backend/src/expert_groups.py`, `.opencode/agents/expert-scout.md`, `.opencode/plugins/expert-scout-tools.ts`, `.opencode/lib/expert-scout-args.mjs` (allowlist `expert-scout`/`znakhar`), `.codex/skills/expert-scout/`, `scripts/expert_scout.sh` (с 1-шаговой авто-починкой после `verify_citations.py`), `scripts/install_expert_scout_skill.sh` |
| Личные уроки владельца для Скаута: публикация, поиск, восстановление | `docs/guides/expert-scout.md` (раздел «Личные уроки владельца») | `scripts/import_owner_lessons.py`, `backend/scripts/owner_lessons.py`; приватная рабочая копия `data/personal_lessons/` |
| Веб-Скаут: GitHub Pages, вход, API, прогресс и публикация | `docs/guides/scout-web.md` | `scout-web/`, `scripts/scout_web_api.py`, `scripts/scout-web.service` |
| Замеры качества Скаута (стенды и верификатор) | `docs/guides/expert-scout.md` (разделы «Измерение качества», «Когда запускать», «Отклонённые и opt-in эксперименты», «Что уже улучшено») | `backend/scripts/search_probe.py`, `backend/scripts/agent_probe.py`, `backend/scripts/verify_citations.py`, фикстуры и baseline: `backend/tests/search_probe_fixtures.py`, `backend/tests/search_probe_baseline.json` |
| Правки после аудита VideoHub/Скаута: проверки, ограничения Bunny, ремонт 16 исторических видео, MiMo drift, visual data release и пересмотр тестовых вопросов | `docs/quality/2026-09-30-videohub-scout-fixes.md` | Текущее поведение — в профильных SSOT; сравнение моделей — `backend/scripts/benchmark_scout_models.py`; результаты ремонта — `output/video_review/2026-09-30/summary.json` |
| Аудит VideoHub, Матрицы и Скаута; сравнение Bunny, Luna max и Sol low | `docs/quality/2026-09-30-videohub-scout-audit.md` | Воспроизведение сравнения: `backend/scripts/benchmark_scout_models.py`; действующее поведение — в профильных SSOT выше |
| Языки / перевод RU-EN | `docs/architecture/multilingual-support.md` | `backend/src/utils/language_utils.py`, `backend/src/services/translation_service.py` |
| Backend runtime / health / CLI bootstrap | `docs/roadmap/backend-runtime-cleanup.md` | `backend/CLAUDE.md` |
| Code deploy / DB update / rollback | `docs/operations.md` | `scripts/update_production_db.sh`, `.github/workflows/deploy-oracle.yml` |
| Frontend layout/state | `frontend/CLAUDE.md` | `docs/design-system/refero-say-briefly/UX_INVARIANTS.md`, frontend source files |
| UI visual system / redesign guardrails | `docs/design-system/refero-say-briefly/UX_INVARIANTS.md` | `docs/design-system/refero-say-briefly/README.md`, `frontend/CLAUDE.md` |

## Правила Навигации

- `docs/architecture/*` - системное поведение и design constraints (текущие SSOT).
- `docs/guides/*` - операторские команды и процедуры.
- `docs/operations.md` - релизные операции (code release / data release / rollback).
- `docs/plans/*` - только АКТИВНЫЕ handoff/starter с датой в имени (`YYYY-MM-DD-*`); завершённый или вытесненный starter сразу уезжает в `docs/archive/`.
- `docs/roadmap/*` - активные планы и обзоры; снятые с актуальности - в `docs/archive/`.
- `docs/concepts/*` - черновики продуктовых идей, не runtime-поведение.
- `docs/quality/*` - рубрики и dogfood evidence.
- `docs/design-system/*` - UI/UX SSOT и снапшоты дизайн-токенов.
- `docs/research/*` and `docs/session-logs/*` - evidence/history, not current SSOT.
- Loose top-level files in `docs/` other than this map are ad hoc artifacts unless listed below.
- `output/expert_admission/*` - generated artifacts, не ручная документация.
- `docs/archive/*` - только история; не использовать как current SSOT. Старое не удаляем - переносим сюда через `git mv` с обновлением всех ссылок.
- Журнальные записи внутри документов (AND-*, датированные dogfood, "Done"-логи) - история, а не текущее состояние. Факты об инфраструктуре (где прод, как деплоится, где БД) сверяй с кодом, `.github/workflows/` и `docs/operations.md`, а не с журналом.

## Главные SSOT

| Файл | Зачем |
| --- | --- |
| `.gemini/GEMINI.md` | Gemini compatibility entry point: общие правила в `AGENTS.md`, факты в профильных SSOT. Предыдущая версия: `docs/archive/2026-10-02-gemini-entrypoint-before-ssot-cleanup.md` (история). |
| `docs/architecture/pipeline.md` | Главный backend pipeline: Map, Resolve, Reduce, Reddit, Video, Meta-Synthesis, SSE, durable UI delivery. |
| `docs/architecture/super-passport-search.md` | Hybrid retrieval: Vector KNN, FTS5, RRF, AI Scout, punctuation hardening. |
| `docs/architecture/current-expert-roster.md` | Актуальный roster, UI-группы, source-of-truth caveats. |
| `docs/design-system/refero-say-briefly/UX_INVARIANTS.md` | Current UI shell/product guardrails: sidebar, Query Deck, result columns, source overflow, and Refero visual boundaries. |
| `docs/design-system/refero-say-briefly/README.md` | Local snapshot index for the Refero Say Briefly design system assets/tokens. |
| `AGENTS.md` | Единые project, Git, VM, release и safety-правила для всех ИИ-агентов. |
| `backend/CLAUDE.md` | Backend services, commands, config, runtime notes. |
| `frontend/CLAUDE.md` | Frontend structure, state, layout conventions. |

## Панэкс

Для обычного использования Панэкса читай `docs/guides/panex-usage.md`.

Текущая краткая модель:

- explicit-only: Панэкс вызывается только по явной просьбе;
- default response: backend `expert_digest`;
- raw/audit mode: только явно через `source_bundle`;
- exact source reveal: `panex expand`;
- real calls: `--save --receipt-json`;
- wide delivery: `--all`, `--group`, или `--experts` с 6+ experts;
- wide результат сохраняется artifact-first и читается через `panex read` / `panex export`;
- external links в постах - references-only, без auto-fetch.

Agent instruction files:

- Codex repo-local: `.codex/agents/experts_panel_researcher.toml`
- Claude repo-local: `.claude/agents/experts_panel_researcher.md`
- Codex global: `/Users/andreysazonov/.codex/agents/experts_panel_researcher.toml`

Если меняется поведение Панэкса, синхронизируй repo-local и global Codex agent.
Global copy живёт вне git.

## Expert Admission / Knowledge Matrix

SSOT: `docs/architecture/expert-admission-control.md`.

Короткая доктрина:

- semantic passport даёт ценностно-смысловой профиль эксперта;
- knowledge matrix даёт карту покрытия и стартовую механическую рекомендацию;
- overlap/gap зона не решается чисто механически;
- при сильных overlap нужен LLM/human semantic review по источникам;
- не переусложнять служебкой: держать паспорт, матрицу, report/verdict и понятный artifact trail.

Generated artifacts:

| Artifact | Зачем |
| --- | --- |
| `output/expert_admission/admission_manifest.json` | Кто принят в матрицу и где лежат паспорта/reports. |
| `output/expert_admission/knowledge_matrix/knowledge_matrix.md` | Человеческая версия матрицы. |
| `output/expert_admission/knowledge_matrix/knowledge_matrix.json` | Машинная версия матрицы. |
| `output/expert_admission/current_coverage.md` | Snapshot покрытия и caveats по данным. |
| `output/expert_admission/semantic_passports/<expert>/...` | Паспорта экспертов. |
| `output/expert_admission/candidates/<expert>/...` | Admission reports и impact/arbitration artifacts. |

Generated artifacts лучше регенерировать скриптами, а не править руками.

## Operator Guides

| Файл | Когда читать |
| --- | --- |
| `docs/guides/add-expert.md` | Добавление/удаление эксперта, DB/embedding sync на Oracle VM. |
| `docs/guides/panex-usage.md` | Как пользоваться Панэксом из чата или CLI. |
| `docs/guides/expert-scout.md` | Agentic read-only поиск по локальному корпусу (`expert-scout`). |
| `docs/guides/drift-analysis.md` | Проверка тематического drift. |
| `docs/guides/ab-testing-super-passport.md` | A/B MapReduce vs Hybrid Retrieval. |
| `docs/guides/video-hub-operator.md` | Операторский Video Hub workflow. |
| `docs/guides/add-video.md` | Короткий flow staging-онбординга; legacy wrapper отдельно обозначен как production data release. |

## UI And Design System

| Файл | Роль |
| --- | --- |
| `frontend/CLAUDE.md` | Engineering guide for the current React layout/state/components. |
| `docs/design-system/refero-say-briefly/UX_INVARIANTS.md` | Product/UX SSOT for the current UI shell and future redesign decisions. |
| `docs/design-system/refero-say-briefly/README.md` | Refero snapshot index and source coverage. |
| `docs/design-system/refero-say-briefly/DESIGN.md` | Refero source material (Design.md). |
| `docs/design-system/refero-say-briefly/tokens.css` | CSS variables snapshot from Refero. |
| `docs/design-system/refero-say-briefly/design-tokens.json` | Machine-readable design token snapshot. |

## Quality Docs

| Файл | Роль |
| --- | --- |
| `docs/quality/panex-product-quality-rubric.md` | Рубрика качества ответа Панэкса. |
| `docs/quality/expert-lens-review-rubric.md` | Рубрика качества parent-Codex Expert Lens review поверх Panex evidence. |
| `docs/quality/panex-product-quality-dogfood-2026-05-07.md` | Product-quality dogfood snapshot. |
| `docs/quality/panex-selector-expansion-dogfood-2026-05-07.md` | Selector expansion dogfood snapshot. |
| `docs/quality/panex-portable-runner-dogfood-2026-05-07.md` | Portable runner dogfood snapshot. |
| `docs/quality/2026-09-30-videohub-scout-fixes.md` | Внедрённые локальные правки, тесты и честные ограничения модельного качества. |
| `docs/quality/2026-09-30-videohub-scout-audit.md` | Дефекты и приоритеты ремонта VideoHub/Скаута, синтетические проверки и живое сравнение трёх моделей. |
| `docs/quality/2026-10-08-joey-video-repair.md` | Независимая приёмка JOEY, выпуск данных и проверки Скаута. |
| `docs/quality/2026-10-08-visual-drift-repair.md` | Разовый ручной разбор visual drift через Sol 6.1 medium после квоты MiMo и повторное продвижение данных. |
| `docs/quality/2026-10-09-joey-genjutsu-repair.md` | Staging-ремонт Genjutsu: отбор полезного, реальные workflow-ячейки, пределы экранных доказательств и приёмка Скаутом. |
| `docs/quality/2026-10-11-higgsfield-onboarding-and-scope-repair.md` | Приёмка JOEY higgsfield-ролика, ремонт объявленного `scope` для четырёх видео корпуса и статус staging/production. |
| `docs/quality/2026-10-12-scout-glm-switch.md` | Переключение дефолт-движка Скаута на GLM-5.3 Flash, механический чек-лист ответов, результаты стенда и Sol-инцидент. |
| `docs/quality/2026-10-14-opencode-v2-scout-migration.md` | Миграция Скаута на OpenCode 2: V2-плагин с `codemode: false`, маркер завершения прогона, MCP-адаптер, результаты стенда и путь отката. |

Quality docs - evidence snapshots and guardrails, not current API specs.

## Concepts, Roadmap, Archive

| Файл/папка | Статус |
| --- | --- |
| `docs/roadmap/2026-09-system-review.md` | Active roadmap: ценностные фичи и техздоровье по большому обзору 09.2026, со статусами (сделано/осталось). Начинай отсюда при планировании следующих шагов. |
| `docs/roadmap/2026-10-18-reddit-search-v2-fix-plan.md` | Active plan: развязка evidence-гейта и синтеза Reddit Search V2 фазами A–D с диффами и тестами. Перевод этапов на DeepSeek Harness и фазы A, B, C (включая A4) внедрены и замерены (разделы 0.1–0.4); остались B4 (резерв слотов на разнообразие) и задержка. Не SSOT рантайма — текущее поведение в `docs/architecture/reddit-service.md`. |
| `docs/concepts/ai-architect-mode.md` | Product concept, not runtime behavior. |
| `docs/concepts/expert-lens-global-skill.md` | Draft concept for a global Codex skill that turns Panex evidence into bounded source-grounded expert-lens critique packets. |
| `docs/roadmap/video-hub-scaling.md` | Active scaling roadmap for larger Video Hub usage. |
| `docs/archive/scout-next-steps.md` | Historical metadata-enrichment plan; removed phases are not active. |
| `docs/archive/2026-10-01-video-hub-operator-before-doc-repair.md` | Historical operator snapshot with the superseded AI Studio / Gemini Merge & Deploy instructions; current workflow is `docs/guides/video-hub-operator.md`. |
| `docs/archive/hybrid_retrieval_plan.md` | Historical implemented plan; current retrieval SSOT is `docs/architecture/super-passport-search.md`. |
| `docs/archive/*` | Historical only. Do not route new implementation from archive docs. |

## Update Checklist

| Change | Update |
| --- | --- |
| Статус пунктов обзора (фича сделана/болячка закрыта) | `docs/roadmap/2026-09-system-review.md` |
| Pipeline/model/SSE/final delivery | `docs/architecture/pipeline.md`; maybe `backend/CLAUDE.md` |
| Языковая логика / перевод / кэш переводов | `docs/architecture/multilingual-support.md` |
| Hybrid search / embeddings / FTS5 / Scout | `docs/architecture/super-passport-search.md`; maybe `docs/architecture/pipeline.md` |
| Панэкс CLI/API/subagent behavior | `docs/guides/panex-usage.md`, `docs/architecture/agent-context-api.md`, repo-local agent files, global Codex agent |
| Expert Scout behavior / boundaries | `docs/guides/expert-scout.md`, `AGENTS.md`, `.codex/skills/expert-scout/SKILL.md` |
| Личные уроки Скаута: хранение, импорт, источник цитат | `docs/guides/expert-scout.md`, `AGENTS.md`, `.codex/skills/expert-scout/SKILL.md`; приватное содержимое только в `data/personal_lessons/` |
| Expert Scout retrieval tuning (пул, свежесть, digest, соседи) и целостность ответов | `docs/guides/expert-scout.md` («Когда запускать»): сопоставимые поисковые замеры для retrieval, профильные тесты и агентные вопросы для цитирования; исторический baseline — диагностический ориентир |
| New env var | `.env.example`, `backend/CLAUDE.md`, relevant architecture doc |
| Expert roster/groups | `docs/architecture/current-expert-roster.md`, `docs/guides/add-expert.md`, frontend config if UI changes |
| Expert admission doctrine / matrix workflow | `docs/architecture/expert-admission-control.md`; this map only if navigation changes |
| Add/remove expert scripts | `docs/guides/add-expert.md` |
| Video Hub behavior | `docs/architecture/video-hub-service.md`, `docs/guides/video-hub-operator.md` |
| VideoHub metadata contract: `scope` / `scope_range_s` / `coverage` semantics | `docs/architecture/video-hub-service.md`, `docs/guides/video-hub-operator.md` (0.4), `docs/guides/add-video.md` |
| VideoHub admission gate / video matrix | `docs/architecture/expert-admission-control.md` (§16), `docs/guides/video-hub-operator.md` (0.0b, 0.4); матрицу обновлять через `/usr/local/bin/bh-matrix-merge.py --video-id <id> --apply`, не править руками и не перезаписывать полной `build_video_matrix.py` |
| Reddit behavior | `docs/architecture/reddit-service.md` |
| Frontend layout/state / UI shell | `frontend/CLAUDE.md`, `docs/design-system/refero-say-briefly/UX_INVARIANTS.md` |
| Backend runtime/health/CLI bootstrap | `docs/roadmap/backend-runtime-cleanup.md`, `backend/CLAUDE.md` |

If a file or command is removed, run `rg` over Markdown docs for stale
references and update only real hits.
