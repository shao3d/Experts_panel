#!/usr/bin/env python3
"""Read-only audit of comment authors across the AI channels (scope="ai").

Purpose: check whether comment authors are matched to the channel formula
`channel<id>` (posts) vs `<id>` (comments). A channel with few formula matches
means comment authors are stored under a different id shape, so author-reply
detection and community/expert separation may be silently wrong there.

For every AI channel the report shows total posts/comments, the number of
comments whose `author_id` equals the safe channel formula, and the distinct
post author/channel ids. When a channel has comments but at most `--threshold`
formula matches, the top-3 comment authors by unique commented posts are listed
with their names, counts and real example replies.

Sources (read-only):
  * local dev corpus `backend/data/experts.db` (opened `mode=ro`,
    `PRAGMA query_only=ON`, never written, never copied).

Usage:
  backend/.venv/bin/python backend/scripts/audit_comment_authors.py
  backend/.venv/bin/python backend/scripts/audit_comment_authors.py --db backend/data/experts.db
  backend/.venv/bin/python backend/scripts/audit_comment_authors.py --threshold 5 --examples 2
  backend/.venv/bin/python backend/scripts/audit_comment_authors.py --json

Exit codes: 0 = report printed (findings are data, not an error);
1 = technical failure (missing DB, broken schema, import error).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = SCRIPT_DIR.parent
REPO_ROOT = BACKEND_DIR.parent

DEFAULT_DB = REPO_ROOT / "backend" / "data" / "experts.db"
DEFAULT_THRESHOLD = 3
DEFAULT_EXAMPLES = 3
TOP_CANDIDATES = 3
SUBSTANTIVE_CHARS = 40
EXCERPT_CHARS = 160

# Comments store `<id>`, posts store `channel<id>`. Strip the prefix only at
# the start of the string and fall back to `channel_id` when `author_id` is
# NULL (or becomes empty after stripping).
_CHANNEL_AUTHOR_FORMULA = """
NULLIF(COALESCE(
  CASE WHEN p.author_id LIKE 'channel%' THEN SUBSTR(p.author_id, 8) ELSE p.author_id END,
  p.channel_id
), '')
"""

_STATS_SQL = f"""
SELECT
    COUNT(DISTINCT p.post_id) AS total_posts,
    COUNT(c.comment_id) AS total_comments,
    COALESCE(SUM(
        CASE WHEN c.comment_id IS NOT NULL
              AND c.author_id = {_CHANNEL_AUTHOR_FORMULA}
             THEN 1 ELSE 0 END
    ), 0) AS channel_formula_matches,
    COUNT(DISTINCT p.author_id) AS distinct_post_author_ids,
    COUNT(DISTINCT p.channel_id) AS distinct_channel_ids
FROM posts p
LEFT JOIN comments c ON c.post_id = p.post_id
WHERE p.expert_id = ?
"""

_CANDIDATES_SQL = """
SELECT c.author_id, COUNT(DISTINCT c.post_id) AS posts_commented,
       COUNT(*) AS total_comments
FROM comments c
JOIN posts p ON p.post_id = c.post_id
WHERE p.expert_id = ?
  AND c.author_id IS NOT NULL
  AND TRIM(c.author_id) <> ''
GROUP BY c.author_id
ORDER BY posts_commented DESC, total_comments DESC, c.author_id ASC
LIMIT ?
"""

_NAMES_SQL = """
SELECT DISTINCT c.author_name
FROM comments c
JOIN posts p ON p.post_id = c.post_id
WHERE p.expert_id = ?
  AND c.author_id = ?
  AND c.author_name IS NOT NULL
  AND TRIM(c.author_name) <> ''
ORDER BY c.author_name
"""

# Ordered newest first; the substantive variant keeps replies that carry text.
_EXAMPLES_SQL = """
SELECT c.comment_id, c.author_name, c.created_at, c.comment_text,
       p.telegram_message_id
FROM comments c
JOIN posts p ON p.post_id = c.post_id
WHERE p.expert_id = ?
  AND c.author_id = ?
  AND c.comment_text IS NOT NULL
  AND TRIM(c.comment_text) <> ''
"""


def _connect(db_path: Path) -> sqlite3.Connection:
    uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _resolve_ai_experts() -> list[str]:
    sys.path.insert(0, str(BACKEND_DIR))
    from src.expert_groups import resolve_expert_scope

    return list(resolve_expert_scope("ai"))


def _excerpt(text: str | None) -> str:
    """One-line excerpt: drop line breaks and collapse runs of whitespace."""
    return " ".join((text or "").split())[:EXCERPT_CHARS]


def _channel_stats(conn: sqlite3.Connection, expert_id: str) -> dict[str, int]:
    row = conn.execute(_STATS_SQL, (expert_id,)).fetchone()
    total_posts, total_comments, matches, post_authors, channel_ids = row
    return {
        "total_posts": int(total_posts or 0),
        "total_comments": int(total_comments or 0),
        "channel_formula_matches": int(matches or 0),
        "distinct_post_author_ids": int(post_authors or 0),
        "distinct_channel_ids": int(channel_ids or 0),
    }


def _top_candidates(
    conn: sqlite3.Connection, expert_id: str, examples_limit: int
) -> list[dict[str, Any]]:
    rows = conn.execute(_CANDIDATES_SQL, (expert_id, TOP_CANDIDATES)).fetchall()
    candidates: list[dict[str, Any]] = []
    for author_id, posts_commented, total_comments in rows:
        names = [
            name
            for (name,) in conn.execute(_NAMES_SQL, (expert_id, author_id)).fetchall()
        ]
        candidates.append(
            {
                "author_id": author_id,
                "author_names": names,
                "posts_commented": int(posts_commented),
                "total_comments": int(total_comments),
                "examples": _examples(conn, expert_id, author_id, examples_limit),
            }
        )
    return candidates


def _examples(
    conn: sqlite3.Connection, expert_id: str, author_id: str, limit: int
) -> list[dict[str, Any]]:
    """Prefer substantive replies (>= 40 chars), fill the rest with any text."""
    if limit <= 0:
        return []
    base = f"{_EXAMPLES_SQL} AND LENGTH(TRIM(c.comment_text)) >= {SUBSTANTIVE_CHARS}"
    rows = conn.execute(
        f"{base} ORDER BY c.created_at DESC, c.comment_id DESC LIMIT ?",
        (expert_id, author_id, limit),
    ).fetchall()
    if len(rows) < limit:
        chosen = [row[0] for row in rows]
        placeholders = ",".join("?" for _ in chosen)
        exclusion = f" AND c.comment_id NOT IN ({placeholders})" if chosen else ""
        rows.extend(
            conn.execute(
                f"{_EXAMPLES_SQL}{exclusion} "
                "ORDER BY c.created_at DESC, c.comment_id DESC LIMIT ?",
                (expert_id, author_id, *chosen, limit - len(rows)),
            ).fetchall()
        )
    return [
        {
            "source_key": f"{expert_id}:{telegram_message_id}",
            "comment_id": comment_id,
            "author_name": author_name,
            "created_at": created_at,
            "excerpt": _excerpt(comment_text),
        }
        for comment_id, author_name, created_at, comment_text, telegram_message_id in rows
    ]


def build_report(
    conn: sqlite3.Connection,
    expert_ids: list[str],
    threshold: int,
    examples_limit: int,
) -> list[dict[str, Any]]:
    report: list[dict[str, Any]] = []
    for expert_id in expert_ids:
        stats = _channel_stats(conn, expert_id)
        flagged = (
            stats["channel_formula_matches"] <= threshold
            and stats["total_comments"] > 0
        )
        entry: dict[str, Any] = {
            "expert_id": expert_id,
            "present": stats["total_posts"] > 0,
            **stats,
            "flagged": flagged,
            "candidates": (
                _top_candidates(conn, expert_id, examples_limit) if flagged else []
            ),
        }
        report.append(entry)
    return report


def _print_summary(payload: dict[str, Any]) -> None:
    experts = payload["experts"]
    flagged = [entry for entry in experts if entry["flagged"]]
    print("Comment author audit (read-only)")
    print(f"db: {payload['db']}")
    print(
        f"experts: {len(experts)} | flagged (<= {payload['threshold']} "
        f"channel-formula matches): {len(flagged)}"
    )
    print()
    print(
        f"{'expert_id':22} {'posts':>6} {'comments':>8} {'matches':>7} "
        f"{'post_auth':>9} {'channels':>8}  flag"
    )
    for entry in experts:
        print(
            f"{entry['expert_id']:22} {entry['total_posts']:>6} "
            f"{entry['total_comments']:>8} {entry['channel_formula_matches']:>7} "
            f"{entry['distinct_post_author_ids']:>9} "
            f"{entry['distinct_channel_ids']:>8}  "
            f"{'CHECK' if entry['flagged'] else ''}"
        )
    if not flagged:
        print("\nNo channel needs author-id inspection at this threshold.")
        return
    print("\nFlagged channels — top comment authors by unique commented posts:")
    for entry in flagged:
        print(
            f"\n! {entry['expert_id']}  posts={entry['total_posts']} "
            f"comments={entry['total_comments']} "
            f"matches={entry['channel_formula_matches']}"
        )
        if not entry["candidates"]:
            print("  (no non-empty comment author ids)")
            continue
        for index, candidate in enumerate(entry["candidates"], start=1):
            names = ", ".join(candidate["author_names"]) or "—"
            print(
                f"  {index}. author_id={candidate['author_id']} "
                f"posts_commented={candidate['posts_commented']} "
                f"total_comments={candidate['total_comments']}"
            )
            print(f"     names: {names}")
            for example in candidate["examples"]:
                print(
                    f"     [{example['source_key']}] comment "
                    f"{example['comment_id']} | {example['author_name']} | "
                    f"{example['created_at']}"
                )
                print(f"       {example['excerpt']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB),
        help=f"corpus path (read-only), default {DEFAULT_DB}",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=DEFAULT_THRESHOLD,
        help="flag channels with at most this many channel-formula matches "
        f"(default {DEFAULT_THRESHOLD})",
    )
    parser.add_argument(
        "--examples",
        type=int,
        default=DEFAULT_EXAMPLES,
        help=f"example replies per candidate (default {DEFAULT_EXAMPLES})",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)

    if args.threshold < 0:
        parser.error("--threshold must be >= 0")
    if args.examples < 0:
        parser.error("--examples must be >= 0")

    db_path = Path(args.db).resolve()
    if not db_path.is_file():
        print(f"error: database not found: {db_path}", file=sys.stderr)
        return 1

    try:
        expert_ids = _resolve_ai_experts()
    except (ImportError, KeyError) as exc:
        print(f"error: cannot resolve AI expert scope: {exc}", file=sys.stderr)
        return 1

    try:
        with closing(_connect(db_path)) as conn:
            experts = build_report(conn, expert_ids, args.threshold, args.examples)
    except sqlite3.Error as exc:
        print(f"error: cannot read {db_path}: {exc}", file=sys.stderr)
        return 1

    payload = {
        "db": str(db_path),
        "threshold": args.threshold,
        "examples": args.examples,
        "experts_total": len(expert_ids),
        "flagged_total": sum(1 for entry in experts if entry["flagged"]),
        "experts": experts,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_summary(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
