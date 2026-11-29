# 🚀 Добавление нового эксперта (Полный алгоритм)

**Версия:** 7.4 (Admission-first + Single Config + Staged Oracle VM DB Deploy)
**Last updated:** 2026-11-29
**Status:** Active (visual contour on `aspire`)

> **2026-11-29:** панель не развёрнута; единственный рабочий корпус и хост
> разработки — `aspire` (`/srv/bh/Experts_panel`). Для новых визуальных
> Telegram-экспертов вместо старой тяжёлой `expert_admission` матрицы
> используется лёгкий гейт: проба выборки постов через `expert-scout` +
> сверка по 13 ячейкам визуальной таксономии (`creative_multimodal`).
> `TELEGRAM_API_ID/HASH/SESSION_NAME` и сессия на `aspire` настроены.
> После импорта обязательно добавь нового эксперта в `backend/src/expert_groups.py`
> (`visual`) и `docs/architecture/current-expert-roster.md`, затем запусти
> `embed_posts.py --continuous`. Drift-анализ комментариев и production-промоушен
> в текущем контуре не требуются.

---

## 📋 Краткий алгоритм (TL;DR)

```
0. Admission: паспорт + knowledge matrix + accept/reject verdict
1. Экспорт JSON из Telegram Desktop
2. ./scripts/add_new_expert.sh <id> "<name>" <username> <json>
3. UI интеграция + roster doc (`expertConfig.ts`, `current-expert-roster.md`)
4. (Опционально) Ручной запуск Drift Analysis
5. Публикация: снимок staging-БД (таймер 04:30) + targeted git commit/push
```

Этот runbook начинается после продуктового решения `accept`. Для оценки
кандидата до импорта используй `docs/architecture/expert-admission-control.md`
и artifacts under `output/expert_admission/*`.

---

## 📋 Требования

1. **JSON Экспорт канала:**
   - Telegram Desktop → Канал → ⋮ → Export chat history → **JSON**

2. **Доступ к Telegram API** (в `backend/.env`):
   - `TELEGRAM_API_ID`
   - `TELEGRAM_API_HASH`
   - `TELEGRAM_SESSION_NAME`

   На `aspire` эти переменные настроены в `backend/.env` (сессия:
   `backend/data/telegram_fetcher.session`, 0600).

3. **LLM runtime** (в `backend/.env`):
   - `OPENROUTER_API_KEY` — эмбеддинги (`MODEL_EMBEDDING=google/gemini-embedding-001`, 768d) и рантайм пайплайна.
   - Drift-анализ идёт через headless opencode: `DRIFT_BACKEND=opencode`, живой `OPENCODE_URL`. Выбор модели и диагностика — [анализ дрифта](drift-analysis.md). Gemini для drift не используется.

---

## 🛠️ Setup: venv + dependencies

Note: после clone/pull переустанови venv: cd backend && python -m venv .venv && .venv/bin/pip install -r requirements.txt. Без этого maintenance-скрипты типа backfill_drift_embeddings могут упасть на ModuleNotFoundError (numpy и др.).

## 🚀 Полная инструкция

### Step 1: Подготовьте данные

| Поле | Пример | Правила |
|------|--------|---------|
| `expert_id` | `doronin` | Только `a-z`, `0-9`, `_` |
| `display_name` | `"Doronin"` | В кавычках, для UI |
| `username` | `kdoronin_blog` | Telegram username без `@` |
| `json_path` | `data/exports/result.json` | Путь к экспорту |

### Step 2: Запустите скрипт регистрации

```bash
./scripts/add_new_expert.sh <expert_id> "<Display Name>" <username> <json_path>
```

**Пример (из корня проекта):**
```bash
./scripts/add_new_expert.sh polyakov "Polyakov" countwithsasha data/exports/polyakov.json
```

**Что произойдёт автоматически:**
- ✅ Метаданные в `expert_metadata`
- ✅ Посты из JSON
- ✅ Комментарии из Telegram API
- ✅ `pending` задачи для Drift Analysis

> **Важно:** Скрипт предложит запустить `update_production_db.sh` для анализа дрифта.
> **ОТВЕТЬ 'N' (Нет)**. Мы запустим этот процесс отдельно, когда будем готовы.
> На `aspire` этот скрипт всё равно не выполняется: его production-пути там
> отсутствуют.

⏱️ **Длительность:** 5-15 минут

### Step 3: UI интеграция (Single Config)

Добавьте эксперта в **единственный файл конфигурации**: `frontend/src/config/expertConfig.ts`.

> **Note:** Файл `ExpertSelectionBar.tsx` редактировать **НЕ НУЖНО**, он подтянет настройки автоматически.
> Актуальный roster и группы фиксируются в `docs/architecture/current-expert-roster.md`.

```typescript
// 1. Добавить в EXPERT_GROUPS (выбрать нужную категорию):
{ label: 'Tech', expertIds: [..., '<expert_id>'] },

// 2. Добавить в displayNames:
'<expert_id>': '<Display Name>',

// 3. Добавить в order (определяет порядок сортировки):
order: [..., '<expert_id>']
```

### Step 4: Drift Analysis (Ручной или Автоматический)

На этом этапе эксперт добавлен в систему, но его комментарии ещё не проанализированы на предмет дрифта тем.

**Вариант А: Автоматический (при деплое) — исторический.**
`./scripts/update_production_db.sh` на `aspire` не работает: его production-пути
`/home/ubuntu/apps/experts-panel` там отсутствуют. Пропусти этот вариант; drift
запускается отдельно, когда настроены `opencode serve` и `OPENCODE_PASSWORD`.

**Вариант Б: Ручной (Dev)**
Если хотите проверить результат локально перед деплоем:
1.  Убедитесь, что opencode serve поднят.
2.  Запустите: `backend/.venv/bin/python backend/run_drift_service.py`

> **Важно:** `backend/run_drift_service.py` подхватывает `backend/.env` и требует
> `OPENROUTER_API_KEY` (для эмбеддингов дрейфа) и живой opencode serve
> (`DRIFT_BACKEND=opencode`). Gemini для drift не используется: при недоступном
> serve группы остаются `pending`.

### Step 5: Публикация

Production-БД и контейнера `panel` больше нет, поэтому отдельного деплоя данных
нет: staging-БД на `aspire` (`backend/data/experts.db`) — это и есть корпус.
После успешного импорта:

```bash
# 1. Убедиться, что корпус читается и Scout его видит
backend/.venv/bin/python backend/scripts/expert_scout.py videos --json >/dev/null
expert-scout "проверка после добавления <expert_id>"

# 2. Закоммитить только конфиг и roster
git add frontend/src/config/expertConfig.ts docs/architecture/current-expert-roster.md
git commit -m "feat: add new expert <expert_id>"
git push
```

Снимок БД делает `bh-db-snapshot.timer` в 04:30 CET; `oracle-micro-2` забирает
его в 05:00. `update_production_db.sh` на `aspire` не запускается: его пути
`/home/ubuntu/apps/experts-panel` там отсутствуют.

> **Важно:** `git push` не меняет SQLite. Он обновляет код и roster; данные
> эксперта уже лежат в staging-БД на `aspire`.

---

## 🗑️ Удаление эксперта

Удаление эксперта состоит из двух независимых частей: UI config и SQLite data. Нельзя считать задачу завершённой после одного `git push`.

### 1. Уберите эксперта из UI

В `frontend/src/config/expertConfig.ts` удалите `expert_id` из:

```typescript
EXPERT_GROUPS
EXPERT_UI_CONFIG.displayNames
EXPERT_UI_CONFIG.order
```

После этого обновите `docs/architecture/current-expert-roster.md`.

### 2. Уберите данные из локальной SQLite

Перед удалением сделайте backup `backend/data/experts.db`. Затем в одной транзакции очистите связанные строки:

- `expert_metadata`
- `posts`
- `comments`
- `links`
- `comment_group_drift`
- `post_embeddings`
- `posts_fts`
- `vec_posts`
- `sync_state`

`vec_posts` требует загруженный `sqlite-vec`. Если локальная версия `sqlite-vec` не удаляет строки из `vec0` direct `DELETE`, используйте проверенную пересборку virtual table или обновите `sqlite-vec`.

### 3. Проверьте staging-БД на `aspire`

Production-БД и контейнера `panel` больше нет: staging-БД на `aspire`
(`/srv/bh/Experts_panel/backend/data/experts.db`) — это и есть корпус.
Очистка строк выполняется там же, в одной транзакции, после снимка
`sqlite3 ... ".backup ..."`. Отдельного upload-шага нет; снимок делает
`bh-db-snapshot.timer`.

`update_production_db.sh` и прежний путь
`/home/ubuntu/apps/experts-panel/data/experts.db` не выполняются: хост
терминирован 2026-10-28. Устаревшая Fly-инструкция про `/app/data/experts.db`
и `vNNN` неактуальна с 24.08.2026.

### 4. Проверка после удаления

```bash
sqlite3 backend/data/experts.db "SELECT COUNT(*) FROM expert_metadata WHERE expert_id='<expert_id>';"
sqlite3 backend/data/experts.db "PRAGMA foreign_key_check;"
backend/.venv/bin/python backend/scripts/expert_scout.py videos --json >/dev/null
expert-scout "проверка после удаления <expert_id>"
```

Production-панели нет, поэтому `curl https://expa.beyondhorizon.dev/...` и
проверка production checkout не выполняются. Frontend sanity check возможен
только после сборки локального bundle; удалённый `expert_id` не должен
встречаться в `frontend/src/config/expertConfig.ts`.

---

## 🛠️ Ручное управление (Troubleshooting)

### Только регистрация эксперта
```bash
python3 backend/tools/add_expert.py expert_id "Name" username path/to.json
```

### Только выкачка комментариев
```bash
TELEGRAM_CHANNEL=username python3 backend/sync_channel.py --expert-id expert_id --depth 2000
```

### Проверка pending групп
```bash
sqlite3 backend/data/experts.db "SELECT COUNT(*) FROM comment_group_drift WHERE analyzed_by = 'pending';"
```
