# Experts Panel operations

Status: Active
Last updated: 2026-12-26

> **Состояние на 2026-11-28.** Панель нигде не развёрнута. `oracle-work`
> терминирован OCI 28 октября, `82.70.251.73` мёртв, а
> `expa.beyondhorizon.dev` всё ещё указывает на него. Корпус и инструменты
> перенесены на `aspire` (`/srv/bh/Experts_panel`), но production checkout,
> сервис `panel`, `/health` и Docker на `aspire` отсутствуют. Инструкции ниже
> описывают прежнюю схему деплоя и станут выполнимыми только после решения
> владельца о новом хосте. Решение на 2026-11-28: панель пока не разворачиваем.
> Push в `main` больше не запускает деплой: `.github/workflows/deploy-oracle.yml`
> переведён в ручной режим (`workflow_dispatch`) до появления нового хоста.

## Текущая схема на aspire (2026-12-26)

Основной рабочий чекаут и единственный корпус: `/srv/bh/Experts_panel` на
`aspire`. Разработка, обновление Telegram-каналов (`visual` и 21 ИИ), коммиты и
`git push` идут прямо с `aspire`; Mac используется как клиент `expert-scout` и
`znakhar` и резервный `git pull`. Отдельной production-панели, контейнера
`panel` и второй БД нет.

| Задача | Статус | Как |
| --- | --- | --- |
| Scout по визуалам (`visual` + `video_hub` + `personal-lessons`) | **работает** | с Мака `expert-scout "<вопрос>"` → на `aspire` `/usr/local/bin/expert-scout` |
| Знахарь по 21 ИИ-каналу (`tech` + `tech_business`, `scope="ai"`) | **работает** | с Мака `znakhar "<вопрос>"` → на `aspire` `/usr/local/bin/znakhar` |
| Telegram-синк визуалов (`--scope visual`) | **работает** | `sync_channel_multi_expert.py --scope visual` + `embed_posts.py --continuous` (без drift) |
| Telegram-синк 21 ИИ-канала (`tech` + `tech_business`) | **работает** | после снимка `bh-db-snapshot.service`: `sync_channel_multi_expert.py --scope tech` + `--scope tech_business` + `embed_posts.py --continuous` (без drift; триггеры `comments_fts` индексируют комментарии автоматически) |
| VideoHub ingest | **работает** | протокол `.agents/skills/videohub-dsh-worker/SKILL.md` (`Neon High` + `/usr/local/bin/dsh-worker` на `opencode-go/deepseek-v4.1-flash`) или `bh-ingest check/fetch/stage1`; артефакты в `output/video_ingest/<id>` |
| Импорт видео в корпус | **работает** | `import_video_json.py` + `embed_posts.py --continuous --receipt ...` |
| Визуальная матрица (Video Matrix) | **работает** | `/usr/local/bin/bh-matrix-merge.py --video-id <id> --apply` (полный `bh-ingest matrix` пишет только копию для инспекции; рабочий файл не перезаписывается) |
| Visual Production Node Atlas (`visual_map`) | **работает** | `backend/.venv/bin/python scripts/visual_map_pack.py` → `output/visual_map/{index.html,bundle.js}` (SSOT: `docs/guides/visual-production-atlas.md`) |
| Онбординг нового визуального TG-эксперта | **работает** | лёгкий гейт через Скаут + `creative_multimodal` → `scripts/add_new_expert.sh` → добавить в `backend/src/expert_groups.py` (`visual`) → `embed_posts.py --continuous` |
| Drift-анализ комментариев | **заморожено** | не используется (Знахарь ищет напрямую по `comments_fts`, `025_comments_fts.sql`) |
| Пересборка большой Expert Admission Matrix | **заморожено** | исторический снимок `knowledge_matrix.json` используется Знахарем read-only как навигация (`matrix_map`) |
| Веб-панель, Веб-Скаут, Panex, Reddit Search | **заморожено / не развёрнуты** | код сохранён в репо; деплоя нет |

Снимки БД, матриц и разметки `visual_map`: `bh-db-snapshot.timer` (`/usr/local/bin/bh-db-snapshot.sh`), 04:30 CET, в `/srv/bh/backups/daily`; `oracle-micro-2` забирает их в 05:00 в `~/backups/experts`. Архив `matrices-YYYYMMDD.tar.gz` включает текстовые `.json`/`.md` из `output/expert_admission/knowledge_matrix`, `output/video_admission` и `output/visual_map` (`graph_schema.json`, `corpus_bindings.json`, `stories/*.json`, без медиа и кадров).

Соседний read-only проект `/srv/bh/visual-course` (зеркало на Маке `~/Documents/Projects/visual-course`, интерактивный учебник по VideoHub) живёт отдельно со своим `AGENTS.md` и в состав `Experts_panel` не входит.

Правила: не запускай `update_production_db.sh`, `deploy_video.sh` и `git push`
как «деплой» — production-хоста нет. Данные меняются в staging-БД на `aspire`,
снимок делает таймер.

Актуальная операторская схема для ИИ-агента. Исторически все команды
разработки и maintenance выполнялись из VM checkout
`/home/ubuntu/apps/experts-panel/dev`; этот хост терминирован (см. баннер выше).
Production checkout `app` вручную не редактируется.

## Code release: `выкатывай` (историческая процедура)

Панель нигде не развёрнута, а `deploy-oracle.yml` переведён в
`workflow_dispatch`. Сейчас code release — это commit + push в `main` (CI), без
деплоя. Раздел сохранён для будущего production-хоста.

1. В рабочем чекауте проверь Git-состояние и нужные тесты.
2. Убедись, что commit содержит только файлы задачи и не содержит секретов,
   SQLite, backups, логов или локальных артефактов.
3. Push `main` запускает `.github/workflows/ci.yml`, но не деплой.
4. Когда появится новый хост: вернуть push-триггер в `deploy-oracle.yml`,
   обновить пути и секреты, затем возобновить шаги 4–5 прежней процедуры
   (production checkout, сборка `panel` и `reddit-proxy`, проверка `/health`).

Перед релизом, который трогает Reddit-роли, проверь предусловие движка `dsh`
(см. «Reddit Search V2: движок `dsh` в контейнере панели» ниже): без него
сборка пройдёт, а Reddit-поиск в проде будет деградировать.

## Reddit Search V2: движок `dsh` в контейнере панели

> **2026-11-28:** раздел описывает прежний контейнер `panel`. Сейчас Reddit
> Search не развёрнут; оставлено для будущего production-хоста.
> Интерактивный `dsh` CLI при этом установлен на `aspire`
> (а headless-воркер `/usr/local/bin/dsh-worker` используется в VideoHub ingest
> на `opencode-go/deepseek-v4.1-flash`, с бэкапом `commandcode`), но Reddit
> Search он не включает: hosted API по-прежнему отсутствует.

Все Reddit-роли (формулировка запроса, Scout-план, answerability-судья,
reflection-репланер, синтез) идут через локальный CLI `dsh --profile headless`.
Автофолбэка между движками нет: если `dsh` или ключ недоступны, поиск
деградирует (судья без оценок, синтез может отказать), а не переключается молча
на Gemini. Поэтому у образа панели есть жёсткие предусловия:

| Что | Где живёт | Как попадает |
| --- | --- | --- |
| CLI `dsh` (пинованный) | образ панели | `Dockerfile`: `ARG DSH_VERSION`, npm-пакет `@deepseek-ai/dsh` |
| профиль `headless` | образ панели | `backend/deploy/dsh/profile-headless/` → `$DSH_HOME/profiles/headless` |
| tool-free оверлей | образ панели | `backend/deploy/dsh/reddit-llm.patch.yml` (в образе `/app/deploy/dsh/reddit-llm.patch.yml`, путь в `DSH_PATCH_PATH`) |
| ключ CommandCode | `.env.panel` на VM | `COMMANDCODE_API_KEY=…` — тот же ключ, что лежит в `~/.dsh/.credentials.yaml` |

Версия CLI меняется только через `ARG DSH_VERSION` в `Dockerfile` и повторный
деплой; файлы профиля в репозитории — копия слоя, который создаёт сам CLI, и
должны оставаться совместимыми с этой версией.

Проверка после релиза (ключ не печатается, значение читает сам `dsh`):

```bash
cd ~/apps/experts-panel
sudo docker compose -f docker-compose.vm.yml --env-file .env.panel exec panel sh -lc \
  'printf "%s" "{\"task\":\"Reply with exactly: OK\"}" | dsh --profile headless --patch "$DSH_PATCH_PATH" --json - | tail -2'
```

Ожидаемый вывод — событие `final` со словом `OK`. Если `dsh: not found` или
ошибка ключа — в проде Reddit Search V2 работать не будет; быстрый откат:
`REDDIT_LLM_BACKEND=gemini` и `REDDIT_SYNTH_BACKEND=gemini` в `.env.panel` +
`docker compose ... up -d` (возвращает прежний движок без отката образа).

## Общий CI

Общий CI (`.github/workflows/ci.yml`) независим от deploy workflow. Backend
проверяется на чистом runner с фиктивными ключами и пустой тестовой БД:
`python -m pytest tests -q --tb=short` из `backend`. Обычные Scout-тесты
используют искусственные данные; проверка настоящих fixture keys и поисковых
метрик требует отдельного `SEARCH_PROBE=1` и рабочего dev-корпуса
([поисковый стенд](guides/expert-scout.md)). Не копируй рабочую БД в CI.

Для MCP contract test CI устанавливает Bun 1.4.2 и зависимости `.opencode`
через `npm ci --prefix .opencode --ignore-scripts`. В CI отсутствие Bun —
ошибка, а не незаметный пропуск проверки. Итоговое задание CI завершается
успешно только при успехе всех пяти проверочных заданий.

## Веб-Скаут

Отдельная статическая страница и API публикуются по
[процедуре Веб-Скаута](guides/scout-web.md). Обычный workflow Панели
не перезапускает `scout-web.service` и не публикует GitHub Pages.
Это code release, без обновления production DB.

## Data release: `обнови базу`

Для агентской работы текущий режим анализа задаёт
[drift guide](guides/drift-analysis.md#режим-работы-агента-codex). Полный скрипт
ниже включает вызов OpenCode; в режиме Codex подготовку и смысловую проверку
выполняй под контролем агента, а завершённую staging-БД публикуй upload-only.
Этот режим не повторяет sync, migrations, embeddings и анализ: они должны быть
завершены и проверены до продвижения базы.

Сейчас production-БД нет, поэтому «data release» = обновление staging-БД на
`aspire` и снимок. Production-часть прежнего скрипта невыполнима: каталога
`/home/ubuntu/apps/experts-panel` на этом хосте нет.

Рабочая последовательность на `aspire` (долгие шаги — в tmux):

```bash
cd /srv/bh/Experts_panel

# 0. Ручной снимок перед изменениями
sqlite3 backend/data/experts.db ".backup 'backend/data/backups/manual_$(date +%Y%m%d_%H%M%S).db'"

# 1. Telegram-синк визуалов (TELEGRAM_API_ID/HASH/SESSION_NAME настроены в backend/.env)
backend/.venv/bin/python backend/sync_channel_multi_expert.py --scope visual

# 2. Эмбеддинги новых постов и видео-сегментов
backend/.venv/bin/python backend/scripts/embed_posts.py --continuous

# Drift-анализ комментариев осознанно отключён в текущем контуре
```

Отдельного runner'а миграций нет: они применяются функцией внутри
`update_production_db.sh`, который на `aspire` не запускается. Если меняется
схема, сначала добавить безопасный staging-only запуск, а не применять SQL
вручную.

Историческая процедура (не выполняется): `update_production_db.sh` работал со
staging-БД `dev/backend/data/experts.db`, выполнял sync, migrations, embeddings
и drift, проверял SQLite, создавал production backup, атомарно заменял
`/home/ubuntu/apps/experts-panel/data/experts.db`, перезапускал `panel` и ждал
успешный `/health`.

Не запускай pipeline из `app`, с Mac или как тест. Не совмещай его с code
release. Перед стартом проверь наличие `dev/backend/.env`, Python 3.11 venv,
staging-БД, свободное место и отсутствие второго DB update процесса. Не выводи
содержимое `.env`.

Перед каждым data release сверь весь staging-каталог VideoHub через read-only
`backend/.venv/bin/python backend/scripts/expert_scout.py videos --json` с
предыдущим выпущенным составом. Проверь приёмку новых или отремонтированных
роликов и соответствие их финальных файлов receipt. Даже scoped visual и
upload-only переносят всю staging-БД: незавершённый соседний онбординг также
попадёт в production. `searchable` подтверждает индексы, но не заменяет
содержательную приёмку.

Безопасная read-only проверка staging-БД (без production-путей):

```bash
cd /srv/bh/Experts_panel
sqlite3 backend/data/experts.db "PRAGMA integrity_check;"
backend/.venv/bin/python backend/scripts/expert_scout.py videos --json >/dev/null
```

Исторический `./scripts/update_production_db.sh --check` не запускается: скрипт
рассчитан на production-каталог, которого на `aspire` нет. Его особенность —
режим выбирается по первому аргументу, поэтому `--scope visual --check` запустил
бы настоящее обновление, а не проверку.

Режим `DB_UPLOAD_ONLY=1` и wrapper `deploy_video.sh` тоже относятся к прежнему
production-контуру и сейчас не выполняются: они заменяли production DB и
перезапускали `panel`. Основной VideoHub workflow — импорт в staging и матрица —
описан в [руководстве](guides/add-video.md); production-шага в нём нет.

## Scoped update: `обнови базу по визуалам`

Обновление только группы `visual` (`strangedalle`, `acidcrunch`, `cgevent`,
`neyrograph`, `iideyalogiya`) на staging-БД `aspire`:

```bash
cd /srv/bh/Experts_panel
sqlite3 backend/data/experts.db ".backup 'backend/data/backups/manual_$(date +%Y%m%d_%H%M%S).db'"
backend/.venv/bin/python backend/sync_channel_multi_expert.py --scope visual
backend/.venv/bin/python backend/scripts/embed_posts.py --continuous
```

- **Scoped:** sync ограничен группой `visual` из `backend/src/expert_groups.py`.
  Drift-анализ комментариев в текущем контуре не запускается.
- **Эмбеддинги** идут по всей БД на `aspire`, поэтому новые посты и новые
  видео-сегменты получают векторы за один проход. Отдельного production-шага нет.
- Учётные данные `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_SESSION_NAME`
  настроены в `backend/.env` (сессия: `backend/data/telegram_fetcher.session`, 0600).
- Историческая команда `update_production_db.sh --scope visual` не выполняется:
  production-хоста и каталога `/home/ubuntu/apps/experts-panel` нет.

## Scoped update: `обнови базу по ИИ` (Знахарь)

Регулярное обновление 21 ИИ-канала (`tech` + `tech_business`) на рабочей БД
`aspire` (рекомендуемый ритм — раз в 2–4 недели, только по явной команде
владельца и после свежего снимка БД):

```bash
cd /srv/bh/Experts_panel
sqlite3 backend/data/experts.db ".backup 'backend/data/backups/manual_$(date +%Y%m%d_%H%M%S).db'"
backend/.venv/bin/python backend/sync_channel_multi_expert.py --scope tech
backend/.venv/bin/python backend/sync_channel_multi_expert.py --scope tech_business
backend/.venv/bin/python backend/scripts/embed_posts.py --continuous
```

- Drift-анализ комментариев отключён; триггеры `comments_fts` индексируют новые
  комментарии автоматически при синке.

## Health и rollback (историческая процедура)

Runtime-панели нет, `/health` проверять нечего. Снимки staging-БД лежат в
`/srv/bh/backups/daily` (10 дней) и в `~/backups/experts` на `oracle-micro-2`
(14 дней, weekly/monthly). Восстановление — только по явной команде владельца:
остановить процессы, которые пишут в БД, распаковать снимок, проверить
`PRAGMA integrity_check`, затем перезапустить ingest/Scout.

Прежний rollback `update_production_db.sh --rollback` не выполняется:
production DB и контейнера `panel` нет.
