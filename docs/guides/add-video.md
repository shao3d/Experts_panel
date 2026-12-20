# Adding New Videos (The "Video Hub" Pipeline)

**Status:** Active
**Last updated:** 2026-12-20
**Scope:** VideoHub onboarding; query-time behavior is documented in `docs/architecture/video-hub-service.md`.
**Хост: `aspire` (рабочий checkout); production DB больше нет**

## 🤖 Automated Ingest (preferred)

The preferred workflow combines scripted extraction with agent annotation and
source review. Start with duplicate and admission checks, then obtain owner
approval before ingest. Full playbook and source of truth for commands:
[operator guide](video-hub-operator.md) (Phase 0). Manual export follows the same
contract and review requirements.

```bash
# 1. media: follow operator step 0.1 (VM WARP preferred; Mac/G15 are fallbacks)

# 2. deterministic extraction (transcript, chunked frames, windows)
backend/.venv/bin/python backend/scripts/ingest_video.py \
  --video /path/video.mp4 --audio /path/audio.m4a \
  --video-id <youtube_id> --out /tmp/<id>_ingest --chunk-minutes 5

# 3. LLM pass: write chunks/chunk_NN/segments.json per chunk
#    (segment_id — сквозной по всему видео: combine падает на дублях)
#    Ведущий принимает разметку по речи и кадрам до импорта.

# 4. combine, validate, import from permanent output/video_ingest/<id>/, embed, merge matrix
backend/.venv/bin/python backend/scripts/ingest_video.py --combine --out output/video_ingest/<id>
backend/.venv/bin/python backend/scripts/import_video_json.py output/video_ingest/<id>/segments.json --dry-run
backend/.venv/bin/python backend/scripts/import_video_json.py output/video_ingest/<id>/segments.json
backend/.venv/bin/python backend/scripts/embed_posts.py --continuous --receipt output/video_ingest/<id>/segments.import-receipt.json
/usr/local/bin/bh-matrix-merge.py --video-id <id> --apply
backend/.venv/bin/python backend/scripts/video_hub_index.py --write
```

После подтверждения `searchable` обнови Матрицу **через `bh-matrix-merge.py`**
(НЕ перезаписывай рабочий файл полной пересборкой `build_video_matrix.py`) по шагу
0.4 руководства оператора и обнови индекс видео по шагу 0.0. На `aspire` это
единственный рабочий корпус (отдельной production DB нет; снимки делает
`bh-db-snapshot.timer`, см. [operations](../operations.md)).

При повторном заходе по тому же видео (пересегментация) добавь к импорту
`--replace-video`: старые сегменты, найденные по каноническому URL, и их
эмбеддинги удаляются перед импортом новой разметки.

## Legacy wrapper (historical production data release)

`deploy_video.sh` работал как production DB release через
`update_production_db.sh`. Сейчас он **не выполняется**: production-хоста нет.
Обычный онбординг идёт через `import_video_json.py` в staging-БД `aspire`.

> **2026-11-28:** хост `oracle-work` терминирован, production checkout и сервис
> `panel` нигде не развёрнуты. Блок ниже сохранён как историческая процедура.
> На `aspire` есть только рабочий чекаут `/srv/bh/Experts_panel` — без `app`, без
> production-базы и без Docker.

```bash
ssh -t ubuntu@82.70.251.73
cd ~/apps/experts-panel/dev
./scripts/deploy_video.sh path/to/video.json
```

> **Важно:** блок выше — историческая команда на термированную VM. Сейчас
> `deploy_video.sh` не запускается: production DB нет. Импорт в staging-БД
> `aspire` делает `backend/scripts/import_video_json.py`, эмбеддинги —
> `embed_posts.py --continuous`, матрица — `/usr/local/bin/bh-matrix-merge.py --video-id <id> --apply` (`bh-ingest matrix` пишет только копию для инспекции).

> **Важно:** `deploy_video.sh` сам по себе **не вызывает LLM** для разметки.
> Он импортирует готовый JSON в staging SQLite и выкатывает обновлённую БД.
> Query-time Video Hub отвечает через OpenRouter-модели уже позже, во время
> реального runtime.

## 📋 Prerequisite: JSON Format

Ensure your JSON file follows the **Segmented Topic Structure**:

- `topic_id`: Must change every 10-15 mins or at logical chapters.
- `segments`: Must be granular (one thought per segment).

**Example (legacy minimum; the automated pipeline also adds `visual` and `frames`):**
```json
{
  "video_metadata": {
    "title": "My Video",
    "author": "Gleb Kudryavtcev",
    "url": "youtube_id",
    "published_at": "2026-08-21"
  },
  "segments": [
    {
      "segment_id": 1001,
      "topic_id": "chapter_1_intro",
      "title": "Intro",
      "summary": "... (RU: used by map phase and lexical search)",
      "content": "... (original speech)",
      "timestamp_seconds": 0,
      "visual": {
        "kind": "prompt_panel",
        "model": "Seedance 2.5",
        "showcase_prompt_verbatim": "..."
      },
      "frames": [{"time_s": 0, "path": "/abs/path/frame.jpg"}]
    }
  ]
}
```

`visual` is stored in `media_metadata` and appended to `message_text` as a
`VISUAL:` block (searchable by FTS5/vector and visible to synthesis); frame files
are copied to `backend/data/video_frames/<video_hash>/`. `published_at` drives
`created_at`, so recency filters use the video date. Write it as `YYYY-MM-DD`
(the Stage-2 prompt requires it); the importer normalizes any accepted shape to
canonical `YYYY-MM-DD HH:MM:SS`. Missing or unparsable `published_at` aborts
the import; import time is never a substitute for the video publication date.

Объявляй `video_metadata.scope` для каждого ролика: `"full"` при полном приёме
(`scope_range_s: null`) или `"ingest_scoped"` с `scope_range_s` на шкале YouTube.
Без него корпус отдаёт `coverage = unknown`. Проверка после импорта —
`expert_scout.py videos --json`; подробности в
[operator guide](video-hub-operator.md) (шаг 0.4).

## 🛠️ What the script did (historical)

> Описание прежнего production-wrapper'а. Сейчас шаги 5 и rollback не выполняются.

1.  **Guards**: проверяет, что запущен на Oracle VM в dev checkout.
2.  **Import**: runs `backend/scripts/import_video_json.py` to add segments to
    the **staging** SQLite (`backend/data/experts.db`). Успешный импорт фиксирует
    изменения в staging. Ошибка импорта откатывает транзакцию и останавливает
    wrapper до production promotion.
3.  **Integrity**: `PRAGMA integrity_check` на staging DB перед продвижением.
4.  **Embeddings (optional)**: спрашивает, векторизовать ли свежие сегменты
    сразу (`embed_posts.py --continuous`); `N` — пропустить и сделать позже.
5.  **Promote**: вызывает `DB_UPLOAD_ONLY=1 ./scripts/update_production_db.sh`,
    который: делает production backup, stage + verify (размер/SHA/gzip/integrity),
    атомарно заменяет production DB, перезапускает `panel` и ждёт `/health`.

### Что с этого убрали

- Процесс SFTP-загрузки на Fly.io (`/app/data/experts.db.gz`) + `fly ssh`
  + `fly apps restart` удалён как неактуальный.
- Rollback теперь через штатный `./scripts/update_production_db.sh --rollback`
  (из dev checkout на VM).

## 🔎 Important Runtime Note

- `deploy_video.sh` offers an optional embedding run; skipping it or an embedding
  failure does not stop its production promotion. It does not perform the
  receipt-based readiness check. Use the reviewed workflow above to confirm
  `searchable` before a separate owner-authorized data release:

```bash
backend/.venv/bin/python backend/scripts/embed_posts.py --continuous --receipt /path/segments.import-receipt.json
```

- This embedding step uses the same OpenRouter credentials from `backend/.env` (the legacy Vertex name in older docs is historical).

## 🐛 Troubleshooting (historical wrapper)

> Раздел описывает ошибки прежнего `deploy_video.sh`; сейчас он не запускается.

### "This script must run ON the Oracle VM"
Скрипт не запускается с другой машины или из неверной директории. Зайди на VM
и запусти из `~/apps/experts-panel/dev`.

### Health-проверка после деплоя падает
`deploy_video.sh` упадёт, если `update_production_db.sh` не получит здоровый
`/health`. Подожди и проверь логи контейнера:

```bash
sudo docker logs --tail 100 $(sudo docker ps -qf name=panel-1)
```

Если application greenlit и нужно вернуть прошлую БД:

```bash
cd ~/apps/experts-panel/dev
./scripts/update_production_db.sh --rollback
```

### "No staging DB found"
Первый полный деплой БД ещё не делался (`backend/data/experts.db` отсутствует).
Сначала выполни полноценный sync/pipeline по `docs/operations.md`.

---
**Note:** This process promotes the **entire** production database from your
staging copy, so keep the staging DB up to date (run the normal sync) before
deploying video if other data changed since the last DB release.
