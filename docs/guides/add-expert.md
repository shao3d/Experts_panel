# 🚀 Добавление нового эксперта (Полный алгоритм)

**Версия:** 7.4 (Admission-first + Single Config + Staged Oracle VM DB Deploy)
**Last updated:** 2026-09-30
**Status:** Active

> **2026-11-28:** панель не развёрнута, Oracle VM терминирована. Шаги про
> production DB и контейнер `panel` описывают прежнюю процедуру. Корпус,
> Scout и ингест работают на `aspire` (`/srv/bh/Experts_panel`).

---

## 📋 Краткий алгоритм (TL;DR)

```
0. Admission: паспорт + knowledge matrix + accept/reject verdict
1. Экспорт JSON из Telegram Desktop
2. ./scripts/add_new_expert.sh <id> "<name>" <username> <json>
3. UI интеграция + roster doc (`expertConfig.ts`, `current-expert-roster.md`)
4. (Опционально) Ручной запуск Drift Analysis
5. Деплой: ./scripts/update_production_db.sh + targeted git commit/push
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

**Вариант А: Автоматический (при деплое)**
Если вы планируете сразу деплоить (`Step 5`), скрипт `./scripts/update_production_db.sh` **сам запустит** анализ дрифта для всех pending групп.
*   **Плюс:** Полная автоматизация.
*   **Минус:** Занимает время serve opencode (модель и провайдер указаны в руководстве по анализу дрифта).

**Вариант Б: Ручной (Dev)**
Если хотите проверить результат локально перед деплоем:
1.  Убедитесь, что opencode serve поднят.
2.  Запустите: `backend/.venv/bin/python backend/run_drift_service.py`

> **Важно:** `backend/run_drift_service.py` подхватывает `backend/.env` и требует
> `OPENROUTER_API_KEY` (для эмбеддингов дрейфа) и живой opencode serve
> (`DRIFT_BACKEND=opencode`). Gemini для drift не используется: при недоступном
> serve группы остаются `pending`.

### Step 5: Деплой

```bash
# 1. Production БД на Oracle VM (включает Drift Analysis, если остались pending группы)
./scripts/update_production_db.sh

# 2. Код на GitHub → автодеплой frontend
git add frontend/src/config/expertConfig.ts docs/architecture/current-expert-roster.md
git commit -m "feat: add new expert <expert_id>"
git push
```

`update_production_db.sh` запускается из VM checkout `dev`, сам грузит
`backend/.env`, запускает `embed_posts.py --continuous` и
`run_drift_service.py`. Перед заменой production DB скрипт создаёт backup,
проверяет свободное место, размер, SHA-256, gzip и SQLite integrity, затем
атомарно заменяет `/home/ubuntu/apps/experts-panel/data/experts.db` и
перезапускает контейнер `panel`.

> **Важно:** `git push` сам по себе не меняет production SQLite. Он обновляет
> код, frontend и Reddit search. Если менялись данные эксперта, отдельно
> запустите штатный data release по `docs/operations.md`.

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

### 3. Обновите production DB отдельно

For Oracle production (бывший `/home/ubuntu/apps/experts-panel/data/experts.db` на
VM; хост терминирован 2026-10-28, шаг сейчас невыполним): сначала сделайте
backup, потом выполните targeted cleanup или загрузите
свежую проверенную DB через `./scripts/update_production_db.sh`. Обычный
git push не удалит строки из production SQLite. (Устаревшая Fly-инструкция
про `/app/data/experts.db` и `vNNN` неактуальна с 24.08.2026.)

### 4. Проверка после удаления

```bash
sqlite3 backend/data/experts.db "SELECT COUNT(*) FROM expert_metadata WHERE expert_id='<expert_id>';"
sqlite3 backend/data/experts.db "PRAGMA foreign_key_check;"

curl -sS https://expa.beyondhorizon.dev/api/v1/experts
# production checkout на VM
cd ~/apps/experts-panel/app && git log -1 --oneline
curl -sS https://expa.beyondhorizon.dev/health
```

Для frontend sanity check скачайте production bundle и проверьте, что удалённого `expert_id`/display name там нет.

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
