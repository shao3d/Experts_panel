"""Unit tests for the comments_fts migration and its operator script.

Everything runs on temporary SQLite databases under ``tmp_path``: the real dev
and live corpora are never opened for writing.
"""
from __future__ import annotations

import importlib.util
import os
import sqlite3
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
MIGRATE_PATH = BACKEND_DIR / "scripts" / "maintenance" / "migrate_comments_fts.py"
MIGRATION_PATH = BACKEND_DIR / "migrations" / "025_comments_fts.sql"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def migrate():
    return _load_module("migrate_comments_fts_under_test", MIGRATE_PATH)


def _make_corpus(path: Path) -> None:
    """Two posts, three comments (one orphan) and no schema_migrations."""
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE posts (
            post_id INTEGER PRIMARY KEY,
            expert_id TEXT NOT NULL,
            telegram_message_id INTEGER,
            created_at TEXT,
            message_text TEXT
        );
        CREATE TABLE comments (
            comment_id INTEGER PRIMARY KEY,
            post_id INTEGER,
            comment_text TEXT,
            author_id TEXT,
            author_name TEXT,
            created_at TEXT
        );
        INSERT INTO posts VALUES (1, 'refat', 101, '2026-01-01 00:00:00', 'post one');
        INSERT INTO posts VALUES (2, 'visual_expert', 202, '2026-01-02 00:00:00', 'post two');
        INSERT INTO comments VALUES (10, 1, 'ordinary comment text about agents',
                                     '111', 'Ann', '2026-01-03 00:00:00');
        INSERT INTO comments VALUES (11, 2, 'Кириллица про свет и камеру',
                                     '222', 'Bob', '2026-01-04 00:00:00');
        INSERT INTO comments VALUES (12, 999, 'orphan comment must be excluded',
                                     '333', 'Ghost', '2026-01-05 00:00:00');
        """
    )
    conn.commit()
    conn.close()


def _query(path: Path, sql: str, params: tuple = ()) -> list[tuple]:
    conn = sqlite3.connect(path)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def _fts_ids(path: Path, match: str) -> set[int]:
    return {int(row[0]) for row in _query(
        path, "SELECT rowid FROM comments_fts WHERE comments_fts MATCH ?", (match,)
    )}


def _triggers(path: Path) -> set[str]:
    return {row[0] for row in _query(
        path, "SELECT name FROM sqlite_master WHERE type='trigger'"
    )}


def _table_names(path: Path) -> set[str]:
    return {row[0] for row in _query(
        path, "SELECT name FROM sqlite_master WHERE type='table'"
    )}


def test_migration_spec_keeps_service_columns_unindexed():
    sql = MIGRATION_PATH.read_text(encoding="utf-8")
    assert "post_id UNINDEXED" in sql
    assert "expert_id UNINDEXED" in sql
    assert "created_at UNINDEXED" in sql
    assert "p.expert_id" in sql and "c.created_at" in sql


def test_dry_run_is_default_and_read_only(migrate, tmp_path, capsys):
    db = tmp_path / "corpus.db"
    _make_corpus(db)

    # No explicit mode flag means --dry-run.
    assert migrate.main(["--db", str(db)]) == 0
    out = capsys.readouterr().out
    assert "mode=dry-run" in out
    assert "comments_fts=absent" in out
    assert "status=would_apply" in out
    assert "eligible_rows=2" in out
    assert "comments_fts" not in _table_names(db)

    assert migrate.main(["--db", str(db), "--dry-run"]) == 0
    assert "mode=dry-run" in capsys.readouterr().out
    assert "comments_fts" not in _table_names(db)


def test_apply_creates_index_triggers_and_migration_record(migrate, tmp_path, capsys):
    db = tmp_path / "corpus.db"
    _make_corpus(db)

    assert migrate.main(["--db", str(db), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "mode=apply" in out and "status=ok" in out
    assert "comments_fts=present" in out
    assert "triggers=3/3" in out
    assert "migration_recorded=true" in out
    assert "fts_rows=2" in out
    assert "eligible_rows=2" in out
    assert "quick_check=ok" in out
    assert "integrity_check=ok" in out

    assert _triggers(db) == {
        "comments_fts_delete",
        "comments_fts_insert",
        "comments_fts_update",
    }
    rows = _query(db, "SELECT rowid, expert_id FROM comments_fts ORDER BY rowid")
    assert rows == [(10, "refat"), (11, "visual_expert")]  # orphan excluded
    assert _query(
        db, "SELECT name FROM schema_migrations WHERE name = '025_comments_fts.sql'"
    ) == [("025_comments_fts.sql",)]


def test_apply_is_idempotent_and_never_duplicates_rows(migrate, tmp_path, capsys):
    db = tmp_path / "corpus.db"
    _make_corpus(db)

    assert migrate.main(["--db", str(db), "--apply"]) == 0
    capsys.readouterr()
    before = _fts_ids(db, "agents")
    assert before == {10}

    assert migrate.main(["--db", str(db), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "status=noop" in out
    assert "already applied" in out
    assert "fts_rows=2" in out
    assert _query(db, "SELECT COUNT(*) FROM comments_fts") == [(2,)]
    assert _fts_ids(db, "agents") == before


def test_rebuild_restores_deleted_rows(migrate, tmp_path, capsys):
    db = tmp_path / "corpus.db"
    _make_corpus(db)
    assert migrate.main(["--db", str(db), "--apply"]) == 0
    capsys.readouterr()

    # Simulate index drift: triggers do not fire for direct FTS writes.
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM comments_fts WHERE rowid = 10")
    conn.commit()
    conn.close()
    assert _fts_ids(db, "agents") == set()

    assert migrate.main(["--db", str(db), "--rebuild"]) == 0
    out = capsys.readouterr().out
    assert "mode=rebuild" in out and "status=ok" in out
    assert "fts_rows=2" in out
    assert _fts_ids(db, "agents") == {10}
    assert _triggers(db) == {
        "comments_fts_delete",
        "comments_fts_insert",
        "comments_fts_update",
    }


def test_rollback_removes_index_triggers_and_migration_record(migrate, tmp_path, capsys):
    db = tmp_path / "corpus.db"
    _make_corpus(db)
    assert migrate.main(["--db", str(db), "--apply"]) == 0
    capsys.readouterr()

    assert migrate.main(["--db", str(db), "--rollback"]) == 0
    out = capsys.readouterr().out
    assert "mode=rollback" in out and "status=ok" in out
    assert "comments_fts=absent" in out
    assert "triggers=0/3" in out
    assert "migration_recorded=false" in out
    assert "quick_check=ok" in out

    assert "comments_fts" not in _table_names(db)
    assert _triggers(db) == set()
    assert _query(
        db, "SELECT 1 FROM schema_migrations WHERE name = '025_comments_fts.sql'"
    ) == []
    # The comments themselves are untouched.
    assert _query(db, "SELECT COUNT(*) FROM comments") == [(3,)]


def test_crud_triggers_sync_comments_fts(migrate, tmp_path, capsys):
    db = tmp_path / "corpus.db"
    _make_corpus(db)
    assert migrate.main(["--db", str(db), "--apply"]) == 0
    capsys.readouterr()

    conn = sqlite3.connect(db)
    conn.execute(
        "INSERT INTO comments VALUES (50, 1, 'new camera trigger text', "
        "'111', 'Ann', '2026-02-01 00:00:00')"
    )
    assert conn.execute(
        "SELECT content, expert_id, created_at FROM comments_fts WHERE rowid = 50"
    ).fetchone() == ("new camera trigger text", "refat", "2026-02-01 00:00:00")

    conn.execute(
        "UPDATE comments SET comment_text = 'updated lighting text' WHERE comment_id = 50"
    )
    assert conn.execute(
        "SELECT content FROM comments_fts WHERE rowid = 50"
    ).fetchone() == ("updated lighting text",)
    assert {row[0] for row in conn.execute(
        "SELECT rowid FROM comments_fts WHERE comments_fts MATCH 'camera'"
    )} == set()

    # Moving the comment to another post must move its expert_id too.
    conn.execute("UPDATE comments SET post_id = 2 WHERE comment_id = 50")
    assert conn.execute(
        "SELECT expert_id FROM comments_fts WHERE rowid = 50"
    ).fetchone() == ("visual_expert",)

    # created_at is part of the UPDATE trigger.
    conn.execute(
        "UPDATE comments SET created_at = '2026-03-01 00:00:00' WHERE comment_id = 50"
    )
    assert conn.execute(
        "SELECT created_at FROM comments_fts WHERE rowid = 50"
    ).fetchone() == ("2026-03-01 00:00:00",)

    conn.execute("DELETE FROM comments WHERE comment_id = 50")
    assert conn.execute(
        "SELECT 1 FROM comments_fts WHERE rowid = 50"
    ).fetchone() is None
    conn.commit()
    conn.close()


def test_cyrillic_is_searchable(migrate, tmp_path, capsys):
    db = tmp_path / "corpus.db"
    _make_corpus(db)
    assert migrate.main(["--db", str(db), "--apply"]) == 0
    capsys.readouterr()

    assert _fts_ids(db, "камеру") == {11}
    assert _fts_ids(db, "свет") == {11}


def test_unindexed_service_columns_are_not_searchable(migrate, tmp_path, capsys):
    """Metadata in comments_fts must never make a comment a text match."""
    db = tmp_path / "corpus.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE posts (
            post_id INTEGER PRIMARY KEY, expert_id TEXT, telegram_message_id INTEGER,
            created_at TEXT, message_text TEXT
        );
        CREATE TABLE comments (
            comment_id INTEGER PRIMARY KEY, post_id INTEGER, comment_text TEXT,
            author_id TEXT, author_name TEXT, created_at TEXT
        );
        INSERT INTO posts VALUES (1, 'ai_architect', 101, '2026-05-01', 'metadata post');
        INSERT INTO comments VALUES (10, 1, 'plain words without those tokens',
                                     '111', 'Ann', '2026-05-02 00:00:00');
        """
    )
    conn.commit()
    conn.close()
    assert migrate.main(["--db", str(db), "--apply"]) == 0
    capsys.readouterr()

    assert _fts_ids(db, "plain") == {10}
    assert _fts_ids(db, "ai_architect") == set()
    assert _fts_ids(db, "2026") == set()
    assert _query(
        db, "SELECT expert_id, created_at FROM comments_fts WHERE rowid = 10"
    ) == [("ai_architect", "2026-05-02 00:00:00")]


@pytest.mark.parametrize("action", ["--apply", "--rebuild", "--rollback"])
def test_live_path_is_refused_without_live_flag(migrate, tmp_path, monkeypatch, capsys, action):
    db = tmp_path / "live.db"
    _make_corpus(db)
    monkeypatch.setattr(migrate, "LIVE_DB_PATH", db)

    assert migrate.main(["--db", str(db), action]) == 2
    err = capsys.readouterr().err
    assert "without --live" in err
    assert "matched by path" in err
    assert "comments_fts" not in _table_names(db)


def test_live_hardlink_is_refused_by_inode(migrate, tmp_path, monkeypatch, capsys):
    live = tmp_path / "live.db"
    _make_corpus(live)
    hardlink = tmp_path / "copy.db"
    os.link(live, hardlink)
    assert live.stat().st_ino == hardlink.stat().st_ino
    monkeypatch.setattr(migrate, "LIVE_DB_PATH", live)

    assert migrate.main(["--db", str(hardlink), "--apply"]) == 2
    err = capsys.readouterr().err
    assert "without --live" in err
    assert "matched by inode" in err
    assert "comments_fts" not in _table_names(hardlink)

    # Explicit confirmation is the only way through.
    assert migrate.main(["--db", str(hardlink), "--apply", "--live"]) == 0
    assert "comments_fts=present" in capsys.readouterr().out
    assert "comments_fts" in _table_names(live)


def test_dry_run_on_live_path_does_not_require_live_flag(migrate, tmp_path, monkeypatch, capsys):
    db = tmp_path / "live.db"
    _make_corpus(db)
    monkeypatch.setattr(migrate, "LIVE_DB_PATH", db)

    assert migrate.main(["--db", str(db), "--dry-run"]) == 0
    assert "mode=dry-run" in capsys.readouterr().out
    assert "comments_fts" not in _table_names(db)


def test_db_flag_is_required(migrate):
    with pytest.raises(SystemExit):
        migrate.build_parser().parse_args([])
