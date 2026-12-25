# Experts Panel: правила для ИИ-агентов

Андрей всегда запускает агента из корня проекта. Не проси его выполнять Git,
Docker, SSH или диагностические команды: технические проверки делает агент.

## Язык общения: только русский или английский

Вся коммуникация агента — ответы пользователю, прогресс-ноты между вызовами
инструментов, комментарии в коде, commit message и документация — пишется
**только на русском или на английском**. Китайский, японский, корейский и
любые другие языки запрещены, включая короткие технические заметки и
автоматические сообщения о прогрессе. Если заметил, что написал на другом
языке, немедленно исправь текст и продолжай на русском или английском.

(Language rule: All agent communication — user-facing replies, progress notes
between tool calls, code comments, commit messages and documentation — must
be written **only in Russian or English**. Chinese, Japanese, Korean and any
other language are forbidden, including short technical notes and automatic
progress messages. If you notice you wrote in another language, fix the text
immediately and continue in Russian or English.)

## Рабочее место и активный контур (обновлено 2026-12-26)

- **Основной и единственный рабочий хост:** `aspire:/srv/bh/Experts_panel` —
  здесь ведётся разработка, живут корпус `backend/data/experts.db`, CLI
  `expert-scout` и `znakhar`, обновление Telegram-каналов (`visual` и 21 ИИ),
  VideoHub ingest, Визуальная матрица и `data/personal_lessons/`. Коммиты и
  `git push` в `main` выполняются прямо с `aspire` (write deploy key
  `github-experts-panel`).
- **Mac `~/Documents/Projects/Experts_panel`:** клиент для запуска
  `expert-scout` (`~/.local/bin/expert-scout`) и `znakhar`
  (`~/.local/bin/znakhar`) и резервная копия по `git pull` при необходимости;
  постоянная разработка на Маке не ведётся.
- **Активный контур на `aspire`:**
  1. **`expert-scout`** (по умолчанию: 5 TG-каналов `visual` + `video_hub` +
     `personal-lessons`; модель в `/usr/local/bin/expert-scout`) и **`znakhar`**
     (по умолчанию: 21 ИИ-канал `tech` + `tech_business`, `scope="ai"`,
     `matrix_map`, `comment_search`/`comments_fts`; модель в
     `/usr/local/bin/znakhar`, обе на `opencode-go/deepseek-v4.1-flash#high`).
  2. Обновление Telegram-каналов (`visual` и 21 ИИ `tech` + `tech_business`):
     только свежие посты, комментарии (триггеры `comments_fts` индексируют их
     автоматически) и эмбеддинги (`sync_channel_multi_expert.py` +
     `embed_posts.py --continuous`), **без drift-анализа комментариев**.
  3. Ингест YouTube-роликов (`bh-ingest`) + Визуальная матрица
     (`bh-matrix-merge.py`), интерактивный нодовый атлас пайплайнов
     `visual_map` (`scripts/visual_map_pack.py`, SSOT:
     `docs/guides/visual-production-atlas.md`) и онбординг новых визуальных
     TG-каналов (лёгкий гейт через Скаут + визуальная таксономия
     `creative_multimodal`).
  4. Ежедневные бэкапы БД, матриц и JSON-файлов `visual_map` на
     `oracle-micro-2` (`bh-db-snapshot.timer`).
- **Соседний read-only проект (`visual-course`):** интерактивный учебник-тренажёр
  по практикам VideoHub вынесен из `Experts_panel` в отдельный соседний каталог
  `/srv/bh/visual-course` (на Маке — `~/Documents/Projects/visual-course`) со
  своим `AGENTS.md`. Он только читает корпус `Experts_panel`; файлы курса внутри
  `Experts_panel` не хранятся.
- **Замороженный контур** (код сохранён в репо, не развёрнут и не поддерживается):
  веб-панель, Panex, Веб-Скаут, Reddit Search V2, drift-анализ комментариев и
  пересборка старой большой Expert Admission Matrix (сохранённый снимок
  `knowledge_matrix.json` используется Знахарем только как read-only навигация).
- Бывший `oracle-work` терминирован 2026-10-28; `/home/ubuntu/apps/experts-panel/dev`
  сохранился только как данные в покое на `/mnt/oracle-work` (`oracle-micro-2`).
- GitHub `shao3d/Experts_panel`, ветка `main` — источник истины для commits.
- В один момент времени пишет только один checkout (по умолчанию `aspire`).

Перед работой сам проверь Git-состояние. Не трогай незнакомые изменения и не
используй `reset --hard`, `clean`, rebase общей `main` или force-push.

## Expert Scout и Знахарь (agentic read-only поиск по корпусу)

Владелец явно разрешил отдельный контур: агент-«скаут» может **только читать**
локальный dev-корпус `backend/data/experts.db` через
`backend/scripts/expert_scout.py` (открытие `mode=ro`, `PRAGMA query_only=ON`,
изоляция по `expert_id`, без записи, копирования и печати секретов), а также
опубликованные личные уроки из приватного `data/personal_lessons/` через
read-only команды того же хелпера. Это узкое исключение к запрету на чтение
баз данных и личных уроков из раздела ниже — только для `expert-scout` и
`znakhar`. Уроки владельца в ответе отделяются от материалов внешних экспертов.

Запуск с Мака одной командой (на `aspire` — `/usr/local/bin/expert-scout` и `/usr/local/bin/znakhar`):

```bash
expert-scout "<вопрос>"   # 5 TG-каналов visual + video_hub + личные уроки
znakhar "<вопрос>"        # 21 ИИ/Tech & Business TG-канал (tech + tech_business)
```

- **Expert Scout (`expert-scout`)** — фраза «задействуй Скаута …» маршрутизируется
  скиллом `.codex/skills/expert-scout/` (установка:
  `scripts/install_expert_scout_skill.sh`, на Маке — с `--with-shim`). По умолчанию
  использует `search --scope default` (1 запрос эмбеддинга на `visual` +
  `video_hub` + компактное оглавление `lessons.toc`); для VideoHub также доступны
  фильтры `--author` и `--cell` (`matrix_cells`).
- **Знахарь (`znakhar`)** — фраза «задействуй Знахаря …» маршрутизируется
  скиллом `.codex/skills/znakhar/` (установка:
  `scripts/install_znakhar_skill.sh`, на Маке — с `--with-shim`). По умолчанию
  использует `scope="ai"` (`tech` + `tech_business`, без визуалов, `video_hub` и
  личных уроков), навигационную карту `matrix_map` (не доказательство),
  BM25-поиск по комментариям `comment_search` (`comments_fts`) и верификацию
  ссылок `expert:msg#c<id>`.

Под капотом: Mac-shim (`~/.local/bin/expert-scout` / `~/.local/bin/znakhar`) →
SSH на `aspire` → `scripts/expert_scout.sh` (`scripts/znakhar.sh` передаёт
`EXPERT_SCOUT_AGENT=znakhar`) → headless OpenCode (по умолчанию в скрипте
GLM-5.3 Flash; на `aspire` — `opencode-go/deepseek-v4.1-flash#high`) → plugin tool `scout`
→ read-only хелпер `backend/scripts/expert_scout.py`. Профиль `sol`
(Codex/MCP-адаптер) — только явное сравнение для `expert-scout` (для `znakhar`
`sol` запрещён fail-closed).

У агента нет shell (bash запрещён полностью): единственный инструмент —
read-only `scout` из плагина `.opencode/plugins/expert-scout-tools.ts` +
allowlist `.opencode/lib/expert-scout-args.mjs`, который запускает хелпер
argv-массивом без shell. Каждый прогон автоматически проходит проверку
целостности (`backend/scripts/verify_citations.py`): источники и комментарии
`#c<id>` должны существовать и быть полностью прочитаны; цитаты проверяются по
локально указанному источнику. При исправимом `partial` обёртка делает 1
короткий шаг авто-починки в той же OpenCode-сессии
(`EXPERT_SCOUT_AUTO_REPAIR=1`).

SSOT обоих профилей, команд хелпера, проверок и таблицы «Когда запускать» —
`docs/guides/expert-scout.md`. Новый ролик не требует полного исторического
поискового прогона. Для правок retrieval нужны сравнимые замеры; подтверждённая
регрессия правки = откат. Документация и отчётность стенда проверяются локально
без повторных вызовов моделей. Запрещено: писать в корпус, копировать/выгружать
БД, выводить секреты.

(Expert Scout / Znakhar rule: the owner authorized a narrow read-only exception —
`expert-scout` and `znakhar` may read the local corpus and published private owner
lessons through `backend/scripts/expert_scout.py` only. The agent has no shell
access: its single tool is the read-only `scout` plugin tool which spawns the
helper with an argv array, no shell. Never write to the corpus, never copy or dump
the database, never print secrets. Run from Mac as `expert-scout "<question>"` or
`znakhar "<question>"`, or on `aspire` via `/usr/local/bin/expert-scout` /
`/usr/local/bin/znakhar`.)

## Операции владельца

### Активные регулярные операции на `aspire`

#### `обнови базу по визуалам`

Обновляются только свежие посты Telegram-группы `visual` + пересчитываются
эмбеддинги (**без drift-анализа**; `backend/data/experts.db` на `aspire` и есть
рабочий корпус). Запускай только после явной команды владельца и свежего снимка
БД (`bh-db-snapshot.service`, см. `docs/operations.md`):

```bash
backend/.venv/bin/python backend/sync_channel_multi_expert.py --scope visual
backend/.venv/bin/python backend/scripts/embed_posts.py --continuous
```

#### `обнови базу по ИИ` (Знахарь)

Регулярная data-операция на `aspire` для 21 ИИ-канала (`tech` + `tech_business`),
рекомендуемый ритм — раз в 2–4 недели (**без drift-анализа**; триггеры
`comments_fts` индексируют новые комментарии автоматически). Запускай только
после явной команды владельца и свежего снимка БД (`bh-db-snapshot.service`):

```bash
backend/.venv/bin/python backend/sync_channel_multi_expert.py --scope tech
backend/.venv/bin/python backend/sync_channel_multi_expert.py --scope tech_business
backend/.venv/bin/python backend/scripts/embed_posts.py --continuous
```

### Релизные команды (Git / исторический prod-контур)

- **`выкатывай`** — сейчас на `aspire` это проверки → commit → push `main` →
  GitHub Actions CI (`.github/workflows/ci.yml`), **без деплоя**, т.к.
  production-хоста веб-панели нет (`deploy-oracle.yml` в ручном режиме). Перед
  push всегда требуется явная команда владельца.
- **`обнови базу`** *(заморожено — нет Oracle production-хоста)* — историческая
  команда data release через `scripts/update_production_db.sh` из бывшей VM `dev`
  (см. `docs/operations.md`). Не запускай на `aspire`.
- Команды `проверь`, `разберись`, `подготовь` не разрешают commit, push, deploy,
  restart или изменение БД. `зафиксируй` разрешает только commit.

## Reddit Search (замороженный контур; обязательный механизм при наличии API)

> **Статус:** веб-панель и hosted `reddit-proxy` не развёрнуты (Oracle VM
> терминирована 2026-10-28), поэтому сейчас `reddit-search` вернёт ошибку
> недоступности API. Правило ниже остаётся обязательным при работе с Reddit
> после восстановления хоста.

Когда пользователь просит поискать что-то на Reddit, узнать мнение
практикующего сообщества или проверить обсуждения — используй ТОЛЬКО
официальный механизм Experts Panel, команду:

```bash
reddit-search "<вопрос пользователя>"          # обычный поиск
reddit-search "<вопрос>" --recent              # свежие данные (последние темы)
reddit-search --json "<вопрос>"                # машиночитаемый вывод
reddit-search --doctor                         # проверка доступности API
```

Команда глобальная (`~/.local/bin/reddit-search`), работает из любой
директории. Правила интерпретации:

- `status: completed` — покажи синтез и 2–5 реальных Reddit-ссылок из вывода;
- `status: abstained` — честно скажи, что надёжных обсуждений не найдено;
  НЕ дополняй ответ выдумками или общими знаниями;
- exit code 1 — техническая ошибка (нет токена, API недоступен, таймаут);
  сообщи о ней как о технической проблеме, не выдавай за отсутствие
  результатов.

Запрещено: вызывать `reddit-proxy` напрямую, запускать pipeline локально,
читать/печатать/копировать токен `AGENT_CONTEXT_API_TOKEN`. SSOT:
`docs/architecture/reddit-service.md` (разделы "Agent-facing API",
"CLI-граница").

(Reddit Search rule: currently frozen/offline with the hosted panel. Whenever
the user asks to search Reddit, always use the official `reddit-search` CLI —
never call `reddit-proxy` directly, never run the pipeline locally, never print
`AGENT_CONTEXT_API_TOKEN`. Report `completed` with real links, `abstained`
honestly, and exit code 1 as a technical failure.)

## Проектные ограничения

- Не читай, не печатай, не копируй и не коммить секреты, `.env`, ключи, токены,
  базы данных, backups, логи и временные результаты. Единственное исключение —
  read-only `expert-scout` и `znakhar` по корпусу (см. раздел выше).
- Все запросы к данным эксперта сохраняют изоляцию по `expert_id`.
- Синтез модели не является источником; ответы должны опираться на реальные
  материалы экспертов.
- Для документации действуй по разделу «Документация» ниже.
- Для UI соблюдай `docs/design-system/refero-say-briefly/UX_INVARIANTS.md`.

## Документация

Навигация: начинай с `docs/DOCUMENTATION_MAP.md` — там таблица маршрутов
«вопрос → документ» (активный и замороженный контуры разделены), семантика
папок и Update Checklist «изменение → что править». Читай только профильный
SSOT из маршрута, не весь `docs/`.

Конвенции ведения документации:

- **SSOT-принцип**: один факт живёт в одном документе. Остальные ссылаются на
  него, а не дублируют содержимое. Меняешь факт — правишь его SSOT и
  проходишься по Update Checklist карты.
- **Шапка**: у каждого активного документа — `Status` и `Last updated`
  (YYYY-MM-DD). Обновил документ — обнови дату.
- **Папки**: `architecture/` — текущее системное поведение (SSOT);
  `guides/` — операторские процедуры; `operations.md` — релизные операции;
  `plans/` — только активные handoff/starter с датой в имени; `roadmap/` —
  активные планы и обзоры; `quality/` — рубрики и датированные
  dogfood-снапшоты; `concepts/` — черновики идей (не runtime);
  `research/`, `session-logs/` — evidence, не SSOT; `archive/` — история.
- **Архив вместо удаления**: устаревшее не удаляй — переноси в
  `docs/archive/` через `git mv`, обнови все ссылки (`git grep` по имени файла
  по всему репо, включая тесты и agent-файлы) и маршрут в карте. Завершённый
  или вытесненный starter из `plans/` сразу уезжает в архив.
- **Журнал ≠ текущее состояние**: записи вида AND-*, датированные dogfood и
  «Done»-логи внутри документов — история. Факты об инфраструктуре (где хост,
  как деплоится, где лежит БД) сверяй с кодом, `.github/workflows/` и
  `docs/operations.md`, а не с журнальными записями.
- **Новый документ** без строки в карте считается потерянным: добавляй
  маршрут или строку индекса в `docs/DOCUMENTATION_MAP.md` сразу.

## Проверки и отчёт

Запускай минимальные проверки по изменённому scope. Backend-тесты находятся в
`backend/tests/`; тесты allowlist-парсера плагина — в
`.opencode/lib/expert-scout-args.test.mjs`; frontend-команды — в
`frontend/package.json`; Reddit search — в `services/reddit-proxy/README.md`.
Не запускай весь тяжёлый набор автоматически.

В финале сообщи простыми словами: что сделано, что проверено, что не проверено
и требуется ли `выкатывай` (commit/push) или обновление базы. Не перекладывай
инфраструктурные шаги на Андрея.
