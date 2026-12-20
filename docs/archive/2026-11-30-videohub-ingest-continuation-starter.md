# VideoHub: продолжение онбординга JOEY — starter (handoff)

**Status:** Reference starter (декабрьская волна 15/15 закрыта 2026-12-20; файл сохраняет процедуру §§3–6 и остаток неодобренных JOEY-кандидатов).
**Last updated:** 2026-12-20
**Хост:** `aspire` / `/srv/bh/Experts_panel` (hostname `arta`, 77.67.1.92). Staging-БД `backend/data/experts.db`; production не развёрнут.
**SSOT:** `docs/guides/video-hub-operator.md`, `docs/architecture/video-hub-service.md`, `expert-admission-control.md` §16.

## 0. Текущий статус очереди (обновлено 2026-12-20)

- **Вся декабрьская волна (`approved_owner_2026-12-02`, 15 из 15 видео) полностью завершена:** корпус и Визуальная матрица — **51 видео / 1334 сегмента / 14 ячеек / 0 gap subdomains** (актуальный состав — `docs/video-hub-index.md`, вердикты — `output/video_admission/admission_log.json`).
- Из таблицы JOEY ниже **`5HQwoEZ41G8`** (2026-11-30) и **`r2K2ZvJio7I`** (2026-12-13, `ingest_scoped [351, 995]`, 19 сегментов) уже втянуты и `searchable`.
- Активная одобренная очередь пуста (`0` роликов). Остаются 3 неодобренных/отложенных JOEY-кандидата (`8g3Z1geC8BU`, `s5lhrzcRNqc`, `Sd1MpkDUNzo`) — без новой команды владельца в работу не брать.
- Для новых сканов каналов, пробации и ингеста использовать полный протокол `.agents/skills/videohub-dsh-worker/SKILL.md` (`Neon High` + `/usr/local/bin/dsh-worker`).

Порядок запуска новой сессии при появлении новой очереди:
1. Прочитай `.agents/skills/videohub-dsh-worker/SKILL.md` и разделы 3–6 этого файла.
2. Проверь `git status` в репозитории.
3. Медиа качай напрямую с VM через WARP (раздел 3.2) — туннель на Мак для ингеста не нужен.
4. Сделай дубль-чек ролика (`video_hub_index.py --check <id>`) и приступай по процедуре.

## 1. Что уже сделано (2026-11-30)

- `yb0RWQ0mbXg` (fashion, 13:55) втянут полностью: **24 сегмента, 45 кадров, 6 cells**, `scope=full`, receipt `searchable` 24/24, SHA `aff79049f5045a9f155eeb3a7a5c41b00f96e4b24f5c958bb91c817a40420530`.
- `5HQwoEZ41G8` (Topaz, 8:00) втянут полностью: **20 сегментов, 44 кадра, 5 cells (11 сегментов с cells)**, `scope=full`, receipt `searchable` 20/20, SHA `5346f596321c920d9d6ce9c6af4a01839abb4773397703bf44de40ca52ffcc92`; `audit_frames.py` — 0 промахов, `coverage=declared_scope`, guard-тесты 40 passed.
- Разметка перепроверена независимо тремя проходами: границы сегментов выровнены по ASR-блокам (были перекосы до 24 с), восстановлена потерянная реплика «Okay.» (317,54 с), снят ошибочный маркер 305 с (на кадре — talking head), добавлены кадры 315,1 и 325,1, дословность `content` сверена пословно (0,94–1,00). Итог: 20 сегментов, 44 кадра, 31 маркер, SHA `5346f596321c920d9d6ce9c6af4a01839abb4773397703bf44de40ca52ffcc92`; БД ↔ файл — 20/20 дословно (проверено через `show`).
- Фактические cells Topaz: `hybrid_ai_vfx_pipeline` (8 сегментов), `multimodal_generation/compare_models_for_task` (1), `character_consistency` (3), `prompt_architecture` (2), `scene_blocking` (1). Предварительные `montage_language`/`multimodal_generation` из плана не подтвердились: монтажной темы в ролике нет, зато есть финишинг-пайплайн Topaz и Seedance-промпт с Frame Map.
- **Фактчекинг 21:9:** утверждение «"21:9" в ролике нет» — ошибка прежней пробы. Свежий ASR и кадры подтверждают отдельную ветку 21:9: custom 5040×2160, bitrate constant 24. Ошибка возникла из-за поиска строки «21:9» в транскрипте, где она записана как «21x9».
- Аудит разметки `yb0RWQ0mbXg`: исправлены 8 неточностей (6 маркеров/visual + 2 кадра вне диапазона); после правок — повторный combine/import/embed, receipt снова `searchable`.
- Индекс: **36 видео / 873 сегмента**, JOEY — **10 / 201**. Матрица: **36 видео / 873 сегмента, 14 cells, 0 gap subdomains**; записи `yb0RWQ0mbXg` и `5HQwoEZ41G8` — `searchable`.
- В `admission_log.json` у обеих записей заполнены `cells`, `queue_status`, `segments_path`, `ingest_result` (+ `audit_note` у fashion).
- В git закоммичены `a17b8ef` (доки записи `yb0RWQ0mbXg`, 35/853), `11636ac` (гард матрицы + `bh-matrix-merge.py`), `6f103a7` (этот starter) и строка в `docs/DOCUMENTATION_MAP.md`. Правки 2026-11-30 по `5HQwoEZ41G8` в доках (`docs/plans/…`, `docs/roadmap/video-hub-scaling.md`, `docs/video-hub-index.md`) пока **не закоммичены** — ждут команды «зафиксируй». Каталог `output/` целиком в `.gitignore`: segments, receipt, матрица и `admission_log.json` живут только на `aspire` и в git не попадают.

**Матрица: только слияние.** Обновлять `/usr/local/bin/bh-matrix-merge.py --video-id <id> [--apply]`. Полную пересборку `backend/scripts/build_video_matrix.py` на рабочем файле **не запускать**: гард откажет при уменьшении, а с `--allow-shrink` она потеряет 15 исторических видео без receipt'ов. Для инспекции — `--output-dir /tmp/...`.

## 2. Очередь по приоритету

| # | Видео | Длит. | Формат | Чанки / часы | Гэпы и cells |
|---|---|---|---|---|---|
| 1 | `5HQwoEZ41G8` Topaz upscale | 8:00 | ✅ `ingest` full втянут 2026-11-30 (20 сегментов / 44 кадра) | 2 / 2–2.5 | Iris для лиц, Starlight precise отдельной моделью, digital noise 2–3, recover detail 20, grain 74 / 1.5–1.8, input low quality, advanced auto tuning, 3840×2160, вход 720p; **21:9 есть**: custom 5040×2160 + bitrate constant 24. Cells: `hybrid_ai_vfx_pipeline`, `multimodal_generation/compare_models_for_task`, `character_consistency`, `prompt_architecture`, `scene_blocking` |
| 2 | `r2K2ZvJio7I` Voice Sheet | 21:36 | ✅ `ingest_scoped [351, 995]` втянут 2026-12-13 (19 сегментов) | 2 / 2–3 | панграмма, voice sheet, эмоциональная матрица, двухпанельный эталон, «целые секунды»; эмотеги уже в корпусе. Cells: `emotion_and_voice_consistency`, `character_consistency`, `prompt_architecture` |
| 3 | `8g3Z1geC8BU` production guide | 36:40 | `ingest_scoped` 20:26–30:38 (1226–1838 с), нужно одобрение | 3 / 2–3 | 360°-проба локации, cut-on-action; element grid/2.39:1/24fps/30с — частично покрыты. Cells: `montage_language`, `scene_blocking`, `ai_video_direction` |
| 4 | `s5lhrzcRNqc` credits/assets | 11:38 | `ingest_scoped` 05:41–09:12 (341–552 с), нужно одобрение | 1 / 1–2 | правило 30°, «не спорь с LLM»; draft/ассеты/стемы уже покрыты. Cells: `montage_language`, `prompt_architecture` |
| 5 | `Sd1MpkDUNzo` Premiere plugin | 6:06 | `ingest` full, одобрен 08.10, низкий приоритет | 2 / 2–2.5 | reframe 1-клик + tracking, bg remove, upscale 4K/8K, draw-to-edit, 4–8 с; version_lock высокий + противоречие «плагина ещё нет». Cells: `montage_language`, `multimodal_generation` |

Не втягивать: `-Jm16O41Q1Q` MAGI-2 — `waitlist` (факты уже в Telegram-корпусе, version_lock high); короткометражки `iwuKQpLiE6c`, `zCCHERZRCRU`, `5_oGji_gEjg` — `reject_low_value`; `0YhhPQVXA7c`, `x5nP-3t6R9o` — `waitlist`.

Доказательства и вердикты: `output/video_admission/PROBE_REPORT_2026-11-30.md`; транскрипты — `output/video_admission/<id>/`. Для scoped-роликов сначала подтверди вердикт у владельца, потом режь медиа и втягивай.

## 3. Окружение

### 3.1. ASR

- venv `/srv/bh/.venvs/asr`; `faster-whisper 1.2.1`; **обязательно `av==13.1.0`** — PyAV 19 падает на `metadata_errors`.
- Модель `large-v3-turbo` уже закэширована; первый запуск грузит её из кэша.
- Если venv потерян:
  ```bash
  python3 -m venv /srv/bh/.venvs/asr
  /srv/bh/.venvs/asr/bin/pip install faster-whisper
  /srv/bh/.venvs/asr/bin/pip install 'av==13.1.0'
  ```

### 3.2. YouTube с VM (основной путь для медиа)

- **Медиа (`video.mp4` + `audio.m4a`)**: скачиваются **напрямую с VM через WARP** (проверено 2026-11-30 на `5HQwoEZ41G8`, ~22 MiB/s). Обязательны флаги `--proxy socks5h://127.0.0.1:40000 --js-runtimes "node:$(command -v node)" --remote-components ejs:github`:
  ```bash
  mkdir -p /tmp/<id>_ingest
  yt-dlp --proxy socks5h://127.0.0.1:40000 --js-runtimes "node:$(command -v node)" --remote-components ejs:github \
    --retries 5 -f "137/299/399/best" -o "/tmp/<id>_ingest/video.%(ext)s" "https://youtu.be/<id>"
  yt-dlp --proxy socks5h://127.0.0.1:40000 --js-runtimes "node:$(command -v node)" --remote-components ejs:github \
    --retries 5 -f "140/251/249/bestaudio" -o "/tmp/<id>_ingest/audio.%(ext)s" "https://youtu.be/<id>"
  ```
  Если скачался не `.mp4`/`.m4a` (например `.webm`), передавай фактическое расширение в `ingest_video.py`.
- **Авто-субтитры (`--write-auto-subs`, нужны только для проб новых роликов, НЕ для ингеста)**: YouTube `timedtext` отдаёт `HTTP 429` через WARP → их брать с Мака через туннель (разделы 3.3–3.4). Все 5 роликов текущей очереди уже прозондированы (`output/video_admission/<id>/`).
- Не перерегистрировать WARP; если вдруг медиа через WARP получат 429/bot-check — переходить на fallback через Мак (разделы 3.3–3.4).

### 3.3. Туннель на Мак (fallback для медиа и авто-субтитры для проб)

Для ингеста из текущей очереди **не требуется**, пока WARP (раздел 3.2) качает медиа.
Если нужен fallback: host слушает `127.0.0.1:2222` → Mac sshd. Ключ `/root/.ssh/mac_subs_ed25519`, пользователь `andreysazonov`.
Владелец поднимает туннель у себя:
```bash
ssh -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes \
  -N -R 2222:localhost:22 aspire
```
Проверка с VM:
```bash
ss -ltnp | grep 2222
ssh -p 2222 -i /root/.ssh/mac_subs_ed25519 andreysazonov@127.0.0.1 'echo OK'
```
Если ключа на Маке нет — добавить `/root/.ssh/mac_subs_ed25519.pub` в `~/.ssh/authorized_keys` (Remote Login включён).

### 3.4. yt-dlp на Маке (fallback и авто-субтитры)

`~/ytvenv/bin/yt-dlp` (2026.11.23). Standalone-бинарник на этом Маке висит — не использовать.
```bash
# видео (1080p h264) и аудио
~/ytvenv/bin/yt-dlp --retries 5 -f "137/299/399/best" -o "$HOME/joey_media_2026-11-30/<id>.video.%(ext)s" "https://youtu.be/<id>"
~/ytvenv/bin/yt-dlp --retries 5 -f "140/251/249/bestaudio" -o "$HOME/joey_media_2026-11-30/<id>.audio.%(ext)s" "https://youtu.be/<id>"
# авто-субтитры (для проб, не для ingest)
~/ytvenv/bin/yt-dlp --skip-download --ignore-no-formats-error \
  --write-auto-subs --sub-langs "en,en-orig" --sub-format vtt \
  -o "$HOME/joey_media_2026-11-30/<id>.%(ext)s" "https://youtu.be/<id>"
```
Перенос на VM:
```bash
mkdir -p /tmp/<id>_ingest
scp -P 2222 -i /root/.ssh/mac_subs_ed25519 \
  andreysazonov@127.0.0.1:'~/joey_media_2026-11-30/<id>.video.mp4' /tmp/<id>_ingest/video.mp4
scp -P 2222 -i /root/.ssh/mac_subs_ed25519 \
  andreysazonov@127.0.0.1:'~/joey_media_2026-11-30/<id>.audio.m4a' /tmp/<id>_ingest/audio.m4a
```
Для scoped-роликов качать полное видео, резать на VM (раздел 4.2).

### 3.5. Инструменты

`output/video_ingest/_tools/`:
- `slice_transcript.py <transcript.json> <start> <end>` — читаемый срез ASR с таймкодами;
- `check_segments.py <chunk_dir> [--offset <start_s>]` — приёмка чанка (visual, ids, кадры, 14 cells, таймкоды; для scoped передавай `--offset`);
- `audit_frames.py <video_ingest_dir>` — кадры существуют и не выходят за диапазон сегмента.

## 4. Процедура на ролик

### 4.1. Дубль-чек

```bash
backend/.venv/bin/python backend/scripts/video_hub_index.py --check <id>
# exit 0 FREE; exit 10 DUPLICATE — остановиться и сообщить владельцу
```

### 4.2. Медиа и Stage 1

Full:
```bash
backend/.venv/bin/python backend/scripts/ingest_video.py \
  --video /tmp/<id>_ingest/video.mp4 --audio /tmp/<id>_ingest/audio.m4a \
  --video-id <id> --out /tmp/<id>_ingest --chunk-minutes 5 \
  --asr-python /srv/bh/.venvs/asr/bin/python
```
Scoped (пример: диапазон 351–750 с, `offset=351`, `duration=399`):
```bash
# Не использовать -c copy: оно привязывается к ближайшему keyframe (сдвиг 2–8 с и рассинхрон A/V).
# Точная покадровая резка:
ffmpeg -y -ss 351 -i /tmp/<id>_ingest/video.mp4 -t 399 -c:v libx264 -preset veryfast -crf 23 -an /tmp/<id>_ingest/cut.mp4
ffmpeg -y -ss 351 -i /tmp/<id>_ingest/audio.m4a -t 399 -c:a aac -b:a 128k /tmp/<id>_ingest/cut.m4a
# Проверить длительность исходного полного видео (нужна для video_metadata.duration_seconds):
ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 /tmp/<id>_ingest/video.mp4

backend/.venv/bin/python backend/scripts/ingest_video.py \
  --video /tmp/<id>_ingest/cut.mp4 --audio /tmp/<id>_ingest/cut.m4a \
  --video-id <id> --out /tmp/<id>_ingest --chunk-minutes 5 \
  --asr-python /srv/bh/.venvs/asr/bin/python
```
При разметке scoped:
- **прибавляй `offset` среза** (например, `351`) к `timestamp_seconds` и `frames[].time_s`, чтобы deep-links вели на исходную шкалу YouTube;
- в `video_metadata` указывай `scope="ingest_scoped"`, `scope_range_s=[start, end]` и **`duration_seconds` исходного полного видео** (из `ffprobe` по `video.mp4`, НЕ `cut.mp4` — иначе `audit_frames.py` упадёт на последнем сегменте после сдвига на `offset`).

### 4.3. Stage 2

По одному чанку: `output/video_ingest/_tools/slice_transcript.py` для речи, `read_image` для sheets/native-кадров, затем
`chunks/chunk_NN/segments.json`. Проверка:
```bash
backend/.venv/bin/python output/video_ingest/_tools/check_segments.py /tmp/<id>_ingest/chunks/chunk_NN
# Для scoped-ролика добавь --offset <start_s>, например: --offset 351
```
Границы чанков при `--chunk-minutes 5` (overlap 25 с): чанк 1 — 0–300 с; чанк 2 — с 300 с (не с 275); чанк 3 — с 575 с и так далее (каждый следующий аннотируется с конца предыдущего, чтобы не дублировать overlap). Точные границы всегда сверяй по `chunks_index.json`; для scoped прибавляй `offset`.

### 4.4. Combine, импорт, эмбеддинги

```bash
mkdir -p output/video_ingest/<id>
cp -a /tmp/<id>_ingest/chunks /tmp/<id>_ingest/chunks_index.json \
  /tmp/<id>_ingest/meta.json /tmp/<id>_ingest/transcript.json output/video_ingest/<id>/
backend/.venv/bin/python backend/scripts/ingest_video.py --combine --out output/video_ingest/<id>
backend/.venv/bin/python output/video_ingest/_tools/audit_frames.py output/video_ingest/<id>
backend/.venv/bin/python backend/scripts/import_video_json.py output/video_ingest/<id>/segments.json --dry-run
backend/.venv/bin/python backend/scripts/import_video_json.py output/video_ingest/<id>/segments.json
backend/.venv/bin/python backend/scripts/embed_posts.py --continuous \
  --receipt output/video_ingest/<id>/segments.import-receipt.json
```
Импорт — только из постоянного `output/video_ingest/<id>/segments.json`; receipt привязан к SHA и пути. Первый импорт нового ролика — без `--replace-video`. После правок разметки: правь chunk JSON → combine → import (без `--replace-video`, если `segment_id` не удалялись и не перенумеровывались; иначе с `--replace-video`) → embed заново.

### 4.5. Журнал решений (до матрицы)

Для нового ролика запись в `output/video_admission/admission_log.json` (локальный, в git не идёт) создаётся **после одобрения владельцем** и до импорта: `verdict`, `scope`, `cells`, `attributes`.
После успешного импорта в ту же запись добавь:
`cells`, `queue_status="ingested_<date>"`, `segments_path="output/video_ingest/<id>/segments.json"`, `ingest_result`, `reviewed_at`.
Без `cells` и `segments_path` свежая сборка не покажет ролик в Матрице, и `bh-matrix-merge.py` нечего будет добавить.

### 4.6. Проверки, матрица, индекс, документы

```bash
backend/.venv/bin/python backend/scripts/expert_scout.py videos --video-id <id> --json
backend/.venv/bin/python backend/scripts/video_hub_index.py --check <id>   # ожидаем DUPLICATE
backend/.venv/bin/python -m pytest -o addopts="" backend/tests/test_video_ingest_guards.py -q
/usr/local/bin/bh-matrix-merge.py --video-id <id>           # dry-run
/usr/local/bin/bh-matrix-merge.py --video-id <id> --apply   # merge + backup
backend/.venv/bin/python backend/scripts/video_hub_index.py --write
/usr/local/bin/expert-scout "<вопрос по конкретным приёмам ролика>"
```
Ожидаемо: receipt `searchable`, `scope` непустой, `coverage=declared_scope`, guard-тесты 40 passed, Scout-прогон `completed` и находит deep-links нового ролика; после слияния Матрица остаётся 35/853 + новый ролик (не меньше). Повторный merge уже втянутого ролика ничего не меняет.

Затем обновить `docs/video-hub-index.md` (генерируется), план JOEY и `docs/roadmap/video-hub-scaling.md`; `Last updated` — текущая дата. Коммит — только по «зафиксируй».

## 5. Стандарт Stage 2

- `visual` у **100%** сегментов: `kind`, `app`/`model`, `settings`, `observed`, `prompt_verbatim` где применимо.
- `[НА ЭКРАНЕ, N с: …]` — в каждом сегменте, где на экране есть читаемое: промпт, панель, настройки, цифры, кадр результата. Чистый talking head маркера не требует.
- `frames` — только проверенные кадры; `time_s` и путь сверены с исходником; кадр внутри диапазона сегмента.
- `matrix_cells` — у подтверждающих сегментов, строго `creative_multimodal/<subdomain>/<intent>`.
- `segment_id` — сквозной по видео; `topic_id` гранулярный; `scope` и настоящий `published_at` — в метаданных каждого чанка.
- RU-заголовок и summary, EN-content дословно; чинить только очевидные искажения брендов (Seedance, Higgsfield), смысл не менять.

## 6. Грабли (из аудита `yb0RWQ0mbXg`)

1. **Порядок плиток в contact sheet не соответствует времени.** Не угадывать таймкод по сетке: каждый маркер/кадр проверять отдельным `read_image` по имени файла (в имени — секунды × 10).
2. **Титры и оверлеи** («voice consistency», «not sponsored», карточки вопросов) появляются на 2–10 секунд раньше/позже, чем кажется по сетке. Маркер ставить по фактическому кадру.
3. **Кадр обязан попадать в диапазон сегмента** — после combine запускать `audit_frames.py`; в аудите было 2 таких промаха (359→360.1, 760.2→770.2).
4. **Не обрезать мысль на границе чанка**: конец сегмента чанка 1 продолжается в чанке 2 с 300 с; не дублировать текст.
5. **`visual` не должен противоречить кадру**: если на кадре интервью, не писать «3-panel».
6. **Не верить ASR на брендах**: Seed Dance → Seedance, Higgs field → Higgsfield; цифры и промпты подтверждать по кадрам.
7. **Искать факты с вариантами написания** (урок `5HQwoEZ41G8`): `21x9` в транскрипте и `21:9` в тексте — одно и то же. Поиск одной формой дал ложный вывод «в ролике этого нет»; перед отрицательным выводом проверяй `21x9`, `21:9`, `21/9`, `2.39`, «twenty one by nine».
8. **Экранный кадр должен попадать и в сегмент, и в его смысл**: границу сегмента выравнивай по ASR-блоку и фактическому кадру (так `1012` начинается с 305,04 с, а не с 300, а `1010` — с 246,86 с), а не приклеивай кадр к чужому диапазону — `audit_frames.py` это ловит.

## 7. Приёмка (definition of done)

- 24/24 (или N/N) сегментов с `visual`; кадры существуют и в диапазоне; дублей `segment_id` нет.
- Receipt: `status=searchable`, `indexed_segments == segments`, SHA файла совпадает с receipt.
- `videos --json`: `scope` непустой, `coverage=declared_scope`, `segment_count` совпадает.
- `video_hub_index.py --check` → `DUPLICATE`; guard-тесты 40 passed; Scout-прогон `completed` с deep-links.
- Индекс обновлён, Матрица слита через `bh-matrix-merge.py` (36/873 + новый ролик, без потерь); запись в журнале заполнена; отчёт `output/video_ingest/<id>/INGEST.md` (по желанию, но полезно).

## 8. Ограничения

- Только staging; production и data release не трогать.
- БД напрямую не читать (только `expert_scout.py` read-only); receipt'ы вручную не создавать.
- Не более 1–2 роликов за раз; после каждого — индекс/матрица.
- Не откатывать чужие изменения; `reset --hard`, `clean`, force-push запрещены.
- Секреты, `.env`, токены, дампы БД не читать и не коммитить.
- Язык общения и комментариев — русский или английский.

## 9. Первые шаги и что нужно от владельца

1. Прочитать этот файл; проверить `git status`. После ингеста `5HQwoEZ41G8` в рабочем дереве незакоммичены правки доков (starter, план JOEY, roadmap, индекс) — они ждут команды «зафиксируй»; сам `output/` (журнал, segments, receipt, матрица) вне git и живёт только на `aspire`.
2. Качать медиа напрямую с VM через WARP (раздел 3.2); туннель на Мак (раздел 3.3) просить у владельца только как fallback при 429/bot-check.
3. Следующий ролик — `r2K2ZvJio7I` (Voice Sheet, scoped 351–750 с). Сначала подтверди scoped-вердикт у владельца, потом режь медиа и втягивай.
4. Для `8g3Z1geC8BU` и `s5lhrzcRNqc` — тоже короткое подтверждение scoped-вердикта перед ingest.
5. Матрица обновляется только `bh-matrix-merge.py`; полную пересборку не запускать — она не должна уменьшать 36/873.
6. Коммит документов — только по «зафиксируй».
