#!/usr/bin/env python3
"""Safe, idempotent operator for the ``comments_fts`` FTS5 index.

Spec: ``backend/migrations/025_comments_fts.sql``.

Safety rails:
- ``--db`` is mandatory; there is no implicit live-corpus default.
- Only ``backend/data/experts.db`` in development is the dev corpus. The live
  corpus at ``/srv/bh/Experts_panel/backend/data/experts.db`` is refused for
  every mutating action (--apply / --rebuild / --rollback) unless ``--live`` is
  passed explicitly. The check matches both the resolved path and, when the live
  file exists, the ``(st_dev, st_ino)`` pair (copies/hardlinks included).
- ``--dry-run`` is the default and opens the database with ``mode=ro``.
- Every mutation runs inside ``BEGIN IMMEDIATE`` and rolls back on error.

Usage:
  python backend/scripts/maintenance/migrate_comments_fts.py --db <path> --dry-run
  python backend/scripts/maintenance/migrate_comments_fts.py --db <path> --apply
  python backend/scripts/maintenance/migrate_comments_fts.py --db <path> --rebuild
  python backend/scripts/maintenance/migrate_comments_fts.py --db <path> --rollback
"""
from __future__ import annotations

import argparse
import contextlib
import sqlite3
import sys
import time
from pathlib import Path

LIVE_DB_PATH = Path("/srv/bh/Experts_panel/backend/data/experts.db")
MIGRATION_NAME = "025_comments_fts.sql"
MIGRATION_PATH = Path(__file__).resolve().parents[2] / "migrations" / MIGRATION_NAME
TRIGGERS = ("comments_fts_insert", "comments_fts_update", "comments_fts_delete")
MUTATING_ACTIONS = frozenset({"apply", "rebuild", "rollback"})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Safely apply/rebuild/rollback the comments_fts FTS5 index.",
    )
    parser.add_argument("--db", required=True, help="Path to the SQLite corpus (required)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Inspect only (default)")
    mode.add_argument("--apply", action="store_true", help="Apply the migration or no-op if up to date")
    mode.add_argument("--rebuild", action="store_true", help="Force drop + recreate + backfill")
    mode.add_argument("--rollback", action="store_true", help="Drop comments_fts and its triggers")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Explicit confirmation required to mutate the live corpus",
    )
    return parser


def _action_from_args(args: argparse.Namespace) -> str:
    if args.apply:
        return "apply"
    if args.rebuild:
        return "rebuild"
    if args.rollback:
        return "rollback"
    return "dry-run"


def _is_live_db(db_path: Path) -> tuple[bool, str | None]:
    """Whether ``db_path`` is the live corpus, by resolved path or inode."""
    try:
        resolved = Path(db_path).resolve()
    except OSError:
        resolved = Path(db_path).absolute()
    try:
        live_resolved = LIVE_DB_PATH.resolve()
    except OSError:
        live_resolved = LIVE_DB_PATH.absolute()
    if resolved == live_resolved:
        return True, "path"
    try:
        db_stat = resolved.stat()
        live_stat = live_resolved.stat()
    except OSError:
        return False, None
    if (db_stat.st_dev, db_stat.st_ino) == (live_stat.st_dev, live_stat.st_ino):
        return True, "inode"
    return False, None


def _connect_ro(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _connect_rw(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30, isolation_level=None)
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name = ?",
        (name,),
    ).fetchone() is not None


def _triggers_present(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name IN (?,?,?)",
        TRIGGERS,
    ).fetchall()
    return {row[0] for row in rows}


def _migration_recorded(conn: sqlite3.Connection) -> bool:
    if not _table_exists(conn, "schema_migrations"):
        return False
    return conn.execute(
        "SELECT 1 FROM schema_migrations WHERE name = ?", (MIGRATION_NAME,)
    ).fetchone() is not None


def _eligible_count(conn: sqlite3.Connection) -> int:
    return int(
        conn.execute(
            """
            SELECT COUNT(*) FROM comments c
            JOIN posts p ON p.post_id = c.post_id
            """
        ).fetchone()[0]
    )


def _fts_count(conn: sqlite3.Connection) -> int | None:
    if not _table_exists(conn, "comments_fts"):
        return None
    return int(conn.execute("SELECT COUNT(*) FROM comments_fts").fetchone()[0])


def _quick_check(conn: sqlite3.Connection) -> str:
    row = conn.execute("PRAGMA quick_check").fetchone()
    return str(row[0]) if row else "unknown"


def _integrity_check(conn: sqlite3.Connection) -> str:
    """Run FTS5's own integrity check; returns ``ok`` or the error text."""
    try:
        conn.execute("INSERT INTO comments_fts(comments_fts) VALUES('integrity-check')")
    except sqlite3.Error as exc:
        return f"failed: {exc}"
    return "ok"


def _db_size(db_path: Path) -> int:
    try:
        return db_path.stat().st_size
    except OSError:
        return 0


def _is_up_to_date(conn: sqlite3.Connection, eligible: int) -> bool:
    return (
        _table_exists(conn, "comments_fts")
        and _triggers_present(conn) == set(TRIGGERS)
        and _migration_recorded(conn)
        and _fts_count(conn) == eligible
    )


def _emit_summary(
    *,
    action: str,
    db_path: Path,
    started: float,
    size_before: int,
    status: str,
    conn: sqlite3.Connection,
    eligible: int,
    integrity: str | None = None,
    note: str | None = None,
) -> None:
    triggers = _triggers_present(conn)
    print(f"mode={action}")
    print(f"db={db_path}")
    print(f"status={status}")
    if note:
        print(f"note={note}")
    print(f"comments_fts={'present' if _table_exists(conn, 'comments_fts') else 'absent'}")
    print(f"triggers={len(triggers)}/{len(TRIGGERS)}")
    print(f"migration_recorded={'true' if _migration_recorded(conn) else 'false'}")
    print(f"fts_rows={_fts_count(conn)}")
    print(f"eligible_rows={eligible}")
    print(f"quick_check={_quick_check(conn)}")
    if integrity is not None:
        print(f"integrity_check={integrity}")
    print(f"db_size_bytes_before={size_before}")
    print(f"db_size_bytes_after={_db_size(db_path)}")
    print(f"elapsed_ms={int((time.monotonic() - started) * 1000)}")


def _run_script(conn: sqlite3.Connection, script: str) -> None:
    try:
        conn.executescript(script)
    except sqlite3.Error:
        with contextlib.suppress(sqlite3.Error):
            conn.execute("ROLLBACK")
        raise


def _migration_body() -> str:
    return MIGRATION_PATH.read_text(encoding="utf-8")


def _schema_migrations_ddl() -> str:
    return (
        "CREATE TABLE IF NOT EXISTS schema_migrations (\n"
        "    name TEXT PRIMARY KEY,\n"
        "    applied_at TEXT NOT NULL DEFAULT (datetime('now'))\n"
        ");\n"
    )


def _apply(conn: sqlite3.Connection, db_path: Path, *, rebuild: bool, started: float, size_before: int) -> int:
    eligible = _eligible_count(conn)
    if not rebuild and _is_up_to_date(conn, eligible):
        integrity = _integrity_check(conn)
        _emit_summary(
            action="apply",
            db_path=db_path,
            started=started,
            size_before=size_before,
            status="noop",
            conn=conn,
            eligible=eligible,
            integrity=integrity,
            note="already applied; no rows rewritten",
        )
        return 0 if integrity == "ok" else 1

    script = ["BEGIN IMMEDIATE;"]
    for trigger in TRIGGERS:
        script.append(f"DROP TRIGGER IF EXISTS {trigger};")
    script.append("DROP TABLE IF EXISTS comments_fts;")
    script.append(_migration_body())
    script.append(_schema_migrations_ddl())
    script.append(
        "INSERT OR REPLACE INTO schema_migrations(name, applied_at) "
        f"VALUES ('{MIGRATION_NAME}', datetime('now'));"  # noqa: S608 - constant name
    )
    script.append("COMMIT;")
    try:
        _run_script(conn, "\n".join(script))
    except (OSError, sqlite3.Error) as exc:
        print(f"error: migration failed and was rolled back: {exc}", file=sys.stderr)
        return 1

    eligible = _eligible_count(conn)
    fts_rows = _fts_count(conn)
    integrity = _integrity_check(conn)
    ok = integrity == "ok" and fts_rows == eligible
    _emit_summary(
        action="rebuild" if rebuild else "apply",
        db_path=db_path,
        started=started,
        size_before=size_before,
        status="ok" if ok else "integrity_failed",
        conn=conn,
        eligible=eligible,
        integrity=integrity,
    )
    if not ok:
        print(
            f"error: integrity failed (fts_rows={fts_rows}, eligible_rows={eligible}, "
            f"integrity_check={integrity})",
            file=sys.stderr,
        )
        return 1
    return 0


def _rollback(conn: sqlite3.Connection, db_path: Path, *, started: float, size_before: int) -> int:
    script = ["BEGIN IMMEDIATE;"]
    for trigger in TRIGGERS:
        script.append(f"DROP TRIGGER IF EXISTS {trigger};")
    script.append("DROP TABLE IF EXISTS comments_fts;")
    if _table_exists(conn, "schema_migrations"):
        script.append(
            f"DELETE FROM schema_migrations WHERE name = '{MIGRATION_NAME}';"  # noqa: S608
        )
    script.append("COMMIT;")
    try:
        _run_script(conn, "\n".join(script))
    except sqlite3.Error as exc:
        print(f"error: rollback failed and was rolled back: {exc}", file=sys.stderr)
        return 1

    quick = _quick_check(conn)
    _emit_summary(
        action="rollback",
        db_path=db_path,
        started=started,
        size_before=size_before,
        status="ok" if quick == "ok" else "integrity_failed",
        conn=conn,
        eligible=_eligible_count(conn),
    )
    if quick != "ok":
        print(f"error: quick_check failed after rollback: {quick}", file=sys.stderr)
        return 1
    return 0


def _dry_run(conn: sqlite3.Connection, db_path: Path, *, started: float, size_before: int) -> int:
    eligible = _eligible_count(conn)
    up_to_date = _is_up_to_date(conn, eligible)
    _emit_summary(
        action="dry-run",
        db_path=db_path,
        started=started,
        size_before=size_before,
        status="would_noop" if up_to_date else "would_apply",
        conn=conn,
        eligible=eligible,
        note="read-only inspection; nothing was written",
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    action = _action_from_args(args)
    db_path = Path(args.db).expanduser()

    if action == "dry-run":
        if not db_path.is_file():
            print(f"error: database not found: {db_path}", file=sys.stderr)
            return 2
    else:
        is_live, reason = _is_live_db(db_path)
        if is_live and not args.live:
            print(
                f"error: refusing to {action} the live corpus {LIVE_DB_PATH} "
                f"(matched by {reason}) without --live; this guard is mandatory",
                file=sys.stderr,
            )
            return 2
        if not db_path.is_file():
            print(f"error: database not found: {db_path}", file=sys.stderr)
            return 2
    started = time.monotonic()
    size_before = _db_size(db_path)
    try:
        if action == "dry-run":
            with _connect_ro(db_path) as conn:
                return _dry_run(conn, db_path, started=started, size_before=size_before)
        with _connect_rw(db_path) as conn:
            if action == "rollback":
                return _rollback(conn, db_path, started=started, size_before=size_before)
            return _apply(
                conn,
                db_path,
                rebuild=action == "rebuild",
                started=started,
                size_before=size_before,
            )
    except sqlite3.Error as exc:
        print(f"error: sqlite failure: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
