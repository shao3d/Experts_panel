#!/usr/bin/env python3
"""Unit tests for the read-only Expert Scout helper and output filter."""

from __future__ import annotations

import importlib.util
import io
from contextlib import nullcontext
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest


BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
SCOUT_PATH = BACKEND_DIR / "scripts" / "expert_scout.py"
FILTER_PATH = REPO_ROOT / "scripts" / "expert_scout_filter.py"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def scout():
    return _load_module("expert_scout_under_test", SCOUT_PATH)


def test_parse_source_key_valid_and_invalid(scout):
    assert scout._parse_source_key("refat:238") == ("refat", 238)

    for bad in ["refat", "refat:abc", ":12", "refat:-1"]:
        with pytest.raises(ValueError):
            scout._parse_source_key(bad)


def test_rrf_merge_prefers_ids_found_by_both_retrievers(scout):
    merged = scout._rrf_merge([10, 11], [12, 10], k=60)

    assert merged[0] == 10  # present in both lists wins
    assert set(merged) == {10, 11, 12}


def test_leg_stats_exposes_dead_leg(scout):
    """Improvement 3: hybrid leg telemetry (silent dead-leg detection)."""
    stats = scout.leg_stats([1, 2, 3, 4], [3, 4, 5, 6])
    assert stats["fts_ranked"] == 4
    assert stats["vector_ranked"] == 4
    assert stats["overlap"] == 2
    assert 0 < stats["jaccard"] < 1

    dead = scout.leg_stats([1, 2], [3, 4])
    assert dead["overlap"] == 0 and dead["jaccard"] == 0.0

    empty = scout.leg_stats([], [])
    assert empty["overlap"] == 0 and empty["jaccard"] == 0.0


def test_digest_parser_requires_scope(scout):
    """Improvement 4: digest = windowed exhaustive read of a scope."""
    parser = scout.build_parser()
    args = parser.parse_args(["digest", "--experts", "acidcrunch", "--window", "30", "--page", "2"])
    assert args.command == "digest"
    assert args.window == 30 and args.page == 2
    with pytest.raises(SystemExit):
        parser.parse_args(["digest"])
    with pytest.raises(SystemExit):
        parser.parse_args(["digest", "--experts", "a", "--group", "visual"])


def test_digest_caps_are_bounded(scout):
    assert scout.MAX_DIGEST_WINDOW <= 30
    assert scout.MAX_DIGEST_TEXT <= 500
    assert scout.MAX_DIGEST_CHARS <= 20000


@pytest.fixture
def synthetic_corpus(scout, tmp_path, monkeypatch):
    """Exercise real read-only SQL without a deployment corpus or credentials."""
    backend = tmp_path / "backend"
    (backend / "data").mkdir(parents=True)
    with sqlite3.connect(backend / "data" / "experts.db") as conn:
        conn.executescript("""
            CREATE TABLE expert_metadata (expert_id TEXT);
            CREATE TABLE posts (
                post_id INTEGER PRIMARY KEY, expert_id TEXT,
                telegram_message_id INTEGER, channel_username TEXT,
                channel_id TEXT, created_at TEXT, author_name TEXT, author_id TEXT,
                message_text TEXT, reply_count INTEGER, view_count INTEGER,
                media_metadata TEXT
            );
            CREATE TABLE comments (
                comment_id INTEGER PRIMARY KEY, post_id INTEGER, comment_text TEXT,
                author_name TEXT, author_id TEXT, created_at TEXT
            );
            CREATE TABLE links (source_post_id INTEGER, target_post_id INTEGER);
        """)
        for expert in ("fixture_author", "other_author"):
            conn.execute("INSERT INTO expert_metadata VALUES (?)", (expert,))
            for number in range(1, 24):
                conn.execute(
                    "INSERT INTO posts VALUES (NULL, ?, ?, ?, NULL, ?, ?, NULL, ?, 0, 0, NULL)",
                    (expert, number, expert, f"2026-01-{number:02d} 00:00:00",
                     "Test author", "Synthetic source text. " * 40),
                )
    monkeypatch.setattr(scout, "_load_backend", lambda: backend)
    return backend


def test_digest_walks_small_expert_completely(scout, synthetic_corpus, capsys):
    """Every fixture post is reachable across pages, without scope leakage."""
    keys = []
    for page, size in enumerate((10, 10, 3)):
        args = scout.build_parser().parse_args([
            "digest", "--experts", "fixture_author", "--window", "10",
            "--page", str(page), "--json",
        ])
        assert scout.cmd_digest(args) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["scope"] == ["fixture_author"]
        assert payload["has_more"] is (page < 2)
        assert payload["next_cursor"] == ((page + 1) * 10 if page < 2 else None)
        assert len(payload["posts"]) == size
        assert all(len(post["text"]) <= scout.MAX_DIGEST_TEXT for post in payload["posts"])
        keys.extend(post["source_key"] for post in payload["posts"])
    assert keys == [f"fixture_author:{number}" for number in range(23, 0, -1)]


def test_parse_now_is_optional_and_validated(scout):
    """Reproducible probes: --now anchors the day-based freshness decay."""
    from datetime import datetime, timezone

    assert scout._parse_now(None) is not None
    fixed = scout._parse_now("2026-09-29T12:00:00")
    assert fixed == datetime(2026, 9, 29, 12, 0, 0, tzinfo=timezone.utc)
    assert scout._parse_now("2026-09-29 12:00:00") == fixed
    with pytest.raises(ValueError):
        scout._parse_now("не дата")


def test_diversify_caps_monoculture_but_keeps_order(scout):
    """Improvement 7: the top window keeps at most N posts per expert."""
    assert scout.DIVERSITY_CAP_TOP == 6
    assert scout.DIVERSITY_CAP_REST == 10
    ids = list(range(10))
    experts = {i: ("a" if i < 7 else "b") for i in ids}
    out = scout.diversify(ids, experts, top_k=10)
    # 7 "a" posts, 3 "b" posts: the top window takes only 6 "a", then the "b"s
    # float up; the 7th "a" is deferred to the tail (order kept).
    assert out[:6] == [0, 1, 2, 3, 4, 5]
    assert out[6:9] == [7, 8, 9]
    assert out[9:] == [6]
    assert set(out) == set(ids)
    # single-expert lists are untouched
    mono = {i: "a" for i in ids}
    assert scout.diversify(ids, mono, top_k=10) == ids


def test_show_expand_fetches_adjacent_posts(scout, synthetic_corpus, capsys):
    """Expansion is capped, excludes the center and cannot cross experts."""
    assert scout.MAX_EXPAND_NEIGHBORS <= 5
    args = scout.build_parser().parse_args([
        "show", "fixture_author:12", "--expand", "99", "--json",
    ])
    assert scout.cmd_show(args) == 0
    item = json.loads(capsys.readouterr().out)[0]
    neighbors = item["neighbors"]
    assert len(neighbors) == 2 * scout.MAX_EXPAND_NEIGHBORS
    assert {post["source_key"] for post in neighbors} == {
        f"fixture_author:{number}"
        for number in range(12 - scout.MAX_EXPAND_NEIGHBORS, 13 + scout.MAX_EXPAND_NEIGHBORS)
        if number != 12
    }


def test_cutoff_iso_format(scout):
    assert scout._cutoff_iso(None) is None
    cutoff = scout._cutoff_iso(7)
    assert cutoff is not None
    assert len(cutoff) == len("2026-01-01 00:00:00")


def test_search_pool_is_wide_for_llm_reranking(scout):
    """Improvement 1: the candidate pool is wide enough for the model to re-rank."""
    assert scout.MAX_LIMIT >= 40
    assert scout.DEFAULT_LIMIT >= 20
    assert scout.VECTOR_TOP_K >= scout.MAX_LIMIT
    args = scout.build_parser().parse_args(["search", "q"])
    assert args.limit == scout.DEFAULT_LIMIT
    assert scout.build_parser().parse_args(["search", "q", "--limit", "40"]).limit == 40


def test_search_candidate_depth_is_limit_independent(scout):
    """Ranking must not reshuffle when the caller widens the pool (BM25 max_rank)."""
    assert scout.FTS_CANDIDATES >= 90
    src = Path(scout.__file__).read_text(encoding="utf-8")
    assert "limit * 3" not in src


def test_freshness_craft_mode_neutralizes_age_penalty(scout):
    """Improvement 2: craft/any profiles must not demote old canonical posts."""
    from datetime import datetime, timezone

    now = datetime(2026, 9, 29, tzinfo=timezone.utc)
    old = "2024-01-01 00:00:00"
    fresh = "2026-09-01 00:00:00"
    assert scout._soft_freshness(old, now, "tool") == scout.FRESHNESS_MAX_PENALTY
    assert scout._soft_freshness(old, now, "craft") == 1.0
    assert scout._soft_freshness(old, now, "any") == 1.0
    assert scout._soft_freshness(fresh, now, "tool") > scout._soft_freshness(old, now, "tool")

    # old strong BM25 match vs a slightly weaker fresh one: age penalty flips the order
    fts_rows = [
        (1, "old strong", -10.0, old),
        (2, "fresh slightly weaker", -9.0, fresh),
    ]
    tool_order = scout._rank_fts(fts_rows, now, "tool")
    craft_order = scout._rank_fts(fts_rows, now, "craft")
    assert craft_order[0] == 1, "craft must keep the strong old match first"
    assert tool_order[0] == 2, "tool profile demotes the old match (recency trap demo)"


def test_connect_is_read_only(scout, tmp_path):
    db_path = tmp_path / "sample.db"
    with sqlite3.connect(db_path) as setup:
        setup.execute("CREATE TABLE t (x INTEGER)")
        setup.execute("INSERT INTO t VALUES (1)")
        setup.commit()

    with scout._connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 1
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO t VALUES (2)")


def test_resolve_db_path_rejects_outside_backend_data(scout):
    with pytest.raises(SystemExit):
        scout._resolve_db_path(BACKEND_DIR, "/etc/passwd")

    resolved = scout._resolve_db_path(BACKEND_DIR, None)
    assert resolved == (BACKEND_DIR / "data" / "experts.db").resolve()


def test_expert_ids_validates_against_metadata(scout):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE expert_metadata (expert_id TEXT)")
    conn.executemany(
        "INSERT INTO expert_metadata VALUES (?)", [("refat",), ("akimov",)]
    )

    known, unknown = scout._expert_ids(conn, "refat,bogus")
    assert known == ["refat"]
    assert unknown == ["bogus"]

    all_known, no_unknown = scout._expert_ids(conn, None)
    assert all_known == ["akimov", "refat"]
    assert no_unknown == []


def test_expert_ids_resolves_canonical_group(scout):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE expert_metadata (expert_id TEXT)")
    conn.executemany(
        "INSERT INTO expert_metadata VALUES (?)",
        [("acidcrunch",), ("strangedalle",), ("cgevent",), ("neyrograph",), ("iideyalogiya",), ("refat",)],
    )

    known, unknown = scout._expert_ids(conn, None, "visual")
    assert known == ["strangedalle", "acidcrunch", "cgevent", "neyrograph", "iideyalogiya"]
    assert unknown == []

    known_tb, _ = scout._expert_ids(conn, None, "tech_business")
    assert known_tb == ["refat"]


def test_expert_ids_rejects_unknown_group(scout):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE expert_metadata (expert_id TEXT)")

    with pytest.raises(ValueError, match="unknown expert group"):
        scout._expert_ids(conn, None, "bogus")


def test_expert_groups_shared_module_is_canonical():
    from src.expert_groups import AGENT_CONTEXT_EXPERT_GROUPS, groups_for_expert

    assert "visual" in AGENT_CONTEXT_EXPERT_GROUPS
    assert "strangedalle" in AGENT_CONTEXT_EXPERT_GROUPS["visual"]
    assert groups_for_expert("acidcrunch") == ["visual"]
    assert groups_for_expert("cgevent") == ["visual"]
    assert groups_for_expert("neyrograph") == ["visual"]
    assert groups_for_expert("iideyalogiya") == ["visual"]
    assert groups_for_expert("refat") == ["tech_business"]
    assert groups_for_expert("mkarpov") == []


def test_expert_groups_are_disjoint_11_11_5():
    from src.expert_groups import (
        AGENT_CONTEXT_EXPERT_GROUPS,
        groups_for_expert,
        resolve_expert_group,
        resolve_expert_scope,
    )

    # Exactly three base groups: a synthetic "ai" key would break the
    # agent_context_endpoint group lookup and groups_for_expert().
    assert list(AGENT_CONTEXT_EXPERT_GROUPS) == ["tech", "tech_business", "visual"]
    assert {name: len(ids) for name, ids in AGENT_CONTEXT_EXPERT_GROUPS.items()} == {
        "tech": 11,
        "tech_business": 10,
        "visual": 5,
    }

    all_ids = [
        expert_id
        for expert_ids in AGENT_CONTEXT_EXPERT_GROUPS.values()
        for expert_id in expert_ids
    ]
    assert len(all_ids) == len(set(all_ids)) == 26
    assert all(len(groups_for_expert(expert_id)) == 1 for expert_id in all_ids)
    assert groups_for_expert("refat") == ["tech_business"]
    assert groups_for_expert("mkarpov") == []
    assert groups_for_expert("vlad_kooklev") == []

    ai_ids = resolve_expert_scope("ai")
    assert len(ai_ids) == 21
    assert len(set(ai_ids)) == 21
    assert ai_ids == [
        *resolve_expert_group("tech"),
        *resolve_expert_group("tech_business"),
    ]
    assert set(ai_ids).isdisjoint(AGENT_CONTEXT_EXPERT_GROUPS["visual"])
    assert "video_hub" not in ai_ids

    with pytest.raises(KeyError):
        resolve_expert_scope("bogus")


def test_expert_metadata_rows_belong_to_exactly_one_base_group():
    from src.expert_groups import AGENT_CONTEXT_EXPERT_GROUPS, groups_for_expert

    db_path = BACKEND_DIR / "data" / "experts.db"
    if not db_path.exists():
        pytest.skip("dev corpus is not available")

    uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        conn.execute("PRAGMA query_only=ON")
        expert_ids = [
            row[0] for row in conn.execute("SELECT expert_id FROM expert_metadata")
        ]
    finally:
        conn.close()

    all_grouped = {
        expert_id
        for expert_ids in AGENT_CONTEXT_EXPERT_GROUPS.values()
        for expert_id in expert_ids
    }
    for expert_id in expert_ids:
        if expert_id == "video_hub":
            assert expert_id not in all_grouped
            continue
        assert len(groups_for_expert(expert_id)) == 1, (
            f"{expert_id} must belong to exactly one base group, "
            f"got {groups_for_expert(expert_id)}"
        )


def test_filter_keeps_only_text_after_last_tool(capsys, monkeypatch):
    filter_module = _load_module("expert_scout_filter_under_test", FILTER_PATH)
    events = "\n".join(
        [
            '{"type":"text","part":{"messageID":"m1","text":"narration"}}',
            '{"type":"tool_use","part":{"messageID":"m2","tool":"bash"}}',
            '{"type":"text","part":{"messageID":"m3","text":"FINAL "}}',
            '{"type":"text","part":{"messageID":"m3","text":"ANSWER"}}',
            '{"type":"step_finish","part":{"reason":"stop"}}',
        ]
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(events))

    assert filter_module.main() == 0
    assert capsys.readouterr().out.strip() == "FINAL ANSWER"


def test_filter_marks_fallback_narration(capsys, monkeypatch):
    filter_module = _load_module("expert_scout_filter_fallback", FILTER_PATH)
    events = "\n".join(
        [
            '{"type":"text","part":{"messageID":"m1","text":"thinking out loud"}}',
            '{"type":"tool_use","part":{"messageID":"m2","tool":"scout"}}',
        ]
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(events))

    assert filter_module.main() == 3
    out = capsys.readouterr().out
    assert out.startswith("# WARNING")
    assert "thinking out loud" in out


def test_soft_freshness_parses_both_formats_and_floors(scout):
    now = datetime(2026, 9, 13, 12, 0, 0, tzinfo=timezone.utc)
    one_day_space = scout._soft_freshness("2026-09-12 12:00:00.000000", now)
    one_day_iso = scout._soft_freshness("2026-09-12T12:00:00", now)

    assert one_day_space == pytest.approx(one_day_iso)
    assert one_day_space == pytest.approx(1 - 1 / 365, abs=1e-6)
    assert scout._soft_freshness("2020-01-01 00:00:00", now) == 0.7
    assert scout._soft_freshness(None, now) == 0.7
    assert scout._soft_freshness("garbage", now) == 0.7


def test_rank_fts_demotes_stale_strong_match(scout):
    now = datetime(2026, 9, 13, tzinfo=timezone.utc)
    rows = [
        (1, "s1", -6.0, "2023-01-01 00:00:00.000000"),  # better BM25, stale
        (2, "s2", -5.0, "2026-09-12 00:00:00"),  # slightly weaker, fresh
    ]

    assert scout._rank_fts(rows, now) == [2, 1]


def test_rank_vector_prefers_fresh_relevant(scout):
    now = datetime(2026, 9, 13, tzinfo=timezone.utc)
    rows = [
        (1, 0.10, "2023-01-01 00:00:00.000000"),  # closest, stale
        (2, 0.30, "2026-09-12 00:00:00"),  # farther, fresh
    ]

    assert scout._rank_vector(rows, now)[:1] == [2]


@pytest.mark.parametrize('freshness', ['tool', 'craft', 'any'])
def test_rank_vector_distinguishes_distances_above_one(scout, freshness):
    now = datetime(2026, 10, 2, tzinfo=timezone.utc)
    rows = [(1, 1.4, '2026-10-01'), (2, 1.1, '2026-10-01'),
            (3, 1.01, '2026-10-01'), (4, 0.9, '2026-10-01')]
    expected = [4, 3, 2, 1]
    assert scout._rank_vector(rows, now, freshness) == expected
    # Expert iteration order must not decide relevance for distant matches.
    assert scout._rank_vector(list(reversed(rows)), now, freshness) == expected


def test_vec_default_metric_can_exceed_one(scout):
    if scout.sqlite_vec is None:
        pytest.skip('sqlite_vec not installed')
    with sqlite3.connect(':memory:') as conn:
        conn.enable_load_extension(True)
        scout.sqlite_vec.load(conn)
        conn.execute('CREATE VIRTUAL TABLE vectors USING vec0(embedding float[2])')
        conn.execute("INSERT INTO vectors(rowid, embedding) VALUES (1, '[0, 1]')")
        distance = conn.execute(
            "SELECT distance FROM vectors WHERE embedding MATCH '[1, 0]' AND k=1"
        ).fetchone()[0]
    assert distance == pytest.approx(2 ** 0.5)


def test_broad_candidate_pool_keeps_text_and_vector_tail(scout):
    fts = list(range(90))
    vector = list(range(100,140))
    rows = [(i,1.4,'2026-09-30') for i in vector] + [(200,1.1,'2026-09-30')]
    pool = scout._candidate_pool(fts,vector,rows,60)
    assert pool[:40] == scout._rrf_merge(fts,vector,60)[:40]
    assert set(pool) == set(fts+vector+[200])
    assert len(pool) == len(set(pool))


@pytest.fixture()
def show_conn():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        """
        CREATE TABLE posts (
            post_id INTEGER PRIMARY KEY, expert_id TEXT, telegram_message_id INTEGER,
            channel_username TEXT, channel_id TEXT, created_at TEXT, author_name TEXT,
            author_id TEXT, message_text TEXT, reply_count INTEGER, view_count INTEGER,
            media_metadata TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE comments (
            comment_id INTEGER PRIMARY KEY, post_id INTEGER, comment_text TEXT,
            author_id TEXT, author_name TEXT, created_at TEXT
        )
        """
    )
    conn.execute(
        "CREATE TABLE links (source_post_id INTEGER, target_post_id INTEGER, link_type TEXT)"
    )
    conn.execute(
        "INSERT INTO posts (post_id, expert_id, telegram_message_id, channel_username,"
        " created_at, author_name, author_id, message_text, reply_count, view_count)"
        " VALUES (1, 'acidcrunch', 2062, 'AcidCrunch',"
        " '2025-06-05 10:00:00.000000', 'Acid', 'channel55', 'post text', 3, 100)"
    )
    for i in range(6):
        conn.execute(
            "INSERT INTO comments VALUES (?, 1, ?, '999', ?, ?)",
            (i + 1, f"community {i}", f"user{i}", f"2025-06-05 11:{i:02d}:00.000000"),
        )
    # Late author replies would fall outside the chronological comment window.
    conn.execute(
        "INSERT INTO comments VALUES (20, 1, 'author answer', '55', 'Acid',"
        " '2025-06-06 10:00:00.000000')"
    )
    conn.execute(
        "INSERT INTO comments VALUES (21, 1, 'author answer 2', '55', 'Acid',"
        " '2025-06-06 11:00:00.000000')"
    )
    conn.execute(
        "INSERT INTO posts (post_id, expert_id, telegram_message_id, channel_username,"
        " created_at, author_name, author_id, message_text, reply_count, view_count)"
        " VALUES (2, 'acidcrunch', 2070, 'AcidCrunch',"
        " '2025-06-07 10:00:00.000000', 'Acid', 'channel55', 'linked post text', 0, 5)"
    )
    conn.execute(
        "INSERT INTO posts (post_id, expert_id, telegram_message_id, channel_username,"
        " created_at, author_name, author_id, message_text, reply_count, view_count, media_metadata)"
        " VALUES (3, 'video_hub', 825056013, NULL, '2026-08-21T00:00:00',"
        " 'Youri van Hofwegen', 'youri', 'video segment text', 0, 0, ?)",
        (
            json.dumps(
                {
                    "type": "video_segment",
                    "video_url": "https://youtu.be/2b3Z4rW5VJc",
                    "timestamp_seconds": 258,
                    "video_title": "Seedance 2.5 tutorial",
                }
            ),
        ),
    )
    conn.execute("INSERT INTO links VALUES (1, 2, 'reply')")
    conn.commit()
    return conn


def test_collect_show_payload_keeps_late_author_comments(scout, show_conn):
    payload = scout._collect_show_payload(show_conn, ["acidcrunch:2062"], 5)
    item = payload[0]

    author = [c for c in item["comments"] if c["is_author"]]
    community = [c for c in item["comments"] if not c["is_author"]]
    assert len(author) == 2  # both late author replies are kept
    assert len(community) == 5  # community window stays capped
    assert item["linked_context"][0]["source_key"] == "acidcrunch:2070"


def test_collect_show_payload_reports_bad_keys(scout, show_conn):
    payload = scout._collect_show_payload(
        show_conn, ["acidcrunch:abc", "acidcrunch:999999"], 5
    )

    assert payload[0]["error"].startswith("invalid source_key")
    assert payload[1]["error"] == "not_found"


def test_video_fields_builds_deep_link(scout):
    fields = scout._video_fields(
        json.dumps(
            {
                "type": "video_segment",
                "video_url": "https://youtu.be/abc",
                "timestamp_seconds": 258,
                "video_title": "Title",
            }
        )
    )
    assert fields["video_link"] == "https://youtu.be/abc?t=258s"
    assert fields["video_timestamp_s"] == 258
    assert fields["video_title"] == "Title"


def test_video_fields_ignores_non_video_and_bad_json(scout):
    assert scout._video_fields("not json at all") == {}
    assert scout._video_fields(json.dumps({"type": "telegram_post"})) == {}
    assert scout._video_fields(None) == {}


def test_collect_show_payload_exposes_video_link(scout, show_conn):
    payload = scout._collect_show_payload(show_conn, ["video_hub:825056013"], 3)
    item = payload[0]

    assert item["video_link"] == "https://youtu.be/2b3Z4rW5VJc?t=258s"
    assert item["video_timestamp_s"] == 258
    assert item["video_title"] == "Seedance 2.5 tutorial"


def _mock_corpus(scout, monkeypatch, conn):
    monkeypatch.setattr(scout, "_load_backend", lambda: BACKEND_DIR)
    monkeypatch.setattr(scout, "_connect", lambda *args: nullcontext(conn))


def test_search_returns_fts_after_embedding_timeouts(scout, show_conn, monkeypatch, capsys):
    from unittest.mock import AsyncMock
    import requests
    from src.services import embedding_service as embeddings

    _mock_corpus(scout, monkeypatch, show_conn)
    monkeypatch.setattr(scout, '_expert_ids', lambda *a: (['acidcrunch'], []))
    monkeypatch.setattr(scout, '_fts_search', lambda *a: ([(1, 'post text', -1, '2025-06-05')], None))
    monkeypatch.setattr(embeddings.config, 'OPENROUTER_API_KEY', 'test-only')
    calls = []

    def fail(*a, **kw):
        calls.append(kw['timeout'])
        raise requests.Timeout('simulated timeout')

    monkeypatch.setattr(embeddings.requests, 'post', fail)
    monkeypatch.setattr(embeddings.asyncio, 'sleep', AsyncMock())
    args = scout.build_parser().parse_args(['search', 'post', '--experts', 'acidcrunch', '--json'])
    assert scout.cmd_search(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert calls == [15, 15]
    assert result['status'] == 'partial'
    assert result['warnings'] == ['embedding_failed: RetryableEmbeddingError']
    assert result['results'][0]['source_key'] == 'acidcrunch:2062'
    assert result['results'][0]['found_by'] == ['fts']


def test_compact_search_keeps_candidates_and_show_keeps_metadata(scout, show_conn, monkeypatch, capsys):
    _mock_corpus(scout, monkeypatch, show_conn)
    monkeypatch.setattr(scout, '_expert_ids', lambda *a: (['video_hub'], []))
    monkeypatch.setattr(scout, '_fts_search', lambda *a: ([(3, 'video snippet', -1, '2026-08-21')], None))
    args = scout.build_parser().parse_args(['search', 'video', '--experts', 'video_hub', '--no-vector', '--json'])
    assert scout.cmd_search(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'completed'
    assert result['candidate_pool_size'] == 1
    card = result['results'][0]
    assert card['source_key'] == 'video_hub:825056013'
    assert card['author_name'] == 'Youri van Hofwegen'
    assert card['video_id'] == '2b3Z4rW5VJc'
    assert card['snippet'] == 'video snippet'
    assert card['coverage'] == 'unknown'
    assert card['timestamp_kind'] == 'keyframe'
    assert 'video_url' not in card and 'video_link' not in card
    assert 'channel_username' not in card and 'segment_start_s' not in card
    source = scout._collect_show_payload(show_conn, [card['source_key']], 0)[0]
    assert source['video_link'].endswith('t=258s')
    assert source['content'] == 'video segment text'
    assert source['timestamp_kind'] == 'keyframe'


def test_digest_does_not_skip_rows_at_character_cap(scout, show_conn, monkeypatch, capsys):
    show_conn.execute("DELETE FROM posts")
    show_conn.execute("CREATE TABLE expert_metadata (expert_id TEXT)")
    show_conn.execute("INSERT INTO expert_metadata VALUES ('acidcrunch')")
    show_conn.executemany("INSERT INTO posts (post_id, expert_id, telegram_message_id, created_at, message_text, author_name) VALUES (?, 'acidcrunch', ?, '2026-01-01', ?, 'Author')",
                          [(i, i, 'x'*500) for i in range(1,61)])
    _mock_corpus(scout, monkeypatch, show_conn)
    seen = []
    for page in range(2):
        args = scout.build_parser().parse_args(['digest','--experts','acidcrunch','--window','30','--page',str(page),'--json'])
        assert scout.cmd_digest(args) == 0
        payload = json.loads(capsys.readouterr().out)
        seen.extend(p['source_key'] for p in payload['posts'])
        assert len(payload['posts']) == 30
        assert payload['preview_only']
    assert len(set(seen)) == 60
    assert payload['next_cursor'] is None


def test_exact_video_digest_and_catalog(scout, show_conn, monkeypatch, capsys):
    show_conn.execute("CREATE TABLE expert_metadata (expert_id TEXT)")
    show_conn.execute("INSERT INTO expert_metadata VALUES ('video_hub')")
    _mock_corpus(scout, monkeypatch, show_conn)
    args = scout.build_parser().parse_args(['videos','--video-id','2b3Z4rW5VJc','--json'])
    assert scout.cmd_videos(args) == 0
    record = json.loads(capsys.readouterr().out)['videos'][0]
    assert record['author'] == 'Youri van Hofwegen'
    assert record['segment_count'] == 1 and record['coverage'] == 'unknown'
    args = scout.build_parser().parse_args(['digest','--experts','video_hub','--video-id','2b3Z4rW5VJc','--json'])
    assert scout.cmd_digest(args) == 0
    posts = json.loads(capsys.readouterr().out)['posts']
    assert [p['source_key'] for p in posts] == ['video_hub:825056013']
    assert posts[0]['timestamp_kind'] == 'keyframe'


def test_video_neighbors_follow_video_and_time(scout, show_conn):
    for pid, mid, video, timestamp in [(4,4,'2b3Z4rW5VJc',100),(5,5,'other_video',257),(6,6,'2b3Z4rW5VJc',400)]:
        meta = json.dumps({'type':'video_segment','video_url':f'https://youtu.be/{video}','timestamp_seconds':timestamp})
        show_conn.execute("INSERT INTO posts (post_id,expert_id,telegram_message_id,created_at,message_text,media_metadata) VALUES (?, 'video_hub', ?, '2026-08-21', 'text', ?)", (pid,mid,meta))
    item = scout._collect_show_payload(show_conn,['video_hub:825056013'],0,expand=1)[0]
    assert [p['source_key'] for p in item['neighbors']] == ['video_hub:4','video_hub:6']


def test_show_has_explicit_continuation_and_author(scout, show_conn, monkeypatch, capsys):
    show_conn.execute("UPDATE posts SET message_text=? WHERE post_id=3", ('start-'+ 'x'*10000+'-critical-tail',))
    _mock_corpus(scout, monkeypatch, show_conn)
    args = scout.build_parser().parse_args(['show','video_hub:825056013','--json','--comments-limit','0'])
    assert scout.cmd_show(args) == 0
    first = json.loads(capsys.readouterr().out)[0]
    assert first['truncated'] and first['next_content_offset'] == scout.MAX_SHOW_CHARS
    args.content_offset = first['next_content_offset']
    assert scout.cmd_show(args) == 0
    second = json.loads(capsys.readouterr().out)[0]
    assert second['content'].endswith('-critical-tail') and not second['truncated']
    args.json, args.content_offset = False, 0
    scout.cmd_show(args)
    assert 'AUTHOR: Youri van Hofwegen' in capsys.readouterr().out


def test_normalize_channel_author_id_prefix_and_fallback(scout, show_conn):
    from src.expert_comment_authors import normalize_channel_author_id

    assert normalize_channel_author_id("channel55", None) == "55"
    # Only a prefix at the very start is stripped, never an inner occurrence.
    assert normalize_channel_author_id("mychannel55", None) == "mychannel55"
    # NULL/empty post author id falls back to the channel id.
    assert normalize_channel_author_id(None, "channel123") == "123"
    assert normalize_channel_author_id("", "channel123") == "123"
    assert normalize_channel_author_id("channel", None) is None
    assert normalize_channel_author_id(None, None) is None

    # The same fallback is used when reading posts with author_id IS NULL.
    show_conn.execute(
        "INSERT INTO posts (post_id, expert_id, telegram_message_id, channel_username,"
        " channel_id, created_at, author_name, author_id, message_text)"
        " VALUES (30, 'fallback_expert', 30, 'fallback', 'channel777',"
        " '2026-01-01 00:00:00', 'Fallback', NULL, 'post text')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (300, 30, 'reply from channel', '777',"
        " 'Fallback', '2026-01-01 01:00:00')"
    )
    item = scout._collect_show_payload(show_conn, ["fallback_expert:30"], 5)[0]
    assert item["comments"][0]["is_author"] is True
    assert item["comments"][0]["evidence_role"] == "author"
    assert item["community_total"] == 0


def test_verified_personal_author_comment_is_author(scout, show_conn):
    from src.expert_comment_authors import (
        VERIFIED_PERSONAL_AUTHORS,
        verified_personal_author_ids,
    )

    assert set(VERIFIED_PERSONAL_AUTHORS) == {
        "neuraldeep",
        "glebkudr",
        "ostrikov",
        "llm_under_hood",
        "rodion_mostovoy",
        "ai_architect",
        "strangedalle",
        "cgevent",
    }
    assert verified_personal_author_ids("llm_under_hood") == ("65341407",)
    assert verified_personal_author_ids("ai_architect") == ("1045450",)
    assert verified_personal_author_ids("strangedalle") == ("4713",)
    assert verified_personal_author_ids("cgevent") == ("8864669953",)
    assert verified_personal_author_ids("unknown_expert") == ()

    show_conn.execute(
        "INSERT INTO posts (post_id, expert_id, telegram_message_id, channel_username,"
        " channel_id, created_at, author_name, author_id, message_text)"
        " VALUES (31, 'llm_under_hood', 937, 'llm_under_hood', '937',"
        " '2026-09-11 10:00:00', 'Rinat Abdullin', 'channel937', 'post text')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (310, 31, 'personal reply', '65341407',"
        " 'Rinat Abdullin', '2026-09-11 11:00:00')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (311, 31, 'third-party reply', '999',"
        " 'Someone Else', '2026-09-11 12:00:00')"
    )
    item = scout._collect_show_payload(show_conn, ["llm_under_hood:937"], 10)[0]
    by_id = {comment["comment_id"]: comment for comment in item["comments"]}

    assert by_id[310]["is_author"] is True
    assert by_id[310]["evidence_role"] == "author"
    assert by_id[311]["is_author"] is False
    assert by_id[311]["evidence_role"] == "community"
    assert item["community_total"] == 1
    assert item["community_returned"] == 1
    assert item["community_omitted"] == 0


def test_verified_personal_authors_evidence_and_sql_parity_against_dev_corpus(scout):
    from src.expert_comment_authors import VERIFIED_PERSONAL_AUTHORS, is_author_comment

    db_path = BACKEND_DIR / "data" / "experts.db"
    if not db_path.exists():
        pytest.skip("dev corpus is not available")

    with scout._connect(db_path) as conn:
        has_comments = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='comments'"
        ).fetchone()
        if not has_comments or conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 0:
            pytest.skip("populated dev corpus is not available (CI uses an empty test DB)")
        for expert_id, info in VERIFIED_PERSONAL_AUTHORS.items():
            key_expert, raw_msg_id = info["evidence_source_key"].split(":")
            assert key_expert == expert_id
            row = conn.execute(
                """
                SELECT p.author_id, p.channel_id, c.author_id, c.comment_text
                FROM comments c JOIN posts p ON c.post_id = p.post_id
                WHERE p.expert_id = ? AND p.telegram_message_id = ? AND c.comment_id = ?
                """,
                (expert_id, int(raw_msg_id), info["evidence_comment_id"]),
            ).fetchone()
            assert row is not None, f"missing evidence row for {expert_id}"
            p_aid, p_cid, c_aid, c_text = row
            assert c_aid in info["author_ids"]
            assert info["evidence_note"] in (c_text or "")
            assert is_author_comment(expert_id, c_aid, p_aid, p_cid) is True

            sql_cond, sql_params = scout._author_only_sql([expert_id])
            sql_cnt = conn.execute(
                f"""
                SELECT COUNT(*) FROM comments c JOIN posts p ON c.post_id = p.post_id
                WHERE p.expert_id = ? AND ({sql_cond})
                """,
                [expert_id, *sql_params],
            ).fetchone()[0]
            py_rows = conn.execute(
                """
                SELECT c.author_id, p.author_id, p.channel_id
                FROM comments c JOIN posts p ON c.post_id = p.post_id
                WHERE p.expert_id = ?
                """,
                (expert_id,),
            ).fetchall()
            py_cnt = sum(
                1 for ca, pa, pc in py_rows if is_author_comment(expert_id, ca, pa, pc)
            )
            assert sql_cnt == py_cnt > 0


def test_anonymous_admin_author_allowlist_show_and_fail_closed(scout, show_conn):
    from src.expert_comment_authors import allows_anonymous_admin_author

    assert allows_anonymous_admin_author("deksden_notes") is True
    assert allows_anonymous_admin_author("doronin") is True
    assert allows_anonymous_admin_author("unknown_expert") is False

    # Allowlisted solo-author channel: NULL/blank author_id is treated as author
    # and never hidden by min_comment_chars; community replies remain separate.
    show_conn.execute(
        "INSERT INTO posts (post_id, expert_id, telegram_message_id, channel_username,"
        " channel_id, created_at, author_name, author_id, message_text)"
        " VALUES (41, 'deksden_notes', 100, 'deksden_notes', '2702473127',"
        " '2026-12-10 10:00:00', 'DEKSDEN notes', 'channel2702473127', 'post text')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (410, 41, 'да', NULL, 'Unknown', '2026-12-10 11:00:00')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (411, 41, 'short', '999', 'Reader', '2026-12-10 11:05:00')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (412, 41, 'long community comment text over twenty chars',"
        " '998', 'Reader 2', '2026-12-10 11:10:00')"
    )
    item = scout._collect_show_payload(
        show_conn, ["deksden_notes:100"], comments_limit=10, min_comment_chars=20
    )[0]
    by_id = {c["comment_id"]: c for c in item["comments"]}
    assert 410 in by_id and by_id[410]["is_author"] is True
    assert by_id[410]["evidence_role"] == "author"
    assert by_id[410]["author"] == "DEKSDEN notes"
    assert 411 not in by_id  # short community hidden
    assert 412 in by_id and by_id[412]["is_author"] is False
    assert item["community_total"] == 2
    assert item["community_returned"] == 1
    assert item["community_omitted"] == 1

    # Non-allowlisted channel stays fail-closed: NULL author_id is community.
    show_conn.execute(
        "INSERT INTO posts (post_id, expert_id, telegram_message_id, channel_username,"
        " channel_id, created_at, author_name, author_id, message_text)"
        " VALUES (42, 'unlisted_channel', 200, 'unlisted', '77777',"
        " '2026-12-10 10:00:00', 'Unlisted', 'channel77777', 'post text')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (420, 42, 'anon reply text long enough', NULL,"
        " 'Unknown', '2026-12-10 11:00:00')"
    )
    unlisted = scout._collect_show_payload(show_conn, ["unlisted_channel:200"], 10)[0]
    assert unlisted["comments"][0]["is_author"] is False
    assert unlisted["comments"][0]["evidence_role"] == "community"
    assert unlisted["comments"][0]["author"] == "Unknown"
    assert unlisted["community_total"] == 1


def test_all_26_telegram_channels_have_author_coverage_and_sql_parity(scout):
    from src.expert_comment_authors import is_author_comment
    from src.expert_groups import AGENT_CONTEXT_EXPERT_GROUPS

    db_path = BACKEND_DIR / "data" / "experts.db"
    if not db_path.exists():
        pytest.skip("dev corpus is not available")

    all_tg = [
        eid
        for ids in AGENT_CONTEXT_EXPERT_GROUPS.values()
        for eid in ids
    ]
    with scout._connect(db_path) as conn:
        has_comments = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='comments'"
        ).fetchone()
        if not has_comments or conn.execute("SELECT COUNT(*) FROM comments").fetchone()[0] == 0:
            pytest.skip("populated dev corpus is not available (CI uses an empty test DB)")
        for expert_id in all_tg:
            sql_cond, sql_params = scout._author_only_sql([expert_id])
            sql_cnt = conn.execute(
                f"""
                SELECT COUNT(*) FROM comments c JOIN posts p ON c.post_id = p.post_id
                WHERE p.expert_id = ? AND ({sql_cond})
                """,
                [expert_id, *sql_params],
            ).fetchone()[0]
            py_rows = conn.execute(
                """
                SELECT c.author_id, p.author_id, p.channel_id
                FROM comments c JOIN posts p ON c.post_id = p.post_id
                WHERE p.expert_id = ?
                """,
                (expert_id,),
            ).fetchall()
            py_cnt = sum(
                1 for ca, pa, pc in py_rows if is_author_comment(expert_id, ca, pa, pc)
            )
            assert sql_cnt == py_cnt > 0, (
                f"{expert_id}: sql={sql_cnt}, py={py_cnt}"
            )


def test_min_comment_chars_keeps_short_author_reply(scout, show_conn):
    show_conn.execute(
        "INSERT INTO posts (post_id, expert_id, telegram_message_id, channel_username,"
        " channel_id, created_at, author_name, author_id, message_text)"
        " VALUES (32, 'min_chars_expert', 32, 'min_chars', 'channel777',"
        " '2026-02-01 00:00:00', 'Author', 'channel777', 'post text')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (320, 32, 'ok!', '777', 'Author',"
        " '2026-02-01 01:00:00')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (321, 32, 'spam', '888', 'Flooder',"
        " '2026-02-01 01:01:00')"
    )
    show_conn.execute(
        "INSERT INTO comments VALUES (322, 32, ?, '889', 'Writer',"
        " '2026-02-01 01:02:00')",
        ("substantive community reply " * 5,),
    )
    item = scout._collect_show_payload(
        show_conn, ["min_chars_expert:32"], 10, min_comment_chars=80
    )[0]
    by_id = {comment["comment_id"]: comment for comment in item["comments"]}

    assert by_id[320]["evidence_role"] == "author"  # short author reply survives
    assert 321 not in by_id  # short community flood is filtered
    assert by_id[322]["evidence_role"] == "community"
    assert item["community_total"] == 2
    assert item["community_returned"] == 1
    assert item["community_omitted"] == 1


def test_comment_ids_load_exact_comments_and_report_missing(scout, show_conn):
    # Explicit ids bypass --comments-limit 0 and --min-comment-chars 80.
    item = scout._collect_show_payload(
        show_conn,
        ["acidcrunch:2062"],
        0,
        min_comment_chars=80,
        comment_ids=[6, 21],
    )[0]
    assert [comment["comment_id"] for comment in item["comments"]] == [6, 21]
    by_id = {comment["comment_id"]: comment for comment in item["comments"]}
    assert by_id[6]["evidence_role"] == "community"
    assert by_id[21]["evidence_role"] == "author"
    assert item["community_total"] == 6
    assert item["community_returned"] == 1
    assert item["community_omitted"] == 5
    assert "missing_comment_ids" not in item

    # Comment 6 belongs to post 1, so requesting it for post 2 must not leak it.
    foreign = scout._collect_show_payload(
        show_conn, ["acidcrunch:2070"], 5, comment_ids=[6, 999999]
    )[0]
    assert foreign["comments"] == []
    assert foreign["missing_comment_ids"] == [6, 999999]
    assert foreign["status"] == "partial"
    assert foreign["warnings"] == ["missing_comment_ids: 6, 999999"]
    assert "community 5" not in json.dumps(foreign, ensure_ascii=False)
    assert "author answer" not in json.dumps(foreign, ensure_ascii=False)


def test_show_text_prints_comment_ids(scout, show_conn, monkeypatch, capsys):
    _mock_corpus(scout, monkeypatch, show_conn)
    args = scout.build_parser().parse_args(
        ["show", "acidcrunch:2062", "--comments-limit", "0", "--comment-ids", "6,21"]
    )
    assert scout.cmd_show(args) == 0
    out = capsys.readouterr().out
    assert "[#c6]" in out
    assert "[#c21]" in out
    assert "[AUTHOR] Acid" in out
    assert "[COMMUNITY] user5" in out


def test_show_rejects_invalid_comment_ids(scout, capsys):
    for raw in ["abc", "1,,2", "0", "-1", ",".join(str(i) for i in range(1, 52))]:
        args = scout.build_parser().parse_args(
            ["show", "acidcrunch:2062", "--comment-ids", raw]
        )
        assert scout.cmd_show(args) == 2
        assert "error" in capsys.readouterr().err


def test_digest_missing_expert_is_incomplete_scope(scout,show_conn,monkeypatch,capsys):
    show_conn.execute('CREATE TABLE expert_metadata (expert_id TEXT)')
    show_conn.execute("INSERT INTO expert_metadata VALUES ('video_hub')")
    _mock_corpus(scout,monkeypatch,show_conn)
    args=scout.build_parser().parse_args(['digest','--experts','video_hub,missing_expert','--json'])
    assert scout.cmd_digest(args)==0
    result=json.loads(capsys.readouterr().out)
    assert result['status']=='partial' and result['unknown_experts']==['missing_expert']


def test_expand_fts_query_matches_aspect_ratios_and_compound_variants(scout):
    from src.services.fts5_retrieval_service import sanitize_fts5_query

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE posts_fts USING fts5(content, expert_id UNINDEXED, created_at UNINDEXED)")
    conn.executemany(
        "INSERT INTO posts_fts(rowid, content, expert_id, created_at) VALUES (?, ?, 'video_hub', '2026-10-01')",
        [
            (1, "Cinematic framing in 21:9 anamorphic aspect ratio"),
            (2, "Export 21x9 crop for widescreen look"),
            (3, "Build a voicesheet for consistent character delivery"),
            (4, "Use a voice sheet and lip-sync workflow"),
        ],
    )
    q_ratio_colon = sanitize_fts5_query(scout._expand_fts_query("21:9"))
    q_ratio_x = sanitize_fts5_query(scout._expand_fts_query("21x9"))
    q_quoted_ratio = sanitize_fts5_query(scout._expand_fts_query('"aspect ratio 21:9"'))
    ids_colon = {r[0] for r in conn.execute("SELECT rowid FROM posts_fts WHERE posts_fts MATCH ?", (q_ratio_colon,))}
    ids_x = {r[0] for r in conn.execute("SELECT rowid FROM posts_fts WHERE posts_fts MATCH ?", (q_ratio_x,))}
    ids_quoted = {r[0] for r in conn.execute("SELECT rowid FROM posts_fts WHERE posts_fts MATCH ?", (q_quoted_ratio,))}
    assert ids_colon == {1, 2}
    assert ids_x == {1, 2}
    assert ids_quoted == {1, 2}
    assert q_quoted_ratio.count('"') % 2 == 0

    q_vs = sanitize_fts5_query(scout._expand_fts_query("voicesheet"))
    q_v_s = sanitize_fts5_query(scout._expand_fts_query("voice sheet"))
    ids_vs = {r[0] for r in conn.execute("SELECT rowid FROM posts_fts WHERE posts_fts MATCH ?", (q_vs,))}
    ids_v_s = {r[0] for r in conn.execute("SELECT rowid FROM posts_fts WHERE posts_fts MATCH ?", (q_v_s,))}
    assert ids_vs == {3, 4}
    assert ids_v_s == {3, 4}


def test_expand_fts_query_covers_ai_compound_synonyms(scout):
    from src.services.fts5_retrieval_service import sanitize_fts5_query

    ai_pairs = [
        ("claudecode", "claude code"),
        ("subagent", "sub agent"),
        ("subagents", "sub agents"),
        ("worktree", "work tree"),
        ("worktrees", "work trees"),
        ("langgraph", "lang graph"),
        ("opencode", "open code"),
        ("promptcaching", "prompt caching"),
    ]
    for compound, spaced in ai_pairs:
        # Each pair gets its own corpus: sibling pairs share tokens ("code",
        # "agent"), and sanitizing a quoted phrase leaves bare tokens that
        # would otherwise match a neighbouring pair's document.
        conn = sqlite3.connect(":memory:")
        conn.execute(
            "CREATE VIRTUAL TABLE posts_fts USING fts5(content, expert_id UNINDEXED, created_at UNINDEXED)"
        )
        conn.executemany(
            "INSERT INTO posts_fts(rowid, content, expert_id, created_at) "
            "VALUES (?, ?, 'refat', '2026-10-01')",
            [
                (1, f"draft about {compound} usage"),
                (2, f"notes on {spaced} workflow"),
            ],
        )
        assert f'"{spaced}"' in scout._expand_fts_query(compound)
        assert compound in scout._expand_fts_query(spaced)
        for query in (compound, spaced):
            match_query = sanitize_fts5_query(scout._expand_fts_query(query))
            ids = {
                row[0]
                for row in conn.execute(
                    "SELECT rowid FROM posts_fts WHERE posts_fts MATCH ?", (match_query,)
                )
            }
            assert ids == {1, 2}, query
        conn.close()

    for single_word in ("agent", "code", "model"):
        assert scout._expand_fts_query(single_word) == single_word


def test_videohub_author_and_cell_filters_on_videos_digest_and_search(scout, show_conn, monkeypatch, capsys):
    show_conn.execute("CREATE TABLE expert_metadata (expert_id TEXT)")
    show_conn.execute("INSERT INTO expert_metadata VALUES ('video_hub')")
    show_conn.execute("CREATE VIRTUAL TABLE posts_fts USING fts5(message_text, expert_id UNINDEXED, created_at UNINDEXED)")
    meta_joey = json.dumps({
        "type": "video_segment",
        "video_url": "https://youtu.be/joeyVid1234",
        "timestamp_seconds": 90,
        "video_title": "Voice Consistency Guide",
        "original_author": "JOEY",
        "original_author_id": "joey",
        "matrix_cells": ["creative_multimodal/lipsync_dubbing/emotion_and_voice_consistency"],
    })
    show_conn.execute(
        "INSERT INTO posts (post_id, expert_id, telegram_message_id, created_at, author_name, message_text, media_metadata) "
        "VALUES (10, 'video_hub', 5010, '2026-10-10', 'JOEY', 'Use voicesheet for stable vocal delivery', ?)",
        (meta_joey,),
    )
    show_conn.execute(
        "INSERT INTO posts_fts(rowid, message_text, expert_id, created_at) VALUES (3, 'video segment text vocal', 'video_hub', '2026-08-21')"
    )
    show_conn.execute(
        "INSERT INTO posts_fts(rowid, message_text, expert_id, created_at) VALUES (10, 'Use voicesheet for stable vocal delivery', 'video_hub', '2026-10-10')"
    )
    _mock_corpus(scout, monkeypatch, show_conn)

    # videos --author & --cell
    args = scout.build_parser().parse_args(["videos", "--author", "joey", "--cell", "emotion_and_voice_consistency", "--json"])
    assert scout.cmd_videos(args) == 0
    vids = json.loads(capsys.readouterr().out)["videos"]
    assert len(vids) == 1 and vids[0]["video_id"] == "joeyVid1234"
    assert vids[0]["matrix_cells"] == ["creative_multimodal/lipsync_dubbing/emotion_and_voice_consistency"]

    # digest --experts video_hub --cell
    args = scout.build_parser().parse_args(["digest", "--experts", "video_hub", "--cell", "emotion_and_voice_consistency", "--json"])
    assert scout.cmd_digest(args) == 0
    digest_posts = json.loads(capsys.readouterr().out)["posts"]
    assert [p["source_key"] for p in digest_posts] == ["video_hub:5010"]

    # search --cell auto-targets video_hub and narrows candidates
    args = scout.build_parser().parse_args(["search", "vocal", "--cell", "emotion_and_voice_consistency", "--no-vector", "--json"])
    assert scout.cmd_search(args) == 0
    search_payload = json.loads(capsys.readouterr().out)
    assert [r["source_key"] for r in search_payload["results"]] == ["video_hub:5010"]
    assert search_payload["results"][0]["matrix_cells"] == ["creative_multimodal/lipsync_dubbing/emotion_and_voice_consistency"]


def test_default_scope_search_uses_single_embedding_and_returns_three_sections(scout, show_conn, monkeypatch, capsys):
    show_conn.execute("CREATE TABLE expert_metadata (expert_id TEXT)")
    show_conn.executemany(
        "INSERT INTO expert_metadata VALUES (?)",
        [("strangedalle",), ("acidcrunch",), ("cgevent",), ("neyrograph",), ("iideyalogiya",), ("video_hub",)],
    )
    _mock_corpus(scout, monkeypatch, show_conn)

    embed_calls = []
    monkeypatch.setattr(scout, "_embed_query", lambda q: (embed_calls.append(q) or b"vec", None))
    monkeypatch.setattr(
        scout,
        "_fts_search",
        lambda conn, q, eids, cutoff, top_k: (
            ([(1, "tg snip", -2.0, "2025-06-05")] if "acidcrunch" in eids else [(3, "vh snip", -2.0, "2026-08-21")]),
            None,
        ),
    )
    monkeypatch.setattr(
        scout,
        "_vector_search",
        lambda conn, q, eids, cutoff, top_k, **kw: (
            ([(1, 0.2, "2025-06-05")] if "acidcrunch" in eids else [(3, 0.3, "2026-08-21")]),
            None,
        ),
    )
    monkeypatch.setattr(
        scout,
        "_search_lessons_section",
        lambda q, limit: (
            {
                "status": "completed",
                "total_matches": 0,
                "next_cursor": None,
                "results": [],
                "toc_total": 1,
                "toc_truncated": False,
                "toc": [{"source_key": "lesson:1", "project": "demo", "lesson": "L01", "title": "Camera lock", "created_at": "2026-10-01"}],
            },
            None,
        ),
    )

    args = scout.build_parser().parse_args(["search", "camera", "--scope", "default", "--json"])
    assert scout.cmd_search(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert embed_calls == ["camera"]  # single embedding call for both visual and video_hub
    assert payload["status"] == "completed"
    assert payload["scope"] == "default"
    assert [r["source_key"] for r in payload["visual"]["results"]] == ["acidcrunch:2062"]
    assert [r["source_key"] for r in payload["video_hub"]["results"]] == ["video_hub:825056013"]
    assert payload["lessons"]["toc"][0]["source_key"] == "lesson:1"


def test_search_scope_parser_accepts_default_and_ai(scout):
    parser = scout.build_parser()
    assert parser.parse_args(["search", "q", "--scope", "default"]).scope == "default"
    assert parser.parse_args(["search", "q", "--scope", "ai"]).scope == "ai"
    with pytest.raises(SystemExit):
        parser.parse_args(["search", "q", "--scope", "bogus"])


@pytest.fixture()
def ai_corpus(scout):
    """In-memory corpus with the 21 AI experts plus visual/video_hub decoys."""
    from src.expert_groups import AGENT_CONTEXT_EXPERT_GROUPS, resolve_expert_scope

    ai_experts = resolve_expert_scope("ai")
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE expert_metadata (expert_id TEXT)")
    conn.executemany(
        "INSERT INTO expert_metadata VALUES (?)",
        [
            (expert_id,)
            for expert_id in [
                *ai_experts,
                *AGENT_CONTEXT_EXPERT_GROUPS["visual"],
                "video_hub",
            ]
        ],
    )
    conn.execute(
        """
        CREATE TABLE posts (
            post_id INTEGER PRIMARY KEY, expert_id TEXT,
            telegram_message_id INTEGER, channel_username TEXT,
            created_at TEXT, author_name TEXT, message_text TEXT,
            media_metadata TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO posts VALUES (1, 'refat', 101, 'nobilix',"
        " '2026-05-01 12:00:00', 'Refat', 'AI agents in production', NULL)"
    )
    # Newer non-AI rows must not leak into data_as_of or results.
    conn.execute(
        "INSERT INTO posts VALUES (2, 'acidcrunch', 202, 'AcidCrunch',"
        " '2026-12-31 00:00:00', 'Acid', 'visual post', NULL)"
    )
    conn.execute(
        "INSERT INTO posts VALUES (3, 'video_hub', 303, NULL,"
        " '2026-12-30 00:00:00', 'JOEY', 'video segment', NULL)"
    )
    conn.commit()
    return conn, ai_experts


def test_ai_scope_search_uses_exactly_21_ai_experts_and_one_embedding(
    scout, ai_corpus, monkeypatch, capsys
):
    from src.expert_groups import AGENT_CONTEXT_EXPERT_GROUPS

    conn, ai_experts = ai_corpus
    _mock_corpus(scout, monkeypatch, conn)

    embed_calls = []
    monkeypatch.setattr(
        scout, "_embed_query", lambda q: (embed_calls.append(q) or b"vec", None)
    )
    seen = {"fts": [], "vector": []}

    def fake_fts(conn, query, expert_ids, cutoff, top_k, **kwargs):
        seen["fts"].append(list(expert_ids))
        return [(1, "ai snippet", -1.0, "2026-05-01 12:00:00")], None

    def fake_vector(conn, query, expert_ids, cutoff, top_k, **kwargs):
        seen["vector"].append(list(expert_ids))
        assert kwargs.get("precomputed_vector") == b"vec"
        return [], None

    def fail_lessons(*args, **kwargs):
        raise AssertionError("scope=ai must not search owner lessons")

    monkeypatch.setattr(scout, "_fts_search", fake_fts)
    monkeypatch.setattr(scout, "_vector_search", fake_vector)
    monkeypatch.setattr(scout, "_search_lessons_section", fail_lessons)

    args = scout.build_parser().parse_args(["search", "agents", "--scope", "ai", "--json"])
    assert scout.cmd_search(args) == 0
    payload = json.loads(capsys.readouterr().out)

    assert embed_calls == ["agents"]  # exactly one embedding for all 21 experts
    assert seen["fts"] == [ai_experts]
    assert seen["vector"] == [ai_experts]
    assert set(seen["fts"][0]) == set(ai_experts)
    assert set(seen["fts"][0]).isdisjoint(AGENT_CONTEXT_EXPERT_GROUPS["visual"])
    assert "video_hub" not in seen["fts"][0]

    assert payload["scope"] == "ai"
    assert payload["status"] == "completed"
    assert payload["expert_count"] == 21
    assert payload["data_as_of"] == "2026-05-01 12:00:00"
    assert payload["warnings"] == []
    assert payload["candidate_pool_size"] == 1
    assert [item["source_key"] for item in payload["results"]] == ["refat:101"]
    assert "lessons" not in payload

    # Text output keeps the same flat contract.
    args = scout.build_parser().parse_args(
        ["search", "agents", "--scope", "ai", "--no-vector"]
    )
    assert scout.cmd_search(args) == 0
    text = capsys.readouterr().out
    assert "# scope=ai data_as_of=2026-05-01 12:00:00 expert_count=21" in text
    assert "# candidates=1 offset=0 next_cursor=None" in text
    assert "- refat:101" in text


def test_ai_scope_search_warns_about_missing_experts(
    scout, ai_corpus, monkeypatch, capsys
):
    conn, ai_experts = ai_corpus
    missing = ai_experts[-1]
    conn.execute("DELETE FROM expert_metadata WHERE expert_id = ?", (missing,))
    conn.commit()
    _mock_corpus(scout, monkeypatch, conn)

    monkeypatch.setattr(scout, "_embed_query", lambda q: (b"vec", None))
    monkeypatch.setattr(
        scout,
        "_fts_search",
        lambda conn, q, expert_ids, cutoff, top_k, **kwargs: (
            [],
            None,
        ),
    )
    monkeypatch.setattr(
        scout,
        "_vector_search",
        lambda conn, q, expert_ids, cutoff, top_k, **kwargs: ([], None),
    )

    args = scout.build_parser().parse_args(["search", "agents", "--scope", "ai", "--json"])
    assert scout.cmd_search(args) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "partial"
    assert payload["expert_count"] == 20
    assert payload["warnings"][0] == f"unknown_experts: {missing}"


def test_ai_scope_search_rejects_author_and_cell_filters(
    scout, ai_corpus, monkeypatch, capsys
):
    conn, _ = ai_corpus
    _mock_corpus(scout, monkeypatch, conn)

    for flag, value in (("--author", "joey"), ("--cell", "lipsync_dubbing")):
        args = scout.build_parser().parse_args(
            ["search", "q", "--scope", "ai", flag, value, "--json"]
        )
        assert scout.cmd_search(args) == 2
        stderr = capsys.readouterr().err
        assert "--scope ai" in stderr and flag in stderr


MATRIX_VISUAL_DECOY_IDS = (
    "strangedalle",
    "acidcrunch",
    "cgevent",
    "neyrograph",
    "iideyalogiya",
    "video_hub",
)


def _assert_no_visual_leak(raw: str) -> None:
    leaked = [expert_id for expert_id in MATRIX_VISUAL_DECOY_IDS if expert_id in raw]
    assert leaked == []


def test_matrix_map_navigation_is_bounded_and_ai_only(scout, capsys):
    if not scout._matrix_path(BACKEND_DIR).exists():
        pytest.skip("local knowledge_matrix.json is not available")
    assert scout.main(["matrix_map", "--scope", "ai", "--json"]) == 0
    raw = capsys.readouterr().out

    assert len(raw.encode("utf-8")) <= 6144
    payload = json.loads(raw)
    assert payload["status"] == "completed"
    assert payload["scope"] == "ai"
    assert payload["purpose"] == "navigation_only_not_evidence"
    assert payload["matrix_as_of"] == "2026-09-15"
    assert payload["cell_count"] == 50
    assert payload["domains"]
    assert "vlad_kooklev" not in raw
    _assert_no_visual_leak(raw)

    from src.expert_groups import resolve_expert_scope

    ai_ids = set(resolve_expert_scope("ai"))
    for domain in payload["domains"]:
        assert set(domain["primary_experts"]) <= ai_ids
        assert set(domain["supporting_experts"]) <= ai_ids
        # Primary wins over supporting inside one domain.
        assert not set(domain["primary_experts"]) & set(domain["supporting_experts"])
        assert domain["subdomains"] == list(dict.fromkeys(domain["subdomains"]))

        assert scout.main(
            ["matrix_map", "--scope", "ai", "--domain", domain["domain_id"], "--json"]
        ) == 0
        domain_raw = capsys.readouterr().out
        _assert_no_visual_leak(domain_raw)
        detail = json.loads(domain_raw)
        assert detail["status"] == "completed"
        assert detail["domain"] == domain["domain_id"]
        assert detail["cell_count"] == len(detail["cells"]) > 0
        for cell in detail["cells"]:
            assert isinstance(cell["query_intent_ids"], list)
            assert set(cell["primary_experts"]) <= ai_ids
            assert set(cell["supporting_experts"]) <= ai_ids


def test_matrix_map_domain_view_exposes_agent_ops_cells(scout, capsys):
    if not scout._matrix_path(BACKEND_DIR).exists():
        pytest.skip("local knowledge_matrix.json is not available")
    assert scout.main(["matrix_map", "--domain", "agent_ops", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["status"] == "completed"
    assert payload["scope"] == "ai"
    assert payload["purpose"] == "navigation_only_not_evidence"
    assert payload["domain"] == "agent_ops"
    assert payload["cell_count"] == len(payload["cells"]) > 0
    for cell in payload["cells"]:
        assert cell["matrix_cell_id"].startswith("agent_ops/")
        assert cell["subdomain_id"] and cell["subdomain_name"]
        assert cell["query_intent_ids"]
        assert cell["primary_experts"] or cell["supporting_experts"]
        assert not set(cell["primary_experts"]) & set(cell["supporting_experts"])


def test_matrix_map_degrades_when_matrix_file_is_missing(
    scout, monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(
        scout, "_matrix_path", lambda backend_dir: tmp_path / "missing.json"
    )
    monkeypatch.setattr(scout, "_matrix_corpus_data_as_of", lambda *a, **kw: None)

    assert scout.main(["matrix_map", "--scope", "ai", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "partial"
    assert payload["scope"] == "ai"
    assert payload["purpose"] == "navigation_only_not_evidence"
    assert payload["matrix_as_of"] is None
    assert "matrix_unavailable" in payload["warnings"]
    assert payload["domains"] == []

    assert scout.main(["matrix_map", "--domain", "agent_ops", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "partial"
    assert payload["matrix_as_of"] is None
    assert "matrix_unavailable" in payload["warnings"]
    assert payload["cells"] == []


def test_matrix_map_synthetic_exposes_matrix_as_of_and_filters_ai_scope(
    scout, monkeypatch, capsys, tmp_path
):
    matrix = tmp_path / "knowledge_matrix.json"
    matrix.write_text(
        json.dumps(
            {
                "created_at": "2026-09-15T16:27:37.004635+00:00",
                "cells": [
                    {
                        "matrix_cell_id": "agent_ops/evals",
                        "domain_id": "agent_ops",
                        "subdomain_id": "evals",
                        "subdomain_name": "Agent Evals",
                        "query_intent_ids": ["eval_harness"],
                        "contributors": [
                            {"expert_id": "ai_architect", "source_role": "primary"},
                            {"expert_id": "vlad_kooklev", "source_role": "primary"},
                            {"expert_id": "strangedalle", "source_role": "primary"},
                            {"expert_id": "refat", "source_role": "supporting"},
                        ],
                    },
                    {
                        "matrix_cell_id": "creative_multimodal/video",
                        "domain_id": "creative_multimodal",
                        "subdomain_id": "video",
                        "subdomain_name": "Video",
                        "query_intent_ids": ["video_gen"],
                        "contributors": [
                            {"expert_id": "acidcrunch", "source_role": "primary"},
                        ],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(scout, "_matrix_path", lambda backend_dir: matrix)
    monkeypatch.setattr(
        scout, "_matrix_corpus_data_as_of", lambda *a, **kw: "2026-12-14 10:24:45"
    )

    assert scout.main(["matrix_map", "--scope", "ai", "--json"]) == 0
    raw = capsys.readouterr().out
    assert len(raw.encode("utf-8")) <= 6144
    payload = json.loads(raw)
    assert payload["status"] == "completed"
    assert payload["matrix_as_of"] == "2026-09-15"
    assert payload["corpus_data_as_of"] == "2026-12-14 10:24:45"
    assert payload["cell_count"] == 1
    assert payload["domains"] == [
        {
            "domain_id": "agent_ops",
            "subdomains": ["evals"],
            "primary_experts": ["ai_architect"],
            "supporting_experts": ["refat"],
        }
    ]
    assert "vlad_kooklev" not in raw
    _assert_no_visual_leak(raw)

    assert scout.main(["matrix_map", "--domain", "agent_ops", "--json"]) == 0
    detail = json.loads(capsys.readouterr().out)
    assert detail["status"] == "completed"
    assert detail["matrix_as_of"] == "2026-09-15"
    assert detail["cell_count"] == 1
    assert detail["cells"][0]["primary_experts"] == ["ai_architect"]
    assert detail["cells"][0]["supporting_experts"] == ["refat"]


def test_expanded_ai_compound_synonyms_cover_en_and_ru_pairs(scout):
    assert '"вайб кодинг"' in scout._expand_fts_query("вайбкодинг")
    assert "вайбкодинг" in scout._expand_fts_query("вайб кодинг")
    assert '"open router"' in scout._expand_fts_query("openrouter")
    assert "openrouter" in scout._expand_fts_query("open-router")
    assert '"файн тюнинг"' in scout._expand_fts_query("файнтюнинг")
    assert '"саб агент"' in scout._expand_fts_query("сабагент")
    assert '"суб агент"' in scout._expand_fts_query("субагент")


def test_matrix_map_degrades_on_broken_json(scout, monkeypatch, capsys, tmp_path):
    matrix = tmp_path / "knowledge_matrix.json"
    matrix.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(scout, "_matrix_path", lambda backend_dir: matrix)
    monkeypatch.setattr(scout, "_matrix_corpus_data_as_of", lambda *a, **kw: None)

    assert scout.main(["matrix_map", "--scope", "ai", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "partial"
    assert payload["warnings"] == ["matrix_unavailable"]
    assert payload["domains"] == []

    # A dict without a cells list is also unavailable, not a crash.
    matrix.write_text('{"created_at": "2026-01-01"}', encoding="utf-8")
    assert scout.main(["matrix_map", "--scope", "ai", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "partial"
    assert payload["warnings"] == ["matrix_unavailable"]


# ============================================================================
# comment_search (comments_fts)
# ============================================================================


def _comment_fts_corpus(scout) -> sqlite3.Connection:
    """In-memory corpus with visual + AI experts and a comments_fts mirror."""
    from src.expert_groups import AGENT_CONTEXT_EXPERT_GROUPS, resolve_expert_scope

    now = datetime.now(timezone.utc)
    post_recent = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
    recent = (now - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    old = (now - timedelta(days=40)).strftime("%Y-%m-%d %H:%M:%S")

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE expert_metadata (expert_id TEXT)")
    known = [
        *resolve_expert_scope("ai"),
        *AGENT_CONTEXT_EXPERT_GROUPS["visual"],
        "video_hub",
    ]
    conn.executemany(
        "INSERT INTO expert_metadata VALUES (?)",
        [(expert_id,) for expert_id in dict.fromkeys(known)],
    )
    conn.execute(
        """
        CREATE TABLE posts (
            post_id INTEGER PRIMARY KEY, expert_id TEXT, telegram_message_id INTEGER,
            channel_username TEXT, channel_id TEXT, created_at TEXT, author_name TEXT,
            author_id TEXT, message_text TEXT, reply_count INTEGER, view_count INTEGER,
            media_metadata TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE comments (
            comment_id INTEGER PRIMARY KEY, post_id INTEGER, comment_text TEXT,
            author_id TEXT, author_name TEXT, created_at TEXT
        )
        """
    )
    conn.execute(
        "CREATE VIRTUAL TABLE comments_fts USING fts5("
        "content, post_id UNINDEXED, expert_id UNINDEXED, created_at UNINDEXED, "
        "tokenize='unicode61')"
    )
    conn.execute(
        "INSERT INTO posts VALUES (1, 'llm_under_hood', 937, 'llm_under_hood', '937',"
        " ?, 'Rinat Abdullin', 'channel937', 'post about camera work', 0, 0, NULL)",
        (post_recent,),
    )
    conn.execute(
        "INSERT INTO posts VALUES (2, 'acidcrunch', 2062, 'AcidCrunch', 'channel55',"
        " ?, 'Acid', 'channel55', ?, 0, 0, NULL)",
        (post_recent, "long post excerpt " * 30),
    )
    comments = [
        (310, 1, "verified personal camera reply about movement",
         "65341407", "Rinat Abdullin", recent),
        (311, 1, "camera", "999", "Flooder", old),
        (320, 2, "channel camera answer with lighting notes",
         "55", "Acid", recent),
        (321, 2, "camera community old remark", "888", "Fan", old),
        (322, 2, "camera long community answer about stabilisation",
         "889", "Writer", recent),
    ]
    conn.executemany("INSERT INTO comments VALUES (?,?,?,?,?,?)", comments)
    conn.execute(
        "INSERT INTO comments_fts(rowid, content, post_id, expert_id, created_at) "
        "SELECT c.comment_id, c.comment_text, c.post_id, p.expert_id, c.created_at "
        "FROM comments c JOIN posts p ON p.post_id = c.post_id"
    )
    conn.commit()
    return conn


def test_comment_search_fails_closed_without_comments_fts(
    scout, tmp_path, monkeypatch, capsys
):
    backend = tmp_path / "backend"
    (backend / "data").mkdir(parents=True)
    db = backend / "data" / "experts.db"
    with sqlite3.connect(db) as conn:
        conn.executescript(
            """
            CREATE TABLE expert_metadata (expert_id TEXT);
            CREATE TABLE posts (
                post_id INTEGER PRIMARY KEY, expert_id TEXT, telegram_message_id INTEGER,
                channel_username TEXT, channel_id TEXT, created_at TEXT, author_name TEXT,
                author_id TEXT, message_text TEXT
            );
            CREATE TABLE comments (
                comment_id INTEGER PRIMARY KEY, post_id INTEGER, comment_text TEXT,
                author_id TEXT, author_name TEXT, created_at TEXT
            );
            INSERT INTO expert_metadata VALUES ('acidcrunch');
            INSERT INTO comments VALUES (1, 1, 'camera text', '1', 'A', '2026-01-01');
            """
        )
    monkeypatch.setattr(scout, "_load_backend", lambda: backend)

    assert scout.main(["comment_search", "camera", "--json"]) == 2
    out = capsys.readouterr()
    payload = json.loads(out.out)
    assert payload["status"] == "error"
    assert payload["error"] == "comments_fts_unavailable"
    assert "results" not in payload

    assert scout.main(["comment_search", "camera"]) == 2
    err = capsys.readouterr().err
    assert "error: comments_fts_unavailable" in err


def test_comment_search_scopes_fields_and_author_verification(
    scout, monkeypatch, capsys
):
    conn = _comment_fts_corpus(scout)
    _mock_corpus(scout, monkeypatch, conn)

    args = scout.build_parser().parse_args(
        ["comment_search", "camera", "--scope", "ai", "--json"]
    )
    assert scout.cmd_comment_search(args) == 0
    ai_payload = json.loads(capsys.readouterr().out)
    assert ai_payload["scope"] == "ai"
    assert ai_payload["status"] == "completed"
    assert ai_payload["candidate_pool_size"] == 2
    assert {item["comment_id"] for item in ai_payload["results"]} == {310, 311}

    item = next(r for r in ai_payload["results"] if r["comment_id"] == 310)
    assert isinstance(item["comment_id"], int)
    assert item["source_key"] == "llm_under_hood:937"
    assert item["comment_key"] == "llm_under_hood:937#c310"
    assert item["expert_id"] == "llm_under_hood"
    assert item["author"] == "Rinat Abdullin"
    assert item["is_author"] is True and item["evidence_role"] == "author"
    assert item["created_at"] > item["post_created_at"]  # comment date, not post date
    assert "<<camera>>" in item["snippet"]
    assert item["post_excerpt"] == "post about camera work"
    assert all(
        key in item
        for key in (
            "comment_id", "source_key", "comment_key", "expert_id", "created_at",
            "post_created_at", "author", "is_author", "evidence_role", "snippet",
            "post_excerpt",
        )
    )

    args = scout.build_parser().parse_args(
        ["comment_search", "camera", "--scope", "default", "--json"]
    )
    assert scout.cmd_comment_search(args) == 0
    visual_payload = json.loads(capsys.readouterr().out)
    assert visual_payload["scope"] == "default"
    assert {item["expert_id"] for item in visual_payload["results"]} == {"acidcrunch"}
    assert {item["comment_id"] for item in visual_payload["results"]} == {320, 321, 322}
    long_post = next(r for r in visual_payload["results"] if r["comment_id"] == 320)
    assert len(long_post["post_excerpt"]) <= 200
    assert long_post["is_author"] is True and long_post["evidence_role"] == "author"

    # --author-only keeps the channel author and the verified personal id.
    args = scout.build_parser().parse_args(
        ["comment_search", "camera", "--experts", "llm_under_hood,acidcrunch",
         "--author-only", "--json"]
    )
    assert scout.cmd_comment_search(args) == 0
    author_payload = json.loads(capsys.readouterr().out)
    assert {item["comment_id"] for item in author_payload["results"]} == {310, 320}
    assert all(item["is_author"] for item in author_payload["results"])

    # --min-chars filters short community replies.
    args = scout.build_parser().parse_args(
        ["comment_search", "camera", "--scope", "ai", "--min-chars", "10", "--json"]
    )
    assert scout.cmd_comment_search(args) == 0
    min_chars_payload = json.loads(capsys.readouterr().out)
    assert {item["comment_id"] for item in min_chars_payload["results"]} == {310}


def test_comment_search_recent_days_and_pagination(scout, monkeypatch, capsys):
    conn = _comment_fts_corpus(scout)
    _mock_corpus(scout, monkeypatch, conn)

    args = scout.build_parser().parse_args(
        ["comment_search", "camera", "--experts", "llm_under_hood,acidcrunch",
         "--recent-days", "5", "--json"]
    )
    assert scout.cmd_comment_search(args) == 0
    recent_payload = json.loads(capsys.readouterr().out)
    assert {item["comment_id"] for item in recent_payload["results"]} == {310, 320, 322}

    seen: list[int] = []
    cursor = 0
    pages = 0
    while cursor is not None:
        args = scout.build_parser().parse_args(
            ["comment_search", "camera", "--experts", "llm_under_hood,acidcrunch",
             "--limit", "2", "--cursor", str(cursor), "--json"]
        )
        assert scout.cmd_comment_search(args) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["candidate_pool_size"] == 5
        page_ids = [item["comment_id"] for item in payload["results"]]
        assert len(page_ids) <= 2
        assert not set(page_ids) & set(seen)
        seen.extend(page_ids)
        cursor = payload["next_cursor"]
        pages += 1
    assert sorted(seen) == [310, 311, 320, 321, 322]
    assert pages == 3


def test_comment_search_parser_contract(scout):
    parser = scout.build_parser()
    args = parser.parse_args(["comment_search", "q"])
    assert args.command == "comment_search"
    assert args.min_chars == 0 and args.author_only is False
    assert args.limit == scout.DEFAULT_LIMIT and args.cursor == 0
    assert parser.parse_args(
        ["comment_search", "q", "--scope", "ai", "--author-only"]
    ).scope == "ai"
    with pytest.raises(SystemExit):
        parser.parse_args(["comment_search", "q", "--scope", "ai", "--experts", "refat"])


def test_fit_show_json_budget_trims_community_first_and_keeps_requested_ids(scout):
    payload = [
        {
            "source_key": "llm_under_hood:1004",
            "content": "A" * 800,
            "content_offset": 0,
            "content_chars": 800,
            "content_end": 800,
            "truncated": False,
            "next_content_offset": None,
            "community_total": 3,
            "community_returned": 3,
            "community_omitted": 0,
            "comments": [
                {"comment_id": 1, "text": "author reply " + "x" * 300, "is_author": True, "evidence_role": "author"},
                {"comment_id": 2, "text": "requested community " + "y" * 300, "is_author": False, "evidence_role": "community"},
                {"comment_id": 3, "text": "excess community 1 " + "z" * 400, "is_author": False, "evidence_role": "community"},
                {"comment_id": 4, "text": "excess community 2 " + "w" * 400, "is_author": False, "evidence_role": "community"},
            ],
        }
    ]
    encoded = scout._fit_show_json_budget(payload, requested_comment_ids={2}, max_bytes=1900)
    assert len(encoded.encode("utf-8")) <= 1900
    parsed = json.loads(encoded)[0]
    ids = [c["comment_id"] for c in parsed["comments"]]
    assert 1 in ids and 2 in ids
    assert 4 not in ids
    assert parsed["community_returned"] == sum(1 for c in parsed["comments"] if c["evidence_role"] == "community")
    assert parsed["community_omitted"] == parsed["community_total"] - parsed["community_returned"]
    assert "community_comments_budget_trimmed" in parsed.get("warnings", [])


def test_fit_comment_search_json_budget_updates_next_cursor(scout):
    payload = {
        "status": "completed",
        "query": "q",
        "warnings": [],
        "candidate_pool_size": 10,
        "next_cursor": None,
        "results": [{"comment_id": i, "snippet": "s" * 400} for i in range(10)],
    }
    encoded = scout._fit_comment_search_json_budget(payload, cursor=5, max_bytes=1500)
    assert len(encoded.encode("utf-8")) <= 1500
    parsed = json.loads(encoded)
    assert 1 <= len(parsed["results"]) < 10
    assert parsed["next_cursor"] == 5 + len(parsed["results"])


