"""Parse live Scout events and source reads for verification and evaluation.

This module has no corpus access. A requested key is not evidence until the
tool succeeds and returns its text. Digests and neighbor previews do not count.
"""
from __future__ import annotations

import json
import re


def sources_from_output(output: object) -> list[dict]:
    if isinstance(output, dict):
        if output.get("isError") or output.get("status") == "error":
            return []
        return [row for block in output.get("content", []) if block.get("type") == "text"
                for row in sources_from_output(block.get("text", ""))]
    if not isinstance(output, str):
        return []
    try:
        parsed = json.loads(output)
    except (ValueError, TypeError):
        matches = list(re.finditer(r"^=== ([a-z][a-z_]*:\d+) \[([^\]]+)\] @[^\n]* ===\n", output, re.M))
        rows = []
        for index, match in enumerate(matches):
            end = matches[index+1].start() if index+1 < len(matches) else len(output)
            body = re.split(r"^--- (?:neighbors|author comments|community comments|linked context)",
                            output[match.end():end], maxsplit=1, flags=re.M)[0]
            source = {"source_key": match[1], "created_at": match[2]}
            while body.startswith(("video: ", "AUTHOR: ", "VIDEO_METADATA: ", "READ_STATE: ")):
                header, _, body = body.partition("\n")
                name, _, value = header.partition(": ")
                if name in ("READ_STATE", "VIDEO_METADATA"):
                    try:
                        source.update(json.loads(value))
                    except ValueError:
                        return []
                else:
                    source["video_link" if name == "video" else "author_name"] = value
            source["content"] = body.rstrip("\n")
            rows.append(source)
        return rows
    if isinstance(parsed, list):
        return [row for row in parsed if isinstance(row, dict) and row.get("source_key") and "error" not in row]
    return sources_from_output(parsed) if isinstance(parsed, dict) else []


def tool_calls(events: list[dict]) -> list[dict]:
    calls = []
    for event in events:
        if event.get("type") == "tool_use":
            part = event.get("part") or {}
            state = part.get("state") or {}
            name, args, status, output = part.get("tool"), state.get("input") or {}, state.get("status"), state.get("output", "")
        elif event.get("type") == "item.completed" and event.get("item", {}).get("type") == "mcp_tool_call":
            item = event["item"]
            name, args, status, output = item.get("tool"), item.get("arguments") or {}, item.get("status"), item.get("result") or {}
        else:
            continue
        successful = status == "completed"
        if isinstance(output, dict) and output.get("isError"):
            successful = False
        texts = [output] if isinstance(output, str) else [b.get("text", "") for b in output.get("content", [])] if isinstance(output, dict) else []
        for text in texts:
            try:
                if json.loads(text).get("status") in {"error", "partial"}:
                    successful = False
            except (ValueError, AttributeError):
                pass
            if text.startswith("scout failed:"):
                successful = False
        calls.append({"tool": name, "args": args, "status": status, "successful": successful, "output": output})
    return calls


def read_evidence(events: list[dict]) -> dict[str, dict]:
    reads: dict[str, dict] = {}
    for call in tool_calls(events):
        if not call["successful"] or call["args"].get("command") != "show":
            continue
        for source in sources_from_output(call["output"]):
            key = source["source_key"]
            content = source.get("content") or ""
            offset = source.get("content_offset", 0)
            total = source.get("content_chars", len(content))
            record = reads.setdefault(key, {**source, "parts": {}, "conflict": False})
            if offset in record["parts"] and record["parts"][offset] != content:
                record["conflict"] = True
            record["parts"][offset] = content
            record["content_chars"] = total
            # Several `show` calls for the same post (different content_offset
            # or --comment-ids windows) must accumulate the comments they read.
            comments_by_id = record.setdefault("comments_by_id", {})
            for comment in source.get("comments") or []:
                if not isinstance(comment, dict) or comment.get("comment_id") is None:
                    continue
                try:
                    comment_id = int(comment["comment_id"])
                except (TypeError, ValueError):
                    continue
                comments_by_id[comment_id] = comment
    for record in reads.values():
        text = ""
        for offset, part in sorted(record["parts"].items()):
            if offset > len(text):
                break
            overlap = min(len(part), len(text)-offset)
            if overlap and text[offset:offset+overlap] != part[:overlap]:
                record["conflict"] = True
            text += part[overlap:]
        record["content"] = text
        record["fully_read"] = not record["conflict"] and len(text) >= record["content_chars"]
        comments_by_id = record.get("comments_by_id") or {}
        if comments_by_id:
            record["comments"] = sorted(
                comments_by_id.values(),
                key=lambda comment: (
                    str(comment.get("created_at") or ""),
                    int(comment.get("comment_id") or 0),
                ),
            )
    return reads


def finished(events: list[dict]) -> bool:
    return any(e.get("type") == "turn.completed" or
               (e.get("type") == "step_finish" and e.get("part", {}).get("reason") == "stop")
               for e in events) and not any(e.get("type") in {"error", "turn.failed"} for e in events)


def ensure_turn_completed(events: list[dict], *, timed_out: bool = False) -> list[dict]:
    """Normalize OpenCode 2 event streams for the completion check.

    OpenCode 2 ends the `run --format json` stream with the final text part and
    never emits turn.completed / step_finish(reason=stop). A captured stream
    that ends in a non-empty answer text is a completed turn, so append a
    synthetic marker; killed or failed runs stay unfinished for the gate.
    OpenCode 1 streams already carry a terminal event and pass through intact.
    """
    if timed_out or not events or finished(events):
        return events
    last = events[-1]
    if last.get("type") == "text" and ((last.get("part") or {}).get("text") or "").strip():
        return events + [{"type": "turn.completed", "synthetic": True}]
    return events


def session_id_from_events(events: list[dict]) -> str | None:
    """Return the OpenCode session ID from a captured JSON event stream."""
    for event in events:
        if not isinstance(event, dict):
            continue
        for candidate in (
            event.get("sessionID"),
            event.get("session_id"),
            (event.get("part") or {}).get("sessionID") if isinstance(event.get("part"), dict) else None,
            (event.get("part") or {}).get("session_id") if isinstance(event.get("part"), dict) else None,
        ):
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
    return None


def strip_synthetic_completion(events: list[dict]) -> list[dict]:
    """Remove trailing synthetic turn.completed markers before appending a repair turn."""
    out = list(events)
    while out and out[-1].get("type") == "turn.completed" and out[-1].get("synthetic") is True:
        out.pop()
    return out


def build_repair_prompt(report: dict) -> str | None:
    """Build a single-turn fix prompt for repairable verify_citations failures.

    Returns None when the run is already completed or when the failure cannot
    be resolved by a follow-up turn (infrastructure error, unfinished turn, or
    already-recorded tool loops).
    """
    if not isinstance(report, dict) or report.get("status") != "partial":
        return None
    if report.get("verification_error") or report.get("unfinished_run") or report.get("tool_loops"):
        return None

    items: list[str] = []
    missing = report.get("keys_missing") or []
    if missing:
        items.append(
            "1) Несуществующие source_key — удали их или замени на реально прочитанные: "
            + ", ".join(missing)
        )
    unread = report.get("keys_unread") or []
    if unread:
        items.append(
            "2) Ключи упомянуты без полного чтения через `show` — раскрой их через `scout show` "
            "(пакетами до 3 ключей) или убери из ответа: " + ", ".join(unread)
        )
    incomplete = report.get("keys_incomplete") or []
    offsets = report.get("incomplete_offsets") or {}
    if incomplete:
        formatted = [
            f"{key} (content_offset={offsets[key]})" if key in offsets else key
            for key in incomplete
        ]
        items.append(
            "3) Ключи прочитаны не до конца — дочитай их через `scout show` с указанным "
            "content_offset и обнови ответ: " + ", ".join(formatted)
        )
    quote_issues = report.get("quote_issues") or []
    if quote_issues:
        lines = []
        for issue in quote_issues[:8]:
            quote = str(issue.get("quote") or "")
            reason = issue.get("reason")
            bound_key = issue.get("bound_key")
            preview = quote if len(quote) <= 160 else quote[:157] + "..."
            if reason == "unbound":
                lines.append(
                    f"  - нет source_key в том же абзаце/пункте/строке таблицы (поставь ключ рядом или сними кавычки): {preview}"
                )
            else:
                target = f"источника {bound_key}" if bound_key else "указанного источника"
                lines.append(
                    f"  - не совпало посимвольно с текстом {target} (сними кавычки и переформулируй своими словами, либо вставь точный фрагмент из CONTENT/VISUAL): {preview}"
                )
        items.append("4) Неподтверждённые цитаты в кавычках:\n" + "\n".join(lines))
    else:
        unverified = report.get("quotes_unverified") or []
        if unverified:
            lines = [
                f"  - сними кавычки и переформулируй, либо проверь точность и наличие source_key рядом: {q[:160]}"
                for q in unverified[:8]
            ]
            items.append("4) Неподтверждённые цитаты в кавычках:\n" + "\n".join(lines))

    if report.get("uncited_answer"):
        items.append(
            "5) В ответе нет подтверждённых source_key (и не завершён протокол отсутствия сигнала: "
            "минимум 3 разных успешных search + digest). Добавь source_key прочитанных источников "
            "либо заверши проверку."
        )

    comments_unread = report.get("comments_unread") or []
    if comments_unread:
        items.append(
            "6) Ссылки на комментарии #c<id> не прочитаны — прочитай родительский пост с точными "
            "id (`scout show <parent_key> --comment-ids <id>`) или убери эти ссылки: "
            + ", ".join(comments_unread)
        )
    comment_quotes_unverified = report.get("comment_quotes_unverified") or []
    if comment_quotes_unverified:
        items.append(
            "7) Цитаты из комментариев #c<id> не подтверждены посимвольно — сними кавычки и "
            "переформулируй либо вставь точный фрагмент текста этого комментария: "
            + ", ".join(comment_quotes_unverified)
        )

    if not items:
        return None

    return (
        "Автоматическая проверка целостности ответа (verify_citations) нашла конкретные нарушения:\n\n"
        + "\n".join(items)
        + "\n\nИсправь только эти нарушения (при необходимости дочитай указанные ключи через `scout show`, "
        "не повторяй уже сделанные поиски). Затем выведи ПОЛНЫЙ исправленный финальный ответ целиком — "
        "без извинений и без комментариев о правках."
    )
