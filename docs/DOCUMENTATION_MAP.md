# Карта Документации

Status: Active
Last updated: 2026-12-26

Это навигационный слой проекта Experts Panel. Он отвечает на вопрос
«куда смотреть?», а не пересказывает содержимое всех документов.

## Новый Чат (порядок входа для ИИ-агента)

1. Прочитай `AGENTS.md` (язык, активный хост `aspire`, что работает / что заморожено, запреты).
2. Открой этот файл и выбери маршрут из таблицы **Активный контур на `aspire`** ниже.
3. Читай только профильный SSOT-документ из маршрута — не обходи весь `docs/`.
4. Если в `docs/plans/` есть свежий `*-starter.md` по твоей задаче, прочитай его перед работой:
   это handoff-промт активной работы. Завершённые стартеры лежат в `docs/archive/` и как
   текущее состояние не читаются.
5. Факты о текущем состоянии хоста, CLI, тестов и БД сверяй с кодом и `docs/operations.md`,
   а не с историческими отчётами.

## Быстрые Маршруты

### Активный контур на `aspire`

| Задача | Сначала читать | Потом, если нужно |
| --- | --- | --- |
| Операции на `aspire`, синк TG, бэкапы, CI, статус заморозки | `docs/operations.md` | `.github/workflows/ci.yml`, `.github/workflows/deploy-oracle.yml` |
| Знахарь (`znakhar`): ИИ-поиск по 21 каналу `tech + tech_business`, `matrix_map`, `comment_search`, `comments_fts` | `docs/guides/expert-scout.md` (раздел «Знахарь (`znakhar`) — контур по 21 ИИ-каналу») | `.opencode/agents/znakhar.md`, `scripts/znakhar.sh`, `.codex/skills/znakhar/`, `scripts/install_znakhar_skill.sh`, `backend/scripts/maintenance/migrate_comments_fts.py`, `backend/src/expert_comment_authors.py` |
| Expert Scout (`expert-scout`): read-only поиск по `visual` + `video_hub` + личные уроки | `docs/guides/expert-scout.md` | `backend/scripts/expert_scout.py`, `backend/src/expert_groups.py`, `.opencode/agents/expert-scout.md`, `.opencode/plugins/expert-scout-tools.ts`, `.opencode/lib/expert-scout-args.mjs`, `.codex/skills/expert-scout/`, `scripts/expert_scout.sh`, `scripts/install_expert_scout_skill.sh` |
| Личные уроки владельца для Скаута: публикация, поиск, восстановление | `docs/guides/expert-scout.md` (раздел «Личные уроки владельца») | `scripts/import_owner_lessons.py`, `backend/scripts/owner_lessons.py`; приватная копия `data/personal_lessons/` |
| Замеры качества Скаута и Знахаря (стенды, верификатор цитат) | `docs/guides/expert-scout.md` (разделы «Измерение качества», «Когда запускать») | `backend/scripts/search_probe.py`, `backend/scripts/agent_probe.py`, `backend/scripts/verify_citations.py`, `backend/tests/search_probe_fixtures.py`, `backend/tests/search_probe_baseline.json` |
| Текущий roster экспертов (26 TG-каналов + `video_hub`) и группы | `docs/architecture/current-expert-roster.md` | `backend/src/expert_groups.py`, `frontend/src/config/expertConfig.ts`, таблица `expert_metadata` |
| Добавить/удалить визуального TG-эксперта | `docs/guides/add-expert.md` | `scripts/add_new_expert.sh`, `backend/src/expert_groups.py` |
| VideoHub / TG-визуалы: полный цикл `Neon High` + `dsh-worker` (51 видео / 1334 сегм., активная очередь пуста) | `.agents/skills/videohub-dsh-worker/SKILL.md` | `/usr/local/bin/dsh-worker`; `docs/guides/video-hub-operator.md`, `docs/architecture/expert-admission-control.md` §16, `docs/guides/add-expert.md`; архив закрытой очереди: `docs/archive/2026-11-30-videohub-ingest-continuation-starter.md` |
| VideoHub: архитектура, операторский workflow и индекс корпуса | `docs/architecture/video-hub-service.md` | `docs/guides/video-hub-operator.md`, `docs/guides/add-video.md`, `docs/video-hub-index.md` |
| VideoHub: Knowledge Matrix (гейт до ingest) и watchlist кандидатов | `docs/architecture/expert-admission-control.md` (§16) | `docs/roadmap/video-hub-scaling.md`, `output/video_admission/admission_log.json`, `output/video_admission/video_matrix/video_matrix.md`; слияние: `/usr/local/bin/bh-matrix-merge.py --video-id <id> --apply` (история: `docs/archive/2026-09-20-videohub-knowledge-matrix-proposal.md`) |
| Visual Production Node Atlas (`visual_map`): интерактивная нодовая карта пайплайнов и ручейков историй | `docs/guides/visual-production-atlas.md` | `scripts/visual_map_pack.py`, `scripts/visual_map_template.html`, `output/visual_map/{graph_schema,corpus_bindings}.json`, `output/visual_map/stories/` |

### Замороженный контур (код в репо, не развёрнут на `aspire`)

> Эти документы описывают архитектуру и процедуры замороженной веб-панели,
> Panex, Веб-Скаута, Reddit Search V2, drift-анализа и UI. Их читают только при
> работе с соответствующим кодом или будущем перезапуске хоста.

| Задача | Сначала читать | Потом, если нужно |
| --- | --- | --- |
| Общая архитектура веб-панели / 10-фазный pipeline | `docs/architecture/pipeline.md` | `backend/CLAUDE.md`, `docs/roadmap/backend-runtime-cleanup.md` |
| Hybrid retrieval / Embeddings / FTS5 (панель) | `docs/architecture/super-passport-search.md` | `docs/archive/hybrid_retrieval_plan.md` (история) |
| Языки / перевод RU–EN (панель) | `docs/architecture/multilingual-support.md` | `backend/src/utils/language_utils.py`, `backend/src/services/translation_service.py` |
| Панэкс: CLI, Agent Context API, subagent | `docs/guides/panex-usage.md` | `docs/architecture/agent-context-api.md`, раздел «Панэкс» ниже |
| Веб-Скаут (GitHub Pages + API) | `docs/guides/scout-web.md` | `scout-web/`, `scripts/scout_web_api.py`, `scripts/scout-web.service` |
| Reddit Search V2: sidecar, Agent API, CLI, generic client | `docs/architecture/reddit-service.md` | `services/reddit-proxy/`, `.codex/skills/reddit-search/`, `docs/guides/reddit-search-generic-client.md`, `docs/roadmap/2026-10-18-reddit-search-v2-fix-plan.md`, `docs/research/2026-10-18-reddit-retrieval-channels.md` |
| Большая Expert Admission Matrix (read-only снимок для Знахаря) | `docs/architecture/expert-admission-control.md` | `output/expert_admission/admission_manifest.json`, раздел «Expert Admission / Knowledge Matrix» ниже |
| Drift-анализ комментариев (заморожен; Знахарь использует `comments_fts`) | `docs/guides/drift-analysis.md` | drift-скрипты в `backend/scripts/` |
| Frontend layout/state и дизайн-система Refero | `frontend/CLAUDE.md` | `docs/design-system/refero-say-briefly/UX_INVARIANTS.md`, `docs/design-system/refero-say-briefly/README.md` |
| Исторический системный обзор 09.2026 | `docs/roadmap/2026-09-system-review.md` | `docs/architecture/pipeline.md` |

## Правила Навигации

- `docs/architecture/*` — системное поведение и design constraints (текущие SSOT).
- `docs/guides/*` — операторские команды и процедуры.
- `docs/operations.md` — текущая схема на `aspire`, бэкапы, CI и исторические релизные процедуры.
- `docs/plans/*` — только АКТИВНЫЕ handoff/starter с датой в имени (`YYYY-MM-DD-*`); завершённый или вытесненный starter сразу уезжает в `docs/archive/`.
- `docs/roadmap/*` — планы и обзоры; снятые с актуальности — в `docs/archive/`.
- `docs/concepts/*` — черновики продуктовых идей, не runtime-поведение.
- `docs/quality/*` — рубрики, датированные dogfood и отчёты приёмки/ремонта (история, не SSOT).
- `docs/design-system/*` — UI/UX SSOT и снапшоты дизайн-токенов.
- `docs/research/*` и `docs/session-logs/*` — evidence/история, не current SSOT.
- `output/expert_admission/*` — сгенерированные артефакты (в `.gitignore`), не ручная документация.
- `docs/archive/*` — только история (в `.gitignore`); не использовать как current SSOT. Старое не удаляем — переносим сюда через `git mv` с обновлением ссылок.
- Журнальные записи внутри документов (`AND-*`, датированные dogfood, «Done»-логи) — история, а не текущее состояние. Факты об инфраструктуре сверяй с кодом, `.github/workflows/` и `docs/operations.md`.

## Главные SSOT и Точки Входа

| Файл | Зачем |
| --- | --- |
| `AGENTS.md` | Главные правила проекта, Git, `aspire`, активный/замороженный контур, операции и safety для всех ИИ-агентов. |
| `CLAUDE.md` | Claude compatibility entry point (ссылается на `AGENTS.md` и эту карту). |
| `.gemini/GEMINI.md` | Gemini compatibility entry point (ссылается на `AGENTS.md` и эту карту). |
| `docs/operations.md` | Текущая операторская схема на `aspire`, бэкапы, CI и статус замороженного прод-контура. |
| `docs/guides/expert-scout.md` | Единый SSOT для `expert-scout` и `znakhar` (профили, команды хелпера, верификация, стенды). |
| `docs/architecture/current-expert-roster.md` | Актуальный roster (26 TG-каналов + `video_hub`), группы и source-of-truth caveats. |
| `docs/architecture/video-hub-service.md` | VideoHub sidecar: схема данных, `scope`/`coverage` semantics, ингест. |
| `docs/architecture/pipeline.md` | Главный backend pipeline веб-панели (заморожен): Map, Resolve, Reduce, Reddit, Video, Meta-Synthesis, SSE. |
| `docs/architecture/super-passport-search.md` | Hybrid retrieval: Vector KNN, FTS5, RRF, AI Scout, punctuation hardening. |
| `docs/design-system/refero-say-briefly/UX_INVARIANTS.md` | UI/UX guardrails (замороженный фронтенд). |
| `backend/CLAUDE.md` | Backend services, commands, config, runtime notes. |
| `frontend/CLAUDE.md` | Frontend structure, state, layout conventions. |

## Operator Guides

| Файл | Статус | Когда читать |
| --- | --- | --- |
| `docs/guides/expert-scout.md` | **активен** | Agentic read-only поиск по локальному корпусу (`expert-scout` и `znakhar`). |
| `docs/guides/video-hub-operator.md` | **активен** | Операторский VideoHub workflow (пробация 0.0b, Stage 1/2, приёмка 0.4). |
| `docs/guides/add-video.md` | **активен** | Короткий flow staging-онбординга видео на `aspire`. |
| `docs/guides/add-expert.md` | **активен** | Добавление/удаление TG-эксперта и синк эмбеддингов на `aspire`. |
| `docs/guides/visual-production-atlas.md` | **активен** | Интерактивный нодовый атлас визуального корпуса (`visual_map`), разбор историй и сборка `bundle.js`. |
| `docs/guides/panex-usage.md` | заморожен | Использование Панэкса из чата или CLI (веб-панель offline). |
| `docs/guides/scout-web.md` | заморожен | Веб-Скаут (GitHub Pages + API). |
| `docs/guides/drift-analysis.md` | заморожен | Проверка тематического drift (не используется в активном контуре). |
| `docs/guides/reddit-search-generic-client.md` | заморожен | Generic-клиент Reddit Search. |
| `docs/guides/ab-testing-super-passport.md` | исторический | A/B MapReduce vs Hybrid Retrieval. |

## Панэкс (замороженный контур)

Для использования Панэкса см. `docs/guides/panex-usage.md` и `docs/architecture/agent-context-api.md`.
Краткая модель: explicit-only; default — `expert_digest`; raw/audit — `source_bundle`; exact source — `panex expand`; wide delivery (`--all`/`--group`/6+ experts) — artifact-first (`panex read`/`panex export`).

Agent instruction files:
- Codex repo-local: `.codex/agents/experts_panel_researcher.toml`
- Claude repo-local: `.claude/agents/experts_panel_researcher.md`
- Codex global (вне git): `/Users/andreysazonov/.codex/agents/experts_panel_researcher.toml`

## Expert Admission / Knowledge Matrix

SSOT: `docs/architecture/expert-admission-control.md` (для VideoHub — §16).

Сгенерированные артефакты (живут локально на `aspire`, в `.gitignore`, не правятся руками):

| Artifact | Зачем |
| --- | --- |
| `output/expert_admission/knowledge_matrix/knowledge_matrix.json` | Исторический снимок большой матрицы; используется Знахарем read-only для навигации (`matrix_map`). |
| `output/expert_admission/knowledge_matrix/knowledge_matrix.md` | Человеческая версия большой матрицы. |
| `output/expert_admission/admission_manifest.json` | Кто принят в матрицу и где лежат паспорта/отчёты. |
| `output/expert_admission/current_coverage.md` | Snapshot покрытия и caveats по данным. |
| `output/video_admission/video_matrix/video_matrix.md` | Активная Визуальная матрица VideoHub (обновляется через `bh-matrix-merge.py`). |
| `output/video_admission/admission_log.json` | Единый SSOT вердиктов по видео-кандидатам VideoHub. |
| `output/visual_map/` (`graph_schema.json`, `corpus_bindings.json`, `stories/*.json`, `bundle.js`, `index.html`) | Локальные приватные данные (включая `lesson:*`, бэкапятся ночью через `bh-db-snapshot.timer`) и собранный автономный пакет Visual Production Node Atlas (`scripts/visual_map_pack.py`). |

> **Соседний read-only проект:** интерактивный учебник-тренажёр VideoHub вынесен в отдельный каталог `/srv/bh/visual-course` (на Маке `~/Documents/Projects/visual-course`) со своим `AGENTS.md` и не хранит файлы внутри `Experts_panel`.

## UI And Design System (замороженный контур)

| Файл | Роль |
| --- | --- |
| `frontend/CLAUDE.md` | Engineering guide for the React layout/state/components. |
| `docs/design-system/refero-say-briefly/UX_INVARIANTS.md` | Product/UX SSOT for the UI shell and redesign decisions. |
| `docs/design-system/refero-say-briefly/README.md` | Refero snapshot index and source coverage. |
| `docs/design-system/refero-say-briefly/DESIGN.md` | Refero source material (`DESIGN.md`). |
| `docs/design-system/refero-say-briefly/tokens.css` | CSS variables snapshot from Refero. |
| `docs/design-system/refero-say-briefly/design-tokens.json` | Machine-readable design token snapshot. |

## Quality Docs (рубрики и исторические отчёты — не SSOT)

| Файл | Роль |
| --- | --- |
| `docs/quality/panex-product-quality-rubric.md` | Рубрика качества ответа Панэкса. |
| `docs/quality/expert-lens-review-rubric.md` | Рубрика качества Expert Lens review поверх Panex evidence. |
| `docs/quality/panex-product-quality-dogfood-2026-05-07.md` | Product-quality dogfood snapshot. |
| `docs/quality/panex-selector-expansion-dogfood-2026-05-07.md` | Selector expansion dogfood snapshot. |
| `docs/quality/panex-portable-runner-dogfood-2026-05-07.md` | Portable runner dogfood snapshot. |
| `docs/quality/2026-09-30-videohub-scout-audit.md` | Аудит VideoHub, Матрицы и Скаута; сравнение моделей. |
| `docs/quality/2026-09-30-videohub-scout-fixes.md` | Правки после аудита VideoHub/Скаута и ремонт 16 исторических видео. |
| `docs/quality/2026-10-02-ci-repair.md` | Ремонт общего CI: независимые от корпуса Scout-тесты. |
| `docs/quality/2026-10-02-mimo-video-onboarding-review.md` | Ремонт и приёмка тройки MiMo (`AgUATWAOaKY`, `cCDn0Z6AdmM`, `FJfMTvZvX7w`). |
| `docs/quality/2026-10-02-reddit-v2-audit.md` | Ревью качества Reddit V2 и предложения по моделям. |
| `docs/quality/2026-10-02-reddit-v2-evidence-fixes.md` | Финальные правки evidence/цитат Reddit V2. |
| `docs/quality/2026-10-02-scout-reliability-fixes.md` | Ремонт надёжности Скаута и компактные карточки. |
| `docs/quality/2026-10-02-yapper-music-video-onboarding.md` | Онбординг Yapper (`mbEo8tn2BZA`). |
| `docs/quality/2026-10-04-mimo-trio-repair.md` | Ремонт тройки MiMo (`CAWnlOJbSX4`, `xZx5940qoKE`, `0d8pqU8JRrY`). |
| `docs/quality/2026-10-08-joey-video-repair.md` | Независимая приёмка JOEY (`fMU7Ku8ma4A`). |
| `docs/quality/2026-10-08-visual-drift-repair.md` | Разовый ручной разбор visual drift (история). |
| `docs/quality/2026-10-09-joey-director-repair.md` | Приёмка JOEY Director (`5dWgZDka3Ww`). |
| `docs/quality/2026-10-09-joey-genjutsu-repair.md` | Ремонт и приёмка JOEY Genjutsu (`yNMPr6oBozg`). |
| `docs/quality/2026-10-10-joey-skills-review.md` | Ремонт и приёмка JOEY Claude skills (`4TXaAnittHs`). |
| `docs/quality/2026-10-11-higgsfield-onboarding-and-scope-repair.md` | Приёмка JOEY higgsfield (`sVib0X-PvsY`) и ремонт `scope`-метаданных. |
| `docs/quality/2026-10-12-scout-glm-switch.md` | Переключение дефолт-движка Скаута на GLM-5.3 Flash и чек-лист ответов. |
| `docs/quality/2026-10-14-opencode-v2-scout-migration.md` | Миграция плагина и рантайма Скаута на OpenCode 2. |
| `docs/quality/2026-10-17-loueh3dzlro-onboarding-report.md` | Онбординг JOEY `LOUEH3DzLro` и ремонт кадров. |
| `docs/quality/2026-10-19-video-hub-october-wave-and-frame-repair.md` | Октябрьская волна VideoHub (пробация 47 роликов, ремонт 604 кадров). |

## Concepts, Roadmap, Archive

| Файл/папка | Статус |
| --- | --- |
| `docs/roadmap/video-hub-scaling.md` | **Active roadmap**: масштабирование VideoHub и watchlist кандидатов на ingest. |
| `docs/roadmap/2026-09-system-review.md` | Замороженный контур веб-панели: системный обзор 09.2026 со статусами. |
| `docs/roadmap/2026-10-18-reddit-search-v2-fix-plan.md` | Замороженный контур Reddit V2: план фаз A–D и замеры (`dsh`-движок). |
| `docs/roadmap/backend-runtime-cleanup.md` | Замороженный контур backend runtime/health/CLI bootstrap. |
| `docs/concepts/ai-architect-mode.md` | Product concept, не runtime. |
| `docs/concepts/expert-lens-global-skill.md` | Черновик концепта Expert Lens поверх Panex. |
| `docs/archive/*` | Только история (в `.gitignore`). Не использовать как текущий SSOT. |

## Update Checklist

| Изменение | Что обновить |
| --- | --- |
| Expert Scout / Знахарь (`znakhar`): поведение, границы, команды | `docs/guides/expert-scout.md`, `AGENTS.md`, `.codex/skills/expert-scout/SKILL.md` / `.codex/skills/znakhar/SKILL.md`, `.opencode/agents/` |
| Личные уроки Скаута: хранение, импорт, источник цитат | `docs/guides/expert-scout.md`, `AGENTS.md`, `.codex/skills/expert-scout/SKILL.md`; приватное содержимое только в `data/personal_lessons/` |
| Expert Scout / Знахарь retrieval tuning и целостность ответов | `docs/guides/expert-scout.md` («Когда запускать»): сопоставимые замеры для retrieval, профильные тесты |
| Операции на `aspire`, синк TG, бэкапы, CI | `docs/operations.md`, `AGENTS.md` |
| Expert roster/groups | `docs/architecture/current-expert-roster.md`, `docs/guides/add-expert.md`, `backend/src/expert_groups.py` |
| VideoHub behavior и `scope` / `coverage` контракт | `docs/architecture/video-hub-service.md`, `docs/guides/video-hub-operator.md` (0.4), `docs/guides/add-video.md` |
| VideoHub admission gate / video matrix | `docs/architecture/expert-admission-control.md` (§16), `docs/guides/video-hub-operator.md` (0.0b, 0.4); слияние: `/usr/local/bin/bh-matrix-merge.py --video-id <id> --apply` |
| Visual Production Node Atlas (`visual_map`): схема нод, упаковщик, шаблон, истории | `docs/guides/visual-production-atlas.md`, `.agents/skills/videohub-dsh-worker/SKILL.md` (Контур D); сборка: `backend/.venv/bin/python scripts/visual_map_pack.py` (приватные данные только в gitignored `output/visual_map/`) |
| New env var | `.env.example`, `backend/CLAUDE.md`, профильный architecture doc |
| Замороженный контур (веб-панель / Panex / Reddit / UI) | профильные SSOT (`pipeline.md`, `super-passport-search.md`, `multilingual-support.md`, `panex-usage.md`, `agent-context-api.md`, `reddit-service.md`, `UX_INVARIANTS.md`, `frontend/CLAUDE.md`) |

Если файл или команда удалены/перенесены, проверь ссылки по Markdown-докам через
`git grep` (или `rg`) и обнови реальные вхождения.
