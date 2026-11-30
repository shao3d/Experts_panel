# 🎥 Video Hub Operator Playbook

> **Хост на 2026-11-28:** `aspire:/srv/bh/Experts_panel`. Панель не развёрнута;
> ингест, Scout и видео-матрица работают. Скачивание — только через WARP.

**Role:** Expert Digital Twin Creator
**Status:** Active Workflow (scripted extraction + agent annotation and review)
**Last updated:** 2026-10-24
**Owner:** Project owner

---

## 🎯 Objective
Transform raw video content (YouTube/MP4) into source-backed segments and topics for VideoHub search through Expert Scout. Current operating boundaries: `docs/architecture/video-hub-service.md` → "Current Operating Mode".

---

## 🤖 Phase 0: Automated Ingest (preferred)

The preferred workflow combines scripted media extraction with agent annotation and source review. It is not an unattended LLM runner. Full details:
`docs/architecture/video-hub-service.md` → "Automated Ingest Pipeline".

### Модель для ведения онбординга

Распределение ролей согласовано владельцем 2026-09-30:

| Роль | Модель и reasoning | Ответственность |
|---|---|---|
| Ведущий агент | Astra Medium | Ценность видео, решение по overlap и scope, постановка задач, сверка полноты по исходникам, приёмка разметки Матрицы и итоговых ответов |
| Технический исполнитель | Sol 6.1 low | Метаданные и подготовка материалов, черновой список тем с указателями на исходник, запуск разрешённых технических шагов и проверка их результатов |
| Исполнитель фазы 6 | Sol 6.1 high | Подробный разбор назначенного чанка: речь и кадры, самостоятельные приёмы, точные экранные инструкции, `segments.json`, предложения `matrix_cells` и список неопределённостей |

Фаза 6 в обсуждении с владельцем соответствует **Stage 2 / шагу 0.3** ниже.
Это организация работы агентов, а не новый автоматический LLM-runner.
Ведущий создаёт двух исполнителей с явно заданными моделью и reasoning;
не считать модель новой сессии автоматически выбранной Astra. Успех Sol в
экзамене поиска не доказывает качество разметки видео. Первые результаты
Sol high проверяются ведущим по исходному тексту и кадрам до расширения работы.

Для следующей работы рассматривается Sol 6.1 high как ведущий, с xhigh для
сложных разборов. Это рекомендация, а не проверенная эквивалентность Astra
Medium: сравнение ведущих на одной задаче ещё не проведено. Модель текущего
чата выбирает владелец; таблица выше описывает команду завершённого онбординга.

Технический исполнитель не решает, какие полезные фрагменты отбросить.
Исполнитель фазы 6 сохраняет самостоятельные инструкции даже внутри знакомой
темы; спорные повторы и противоречия передаёт ведущему. Для задания ему нужны
chunk, текст, sheets/native frames, offset исходного видео и выделенный диапазон
`segment_id`. Нечитаемый экранный текст и отсутствие свидетельств отмечаются,
а не восполняются по памяти. Разметка ячеек требует конкретных сегментов.

Параллельная запись в один артефакт запрещена: исполнитель фазы 6 владеет только
назначенным chunk JSON; технический исполнитель запускает combine/import лишь
после приёмки ведущим. Каждый исполнитель учитывает чужие изменения и не
откатывает их. При спорном качестве ведущий углубляет проверку по исходникам;
сводка исполнителя не заменяет такую проверку. Делегирование не отменяет
согласование владельцем вердикта ingest и отдельные правила релиза.

Probe по существующему корпусу идёт через штатный Скаут; его текущая модель и
режим описаны в [руководстве Скаута](expert-scout.md). Скачивание, нарезка,
combine/import и пересборка Матрицы остаются скриптовыми шагами. ASR использует
локальный faster-whisper (по умолчанию large-v3-turbo); это отдельная задача.
MiMo из [анализа дрифта](drift-analysis.md) к онбордингу не подключена.

### 0.0 Duplicate check (MANDATORY)

Before any work on a new video, run the read-only index checker against the
staging DB (`backend/data/experts.db`). This is the source for data releases,
not a live comparison with production; staging can include unpublished videos. All URL shapes normalize to one
identity (`watch?v=…&t=…`, `youtu.be/…?si=…`, `/shorts/…`).

```bash
backend/.venv/bin/python backend/scripts/video_hub_index.py --check <youtube_url|youtube_id>
# exit 0  -> FREE: нет в VideoHub, можно брать в работу
# exit 10 -> DUPLICATE: уже есть (автор, название, сегменты, дата)
```

The full inventory lives in `docs/video-hub-index.md`, grouped by author
(`Higgsfield AI`, …). Regenerate it after every import with:

```bash
backend/.venv/bin/python backend/scripts/video_hub_index.py --write
```

If `--check` reports DUPLICATE — **stop and notify the owner**: author, video
title, segment count, publication date. Re-process an already imported video
only with the owner's explicit consent, and then only with `--replace-video`
at import time (0.4).

### 0.0a Channel sweep (2026-10-24)

"Is there anything new from this author?" is answered by `channel_id`, not by
the author label: one channel may sit in the corpus under two labels (`JOEY`
vs `JOEY (noisygroup)`), and a label-based "latest video" check then lies.
Read-only audit — uploads x staging corpus x `admission_log.json`:

```bash
backend/.venv/bin/python backend/scripts/channel_audit.py UCG0sRL6J1x62Y-FQTrJmP1w          # RSS window (15 latest)
backend/.venv/bin/python backend/scripts/channel_audit.py UCG0sRL6J1x62Y-FQTrJmP1w --ytdlp  # full /videos tab (WARP)
backend/.venv/bin/python backend/scripts/channel_audit.py --channel <id> --strict           # exit 2 when a video has no verdict
```

Known channel ids: JOEY — `UCG0sRL6J1x62Y-FQTrJmP1w`. Author labels are
canonicalised on import via `backend/src/utils/video_authors.py`; old rows are
repaired with `backend/scripts/normalize_video_authors.py --dry-run|--apply`.
A new video from a known channel still goes through 0.0 and 0.0b before ingest;
the sweep only answers "what is on the channel vs what we have".
at import time (0.4).

### 0.0b Knowledge-matrix gate (MANDATORY, механика: `docs/architecture/expert-admission-control.md` §16)

Перед любым ingest нового видео — гейт ценности ДО скачивания медиа.
Полный цикл: траскрипт-проба → probe Скаутом → вердикт → `admission_log`.

1. **Транскрипт-проба:** забрать YouTube auto-captions (механика доступа — шаг 0.1
   ниже; гигиена транскрипта — `expert-admission-control.md` §16.3), один LLM-вызов:
   3–5 реальных тем + черновые `prompt_density` / `version_lock` / `durable_share`.
   Транскрипт — артефакт в `output/video_admission/<id>/`, в БД не импортировать.
2. **Probe-чек Скаутом:** 3–5 вопросов по конкретным приёмам транскрипта (RU и EN) через
   `scripts/expert_scout.sh`. Overlap подтверждается прочитанным источником с тем же
   действием, условием и существенными деталями. Совпадение общей темы или ячейки
   матрицы недостаточно: общий совет о правках клиента не заменяет инструкцию
   про чёрную заглушку для жидкости или speed ramp. Исключая блок, проверь каждый
   полезный приём внутри него; частичное совпадение не исключает весь блок.
   Пустой успешный поиск — кандидат на gap, а ошибка/partial — незавершённая проверка.
   Артефакты — `output/video_admission/<id>/scout_probe*.md`.
3. **Вердикт** в `output/video_admission/admission_log.json`: `ingest` /
   `ingest_scoped` / `waitlist` / `reject_*` + `decision_basis` (маппинг gap-тем
   на source_key) и `caveat` (version_lock / durable_share). Владелец
   утверждает вердикт до старта ingest.
4. **Если `ingest_scoped`:** gap-диапазоны локализовать по vtt-таймкодам,
   срезать один сплошной диапазон ffmpeg-ом на VM (overlap-вставка дешевле
   второго offset), Stage 1/2 только на срезе. **Грабля:** таймкоды ASR —
   относительно среза; при разметке сегментов прибавлять offset, иначе
   deep-links будут вести не туда (`expert-admission-control.md` §16.3).

Свежий пример полного прогона (2026-10-24): `r2UTG2ZyZTU` (scoped 0–1174 с)
и `ZkI0ffqr6-0` (full) — разбор и журнал в
[плане](../plans/2026-10-24-joey-author-cleanup-starter.md).

Пример полного прогона: `OiULPvTJ-0E` (2026-09-20) — ядро overlap, вердикт
`ingest_scoped`, импортировано 8 сегментов хвоста 10:25–19:42, gap-темы
(robo-arm, hypermotion, two-layer prompt) ищутся Скаутом.

### 0.1 Get the media onto the VM

**Хост на 2026-11-28:** «VM» здесь означает `aspire` (`ssh aspire`, 4 vCPU /
8 GB), репозиторий в `/srv/bh/Experts_panel`. Прежний `oracle-work`
терминирован; WARP на `aspire` уже настроен на том же порту `40000`.

YouTube blocks the VM datacenter IP directly ("Sign in to confirm you're not a
bot"). Three paths, in order of preference (0.1a verified 2026-09-26):

**0.1a. Cloudflare WARP in SOCKS-proxy mode on the VM (preferred, no other
machine needed).** Free, community-verified method for datacenter IPs. The
client runs in proxy mode only — a local SOCKS5 on `127.0.0.1:40000`, so the
panel/SSH traffic is untouched and only yt-dlp goes through WARP:

```bash
# one-time setup (arm64/jammy): apt repo pkg.cloudflareclient.com, package
# cloudflare-warp; then:
warp-cli --accept-tos registration new
warp-cli --accept-tos mode proxy
warp-cli --accept-tos connect          # SOCKS5 on 127.0.0.1:40000
# download (rate-limited per community advice; formats are often 50fps —
# request 299/303/399, not just 137):
yt-dlp --proxy socks5h://127.0.0.1:40000 --js-runtimes node:/usr/bin/node \
  -r 5M -c -f "299/303/399/312/18/best" -o video.mp4 URL
yt-dlp --proxy socks5h://127.0.0.1:40000 --js-runtimes node:/usr/bin/node \
  -r 5M -c -f "140/251/249/bestaudio" -o audio.m4a URL
```

Notes: `warp-cli` needs the global `--accept-tos` flag before the subcommand;
proxy mode does not hijack the default route. The `bgutil-ytdlp-pot-provider`
PO-token sidecar was tried and is NOT required with WARP (it even slows
requests when its container cannot reach the proxy) — keep it disabled unless
downloading without WARP. Old notes: keep `-r 5M` (faster rates trigger 403 on
new videos) and avoid hard `[ext=mp4]` constraints (they fall back to blocked
legacy clients).

Fallback paths when WARP is unavailable (detail and commands —
`docs/archive/2026-09-20-videohub-knowledge-matrix-proposal.md` §6.4a,
историческая деталь):

- **G15 (Windows laptop, preferred, 2026-09-20):** fresh `yt-dlp.exe` in
  `%USERPROFILE%\expp` opens formats up to 4K (video `-f 137`, EN-original
  audio `-f 140-20`); persistent reverse tunnel G15→VM on port 2223
  (Task Scheduler `expa-vm-tunnel`), then `scp -P 2223` pulls files to VM.
- **Mac (backup):** reverse tunnel `-R 2222` (the `fetch_audio.sh` pattern),
  SSH from VM with `~/.ssh/mac_remote`. Verified capable of FULL 1080p ingest
  on 2026-09-25 (G15 offline) when the download stack is fresh: standalone
  `yt-dlp` in `~/.local/bin` (the brew-pip copy is stale and dies with
  HTTP 403 / SABR) plus `deno` in `~/.deno/bin` for the n-sig challenge —
  put both on PATH. Video `-f 137`, audio `-f 140/251/bestaudio` (opus is
  fine for ASR). Run downloads under `nohup` so an SSH drop does not kill
  them. The Mac has no ffmpeg (Stage 1 runs on the VM) and overheats on
  long work.

### 0.2 Stage 1 — deterministic extraction (no LLM, no DB)

```bash
backend/.venv/bin/python backend/scripts/ingest_video.py \
  --video /path/video.mp4 --audio /path/audio.m4a \
  --video-id <youtube_id> --out /tmp/<id>_ingest \
  --chunk-minutes 5
```

- ASR: `backend/scripts/asr_whisper.py` (faster-whisper int8, CPU, glossary-biased, auto language).
- Chunks: `chunks/chunk_NN/` with coarse frames, contact sheets, change curve, cue windows, dense frames.
- Caps per chunk: `--max-windows-per-chunk`, `--max-dense-frames-per-chunk`; artifacts are review-only.
- Reuse `--transcript <json>` / `--skip-asr` for re-runs.

При повторном использовании ASR сверь его интервалы с длительностью исходного
медиа. Сохраняй оригинал; в отдельной подготовленной копии убирай только
записи за концом файла и явно отмечай обрезанный последний интервал.
Повторяющийся или подозрительный текст внутри видео требует проверки по
источнику, а не автоматического признания полезной речью.

Лимиты dense frames могут удалить окна. Это ограничение объёма кадров,
а не подтверждение полноты разметки: просмотри coarse sheets всего чанка
и извлеки дополнительные native-кадры для пропущенных промптов или цифр.

### 0.3 Stage 2 — LLM pass per chunk
Read one chunk (transcript slice + sheets + native frames), write
`chunks/chunk_NN/segments.json` with the extended schema (`visual`, `frames`),
then forget the frames. Disk is the memory.

Выходной чек-лист чанка (без него разметку возвращают на ремонт):

- `visual` есть у **каждого** сегмента: `kind`, `app`/`model`, `settings`,
  `observed`, `prompt_verbatim` где применимо. Корпусной стандарт — проверь
  после импорта: `message_text like '%VISUAL:%'` должен давать все сегменты.
- `[НА ЭКРАНЕ, N с: …]` — в каждом сегменте, где на экране есть читаемое
  (промт, панель, настройки, кадр результата). Чистый talking head маркера не
  требует.
- `frames` — только проверенные кадры; `time_s` и путь сверены с исходником.
- `matrix_cells` — у каждого подтверждающего сегмента, строго `domain/subdomain/intent`.

Number `segment_id` **continuously across chunks** (do not restart from 1001 in
each chunk): `--combine` fails on duplicates, and duplicate virtual IDs would
otherwise overwrite segments at import time.

Combine сохраняет разные инструкции даже при одинаковой теме и близких таймкодах. Удаляются только одинаковые свидетельства из соседних чанков. Искусственно менять `topic_id` ради обхода дедупликации больше не требуется.

- **[НА ЭКРАНЕ] по кадрам, OCR помогает чтению.** Промпты и настройки
  сверяй с native-кадрами: результат OCR сам по себе не подтверждает точность
  символов. На VM проверен `rapidocr-onnxruntime 1.4.4` в `/usr/bin/python3`
  (Python 3.10, пользовательский пакет `ubuntu`; не backend venv).
  У установленной модели `ch_PP-OCRv4_rec_infer.onnx` нет полного русского
  алфавита — распознавание русских надписей этой конфигурацией не считать
  надёжным. Проверено 2026-09-30 по словарю в metadata ONNX-модели.
  Нечитаемое не выдумывать; важные цифры и промпты проверять визуально.

### 0.4 Combine, import, embed

```bash
backend/.venv/bin/python backend/scripts/ingest_video.py --combine --out /tmp/<id>_ingest
backend/.venv/bin/python backend/scripts/import_video_json.py /tmp/<id>_ingest/segments.json --dry-run
backend/.venv/bin/python backend/scripts/import_video_json.py /tmp/<id>_ingest/segments.json
backend/.venv/bin/python backend/scripts/embed_posts.py --continuous --receipt /tmp/<id>_ingest/segments.import-receipt.json
```

До combine: каждый чанк должен содержать согласованные метаданные ролика, включая настоящую дату публикации. Проверяется весь ожидаемый набор чанков. Пути кадров автоматически перебазируются относительно каталога чанка; проверить существование файлов всё равно нужно. Import без даты, с пустым текстом, отрицательным таймкодом или конфликтующей идентичностью останавливается.

Перед завершением онбординга сохрани весь набор `chunks/`, `chunks_index.json`
и используемые кадры в `output/video_ingest/<id>/`, а не только итоговый JSON
и receipt. Ремонт вноси в chunk JSON, затем выполняй combine: исправление
только итогового файла потеряется при пересборке. Финальный import/receipt
должен соответствовать именно принятому файлу; повторный combine не должен
менять его содержимое.

Финальный импорт выполняй из постоянного `output/video_ingest/<id>/segments.json`
(или из точного `segments_path` admission-записи), затем подтверждай индексацию
по receipt рядом с этим файлом. Копирование JSON и receipt из `/tmp` само по
себе не переносит подтверждение: Матрица проверяет и SHA256, и точный путь
источника. Одинаковые байты при разных путях не подтверждают постоянный
артефакт. Receipt вручную не переписывать — получить его штатным импортом.

Для scoped ingest сохраняй `video_metadata.scope` и `scope_range_s` (границы на исходной шкале YouTube). `timestamp_seconds` — навигационный keyframe; `start_seconds`/`end_seconds` добавляй только при проверенных границах. Импорт эти поля сохраняет, но не выдумывает отсутствующее покрытие.

`scope` объявляй для **каждого** ingested-ролика, а не только для scoped: полный приём — `"full"` (`scope_range_s: null`), частичный — `"ingest_scoped"` с `scope_range_s`. Поле живёт в метаданных каждого чанка, поэтому правку вноси в chunk JSON и проходи `--combine`; без объявления корпус отдаёт `coverage = unknown`, и Скаут не знает заявленного объёма приёма. После импорта проверяй вывод:

```bash
backend/.venv/bin/python backend/scripts/expert_scout.py videos --json
```

У каждого ingested-видео должно быть непустое `scope` и `coverage = declared_scope`. Пример ремонта отсутствующего `scope` — `docs/quality/2026-10-11-higgsfield-onboarding-and-scope-repair.md`.

Phase 1: до импорта сопоставь реальные сегменты с ячейками таксономии: `matrix_cells: ["domain/subdomain/intent"]` у каждого подтверждающего сегмента. Это лёгкая разметка, не отдельный тяжёлый паспорт. В `admission_log.json` сохраняй выбранные cells и `segments_path`, если источник лежит вне стандартного ingest-каталога.

После успешной фиксации транзакции в staging (не Git commit) импорт создаёт `segments.import-receipt.json` со статусом `loaded`, SHA256 источника и соответствием cell → source_key. Команда embedding выше должна закончиться успешно и подтвердить `searchable`. Только затем обновляй матрицу **через слияние** (НЕ перезаписывай рабочий файл полной пересборкой `build_video_matrix.py` — у 15 старых роликов нет receipt, и полная пересборка их потеряет!):

```bash
/usr/local/bin/bh-matrix-merge.py --video-id <youtube_id>           # dry-run
/usr/local/bin/bh-matrix-merge.py --video-id <youtube_id> --apply   # обновить .json + .md с бэкапом
```

Обновление матрицы — обязательный шаг чек-листа, а не отдельное обещание:
забыл примёржить — карта устаревает (`video_matrix.md`/`.json` обновляются скриптом,
руками их не править). Полный `bh-ingest matrix` пишет в отдельный каталог
`video_matrix_rebuild_<дата>` только для инспекции.

Старые материалы без receipt считаются неподтверждёнными, а не отсутствующими в базе. Не создавай подтверждения вручную по одному verdict. Их проверка/повторный импорт — отдельная работа с данными по разрешению владельца. Изменение исходного JSON делает receipt устаревшим; после уточнения разметки повтори импорт и проверку индексов. Уже импортированные материалы эти правки кода не пересоздают.

Re-importing the same video after re-segmentation: add `--replace-video` so the
old segments (matched by canonical video URL) and their embeddings are deleted
before the new ones are imported.

Production promotion of the updated DB is a separate owner-authorized data release.
Follow [the operations guide](../operations.md#data-release-обнови-базу), including
the scoped visual release when explicitly requested. An onboarding task alone
does not authorize production promotion.

---

## Инструкции для разметки чанка

Используй правила ниже на шаге 0.3 вместе с расширенным контрактом `visual`,
`frames`, scope и `matrix_cells` из шагов 0.3–0.4 и архитектурного SSOT.
JSON-пример — минимальная форма, а не разрешение потерять экранные инструкции
или разметку Матрицы. Идентификаторы остаются сквозными по всему видео.

Перед импортом проверяй содержательную точность по исходным кадрам и ASR,
отдельно от технической валидности JSON и receipt. Для длинного экранного
промпта нужны читаемые кадры всех заявленных частей; обрезанный текст помечай
как частичный, пересказ не называй дословной цитатой. Разногласия речи и экрана
сохраняй с отдельными привязками, не выбирай молча одну версию. Прежде чем
объявлять конфликт настройки, проверь её последовательность: промежуточное
значение до клика не является финальным. Сверяй не только наличие файла
кадра, но и его содержание и время; `time_s` не исправляет неподходящий кадр. Сверяй границы
речи, экранные таймкоды и ячейки Матрицы с конкретными сегментами. Итоговые
вопросы Скауту должны проверять эти детали, а не только общий смысл видео.
Полный исторический поисковый стенд после каждого видео не обязателен;
выбор проверок — [«Когда запускать» в гайде Скаута](expert-scout.md#когда-запускать).
Coarse-кадры с шагом в несколько секунд дают приблизительную точку отбора:
совпадение имени файла и `time_s` не доказывает точное время изображения.
Для важного экранного текста сверяй исходный момент видео и при необходимости
извлекай точный кадр, сохраняя его в ingest-каталоге. Перед повторным импортом
обязательно сравни результат combine с принятой разметкой: исправления только
итогового JSON нельзя считать завершённым ремонтом.
Пример независимой приёмки и ремонта:
[ревью тройки MiMo](../quality/2026-10-02-mimo-video-onboarding-review.md) и
[повторная приёмка 2026-10-04](../quality/2026-10-04-mimo-trio-repair.md).
Ремонт исходных частей, точных кадров и экранных инструкций:
[JOEY Director, 2026-10-09](../quality/2026-10-09-joey-director-repair.md).

### 📝 The Golden Prompt (System Instructions)

```text
Ты — Senior AI Knowledge Architect. Твоя задача — провести глубокий мультимодальный анализ видео и превратить его в структурированную базу знаний (Knowledge Nodes).

ПРАВИЛА АНАЛИЗА:
1. ВИЗУАЛЬНЫЙ КОНТЕКСТ (MULTIMODAL): В отобранных полезных сегментах фиксируй значимое видимое в квадратных скобках [НА ЭКРАНЕ: ...] внутри поля 'content'. Разделяй два случая: служебный фон (говорящий, браузер, обои слайда) — кратко; ценная нагрузка (промт, настройки/параметры генерации, код, формулы, точные цифры, заголовок) — ДОСЛОВНО, промт в кавычках, настройки коротким списком. Нечитаемое — пиши [НА ЭКРАНЕ: текст нечитаем], не выдумывай.
2. СЕМАНТИЧЕСКИЕ ГРАНИЦЫ: Один сегмент = одна законченная мысль. Не режь на полуслове.
3. ПРАВИЛО "КЛЕЯ": Конец сегмента N дублируется в начале сегмента N+1 (1-2 предложения).
4. ТЕМАТИЧЕСКИЕ НИТИ (TOPIC_ID): 
   - Группируй сегменты одной темы под одним ID.
   - ВАЖНО: Меняй topic_id при смене логического блока (главы) или каждые 10-15 минут.
   - ИЗБЕГАЙ гигантских тем на все видео. Используй гранулярные ID: "rag_intro", "rag_architecture".
5. ДОСЛОВНОСТЬ: Речь автора сохраняй дословно.
6. ДАТА ВЫХОДА: в video_metadata.published_at всегда ставь дату публикации видео на YouTube (YYYY-MM-DD) — поле обязательно.
7. КЛЮЧЕВЫЕ КАДРЫ (ON-SCREEN MOMENTS): значимые моменты фиксируй меткой [НА ЭКРАНЕ: ...] в 'content', а в timestamp_seconds ставь СЕКУНДУ ПОЯВЛЕНИЯ кадра, не начало сегмента. Ключевой = читаемый текст (промт/заголовок/метрика), интерфейс/настройки/модалка, таблица/график/код/формула, результат генерации, «до/после», клик или уведомление. Каденция ~1 кадр/15 сек, но без насилия. При сомнении — фиксируй. Частично нечитаемое помечай [НА ЭКРАНЕ (неуверенно): ...].
8. ОТБОР В КОРПУС: Полный разбор видео не требует импорта каждой реплики. Сохраняй самостоятельные инструкции, условия применения, ограничения, примеры и конкретные критерии выбора. Анонсы, розыгрыши, благодарности и общую мотивацию без такого содержания оставляй в исходниках. Полезный фрагмент без подходящей ячейки Матрицы сохраняй в поиске. Анонс скилла или надпись о применённой функции сами по себе не подтверждают пошаговый процесс или ячейку workflow.

ФОРМАТ ВЫХОДА (JSON):
{
  "video_metadata": { "title": "...", "author": "Author or channel name", "url": "...", "duration_seconds": 0, "published_at": "YYYY-MM-DD" },
  "segments": [
    {
      "segment_id": 1001,
      "topic_id": "slug",
      "title": "Заголовок",
      "summary": "Резюме",
      "content": "[НА ЭКРАНЕ: ...] Текст...",
      "timestamp_seconds": 123
    }
  ]
}
```

## Резервный ручной экспорт

Если материал размечается в AI Studio или другом интерфейсе, действуют те же
требования к первоисточникам, метаданным, таймкодам и приёмке, что и на шаге 0.3.
Для длинного видео работай по чанкам; не загружай весь ролик в один проход.
Перед `--combine` приведи части к структуре `chunks/chunk_NN/segments.json`
с согласованными метаданными и уникальными `segment_id` по всему видео.
Разные инструкции внутри одной темы сохраняются: совпадение заголовков само
по себе не является основанием для удаления фрагмента.

После приёмки следуй шагу 0.4. Ручной экспорт не разрешает автоматический
деплой или удаление исходного JSON: подтверждение импорта привязано к его SHA256,
а исходники нужны для повторной проверки и ремонта.

Старые сценарии AI Studio / Gemini «Merge & Deploy» сохранены
[в архиве](../archive/2026-10-01-video-hub-operator-before-doc-repair.md).
Это история, а не инструкция для выполнения.

## Troubleshooting

- **Неполный набор чанков / duplicate segment_id:** восстанови недостающую
  разметку или устрани повторяющиеся идентификаторы в исходных chunk JSON,
  затем повтори combine. Не обходи проверку удалением полезных частей.
- **Неверный JSON / дата / таймкоды / отсутствующий кадр:** исправь артефакт
  по исходникам, повтори проверку и приёмку на шагах 0.3–0.4. Дата публикации
  обязательна; дата импорта её не заменяет.
- **Потеря содержания в длинном видео:** вернись к разбору отдельных чанков
  на шаге 0.3 и сверке ведущим по тексту и кадрам.
- **Ошибка индексации / receipt остаётся loaded:** материал не подтверждён
  как searchable. Устрани ошибку индексации и повтори проверку receipt до
  пересборки Матрицы; успешный импорт сам по себе недостаточен.
- **Ошибка production release / health:** действуй по
  [операционному SSOT](../operations.md#health-и-rollback). Запуск релиза
  и откат требуют соответствующей команды владельца.

## Maintenance

- **Extraction:** `backend/scripts/ingest_video.py`, `backend/scripts/asr_whisper.py`.
- **Import:** `backend/scripts/import_video_json.py` — staging upsert по
  идентичности видео и сегмента. При изменении поискового текста или даты
  старые эмбеддинги сбрасываются; после импорта нужна индексация.
  `--replace-video` удаляет прежние сегменты видео и их эмбеддинги перед
  импортом новой разметки; используется только при разрешённой пересегментации.
- **Readiness and Matrix:** следуй шагу 0.4; receipt не подтверждает
  содержательную полноту и не заменяет приёмку ведущим.
- **Channel sweep:** `backend/scripts/channel_audit.py <channel_id|@handle>` — что
  на канале против корпуса и журнала (шаг 0.0a).
- **Author labels:** `backend/src/utils/video_authors.py` (канон при импорте) и
  `backend/scripts/normalize_video_authors.py --dry-run|--apply` (ремонт старых строк).
- **Production:** правила и команды живут в [operations](../operations.md).
  `scripts/deploy_video.sh` — старый wrapper импорта **с production promotion**,
  а не безопасный staging-only шаг. Он не входит в обычный онбординг;
  описание — в [коротком руководстве](add-video.md).
