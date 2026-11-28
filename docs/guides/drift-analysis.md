# Анализ дрифта: Codex и автоматический OpenCode-путь

Status: Active
Last updated: 2026-10-19

> **2026-11-28:** на `aspire` drift сейчас не запускается: юнита
> `opencode-serve.service` нет, `OPENCODE_URL`/`OPENCODE_PASSWORD` в
> `backend/.env` отсутствуют. Группы остаются `pending`. Модель и процедуры
> ниже описывают прежний хост и станут применимы после настройки serve.

Руководство по анализу «дрейфа тем» в комментариях Telegram-постов.

## Режим работы агента Codex

По указанию владельца 2026-10-09 смысловой анализ в агентских задачах выполняют
ведущий Codex и его субагенты через подписку Codex. **Не вызывать MiMo/OpenCode
generation в этих задачах**, если владелец отдельно не поручил другой режим.
В выпуске Genjutsu 2026-10-09 использован Sol 6.1 medium; это самостоятельный
разбор источников, а не автоматическая подстановка другой модели в runtime.

Используй staging-only adapter штатного `DriftSchedulerService`: прочитай пост и
все комментарии, при необходимости открой исходное медиа, перед записью сверь
fingerprint источников и дословные цитаты тем. Сохраняй решение через
`update_group_status` с меткой `drift_checked_sol61_manual` или отдельной честной
меткой фактического проверяющего. При наличии дрифта embedding создаётся
существующим сервисом; повторное чтение проверяет JSON, 768 измерений, конечные
значения и единичную норму. Запросы к embedding-сервису — индексация, а не
смысловой анализ. Временный adapter не коммитить; после проверки удалить его.
Результат и оставшиеся ограничения сохранить в отчёте.

Для выпуска уже подготовленной базы использовать upload-only по
[operations](../operations.md); он не вызывает анализатор. Полный
`update_production_db.sh` по-прежнему содержит автоматический OpenCode-шаг,
поэтому не запускать его вслепую в режиме Codex. Изменение постоянного
автоматического backend в этом поручении не выполнялось.

## Автоматический путь, сохранённый в коде

**Автоматический runtime:** drift выполняется через headless opencode
(`DRIFT_BACKEND=opencode`) на **GLM-5.3 Flash**, провайдер **Commandcode**.
Точный ID: `commandcode/z-ai/glm-5.3-flash`. Выбор захардкожен в
`backend/src/services/opencode_drift_client.py` (`OPENCODE_MODEL`) и применяется
к пакетному и одиночному анализу; env-переопределения нет. Генерация дрифта через
Gemini/Vertex/OpenRouter **отключена**: если opencode serve недоступен, группы
остаются `pending`, а не уходят в Gemini.

История переключений: до 30.09.2026 — Muse (`opencode-go/muse-spark-1.3-contributor`),
30.09.2026–12.10.2026 — MiMo-V2.6-Pro (`xiaomi-token-plan-sgp/mimo-v2.6-pro`),
с 12.10.2026 — GLM-5.3 Flash. Живой смоук-тест и первый scoped-релиз
visual-группы на GLM-5.3 Flash прошли 2026-10-12 (23/23 групп без ошибок).

Разовая ручная проверка по явному поручению владельца 2026-10-08 через Sol 6.1
medium описана в [отчёте](../quality/2026-10-08-visual-drift-repair.md). Она не
меняет модель автоматического рантайма и не создаёт неявный fallback.

**ВАЖНО:**
1. **НИКАКИХ МОКОВ И ЗАГЛУШЕК.** Анализ должен реально читать текст поста и
   комментариев.
2. Рантайм-скрипты (`backend/run_drift_service.py`,
   `backend/analyze_specific_drift.py`) подхватывают `backend/.env` и ходят в
   opencode serve **v2** (`OPENCODE_URL`, по умолчанию `http://127.0.0.1:4096`).
   Клиент вызывает `opencode run --server` и авторизуется Basic-auth
   `opencode:<OPENCODE_PASSWORD>`; пароль генерируется при старте сервера и
   передаётся в окружение раннера. Убедись, что serve поднят на v2.
3. Прямые чтение/изменение БД агентом запрещены правилами проекта. Примеры
   ручного SQL ниже предназначены оператору; агент использует штатный pipeline.
4. **Пароль serve — предусловие релиза.** Юнит `opencode-serve.service` не
   экспортирует `OPENCODE_PASSWORD`; раннер берёт его из `backend/.env`. Если
   переменной нет, health-проба `/api/session` получает 401, и релиз пишет
   `DRIFT_BACKEND=opencode, но opencode serve недоступен` — дрифт остаётся
   pending, а БД при этом промоутится. Лечение: взять актуальный пароль из
   журнала юнита (`journalctl -u opencode-serve -o cat | grep 'server password'`),
   положить в `backend/.env` и перезапустить цикл
   `backend/.venv/bin/python backend/run_drift_service.py --scope visual`.
   `~/.config/opencode/service.json` может содержать устаревший пароль — сверяй
   с журналом, а не с ним.

---

Сервер и клиент OpenCode должны поддерживать выбранного провайдера. При переключении
30.09.2026 установленный клиент был 1.18.33, а сервер оставался на 1.18.31:
attach-вызов возвращал `Unexpected server error`. После проверки отсутствия активных
сессий сервис `opencode-serve.service` перезапущен на установленной версии 1.18.33.
Ключи и авторизация остаются в OpenCode; в репозитории хранится только ID модели.
Сейчас клиент работает с v2 API (`/api/session`, `--server`, Basic-auth). Старый
v1-процесс в памяти, даже при новом бинарнике на диске, не отдаёт v2-health —
сервис нужно перезапустить.

## Запуск автоматического пути (только при явном выборе этого режима)

```bash
backend/.venv/bin/python backend/run_drift_service.py
```

Он обрабатывает все группы `analyzed_by = 'pending'`, пишет результат и
эмбеддинг темы (`drift_embedding`, модель `gemini-embedding-001` через
OpenRouter). Метка результата — `drift_checked_opencode`.

Query-time в панели: `CommentGroupMapService.score_drift_groups()` не вызывает
LLM — он сравнивает `drift_embedding` с эмбеддингом запроса (cosine). Группы без
эмбеддинга пропускаются с предупреждением; Gemini-фолбэка больше нет.

Проверка прогресса:

```bash
sqlite3 backend/data/experts.db "SELECT analyzed_by, COUNT(*) FROM comment_group_drift GROUP BY analyzed_by;"
```

## Legacy-строки и фильтр «Recent Only»

- Исторические строки `comment_group_drift`, размеченные до перехода на OpenCode
  (метки `drift_checked_gemini`, `drift-on-synced`, `gemini-*` и т.п.), **не
  удалены и не потеряны**. На 2026-10-19 таких строк 5 717 (последняя —
  2026-07-15); это старые по содержанию разметки, но рабочие записи.
- У них есть `drift_embedding`, поэтому query-time скоринг их учитывает.
- Возрастной фильтр зависит от тумблера `use_recent_only` («Recent Only»,
  по умолчанию **выключен**): выключен — `cutoff_date = None`, доступны все
  карточки, включая legacy; включён — `cutoff_date = сегодня − 3 месяца`,
  старые отсекаются.
- Решение владельца 2026-10-19: legacy-строки оставить как есть — не
  пересчитывать и не удалять. Пересчёт потребовал бы полного прогона
  `run_drift_service.py` по этим группам (порядка 10 часов) и отдельного
  решения владельца.

---

## Ручной алгоритм (если нужно разобрать отдельную группу)

### 1. Найти pending-группы

```bash
sqlite3 backend/data/experts.db "SELECT post_id FROM comment_group_drift WHERE analyzed_by = 'pending' LIMIT 10;"
```

### 2. Прочитать данные (Source of Truth)

```bash
sqlite3 backend/data/experts.db "SELECT message_text FROM posts WHERE post_id = <ID>;" && echo "---COMMENTS---" && sqlite3 backend/data/experts.db "SELECT author_name, comment_text FROM comments WHERE post_id = <ID>;"
```

### 3. Смысловой анализ

1. О чем пост? (Основная мысль)
2. О чем комментарии?
3. Есть ли ветки, которые **существенно** отклоняются от темы поста?
   - *Дрейф:* пост про софт-скиллы менеджера → спор про цену H100.
   - *Не дрейф:* пост про софт-склиллы → «Согласен, это важно».

Если подпись поста не раскрывает содержание фото или видео, нельзя выводить тему
по одним комментариям. Для ручной допроверки открой точный оригинальный пост
Telegram и вложение, затем сопоставь с полным набором комментариев. Если
оригинал недоступен, оставь группу `pending` и укажи причину. Разовая проверка
трёх таких групп описана в [отчёте](../quality/2026-10-08-visual-drift-repair.md).

### 4. JSON результата

```json
{
  "has_drift": true,
  "drift_topics": [
    {
      "topic": "Короткое название темы дрейфа",
      "keywords": ["ключевое", "слово"],
      "key_phrases": ["цитата из комментария"],
      "context": "Почему это дрейф (1 предложение)"
    }
  ]
}
```

Если дрейфа нет: `has_drift = 0`, `drift_topics = NULL`.

### 5. Запись в базу (SQL)

**Важно:** SQL-примеры ниже предназначены оператору. Агент Codex использует
service-based adapter выше. Метка должна отражать фактический способ проверки.

Пример (дрейф есть):

```bash
sqlite3 backend/data/experts.db "UPDATE comment_group_drift SET has_drift = 1, drift_topics = '<JSON_СТРОКОЙ>', analyzed_by = 'manual-source-review', analyzed_at = datetime('now') WHERE post_id = <ID>;"
```

Пример (дрейфа нет):

```bash
sqlite3 backend/data/experts.db "UPDATE comment_group_drift SET has_drift = 0, drift_topics = NULL, analyzed_by = 'manual-source-review', analyzed_at = datetime('now') WHERE post_id = <ID>;"
```

---

## Критерии дрейфа

✅ **Считается дрейфом:**
- Обсуждение технических деталей, не упомянутых в посте (железо, библиотеки).
- Организационные вопросы (где купить, почём билеты), если пост не об этом.
- Философские споры, уходящие в абстракцию.
- Личные истории, меняющие фокус обсуждения.

❌ **Не считается дрейфом:**
- Уточняющие вопросы по тексту поста.
- Согласие/несогласие.
- Благодарности.
- Шутки «в тему».
