---
name: videohub-dsh-worker
description: Full-cycle workflow protocol on aspire where Gemini 4 Neon High acts as Architect, Orchestrator, and Auditor, delegating token-heavy reading and Stage 2 annotation to /usr/local/bin/dsh-worker (dsh headless on opencode-go/deepseek-v4.1-flash). Covers quick research/triage of single videos or channels (0.0a), video admission probing and prioritization (0.0b), lightweight visual Telegram expert admission, VideoHub Stage 2 per-chunk ingest, and post-ingest quality audits in /srv/bh/Experts_panel.
---

# Experts Panel: Полный цикл пополнения базы (`Neon High` + `dsh-worker`)

Этот скилл задаёт единый протокол разделения ролей для всего активного контура работы с источниками на `aspire` (`/srv/bh/Experts_panel`):

- **Ведущий (`agy` / `Gemini 4 Neon High`)** — Архитектор, Оркестратор, Ревизор и единственный держатель решений (Scout-проверки, вердикты, визуальная приёмка, запись в БД, Матрицу, индекс и git).
- **Воркер (`/usr/local/bin/dsh-worker`)** — однопоточная обвязка над `dsh --profile headless` (`opencode-go / deepseek-v4.1-flash`, `reasoningEffort: high`, бэкап `commandcode` сохранён в `/root/.dsh/profiles/headless/cordis.patch.yml.bak-commandcode`; без TTY, lockfile `/tmp/dsh_worker.lock` для защиты 8 GB RAM, программный запрет `workspace-write` на корне репо). Берёт на себя **токенно-тяжёлую черновую работу**: чтение длинных транскриптов/дампов/TG-экспортов, экранный триаж и мультимодальную разметку Stage 2 по 1 чанку за вызов.

Границы с другими инструментами (не путать):
- Поиск «что уже есть в корпусе по теме X» → штатный `/usr/local/bin/expert-scout` (скилл `expert-scout`), `dsh-worker` не нужен.
- Мнение сообщества на Reddit → `reddit-search`, `dsh-worker` не нужен.
- Регулярное обновление существующих TG-визуалов («обнови базу по визуалам») → чисто скриптовый шаг из `AGENTS.md` (`sync_channel_multi_expert.py --scope visual` + `embed_posts.py --continuous`, после снимка БД и явной команды владельца), `dsh-worker` не нужен.

Профильные SSOT (не дублируем, сверяемся с ними):
- Операторская процедура VideoHub (Stage 1/2, WARP, грабли, финализация): `docs/guides/video-hub-operator.md`
- Архитектура и контракт VideoHub: `docs/architecture/video-hub-service.md`
- Доктрина гейта и маржинальной ценности: `docs/architecture/expert-admission-control.md` (§16)
- Добавление визуальных TG-экспертов: `docs/guides/add-expert.md`

---

## 1. Карта разделения ролей по всему циклу

| Контур | Входная задача владельца | Что делает `Neon High` | Что делает `dsh-worker` | Режим и песочница |
|---|---|---|---|---|
| **A. Разведка (`0.0a`)** | «Посмотри этот ролик» (одиночный URL/ID) или «посмотри, что нового на канале / по всем каналам / оцени нового YouTube-автора» | Для ролика: `video_hub_index.py --check <id>` + метаданные `yt-dlp`. Для каналов: `channel_audit.py` (RSS, при >15 видео за окно — `--ytdlp`). **Не отсеивает практические ролики по заголовку!** Утверждает список с владельцем (Чекпоинт №1) | *Одиночный ролик / малый список:* идёт сразу в Контур B. *Большой дамп (новый канал 30+ видео или скан 5+ каналов):* первичный форматный триаж (отделить ТОЛЬКО явные Shorts <2 мин / шоурилы / клипы / оффтопик; все практические ролики, включая знакомые темы, оставляет в пробации) | `--mode read-only` |
| **B. Пробация (`0.0b`)** | «Выбери самые нужные видео в базу / проверь, стоит ли брать» | Добывает субтитры (или быстрый ASR через WARP без туннеля; при `screen_blind_risk: high` — выдёргивает 6–10 кадров `ffmpeg`), **сам гоняет `expert-scout`**, читает **полные** ответы Скаута, проверяет повторяющиеся темы по **4 осям новизны** (действие / условия / конкретика / апгрейд), выбирает `scope_range_s`, ранжирует по ценности, пишет `PROBE_REPORT` и несёт владельцу на «ок» (Чекпоинт №2) | **Строго 1 видео на 1 вызов** (макс. 2, если оба <10 мин): хронологический сканер транскрипта (каждые 2–3 мин) — выписывает ВСЕ конкретные механики, цифры, workarounds, скрытые жемчужины в знакомых темах, `screen_blind_risk` с таймкодами, альтернативные написания (`21x9`/`21:9`) и узкие RU/EN вопросы для Скаута | `--mode read-only` |
| **C. Новый TG-эксперт** | «Оцени этого TG-эксперта / стоит ли добавить в visual?» | Выборочно сверяет 5–10 опорных постов в JSON, **сам гоняет `expert-scout`**, готовит вердикт владельцу; после «ок» сам импортирует (`add_new_expert.sh` без drift, `expert_groups.py`, `current-expert-roster.md`, `embed_posts.py`) | Читает тяжёлый JSON-экспорт TG-канала: считает долю практики vs шума, раскладывает сильные посты по 14 ячейкам `creative_multimodal/...` (с `post_id`/датами/цитатами) и готовит 5–8 вопросов для Скаута | `--mode read-only` |
| **D. Ингест видео** | «Втягивай ролик `<id>` (full / scoped)» | Дубль-чек, подтверждение scoped, WARP-скачивание, `ffmpeg`-резка + `ffprobe`, Stage 1, **визуальная ревизия каждого чанка (3–5 кадров глазами)**, combine, `audit_frames.py`, import, embed, `admission_log.json`, `bh-matrix-merge.py`, индекс, guard-тесты, контрольный `expert-scout`, уборка `/tmp/<id>_ingest`, доки | **Строго Stage 2 по 1 чанку за вызов:** `slice_transcript.py`, просмотр sheets и 14–22 ключевых 1080p кадров через `read_image`, запись `chunks/chunk_NN/segments.json`, прогон `check_segments.py`, правки по замечаниям ревизора | `--mode workspace-write --cwd /tmp/<id>_ingest` *(репо защищено песочницей ОС!)* |
| **E. Аудит / ремонт** | «Перепроверь / почини уже размеченный ролик `<id>`» | Перепроверяет находки глазами по кадрам/ASR, решает что чинить; после правок в `chunk_NN` сам делает combine, `audit_frames.py`, re-import, embed, `bh-matrix-merge.py` | По 1 чанку сверяет `transcript.json` ↔ `segments.json` и кадры; при ремонте правит только этот один чанк | Поиск: `--mode read-only`. Правка: `--mode workspace-write --cwd /srv/bh/Experts_panel/output/video_ingest/<id>/chunks/chunk_NN` |

### Жёсткие запреты и технические предохранители (действуют во ВСЕХ контурах)

1. **Песочная изоляция записи:** `dsh-worker` программно отказывается запускать `--mode workspace-write` с `--cwd` в корне `/srv/bh/Experts_panel` (где `.git` и `backend/data/experts.db`). Для Stage 2 всегда передавай `--cwd /tmp/<id>_ingest` — тогда песочница ОС физически блокирует запись в репо, но разрешает читать оттуда скрипты/доки по полным путям.
2. **Никогда не запускать `expert-scout` изнутри `dsh-worker`** — Scout вызывает отдельную LLM-сессию; воркер не должен рекурсивно плодить агентов и принимать решения об overlap.
3. **Никогда не писать из воркера** в `backend/data/experts.db`, `output/video_admission/admission_log.json`, `video_matrix.{json,md}`, отслеживаемые git-файлы.
4. **Никогда не запускать из воркера** `import_video_json.py`, `embed_posts.py`, `build_video_matrix.py`, `bh-matrix-merge.py`, `ingest_video.py --combine`, `add_new_expert.sh`, `git commit/checkout/reset/clean`.
5. **Никогда не запускать два `dsh-worker` параллельно** (lockfile `/tmp/dsh_worker.lock` принудительно вернёт `exit_code: 75`).
6. **Никогда не читать и не выводить** `.env`, секреты, ключи, токены, дампы БД.

---

## 2. Интерфейс `/usr/local/bin/dsh-worker`

```bash
# Контуры A, B, C, E (анализ транскриптов, дампов, TG-экспортов, аудит — без записи):
/usr/local/bin/dsh-worker \
  --prompt-file /tmp/dsh_task.txt \
  --mode read-only \
  --timeout 240

# Контур D (Stage 2 разметка 1 чанка — запись физически ограничена /tmp/<id>_ingest):
/usr/local/bin/dsh-worker \
  --prompt-file /tmp/<id>_ingest/prompt_chunk_01.txt \
  --cwd /tmp/<id>_ingest \
  --mode workspace-write \
  --timeout 420

# Итерация правок в ту же сессию (передаём session_id из JSON-ответа):
/usr/local/bin/dsh-worker \
  --session-id <session_id> \
  --prompt-file /tmp/<id>_ingest/fix_chunk_01_r1.txt \
  --cwd /tmp/<id>_ingest \
  --mode workspace-write \
  --timeout 300
```

Stdout: одна компактная JSON-строка `{"ok", "exit_code", "session_id", "duration_s", "final_message", "error", "log_path"}`. Полный сырой NDJSON-лог лежит в `/tmp/dsh_worker_logs/<timestamp>.jsonl`. Размер промпта ограничен 64 KB — данные всегда передавай путями к файлам, а не вставкой текста.

---

## 3. Протоколы по контурам

### Контур A: Разведка — одиночный ролик или скан YouTube-канала (`0.0a`)
- **Одиночный URL/ID («просто посмотри этот ролик»):**
  1. `backend/.venv/bin/python backend/scripts/video_hub_index.py --check <id>` (если `DUPLICATE` — сразу доложить владельцу).
  2. Снять метаданные через WARP:
     ```bash
     yt-dlp --proxy socks5h://127.0.0.1:40000 --js-runtimes "node:$(command -v node)" \
       --remote-components ejs:github --skip-download \
       --print "%(upload_date>%Y-%m-%d)s | %(duration)s | %(channel)s | %(title)s" "https://youtu.be/<id>"
     ```
  3. Перейти сразу в Контур B (Пробация).
- **Канал(ы) (известные или новый):**
  1. Для регулярного скана нескольких каналов начинай с RSS: `backend/.venv/bin/python backend/scripts/channel_audit.py <channel_id|@handle> --json` (быстро, без bot-check; `--ytdlp` через WARP подключай только если за период вышло >15 видео или это новый канал с нуля).
  2. Собери дельту (видео без записи в БД и `admission_log.json`), простым Python-фильтром отдели Shorts <2 мин (сохранив их в отчёте) и при >15 новинках отдай JSON-дамп в `dsh-worker --mode read-only` (шаблон §4.0).
  3. **Правило анти-отсева по заголовку:** по названию/описанию можно отделять ТОЛЬКО очевидный не-обучающий формат (Shorts, чистые короткометражки/клипы/шоурилы, явный оффтопик). **Любой практический ролик — даже на «повторяющуюся тему» или «обзор новой модели» — НЕ отсеивается без чтения транскрипта** (получает пометку «знакомая тема — проверить на скрытые приёмы»).
  4. **Чекпоинт №1:** покажи полную таблицу дельты владельцу до скачивания аудио/транскриптов.

### Контур B: Пробация видео и отбор в базу (`0.0b`)
1. **Добыча транскрипта (`Neon High`, артефакты в `output/video_admission/<id>/`, в БД не импортировать):**
   - **Путь 1 (быстро, без туннеля на Мак, если `timedtext` отдаёт 429 через WARP):** скачать только аудио через WARP и прогнать локальный faster-whisper (без тяжёлого Stage 1! `--no-words` ускоряет пробацию):
     ```bash
     mkdir -p /tmp/<id>_probe output/video_admission/<id>
     yt-dlp --proxy socks5h://127.0.0.1:40000 --js-runtimes "node:$(command -v node)" --remote-components ejs:github \
       --retries 5 -f "140/251/249/bestaudio" -o "/tmp/<id>_probe/audio.%(ext)s" "https://youtu.be/<id>"
     /srv/bh/.venvs/asr/bin/python backend/scripts/asr_whisper.py /tmp/<id>_probe/audio.* \
       --no-words --out output/video_admission/<id>/asr_probe.json
     ```
     (Затем `/tmp/<id>_probe` можно удалить, а читаемый текст получить через `output/video_ingest/_tools/slice_transcript.py`.)
   - **Путь 2 (массовый прогон >10 видео, если нужен тонкий VTT без скачивания аудио):** снять auto-captions на Маке через туннель (стартер §3.3–3.4).
   - **Экранный триаж (обязателен при `screen_blind_risk: high` или спорном отказе по §16.3):** выдернуть 6–10 кадров ровно в отмеченных таймкодах (`ffmpeg -ss <t> -i video.mp4 -frames:v 1 ...` или равномерно `fps=1/60`) и показать их `dsh-worker --mode read-only` через `read_image`. **Запрещено отправлять ролик с `screen_blind_risk: high` в `reject` по одному транскрипту.**
2. **Хронологический разбор транскрипта (`dsh-worker --mode read-only`, шаблон §4.1):**
   - **Строго 1 видео за 1 вызов** (максимум 2, только если оба короче 10 минут), чтобы внимание модели не смазывалось на длинных роликах.
   - Воркер работает как **хронологический сканер по всему таймлайну** (каждые 2–3 мин), а не краткий суммаризатор: выписывает ВСЕ конкретные механики, цифры, workarounds, anti-patterns, блок «скрытые жемчужины в знакомой теме», флаг `screen_blind_risk` с таймкодами, альтернативные написания (`21x9`/`21:9`, ошибки ASR) и готовые узкие RU+EN вопросы для Скаута.
3. **Проверка overlap по 4 осям и вердикты (ТОЛЬКО `Neon High`):**
   - Запусти `/usr/local/bin/expert-scout` по узким вопросам из карточки (и RU, и EN).
   - **Читай ПОЛНЫЕ ответы Скаута**, не хвосты. Overlap доказан только полностью прочитанным источником (`source_key`). Совпадение общей темы или ячейки матрицы — **НЕ overlap**!
   - **Проверка повторяющихся тем по 4 осям новизны** (сверяя с полным текстом найденных `source_key`):
     1. *Другое действие/механика* (решает задачу иначе);
     2. *Новые условия/ограничения* (2+ персонажа, быстрый экшен, другой пайплайн);
     3. *Новая конкретика* (точные цифры, промпты, параметры, которых нет в старом источнике);
     4. *Апгрейд / опровержение* (чинит или заменяет устаревший совет).
     Если хотя бы по одной из 4 осей есть реальный прирост — **это НЕ дубль**, а кандидат в `ingest_scoped` (вырезать именно этот кусок) или `ingest`.
   - `partial` / timeout / ошибка Скаута — **недоказанная проверка**, не gap и не overlap → повтори узким вопросом.
   - Перед выводом «в ролике этого нет» перепроверь альтернативные написания в транскрипте (урок `5HQwoEZ41G8`: `21x9` вместо `21:9`).
   - Транскрипт не видит экран: `prompt_density` по нему — нижняя граница; при сомнении ставь явный `caveat` или `waitlist`.
   - Для `ingest_scoped` выбирай **один сплошной диапазон `scope_range_s`** (один offset).
   - Отранжируй кандидатов по маржинальной ценности (§16.1: новые ячейки/глубина × долговечность ÷ часы), оформи `output/video_admission/PROBE_REPORT_<YYYY-MM-DD>.md` и **дождись «ок» владельца (Чекпоинт №2)** перед записью в `admission_log.json` и скачиванием видео.

### Контур C: Лёгкий гейт нового визуального Telegram-эксперта
1. Вход: JSON-экспорт канала из Telegram Desktop (либо read-only выборка последних постов через настроенную на `aspire` Telethon-сессию без записи в БД; см. `docs/guides/add-expert.md`).
2. `dsh-worker --mode read-only` (шаблон §4.2) анализирует экспорт: считает долю практики vs шума, раскладывает сильные посты по 14 ячейкам `creative_multimodal/...` (с `post_id`/датами/цитатами) и готовит 5–8 узких вопросов для Скаута.
3. `Neon High` сам перепроверяет 5–10 опорных постов глазами в исходном JSON (исключает галлюцинации), прогоняет 5–8 узких вопросов в `/usr/local/bin/expert-scout` против текущей группы `visual` и VideoHub, и выносит владельцу короткий отчёт с вердиктом (`accept` / `limited_scope` / `waitlist` / `reject`).
4. Только после одобрения владельца `Neon High` выполняет импорт (`./scripts/add_new_expert.sh` — на вопрос про drift/production ответить `N`), добавляет `expert_id` в `backend/src/expert_groups.py` (`visual`) и `docs/architecture/current-expert-roster.md`, запускает `embed_posts.py --continuous` и контрольный `expert-scout`.

### Контур D: Ингест видео в VideoHub (Stage 1 → Stage 2 + Ревизия → Финализация)
1. **Подготовка (`Neon High`):**
   - `video_hub_index.py --check <id>` (должен быть `FREE`);
   - для `ingest_scoped` — убедиться в одобрении владельца на `scope_range_s`;
   - зафиксировать точные метаданные (`title`, `author`, `channel`, настоящий YouTube `published_at`, `duration_seconds` исходного полного видео);
   - скачать медиа через WARP (`yt-dlp --proxy socks5h://127.0.0.1:40000 ...`), для scoped нарезать `ffmpeg` с перекодировкой (**без `-c copy`**) и снять `duration_seconds` исходного полного `video.mp4` через `ffprobe`;
   - запустить Stage 1 (`ingest_video.py ... --out /tmp/<id>_ingest --chunk-minutes 5 --asr-python /srv/bh/.venvs/asr/bin/python`).
2. **Stage 2 по 1 чанку за вызов (`dsh-worker --mode workspace-write --cwd /tmp/<id>_ingest`, шаблон §4.3):**
   - Песочница ОС физически ограничивает запись каталогом `/tmp/<id>_ingest`.
   - *Ограничение vision (подтверждено диагностикой):* `DeepSeek V4.1 Flash` точно читает 1080p UI и промпты через `read_image`, но на ультра-мелком шрифте (~8–10 px: цены на кнопках, мелкие подписи карточек) и тонких акцентах (active vs hover) может ошибаться. PIL на хосте не установлен — воркер читает прямо с 1080p и при сомнении честно пишет `[НА ЭКРАНЕ (неуверенно): ...]`, а `Neon High` перепроверяет спорные цифры глазами.
3. **Жёсткая ревизия `Neon High` после КАЖДОГО чанка (не принимать на слово!):**
   - **Шаг 1 (механика):** сам прогони `check_segments.py /tmp/<id>_ingest/chunks/chunk_NN [--offset <start_s>]`; проверь сквозные `segment_id`, `scope`/`scope_range_s`, настоящий YouTube `published_at`, `duration_seconds` исходного полного видео (для scoped!), 100% `visual`, валидность `matrix_cells` из 14 ячеек, стык overlap без дублей и дословность EN `content` по `slice_transcript.py`.
   - **Шаг 2 (визуальный аудит глазами):** открой через `read_file` **3–5 ключевых 1080p кадров чанка** (где есть `[НА ЭКРАНЕ]`, промпты, настройки, цифры, мелкий UI, титры). Сверь, что таймкод и файл соответствуют реальному кадру, цифры/промпты/active-вкладки не выдуманы, `visual` не противоречит кадру.
   - **Шаг 3 (итерации правок, максимум 2):** при замечаниях отправь конкретный список правок в ту же сессию `dsh-worker --session-id <id> --cwd /tmp/<id>_ingest`. Если после 2-й итерации остались промахи — `Neon High` правит чанк сам.
4. **Финализация (`Neon High`):**
   - убедись, что `/tmp/<id>_ingest/_crops` удалён;
   - скопируй `chunks`, `chunks_index.json`, `meta.json`, `transcript.json` в `output/video_ingest/<id>/`, запусти `--combine`, затем `audit_frames.py output/video_ingest/<id>`;
   - `import_video_json.py output/video_ingest/<id>/segments.json --dry-run`, затем боевой импорт;
   - `embed_posts.py --continuous --receipt output/video_ingest/<id>/segments.import-receipt.json`;
   - обнови (или создай после одобрения владельца) запись в `output/video_admission/admission_log.json` с обязательными полями: `verdict`, `scope`, `cells` (список фактических ячеек), `segments_path` (`"output/video_ingest/<id>/segments.json"`), `queue_status` (`"ingested_<YYYY-MM-DD>"`), `ingest_result`, `reviewed_at` (без `cells` и `segments_path` слияние Матрицы ролик не подхватит!);
   - слей Матрицу: `/usr/local/bin/bh-matrix-merge.py --video-id <id>` (dry-run), затем `--apply` (**никогда не перезаписывай рабочий файл через `build_video_matrix.py`**);
   - обнови нодовый атлас (`output/visual_map/corpus_bindings.json`, см. `docs/guides/visual-production-atlas.md`): добавь `primary_backbone` (по 1 главной ноде на каждый пройденный этап строго по возрастанию этапов), `secondary_nodes` (только для параллельных/попутных приёмов внутри уже покрытых `primary_backbone` этапов — иначе валидатор не пропустит) и 2–4 производственных сегмента нового ролика по текущему `graph_schema.json` (если появился новый класс пайплайна — сначала согласуй добавление/расщепление ноды с владельцем), пересобери пакет `backend/.venv/bin/python scripts/visual_map_pack.py` и при открытом туннеле синхронизируй `output/visual_map/{index.html,bundle.js}` на Мак;
   - выполни проверки: `expert_scout.py videos --video-id <id> --json`, `video_hub_index.py --check <id>` (`DUPLICATE`), `pytest -o addopts="" backend/tests/test_video_ingest_guards.py -q`, `video_hub_index.py --write`, контрольный `/usr/local/bin/expert-scout "<вопрос по конкретным приёмам ролика>"`;
   - после успешного прохождения всех проверок убери временную папку `rm -rf /tmp/<id>_ingest` (принятые артефакты уже лежат в `output/video_ingest/<id>/`);
   - обнови документы (`docs/video-hub-index.md`, план, roadmap). `git commit` — **только по команде владельца «зафиксируй»**.

### Контур E: Аудит и ремонт уже размеченного ролика
1. `Neon High` отправляет `dsh-worker --mode read-only` на 1 чанк (`/srv/bh/Experts_panel/output/video_ingest/<id>/chunks/chunk_NN` + `transcript.json`) со списком проверок: пословная сверка ASR ↔ `content` (пропущенные реплики, перекосы границ), проверка `[НА ЭКРАНЕ]` и `visual` по реальным 1080p кадрам.
2. `Neon High` лично перепроверяет каждую находку глазами (отсеивает ложные срабатывания) и либо отправляет точечный список фиксов в `dsh-worker --mode workspace-write --cwd /srv/bh/Experts_panel/output/video_ingest/<id>/chunks/chunk_NN` (песочница изолирует запись этим одним чанком), либо правит `chunk_NN/segments.json` сам.
3. После правок `Neon High` сам выполняет `--combine`, `audit_frames.py`, повторный импорт (`--replace-video` только если менялись/удалялись `segment_id`), `embed_posts.py --continuous`, проверку receipt и `bh-matrix-merge.py`.

---

## 4. Шаблоны промптов для `dsh-worker`

### 4.0. Шаблон первичного форматного триажа дампа канала(ов) (Контур A, `--mode read-only`)

```text
Ты — аналитик первичного форматного триажа YouTube-новинок для VideoHub (строго READ-ONLY, ничего не создавай и не редактируй).
Прочитай дамп новинок: <PATH_TO_CHANNEL_DUMP_JSON>

КРИТИЧЕСКОЕ ПРАВИЛО АНТИ-ОТСЕВА ПО ЗАГОЛОВКУ:
- НЕ отсеивай практические ролики только потому, что тема кажется «знакомой» или заголовок похож на «обзор новой модели» (внутри часто лежат скрытые приёмы и апгрейды).
- В корзину «не брать в пробацию» отправляй ТОЛЬКО очевидный не-обучающий формат: Shorts <2 мин, чистые короткометражки/клипы/шоурилы без разбора, анонсы/стримы без техники, явный оффтопик (бизнес/маркетинг/крипта).

ЗАДАЧА — вернуть компактный триаж на русском по 3 корзинам (с сохранением ВСЕХ ID из дампа, ничего не терять):
1. В обязательную транскрипт-пробу — высокий приоритет (явные туториалы, workflow, пайплайны, промптинг, VFX/монтаж, постпродакшн): Автор | ID | Дата | Длит. | Название | 1 строка ожидаемой пользы.
2. В транскрипт-пробу — «знакомая тема / обзор модели» (проверить по транскрипту на скрытые приёмы и апгрейды, НЕ отсеивать заранее): Автор | ID | Дата | Длит. | Название | что искать внутри.
3. Не-обучающий формат (витрина / клип / тизер / оффтопик — показать владельцу на подтверждение): Автор | ID | Дата | Длит. | Название | причина.

ЗАПРЕТЫ: не запускай expert-scout и yt-dlp, не пиши файлы.
```

### 4.1. Шаблон хронологической пробации 1 видео (Контур B, `--mode read-only`)

Сохрани в `/tmp/probe_<VIDEO_ID>.txt` и запусти `/usr/local/bin/dsh-worker --prompt-file /tmp/probe_<VIDEO_ID>.txt --mode read-only --timeout 180`. **Строго 1 видео на вызов** (макс. 2, если оба <10 мин).

```text
Ты — хронологический аналитик пробации видео для VideoHub (строго READ-ONLY, ничего не создавай и не редактируй).
Твоя роль — ОХОТНИК ЗА КОНКРЕТИКОЙ, а не краткий суммаризатор. Даже 40-секундный редкий приём внутри «банальной» темы имеет высокую ценность.
Прочитай транскрипт ролика <VIDEO_ID> ("<TITLE>", длительность <DURATION>):
- <PATH_TO_TRANSCRIPT_OR_ASR_JSON>
(Если передан asr_probe.json — читай его через /srv/bh/Experts_panel/output/video_ingest/_tools/slice_transcript.py.
Если приложены триажные кадры <OPTIONAL_FRAMES_DIR> — просмотри их через read_image и отдельно отметь экранные промпты/UI.)

ЗАДАЧА — пройти ролик ХРОНОЛОГИЧЕСКИ от начала до конца (каждые 2–3 мин) и вернуть компактную карточку пробы на русском:
1. Тип видео и карта структуры по минутам (где хук/спонсор/витрина, где реальная практика). Если чистая витрина без обучения — докажи 2–3 цитатами с таймкодами.
2. ВСЕ конкретные приёмы, параметры, workarounds и anti-patterns (не ограничивайся 3 пунктами, если их больше!): для каждого укажи:
   - конкретную механику (действие + условия/ограничения + точные цифры/параметры/инструменты);
   - точный диапазон таймкодов [MM:SS–MM:SS] (и в секундах);
   - альтернативные написания и возможные искажения ASR для поиска (например: 21x9 / 21:9 / 2.39; Seed Dance / Seedance);
   - вероятные ячейки из 14 ячеек creative_multimodal/... (список в /srv/bh/Experts_panel/output/video_ingest/_tools/check_segments.py).
3. Отдельный блок «Скрытые жемчужины внутри знакомой темы»: короткие (30–90 с) но конкретные приёмы, апгрейды старых техник или опровержения популярных советов, которые легко пропустить при поверхностном чтении.
4. Риск «слепого транскрипта» (`screen_blind_risk`: low / medium / high): выпиши все таймкоды, где автор ссылается на экран («look here», «these settings», «copy this prompt», «my node graph», «on screen»), и укажи, какой критичный контент не виден в речи.
5. Черновые атрибуты (честно отмечай lower bound по ASR): prompt_density, version_lock, durable_share.
6. Узкие вопросы для expert-scout (парами RU + EN) — строго по конкретным механикам и скрытым жемчужинам из пп. 2–3 (чтобы ведущий проверил их по 4 осям: действие / условия / конкретика / апгрейд).
7. Предварительные границы сплошного диапазона [start_s..end_s] для ingest_scoped, если практика локализована в одном блоке.

ЗАПРЕТЫ: не запускай expert-scout, не пиши файлы, не выдумывай параметры, которых нет в исходнике.
```

### 4.2. Шаблон оценки нового визуального TG-эксперта (Контур C, `--mode read-only`)

```text
Ты — аналитик лёгкого гейта визуальных Telegram-каналов (строго READ-ONLY, ничего не создавай и не редактируй).
Прочитай JSON-экспорт Telegram-канала: <PATH_TO_EXPORT_JSON> (можно анализировать через python3 в bash без записи файлов).

ЗАДАЧА — вернуть компактную структурированную карточку кандидата на русском:
1. Базовая статистика: период постов, всего постов, сколько содержательных (разборы, пайплайны, промпты, параметры, сравнения) vs шум (анонсы, репосты, реклама, короткие ссылки без разбора).
2. Покрытие 14 ячеек creative_multimodal/... (список ячеек — в /srv/bh/Experts_panel/output/video_ingest/_tools/check_segments.py): для каждой реально подтверждённой ячейки приведи 2–3 конкретных поста (post_id, дата, 1 строка сути + короткая цитата). Не притягивай за уши.
3. Топ-5..8 самых сильных и специфичных практических приёмов канала (конкретное действие + параметры/инструменты + post_id).
4. Список из 5–8 узких вопросов для expert-scout (RU + EN) по этим приёмам, чтобы ведущий проверил overlap с текущей группой visual и VideoHub.
5. Риски: высокая доля новостей/репостов, version_lock, отсутствие параметров/примеров, дублирование известных тем.

ЗАПРЕТЫ: не запускай expert-scout, не трогай БД и git, не пиши файлы.
```

### 4.3. Шаблон «Стартового Пакета» на 1 чанк Stage 2 (Контур D, `--mode workspace-write --cwd /tmp/<id>_ingest`)

Сохрани в `/tmp/<id>_ingest/prompt_chunk_NN.txt` и запусти `/usr/local/bin/dsh-worker --prompt-file /tmp/<id>_ingest/prompt_chunk_NN.txt --cwd /tmp/<id>_ingest --mode workspace-write --timeout 420`.

```text
Ты — исполнитель Stage 2 (разметка одного чанка видео для VideoHub).
Твой рабочий каталог: /tmp/<VIDEO_ID>_ingest (запись разрешена ТОЛЬКО внутри него).
Твоя единственная задача — разметить ЧАНК <chunk_NN> и записать файл:
  /tmp/<VIDEO_ID>_ingest/chunks/<chunk_NN>/segments.json

ОБЯЗАТЕЛЬНЫЕ ПРАВИЛА (доступны на чтение):
- /srv/bh/Experts_panel/docs/guides/video-hub-operator.md (разделы 0.2–0.4 и «Инструкции для разметки чанка»)

ВХОДНЫЕ ПАРАМЕТРЫ ВИДЕО И ЧАНКА:
- video_id: <VIDEO_ID>
- url: https://www.youtube.com/watch?v=<VIDEO_ID>
- title: <TITLE>
- author: <AUTHOR>
- channel: <CHANNEL>
- published_at: <YYYY-MM-DD>
- duration_seconds (исходного полного видео!): <DURATION_S>
- scope: <"full" | "ingest_scoped">
- scope_range_s: <null | [START_S, END_S]>
- offset_s (прибавлять к timestamp_seconds и frames[].time_s!): <0 | START_S>
- chunk_dir: /tmp/<VIDEO_ID>_ingest/chunks/<chunk_NN>
- границы чанка по chunks_index.json (локальные, до offset): <CHUNK_LO>..<CHUNK_HI> с
- размечай сегменты начиная с: <EFFECTIVE_START_S> с (учитывая стык с предыдущим чанком, без дублей overlap!)
- стартовый segment_id: <START_SEGMENT_ID> (сквозная нумерация по видео)
- контекст конца предыдущего чанка (если chunk_NN > chunk_01): <последний segment_id, timestamp, на чём закончилась мысль>

ПОРЯДОК РАБОТЫ:
1. Прочитай срез транскрипта:
   /srv/bh/Experts_panel/backend/.venv/bin/python /srv/bh/Experts_panel/output/video_ingest/_tools/slice_transcript.py \
     /tmp/<VIDEO_ID>_ingest/transcript.json <SLICE_START> <SLICE_END>
2. Просмотри contact sheets в <chunk_dir>/sheets_coarse/ и sheets_dense/ через read_image (СТРОГО ≤3 read_image за один ход),
   а затем выбери ТОЛЬКО 14–22 самых информативных 1080p-кадра (UI, промпты, настройки, цифры, титры; не читай подряд каждые 5 с talking head)
   и проверь их ОТДЕЛЬНЫМ 1080p файлом в frames_coarse/ или frames_dense/ через read_image.
   ЗАПРЕЩЕНО делать дампы кадров в _probe/ или через ffmpeg; PIL на хосте не установлен — читай прямо с 1080p.
   ВНИМАНИЕ: порядок плиток в contact sheet не равен времени — время бери из имени файла (8 цифр / 10 + offset_s).
   Если текст реально нечитаем — пиши [НА ЭКРАНЕ (неуверенно): ...] или [НА ЭКРАНЕ: текст нечитаем], НЕ выдумывай.
   Язык: строго RU/EN, 0 CJK.
3. Сформируй /tmp/<VIDEO_ID>_ingest/chunks/<chunk_NN>/segments.json:
   - video_metadata: url, title, author, channel, published_at, duration_seconds, scope, scope_range_s.
   - У 100% сегментов заполнен visual: {kind, app/model, settings, observed, prompt_verbatim (где применимо)}.
   - RU title и summary; EN content дословно из ASR (чини только очевидные искажения брендов).
   - [НА ЭКРАНЕ, N с: ...] везде, где на экране есть читаемая смысловая нагрузка (не чистый talking head).
   - frames: только проверенные файлы из <chunk_dir>, пути относительные, time_s = время файла + offset_s,
     каждый кадр строго внутри [timestamp_seconds, next_timestamp_seconds] своего сегмента.
   - matrix_cells: только у подтверждающих сегментов, строго из 14 ячеек creative_multimodal/...
     (список в /srv/bh/Experts_panel/output/video_ingest/_tools/check_segments.py).
4. Прогони проверку и добейся RESULT: OK:
   /srv/bh/Experts_panel/backend/.venv/bin/python /srv/bh/Experts_panel/output/video_ingest/_tools/check_segments.py \
     /tmp/<VIDEO_ID>_ingest/chunks/<chunk_NN> [--offset <OFFSET_S>]
   Удали /tmp/<VIDEO_ID>_ingest/_crops/ если создавал.

ЖЁСТКИЕ ЗАПРЕТЫ:
- НЕ запускай import_video_json.py, embed_posts.py, build_video_matrix.py, bh-matrix-merge.py, ingest_video.py --combine, expert-scout.
- НЕ трогай backend/data/experts.db, video_matrix.json, admission_log.json и любые файлы вне /tmp/<VIDEO_ID>_ingest/.

В ФИНАЛЬНОМ ОТВЕТЕ ВЕРНИ КРАТКУЮ СВОДКУ:
- диапазон segment_id и число сегментов/кадров/маркеров;
- вывод check_segments.py;
- на каком таймкоде и фразе закончился последний сегмент (для стыка со следующим чанком);
- список всех спорных моментов или неуверенно прочитанных кадров для ревизора.
```
