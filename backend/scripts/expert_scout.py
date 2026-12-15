#!/usr/bin/env python3
"""Read-only Expert Scout corpus helper.

Gives an agentic searcher direct read-only access to the Experts Panel
corpus (SQLite): expert roster, hybrid FTS5 + vector search over posts,
and exact source lookup by source_key.

Safety:
- opens the corpus with `mode=ro` and `PRAGMA query_only=ON`;
- never writes to the corpus and never prints secrets;
- result/row caps on every command.

This helper mirrors the retrieval logic of `HybridRetrievalService`
(sanitize_fts5_query + sqlite-vec KNN + soft freshness + RRF) in a standalone
form so the scout can run without the full FastAPI stack. Consolidate later
if the scout outlives the experiment.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# The helper usually runs as a script (`backend/scripts` on sys.path), so make
# the backend package root importable before pulling in the comment-author map.
_SCRIPT_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPT_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_BACKEND_DIR))

from src.expert_comment_authors import (  # noqa: E402  (path bootstrap above)
    allows_anonymous_admin_author,
    author_ids_for_post,
    is_author_comment,
    verified_personal_author_ids,
)

try:
    import sqlite_vec
except ImportError:  # pragma: no cover - vector search degrades gracefully
    sqlite_vec = None


DEFAULT_LIMIT = 20
MAX_LIMIT = 40
# Candidate fetch depth is constant (not tied to the output limit): BM25
# rescoring normalizes over the fetched set, so a limit-dependent depth would
# reshuffle the top-10 whenever the caller asks for a wider pool.
FTS_CANDIDATES = 90
DEFAULT_COMMENTS_LIMIT = 20
MAX_COMMENTS_LIMIT = 100
MAX_REQUESTED_COMMENT_IDS = 50
# Comments store the bare channel id; strip the prefix only at the start so the
# SQL window and `is_author_comment` classify rows identically.
_COMMENT_AUTHOR_ID_SQL = (
    "CASE WHEN author_id LIKE 'channel%' THEN SUBSTR(author_id, 8) ELSE author_id END"
)
MAX_SNIPPET_CHARS = 500
VECTOR_TOP_K = 40
MAX_EXPAND_NEIGHBORS = 5
MAX_DIGEST_WINDOW = 30
MAX_DIGEST_TEXT = 400
MAX_DIGEST_CHARS = 12000
MAX_SHOW_CHARS = 8000
MAX_SHOW_KEYS = 3
# OpenCode 2 truncates tool stdout past ~35 KB (breaking JSON parsing in both
# the model and scout_evidence.py). Keep JSON responses safely under 28 KB.
MAX_TOOL_JSON_BYTES = 28000
# The Knowledge Matrix is a navigation aid, never evidence: it only points at
# cells and experts, which the scout must still read with `show` before citing.
MATRIX_NAVIGATION_MAX_BYTES = 6144
MATRIX_USAGE_NOTE = (
    "Navigation map only, not evidence: pick a domain or cell, then read the "
    "actual sources with show before citing them."
)
# Soft freshness mirrors HybridRetrievalService: linear decay over one year,
# capped at 0.7, applied to both retrievers before the RRF merge.
FRESHNESS_MAX_PENALTY = 0.7
FRESHNESS_DECAY_DAYS = 365.0


def _resolve_backend_dir() -> Path:
    current = Path(__file__).resolve()
    for candidate in [current.parent, *current.parents]:
        if (candidate / "src").is_dir() and (candidate / "data").is_dir():
            return candidate
    raise RuntimeError("Could not resolve backend directory")


def _load_backend() -> Path:
    backend_dir = _resolve_backend_dir()
    sys.path.insert(0, str(backend_dir))
    from src.cli.bootstrap import load_backend_env

    load_backend_env(backend_dir / ".env")
    return backend_dir


def _resolve_db_path(backend_dir: Path, raw_db: str | None) -> Path:
    """Resolve the corpus path, allowing only the local dev backend data dir."""
    dev_data = (backend_dir / "data").resolve()
    if raw_db:
        candidate = Path(raw_db).resolve()
        if dev_data not in candidate.parents:
            raise SystemExit(
                f"--db must point inside {dev_data} (dev corpus only); "
                f"refusing {candidate}"
            )
        return candidate
    return dev_data / "experts.db"


def _connect(db_path: Path) -> sqlite3.Connection:
    uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def _expert_ids(
    conn: sqlite3.Connection, experts: str | None, group: str | None = None
) -> tuple[list[str], list[str]]:
    """Resolve selected experts from an explicit list or a canonical group name.

    Returns `(known_ids, unknown_ids)`; raises `ValueError` for an unknown group.
    """
    known = {
        row[0] for row in conn.execute("SELECT expert_id FROM expert_metadata")
    }
    if group:
        from src.expert_groups import AGENT_CONTEXT_EXPERT_GROUPS, resolve_expert_group

        if group not in AGENT_CONTEXT_EXPERT_GROUPS:
            raise ValueError(
                f"unknown expert group: {group!r} "
                f"(known: {', '.join(sorted(AGENT_CONTEXT_EXPERT_GROUPS))})"
            )
        requested = resolve_expert_group(group)
        unknown = [expert_id for expert_id in requested if expert_id not in known]
        return [expert_id for expert_id in requested if expert_id in known], unknown
    if experts:
        requested = [part.strip() for part in experts.split(",") if part.strip()]
        unknown = [expert_id for expert_id in requested if expert_id not in known]
        return [expert_id for expert_id in requested if expert_id in known], unknown
    return sorted(known), []


def _resolve_ai_scope(conn: sqlite3.Connection) -> tuple[list[str], list[str]]:
    """Resolve the AI scope channels against expert_metadata -> (known, unknown)."""
    from src.expert_groups import resolve_expert_scope

    known = {row[0] for row in conn.execute("SELECT expert_id FROM expert_metadata")}
    requested = resolve_expert_scope("ai")
    return (
        [expert_id for expert_id in requested if expert_id in known],
        [expert_id for expert_id in requested if expert_id not in known],
    )


def _scope_data_as_of(conn: sqlite3.Connection, expert_ids: list[str]) -> str | None:
    """Return newest post timestamp across expert_ids, or None."""
    if not expert_ids:
        return None
    placeholders = ",".join("?" for _ in expert_ids)
    row = conn.execute(
        f"SELECT MAX(created_at) FROM posts WHERE expert_id IN ({placeholders})",  # noqa: S608
        expert_ids,
    ).fetchone()
    return row[0] if row and row[0] else None


def _cutoff_iso(recent_days: int | None) -> str | None:
    if not recent_days:
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(days=recent_days)
    return cutoff.strftime("%Y-%m-%d %H:%M:%S")


KNOWN_ASPECT_RATIOS = {
    ("21", "9"), ("16", "9"), ("9", "16"), ("4", "3"), ("3", "4"),
    ("3", "2"), ("2", "3"), ("1", "1"), ("4", "5"), ("5", "4"),
    ("16", "10"), ("2", "1"),
}
ASPECT_COLON_RE = re.compile(r"(?<![A-Za-z0-9_])(\d{1,2})\s*:\s*(\d{1,2})(?![A-Za-z0-9_])")
ASPECT_X_RE = re.compile(r"(?<![A-Za-z0-9_])(\d{1,2})\s*[xXхХ×]\s*(\d{1,2})(?![A-Za-z0-9_])")
FTS_COMPOUND_SYNONYMS: tuple[tuple[str, str], ...] = (
    ("voicesheet", "voice sheet"),
    ("lipsync", "lip sync"),
    ("keyframe", "key frame"),
    ("storyboard", "story board"),
    ("firstframe", "first frame"),
    ("lastframe", "last frame"),
    ("endframe", "end frame"),
    ("startframe", "start frame"),
    ("controlnet", "control net"),
    ("styleframe", "style frame"),
    ("faceswap", "face swap"),
    ("charactersheet", "character sheet"),
    ("text2video", "text to video"),
    ("img2vid", "image to video"),
    ("img2img", "image to image"),
    ("claudecode", "claude code"),
    ("subagent", "sub agent"),
    ("subagents", "sub agents"),
    ("worktree", "work tree"),
    ("worktrees", "work trees"),
    ("langgraph", "lang graph"),
    ("opencode", "open code"),
    ("promptcaching", "prompt caching"),
    ("finetuning", "fine tuning"),
    ("finetune", "fine tune"),
    ("vibecoding", "vibe coding"),
    ("openrouter", "open router"),
    ("llamaindex", "llama index"),
    ("deepseek", "deep seek"),
    ("notebooklm", "notebook lm"),
    ("litellm", "lite llm"),
    ("graphrag", "graph rag"),
    ("guardrails", "guard rails"),
    ("codereview", "code review"),
    ("вайбкодинг", "вайб кодинг"),
    ("файнтюнинг", "файн тюнинг"),
    ("тулколлинг", "тул коллинг"),
    ("сабагент", "саб агент"),
    ("субагент", "суб агент"),
)
_FTS_COMPOUND_PATTERNS: tuple[tuple[str, str, re.Pattern[str], re.Pattern[str]], ...] = tuple(
    (
        compound,
        spaced,
        re.compile(r"\b" + re.escape(compound) + r"\b", re.IGNORECASE),
        re.compile(
            r"\b" + r"[\s\-]+".join(re.escape(part) for part in spaced.split()) + r"\b",
            re.IGNORECASE,
        ),
    )
    for compound, spaced in FTS_COMPOUND_SYNONYMS
)


def _expand_fts_query(query: str) -> str:
    """Expand spelling variants that FTS5 tokenizes differently (e.g. 21:9/21x9,
    voicesheet/voice sheet) without introducing Russian wildcard stemming.
    """
    extras: list[str] = []

    def _replace_colon(match: re.Match[str]) -> str:
        a, b = match.group(1), match.group(2)
        if (a, b) in KNOWN_ASPECT_RATIOS:
            extras.append(f'"{a} {b}"')
            return f"{a}x{b}"
        return match.group(0)

    expanded = ASPECT_COLON_RE.sub(_replace_colon, query)
    for match in ASPECT_X_RE.finditer(expanded):
        a, b = match.group(1), match.group(2)
        if (a, b) in KNOWN_ASPECT_RATIOS:
            extras.append(f"{a}x{b}")
            extras.append(f'"{a} {b}"')

    lowered = expanded.lower()
    for compound, spaced, compound_re, spaced_re in _FTS_COMPOUND_PATTERNS:
        if compound_re.search(lowered):
            extras.append(f'"{spaced}"')
        elif spaced_re.search(lowered):
            extras.append(f'"{spaced}"')
            extras.append(compound)

    if not extras:
        return expanded
    return expanded + " OR " + " OR ".join(dict.fromkeys(extras))


def _fts_search(
    conn: sqlite3.Connection,
    query: str,
    expert_ids: list[str],
    cutoff_iso: str | None,
    top_k: int,
    *,
    allowed_post_ids: set[int] | None = None,
) -> tuple[list[tuple[int, str, float, str | None]], str | None]:
    from src.services.fts5_retrieval_service import sanitize_fts5_query

    if allowed_post_ids is not None and not allowed_post_ids:
        return [], None

    match_query = sanitize_fts5_query(_expand_fts_query(query))
    if not match_query:
        return [], "fts_query_empty_after_sanitize"

    placeholders = ",".join("?" for _ in expert_ids)
    sql = f"""
        SELECT f.rowid AS post_id,
               snippet(posts_fts, 0, '<<', '>>', ' … ', 24) AS snip,
               f.rank AS bm25_rank,
               f.created_at
        FROM posts_fts f
        WHERE posts_fts MATCH ?
          AND f.expert_id IN ({placeholders})
    """
    params: list[Any] = [match_query, *expert_ids]
    if cutoff_iso:
        sql += " AND f.created_at >= ?"
        params.append(cutoff_iso)
    python_filter = False
    if allowed_post_ids is not None:
        if len(allowed_post_ids) <= 5000:
            id_placeholders = ",".join("?" for _ in allowed_post_ids)
            sql += f" AND f.rowid IN ({id_placeholders})"
            params.extend(sorted(allowed_post_ids))
        else:
            python_filter = True
    sql += " ORDER BY f.rank LIMIT ?"
    params.append(top_k if not python_filter else max(top_k * 10, 1000))

    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError as exc:
        return [], f"fts_error: {exc}"
    out = [
        (int(pid), str(snip), float(rank), created_at)
        for pid, snip, rank, created_at in rows
        if not python_filter or int(pid) in allowed_post_ids
    ]
    return out[:top_k], None


# Comments store the bare channel id; posts may store "channelXXX" or nothing.
# This mirrors `normalize_channel_author_id`/`is_author_comment` in SQL so that
# `--author-only` filters and paginates the real matching set.
_COMMENT_NORMALIZED_AUTHOR_SQL = (
    "CASE WHEN c.author_id LIKE 'channel%' THEN SUBSTR(c.author_id, 8) "
    "ELSE c.author_id END"
)
_POST_NORMALIZED_AUTHOR_SQL = (
    "CASE WHEN COALESCE(p.author_id, '') = '' THEN "
    "CASE WHEN p.channel_id LIKE 'channel%' THEN SUBSTR(p.channel_id, 8) "
    "ELSE p.channel_id END "
    "ELSE CASE WHEN p.author_id LIKE 'channel%' THEN SUBSTR(p.author_id, 8) "
    "ELSE p.author_id END END"
)


def _display_comment_author(
    comment_author_name: str | None,
    post_author_name: str | None,
    is_author: bool,
) -> str:
    """Resolve comment author label without leaving 'Unknown' on anonymous-admin author replies."""
    name = (comment_author_name or "").strip()
    if is_author and (not name or name == "Unknown") and post_author_name:
        fallback = str(post_author_name).strip()
        if fallback:
            return fallback
    return name


def _author_only_sql(expert_ids: list[str]) -> tuple[str, list[Any]]:
    """SQL equivalent of `is_author_comment` for the selected experts."""
    clauses = [
        "(COALESCE(TRIM(c.author_id), '') <> '' AND "
        f"{_COMMENT_NORMALIZED_AUTHOR_SQL} = {_POST_NORMALIZED_AUTHOR_SQL})"
    ]
    params: list[Any] = []
    for expert_id in expert_ids:
        personal_ids = verified_personal_author_ids(expert_id)
        if personal_ids:
            placeholders = ",".join("?" for _ in personal_ids)
            clauses.append(
                f"(p.expert_id = ? AND {_COMMENT_NORMALIZED_AUTHOR_SQL} "
                f"IN ({placeholders}))"
            )
            params.append(expert_id)
            params.extend(personal_ids)
        if allows_anonymous_admin_author(expert_id):
            clauses.append("(p.expert_id = ? AND COALESCE(TRIM(c.author_id), '') = '')")
            params.append(expert_id)
    return "(" + " OR ".join(clauses) + ")", params


def _comments_fts_available(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') "
        "AND name = 'comments_fts'"
    ).fetchone() is not None


def _embed_query(query: str) -> tuple[bytes | None, str | None]:
    if sqlite_vec is None:
        return None, "sqlite_vec_unavailable"

    from src.services.embedding_service import EmbeddingService

    try:
        # Leave time for FTS results to return before the tool's 120s timeout.
        # The ingestion service keeps its default, longer retry policy.
        service = EmbeddingService(request_timeout=15, max_retry_attempts=2)
        embedding = asyncio.run(service.embed_query(query))
    except Exception as exc:  # noqa: BLE001 - degrade to FTS-only
        return None, f"embedding_failed: {type(exc).__name__}"
    return sqlite_vec.serialize_float32(embedding), None


def _vector_search(
    conn: sqlite3.Connection,
    query: str,
    expert_ids: list[str],
    cutoff_iso: str | None,
    top_k: int,
    *,
    precomputed_vector: bytes | None = None,
    allowed_post_ids: set[int] | None = None,
) -> tuple[list[tuple[int, float, str | None]], str | None]:
    if sqlite_vec is None:
        return [], "sqlite_vec_unavailable"
    if allowed_post_ids is not None and not allowed_post_ids:
        return [], None

    if precomputed_vector is not None:
        vector = precomputed_vector
    else:
        vector, embed_warning = _embed_query(query)
        if vector is None:
            return [], embed_warning

    try:
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
    except (AttributeError, sqlite3.OperationalError) as exc:
        return [], f"sqlite_vec_load_failed: {type(exc).__name__}"

    # When narrowing video_hub by author/cell, fetch a wider KNN slice before
    # intersecting with the allowed post IDs so relevant segments are not crowded out.
    per_expert = max(top_k, 400) if allowed_post_ids is not None else top_k
    rows: list[tuple[int, float, str | None]] = []
    errors: list[str] = []
    for expert_id in expert_ids:
        sql = (
            "SELECT post_id, distance, created_at FROM vec_posts "
            "WHERE embedding MATCH ? AND k = ? AND expert_id = ?"
        )
        params: list[Any] = [vector, per_expert, expert_id]
        if cutoff_iso:
            sql += " AND created_at >= ?"
            params.append(cutoff_iso)
        try:
            fetched = conn.execute(sql, params).fetchall()
            for post_id, distance, created_at in fetched:
                pid = int(post_id)
                if allowed_post_ids is not None and pid not in allowed_post_ids:
                    continue
                rows.append((pid, float(distance), created_at))
        except sqlite3.OperationalError as exc:
            errors.append(f"{expert_id}: {exc}")
    warning = "; ".join(f"vector_partial_error: {item}" for item in errors) or None
    return rows, warning


def _parse_created_at(value: Any) -> datetime | None:
    """Parse stored timestamps (space/ISO-T/date-only); None means 'treat as old'.

    Date-only values ("2026-08-07") are midnight of that day: ingest artifacts
    sometimes carry bare dates, and treating those rows as maximally old would
    punish the freshest videos in freshness ranking.
    """
    from src.utils.date_utils import parse_timestamp

    return parse_timestamp(value)


def _parse_now(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    from src.utils.date_utils import parse_timestamp

    parsed = parse_timestamp(raw)
    if parsed is None:
        raise ValueError(f"invalid --now timestamp: {raw!r}")
    return parsed.replace(tzinfo=timezone.utc)


def _soft_freshness(created_at: Any, now: datetime, freshness: str = "tool") -> float:
    if freshness in ("craft", "any"):
        return 1.0
    parsed = _parse_created_at(created_at)
    if parsed is None:
        return FRESHNESS_MAX_PENALTY
    age_days = max(0, (now - parsed.replace(tzinfo=timezone.utc)).days)
    return max(FRESHNESS_MAX_PENALTY, 1.0 - age_days / FRESHNESS_DECAY_DAYS)


def _rank_fts(
    fts_rows: list[tuple[int, str, float, str | None]], now: datetime, freshness: str = "tool"
) -> list[int]:
    """Rescore BM25 rows with soft freshness, return post_ids best-first.

    Mirrors HybridRetrievalService: norm_rank in [0,1] -> base 0.3..1.0,
    multiplied by soft freshness. `freshness="craft"`/`"any"` disables the
    age penalty for durable craft knowledge (recency trap).
    """
    if not fts_rows:
        return []
    max_rank = max((abs(rank) for _, _, rank, _ in fts_rows), default=1) or 1
    scored = [
        (post_id, (abs(rank) / max_rank * 0.7 + 0.3) * _soft_freshness(created_at, now, freshness))
        for post_id, _, rank, created_at in fts_rows
    ]
    scored.sort(key=lambda item: item[1], reverse=True)
    return [post_id for post_id, _ in scored]


def _rank_vector(
    vector_rows: list[tuple[int, float, str | None]], now: datetime, freshness: str = "tool"
) -> list[int]:
    """Keep the calibrated freshness score; break ties by vector distance.

    L2 distances can exceed one. Their clamped score must not let the order
    of expert partitions decide relevance. Changing the score scale itself
    regressed measured retrieval, so distance only resolves equal scores.
    """
    scored = [
        (post_id, max(0.0, 1.0 - distance) * _soft_freshness(created_at, now, freshness), distance)
        for post_id, distance, created_at in vector_rows
    ]
    scored.sort(key=lambda item: (-item[1], item[2]))
    return [post_id for post_id, _, _ in scored]


def _rrf_merge(fts_ids: list[int], vector_ids: list[int], k: int) -> list[int]:
    scores: dict[int, float] = {}
    for rank, post_id in enumerate(fts_ids):
        scores[post_id] = scores.get(post_id, 0.0) + 1.0 / (k + rank + 1)
    for rank, post_id in enumerate(vector_ids):
        scores[post_id] = scores.get(post_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores, key=lambda pid: scores[pid], reverse=True)


def _candidate_pool(fts_ids: list[int], vector_ids: list[int], vector_rows: list[tuple], k: int) -> list[int]:
    """Keep the measured first page; never discard the other fetched candidates.

    Vector similarity is a source of additional leads, not a veto on textual
    matches. The remaining per-expert KNN candidates are also walkable.
    """
    primary = _rrf_merge(fts_ids, vector_ids, k)
    vector_tail = [pid for pid, _, _ in sorted(vector_rows, key=lambda row: row[1])]
    return list(dict.fromkeys([*primary, *vector_tail]))


DIVERSITY_CAP_TOP = 6
DIVERSITY_CAP_REST = 10


def diversify(
    merged_ids: list[int], expert_by_post: dict[int, str], top_k: int = 10
) -> list[int]:
    """Anti-monoculture reorder: no more than N posts per expert in the top
    window, while other experts' candidates exist. Relative order is kept for
    items that fit the cap; overflow is deferred to the tail of the list.
    """
    counts: dict[tuple[str, int], int] = {}
    taken: list[int] = []
    deferred: list[int] = []
    for index, post_id in enumerate(merged_ids):
        expert = expert_by_post.get(post_id, "?")
        window = 0 if index < top_k else 1
        cap = DIVERSITY_CAP_TOP if window == 0 else DIVERSITY_CAP_REST
        if counts.get((expert, window), 0) < cap:
            counts[(expert, window)] = counts.get((expert, window), 0) + 1
            taken.append(post_id)
        else:
            deferred.append(post_id)
    return taken + deferred


def leg_stats(fts_ids: list[int], vector_ids: list[int]) -> dict[str, Any]:
    """Hybrid leg telemetry: a dead leg (overlap ~ 0) fails silently without it."""
    fts_set, vec_set = set(fts_ids), set(vector_ids)
    overlap = fts_set & vec_set
    union = fts_set | vec_set
    jaccard = (len(overlap) / len(union)) if union else 0.0
    return {
        "fts_ranked": len(fts_ids),
        "vector_ranked": len(vector_ids),
        "overlap": len(overlap),
        "jaccard": round(jaccard, 4),
    }


def _video_fields(media_metadata: Any) -> dict[str, Any]:
    """Expose deep-link fields for synthetic video segments.

    Video Hub posts carry `video_url` and `timestamp_seconds` in
    `media_metadata`; surfacing them lets Scout cite an exact moment instead of
    just a source_key.
    """
    if not media_metadata:
        return {}
    try:
        meta = json.loads(media_metadata) if isinstance(media_metadata, str) else media_metadata
    except (ValueError, TypeError):
        return {}
    if not isinstance(meta, dict) or meta.get("type") != "video_segment":
        return {}

    fields: dict[str, Any] = {}
    url = meta.get("video_url")
    timestamp = meta.get("timestamp_seconds")
    if url:
        fields["video_url"] = url
        if timestamp is not None:
            try:
                seconds = int(float(timestamp))
            except (ValueError, TypeError):
                seconds = None
            if seconds is not None:
                fields["video_timestamp_s"] = seconds
                separator = "&" if "?" in url else "?"
                fields["video_link"] = f"{url}{separator}t={seconds}s"
        if "video_link" not in fields:
            fields["video_link"] = url
    if meta.get("video_title"):
        fields["video_title"] = meta["video_title"]
    from src.utils.video_identity import youtube_id
    fields.update(
        video_id=youtube_id(url or ""),
        timestamp_kind=meta.get("timestamp_kind", "keyframe"),
        coverage="unknown" if not meta.get("scope") else "declared_scope",
        segment_start_s=meta.get("start_seconds"),
        segment_end_s=meta.get("end_seconds"),
        coverage_note="Keyframes are navigation points, not interval boundaries. Do not infer missing time ranges or continuous coverage from their spacing.",
    )
    if meta.get("context_bridge"):
        fields["editorial_context_bridge"] = meta["context_bridge"]
    for name in ("original_author", "original_author_id", "published_at", "duration_seconds", "scope", "scope_range_s", "segment_id"):
        if name in meta:
            fields[name] = meta[name]
    cells = meta.get("matrix_cells")
    if isinstance(cells, list):
        cleaned_cells = [str(cell).strip() for cell in cells if isinstance(cell, str) and cell.strip()]
        if cleaned_cells:
            fields["matrix_cells"] = cleaned_cells
    return fields


def _norm_filter(value: str) -> str:
    return re.sub(r"[\s_]+", " ", value.strip().lower())


def _video_matches_filters(
    post: dict[str, Any], *, author: str | None = None, cell: str | None = None
) -> bool:
    if author:
        needle = _norm_filter(author)
        haystacks = [
            post.get("original_author") or "",
            post.get("author_name") or "",
            post.get("original_author_id") or "",
        ]
        if not any(needle in _norm_filter(str(h)) for h in haystacks if h):
            return False
    if cell:
        needle = cell.strip().lower()
        cells = post.get("matrix_cells") or []
        if not any(needle in str(c).lower() for c in cells):
            return False
    return True


def _video_posts(
    conn: sqlite3.Connection,
    video_id: str | None = None,
    *,
    author: str | None = None,
    cell: str | None = None,
) -> list[dict]:
    """A small read-only catalog; no new index or database migration."""
    ids = [r[0] for r in conn.execute("SELECT post_id FROM posts WHERE expert_id='video_hub'")]
    posts = _fetch_posts(conn, ids).values()
    return sorted(
        (
            p for p in posts
            if p.get("video_id")
            and (not video_id or p["video_id"] == video_id)
            and _video_matches_filters(p, author=author, cell=cell)
        ),
        key=lambda p: (p.get("video_timestamp_s", 0), p["telegram_message_id"]),
    )


def _matching_video_post_ids(
    conn: sqlite3.Connection, *, author: str | None = None, cell: str | None = None
) -> set[int]:
    return {
        int(p["post_id"])
        for p in _video_posts(conn, author=author, cell=cell)
        if p.get("post_id") is not None
    }


def cmd_videos(args: argparse.Namespace) -> int:
    with _connect(_resolve_db_path(_load_backend(), args.db)) as conn:
        posts = _video_posts(
            conn,
            args.video_id,
            author=getattr(args, "author", None),
            cell=getattr(args, "cell", None),
        )
    videos: dict[str, dict] = {}
    for post in posts:
        record = videos.setdefault(post["video_id"], {
            "video_id": post["video_id"], "title": post.get("video_title"),
            "author": post.get("original_author") or post["author_name"],
            "published_at": post.get("published_at") or post["created_at"],
            "scope": post.get("scope"), "scope_range_s": post.get("scope_range_s"),
            "coverage": post.get("coverage", "unknown"), "timestamp_kind": post.get("timestamp_kind"),
            "segment_count": 0, "first_keyframe_s": post.get("video_timestamp_s"),
            "last_keyframe_s": post.get("video_timestamp_s"),
            "coverage_note": post.get("coverage_note"),
            "_cells": set(),
        })
        record["segment_count"] += 1
        record["last_keyframe_s"] = post.get("video_timestamp_s")
        for cell_id in post.get("matrix_cells") or []:
            record["_cells"].add(cell_id)
    for record in videos.values():
        cells = sorted(record.pop("_cells"))
        if cells:
            record["matrix_cells"] = cells
    offset = max(0, args.cursor or 0)
    ordered = sorted(videos.values(), key=lambda v: v["video_id"])
    selected = ordered[offset:offset + MAX_DIGEST_WINDOW]
    payload = {"status": "completed", "videos": selected, "total_videos": len(ordered),
               "next_cursor": offset + len(selected) if offset + len(selected) < len(ordered) else None,
               "note": "Keyframes are navigation points. They do not prove segment boundaries or continuous coverage."}
    print(json.dumps(payload, ensure_ascii=False, indent=1))
    return 0


def _fetch_posts(conn: sqlite3.Connection, post_ids: list[int]) -> dict[int, dict[str, Any]]:
    if not post_ids:
        return {}
    placeholders = ",".join("?" for _ in post_ids)
    rows = conn.execute(
        f"""
        SELECT post_id, expert_id, telegram_message_id, channel_username,
               created_at, author_name, message_text, media_metadata
        FROM posts WHERE post_id IN ({placeholders})
        """,
        post_ids,
    ).fetchall()
    result: dict[int, dict[str, Any]] = {}
    for (
        post_id,
        expert_id,
        telegram_message_id,
        channel_username,
        created_at,
        author_name,
        message_text,
        media_metadata,
    ) in rows:
        result[int(post_id)] = {
            "post_id": int(post_id),
            "source_key": f"{expert_id}:{telegram_message_id}",
            "expert_id": expert_id,
            "telegram_message_id": telegram_message_id,
            "channel_username": channel_username,
            "created_at": created_at,
            "author_name": author_name,
            "message_text": message_text or "",
            **_video_fields(media_metadata),
        }
    return result


def _excerpt(text: str, limit: int = MAX_SNIPPET_CHARS) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def cmd_experts(args: argparse.Namespace) -> int:
    backend_dir = _load_backend()
    from src.expert_groups import groups_for_expert

    db_path = _resolve_db_path(backend_dir, args.db)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT em.expert_id, em.display_name, em.channel_username,
                   COUNT(p.post_id)
            FROM expert_metadata em
            LEFT JOIN posts p ON p.expert_id = em.expert_id
            GROUP BY em.expert_id
            ORDER BY em.expert_id
            """
        ).fetchall()
    payload = [
        {
            "expert_id": expert_id,
            "display_name": display_name,
            "channel_username": channel_username,
            "posts_count": count,
            "groups": groups_for_expert(expert_id),
        }
        for expert_id, display_name, channel_username, count in rows
    ]
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for item in payload:
            groups = f" [{'/'.join(item['groups'])}]" if item["groups"] else ""
            print(
                f"{item['expert_id']:<18} {item['posts_count']:>5} posts  "
                f"{item['display_name']} (@{item['channel_username']}){groups}"
            )
    return 0


SEARCH_CARD_FIELDS = {
    "source_key", "author_name", "created_at", "found_by", "chars", "snippet",
    "video_id", "video_title", "video_timestamp_s", "published_at",
    "scope", "coverage", "timestamp_kind", "matrix_cells",
}


def _compact_search_cards(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {key: value for key, value in item.items() if key in SEARCH_CARD_FIELDS}
        for item in results
    ]


def _run_scoped_search(
    conn: sqlite3.Connection,
    *,
    query: str,
    expert_ids: list[str],
    cutoff: str | None,
    now: datetime,
    freshness: str,
    limit: int,
    offset: int,
    no_vector: bool,
    diversity: bool,
    rrf_k: int,
    precomputed_vector: bytes | None = None,
    embed_warning: str | None = None,
    allowed_post_ids: set[int] | None = None,
) -> dict[str, Any]:
    warnings: list[str] = []
    if not expert_ids:
        warnings.append("no_known_experts_selected")
        return {
            "status": "partial",
            "warnings": warnings,
            "retrieval_stats": leg_stats([], []),
            "candidate_pool_size": 0,
            "next_cursor": None,
            "results": [],
        }

    if allowed_post_ids is not None and not allowed_post_ids:
        return {
            "status": "completed",
            "warnings": warnings,
            "retrieval_stats": leg_stats([], []),
            "candidate_pool_size": 0,
            "next_cursor": None,
            "results": [],
        }

    if allowed_post_ids is None:
        fts_rows, fts_warning = _fts_search(conn, query, expert_ids, cutoff, FTS_CANDIDATES)
    else:
        fts_rows, fts_warning = _fts_search(
            conn, query, expert_ids, cutoff, FTS_CANDIDATES, allowed_post_ids=allowed_post_ids
        )
    if fts_warning:
        warnings.append(fts_warning)

    vector_rows: list[tuple[int, float, str | None]] = []
    if no_vector:
        warnings.append("vector_skipped_by_flag")
    elif embed_warning:
        warnings.append(embed_warning)
    else:
        if precomputed_vector is None and allowed_post_ids is None:
            vector_rows, vector_warning = _vector_search(conn, query, expert_ids, cutoff, VECTOR_TOP_K)
        else:
            vector_rows, vector_warning = _vector_search(
                conn,
                query,
                expert_ids,
                cutoff,
                VECTOR_TOP_K,
                precomputed_vector=precomputed_vector,
                allowed_post_ids=allowed_post_ids,
            )
        if vector_warning:
            warnings.append(vector_warning)

    fts_ids = _rank_fts(fts_rows, now, freshness)
    vector_ids = _rank_vector(vector_rows, now, freshness)[:VECTOR_TOP_K]
    pool = _candidate_pool(fts_ids, vector_ids, vector_rows, rrf_k)
    merged = pool[offset : offset + limit]
    posts = _fetch_posts(conn, pool if diversity else merged)

    fts_snippets = {post_id: snip for post_id, snip, _, _ in fts_rows}
    # Anti-monoculture: only meaningful when the scope spans several experts.
    if len(expert_ids) > 1 and diversity and merged:
        expert_by_post = {pid: p["expert_id"] for pid, p in posts.items()}
        pool = diversify(pool, expert_by_post)
        merged = pool[offset : offset + limit]
    found_by: dict[int, list[str]] = {}
    for post_id in fts_ids:
        found_by.setdefault(post_id, []).append("fts")
    for post_id, _, _ in vector_rows:
        found_by.setdefault(post_id, []).append("vector")

    results = []
    for post_id in merged:
        post = posts.get(post_id)
        if not post:
            continue
        snippet = fts_snippets.get(post_id) or _excerpt(post["message_text"])
        item: dict[str, Any] = {
            "source_key": post["source_key"],
            "expert_id": post["expert_id"],
            "created_at": post["created_at"],
            "channel_username": post["channel_username"],
            "found_by": found_by.get(post_id, []),
            "chars": len(post["message_text"]),
            "snippet": snippet,
        }
        for key in ("video_link", "video_url", "video_timestamp_s", "video_title"):
            if key in post:
                item[key] = post[key]
        item["author_name"] = post["author_name"]
        item.update({key: value for key, value in post.items() if key in {
            "video_id", "original_author", "timestamp_kind", "coverage", "scope", "scope_range_s",
            "segment_start_s", "segment_end_s", "published_at", "duration_seconds", "matrix_cells",
        }})
        results.append(item)

    degraded = any(w != "vector_skipped_by_flag" for w in warnings)
    return {
        "status": "partial" if degraded else "completed",
        "warnings": warnings,
        "retrieval_stats": leg_stats(fts_ids, vector_ids),
        "candidate_pool_size": len(pool),
        "next_cursor": offset + len(merged) if offset + len(merged) < len(pool) else None,
        "results": results,
    }


def _search_lessons_section(query: str, limit: int) -> tuple[dict[str, Any], str | None]:
    from owner_lessons import list_lessons, search as search_lessons

    try:
        hits = search_lessons(query, limit=limit, cursor=0)
        toc = list_lessons()
    except (FileNotFoundError, ValueError) as exc:
        return (
            {"status": "error", "error": "lesson_store_unavailable", "message": str(exc)},
            f"lesson_store_unavailable: {exc}",
        )
    return (
        {
            "status": "completed",
            "total_matches": hits["total"],
            "next_cursor": hits["next_cursor"],
            "results": hits["posts"],
            "toc_total": toc["total"],
            "toc_truncated": toc["toc_truncated"],
            "toc": toc["lessons"],
        },
        None,
    )


def cmd_lessons(args: argparse.Namespace) -> int:
    from owner_lessons import list_lessons

    try:
        result = list_lessons()
    except (FileNotFoundError, ValueError) as exc:
        result = {"status": "error", "error": "lesson_store_unavailable", "message": str(exc)}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if result["status"] != "completed":
            print(f"# error: {result.get('message')}")
            return 2
        print(f"# owner lessons: {result['total']}")
        for item in result["lessons"]:
            print(f"- {item['source_key']} [{item['created_at']}] ({item['project']} {item['lesson']}) {item['title']}")
    return 0 if result["status"] == "completed" else 2


def cmd_search(args: argparse.Namespace) -> int:
    if not args.query.strip():
        print("error: query must not be empty", file=sys.stderr)
        return 2
    backend_dir = _load_backend()
    from src import config

    db_path = _resolve_db_path(backend_dir, args.db)
    limit = max(1, min(args.limit, MAX_LIMIT))
    cutoff = _cutoff_iso(args.recent_days)
    offset = max(0, getattr(args, "cursor", 0))
    diversity = getattr(args, "diversity", False)
    scope = getattr(args, "scope", None)
    author_filter = getattr(args, "author", None)
    cell_filter = getattr(args, "cell", None)

    try:
        now = _parse_now(args.now)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if scope == "default":
        if author_filter or cell_filter:
            print("error: --author and --cell cannot be combined with --scope default; use --experts video_hub", file=sys.stderr)
            return 2
        with _connect(db_path) as conn:
            try:
                visual_ids, visual_unknown = _expert_ids(conn, None, "visual")
            except ValueError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            vh_ids, vh_unknown = _expert_ids(conn, "video_hub", None)
            precomputed_vector: bytes | None = None
            embed_warning: str | None = None
            if not args.no_vector and (visual_ids or vh_ids):
                precomputed_vector, embed_warning = _embed_query(args.query)
            visual_out = _run_scoped_search(
                conn,
                query=args.query,
                expert_ids=visual_ids,
                cutoff=cutoff,
                now=now,
                freshness=args.freshness,
                limit=limit,
                offset=offset,
                no_vector=args.no_vector,
                diversity=diversity,
                rrf_k=config.HYBRID_RRF_K,
                precomputed_vector=precomputed_vector,
                embed_warning=embed_warning,
            )
            vh_out = _run_scoped_search(
                conn,
                query=args.query,
                expert_ids=vh_ids,
                cutoff=cutoff,
                now=now,
                freshness=args.freshness,
                limit=limit,
                offset=offset,
                no_vector=args.no_vector,
                diversity=False,
                rrf_k=config.HYBRID_RRF_K,
                precomputed_vector=precomputed_vector,
                embed_warning=embed_warning,
            )
        lessons_out, lessons_warning = _search_lessons_section(args.query, limit=limit)
        warnings: list[str] = []
        if visual_unknown:
            warnings.append(f"unknown_visual_experts: {','.join(visual_unknown)}")
        if vh_unknown:
            warnings.append(f"unknown_video_hub: {','.join(vh_unknown)}")
        for w in [*visual_out["warnings"], *vh_out["warnings"]]:
            if w not in warnings:
                warnings.append(w)
        if lessons_warning:
            warnings.append(lessons_warning)
        degraded = any(w != "vector_skipped_by_flag" for w in warnings)
        if args.json:
            visual_out["results"] = _compact_search_cards(visual_out["results"])
            vh_out["results"] = _compact_search_cards(vh_out["results"])
            payload = {
                "status": "partial" if degraded else "completed",
                "scope": "default",
                "query": args.query,
                "warnings": warnings,
                "visual": visual_out,
                "video_hub": vh_out,
                "lessons": lessons_out,
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            if warnings:
                print(f"# warnings: {'; '.join(warnings)}")
            for label, section in (("visual", visual_out), ("video_hub", vh_out)):
                stats = section["retrieval_stats"]
                print(f"== {label} (candidates={section['candidate_pool_size']}, fts={stats['fts_ranked']}, vec={stats['vector_ranked']}) ==")
                for item in section["results"]:
                    print(f"- {item['source_key']} [{item['created_at']}] ({'+'.join(item['found_by'])}, {item['chars']} chars)\n  {item['snippet']}")
            print(f"== lessons (matches={lessons_out.get('total_matches', 0)}, toc={lessons_out.get('toc_total', 0)}) ==")
            for item in lessons_out.get("results", []):
                print(f"- {item['source_key']} [{item['created_at']}] ({item['project']}) {item['title']}")
        return 0

    if scope == "ai":
        if author_filter or cell_filter:
            print(
                "error: --author and --cell cannot be combined with --scope ai; "
                "use --experts video_hub",
                file=sys.stderr,
            )
            return 2
        with _connect(db_path) as conn:
            expert_ids, unknown_experts = _resolve_ai_scope(conn)
            precomputed_vector: bytes | None = None
            embed_warning: str | None = None
            if not args.no_vector and expert_ids:
                precomputed_vector, embed_warning = _embed_query(args.query)
            section = _run_scoped_search(
                conn,
                query=args.query,
                expert_ids=expert_ids,
                cutoff=cutoff,
                now=now,
                freshness=args.freshness,
                limit=limit,
                offset=offset,
                no_vector=args.no_vector,
                diversity=diversity,
                rrf_k=config.HYBRID_RRF_K,
                precomputed_vector=precomputed_vector,
                embed_warning=embed_warning,
            )
            data_as_of = _scope_data_as_of(conn, expert_ids)

        warnings = list(section["warnings"])
        if unknown_experts:
            warnings.insert(0, f"unknown_experts: {','.join(unknown_experts)}")
        results = section["results"]
        stats = section["retrieval_stats"]
        pool_size = section["candidate_pool_size"]
        next_cursor = section["next_cursor"]
        degraded = any(w != "vector_skipped_by_flag" for w in warnings)

        if args.json:
            print(
                json.dumps(
                    {
                        "status": "partial" if degraded else "completed",
                        "scope": "ai",
                        "query": args.query,
                        "expert_count": len(expert_ids),
                        "data_as_of": data_as_of,
                        "warnings": warnings,
                        "retrieval_stats": stats,
                        "candidate_pool_size": pool_size,
                        "next_cursor": next_cursor,
                        "results": _compact_search_cards(results),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            print(
                f"# scope=ai data_as_of={data_as_of} "
                f"expert_count={len(expert_ids)}"
            )
            if warnings:
                print(f"# warnings: {'; '.join(warnings)}")
            print(
                f"# legs: fts={stats['fts_ranked']} vec={stats['vector_ranked']} "
                f"overlap={stats['overlap']} jaccard={stats['jaccard']}"
            )
            print(
                f"# candidates={pool_size} offset={offset} "
                f"next_cursor={next_cursor}"
            )
            for item in results:
                print(
                    f"- {item['source_key']} [{item['created_at']}] "
                    f"({'+'.join(item['found_by'])}, {item['chars']} chars)\n"
                    f"  {item['snippet']}"
                )
        return 0

    with _connect(db_path) as conn:
        if (author_filter or cell_filter) and not args.experts and not args.group:
            args_experts = "video_hub"
        else:
            args_experts = args.experts
        try:
            expert_ids, unknown_experts = _expert_ids(conn, args_experts, args.group)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if (author_filter or cell_filter) and expert_ids != ["video_hub"]:
            print("error: --author and --cell require video_hub scope", file=sys.stderr)
            return 2
        allowed_post_ids: set[int] | None = None
        if author_filter or cell_filter:
            allowed_post_ids = _matching_video_post_ids(conn, author=author_filter, cell=cell_filter)
        section = _run_scoped_search(
            conn,
            query=args.query,
            expert_ids=expert_ids,
            cutoff=cutoff,
            now=now,
            freshness=args.freshness,
            limit=limit,
            offset=offset,
            no_vector=args.no_vector,
            diversity=diversity,
            rrf_k=config.HYBRID_RRF_K,
            allowed_post_ids=allowed_post_ids,
        )

    warnings = list(section["warnings"])
    if unknown_experts:
        warnings.insert(0, f"unknown_experts: {','.join(unknown_experts)}")
    results = section["results"]
    stats = section["retrieval_stats"]
    pool_size = section["candidate_pool_size"]
    next_cursor = section["next_cursor"]

    if args.json:
        degraded = any(w != "vector_skipped_by_flag" for w in warnings)
        # Search cards select what to read. Links and interval metadata belong
        # to show, which is still required before citing a primary source.
        print(json.dumps({"status": "partial" if degraded else "completed", "query": args.query, "warnings": warnings,
                          "retrieval_stats": stats, "candidate_pool_size": pool_size,
                          "next_cursor": next_cursor,
                          "results": _compact_search_cards(results)}, ensure_ascii=False, indent=2))
    else:
        if warnings:
            print(f"# warnings: {'; '.join(warnings)}")
        print(f"# legs: fts={stats['fts_ranked']} vec={stats['vector_ranked']} overlap={stats['overlap']} jaccard={stats['jaccard']}")
        print(f"# candidates={pool_size} offset={offset} next_cursor={next_cursor}")
        for item in results:
            print(
                f"- {item['source_key']} [{item['created_at']}] "
                f"({'+'.join(item['found_by'])}, {item['chars']} chars)\n"
                f"  {item['snippet']}"
            )
            if item.get("video_link"):
                print(f"  video: {item['video_link']}")
                print(f"  author={item['author_name']}; video_id={item.get('video_id')}; timestamp_kind=keyframe; coverage={item.get('coverage')}")
    return 0


def cmd_comment_search(args: argparse.Namespace) -> int:
    """BM25 search over the standalone comments_fts mirror.

    This command is deliberately fail-closed: without the FTS table it exits 2
    and never falls back to a LIKE scan. Comment snippets select what to read;
    `show <parent_key> --comment-ids <id>` is still required before citing.
    """
    query = (args.query or "").strip()
    if not query:
        print("error: query must not be empty", file=sys.stderr)
        return 2
    min_chars = getattr(args, "min_chars", 0)
    if min_chars < 0:
        print("error: --min-chars must be >= 0", file=sys.stderr)
        return 2
    cursor = max(0, getattr(args, "cursor", 0))
    limit = max(1, min(getattr(args, "limit", DEFAULT_LIMIT), MAX_LIMIT))

    backend_dir = _load_backend()
    db_path = _resolve_db_path(backend_dir, args.db)
    scope = getattr(args, "scope", None)
    cutoff = _cutoff_iso(getattr(args, "recent_days", None))

    with _connect(db_path) as conn:
        if not _comments_fts_available(conn):
            error = "comments_fts_unavailable"
            if args.json:
                print(
                    json.dumps(
                        {
                            "status": "error",
                            "error": error,
                            "query": query,
                            "message": (
                                "comments_fts is missing; apply migration "
                                "025_comments_fts.sql. No LIKE fallback is used."
                            ),
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print(f"error: {error}", file=sys.stderr)
            return 2

        unknown_experts: list[str] = []
        try:
            if scope == "default":
                expert_ids, unknown_experts = _expert_ids(conn, None, "visual")
            elif scope == "ai":
                expert_ids, unknown_experts = _resolve_ai_scope(conn)
            else:
                expert_ids, unknown_experts = _expert_ids(
                    conn, getattr(args, "experts", None), getattr(args, "group", None)
                )
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

        payload = _comment_search_payload(
            conn,
            query=query,
            expert_ids=expert_ids,
            unknown_experts=unknown_experts,
            scope=scope,
            min_chars=min_chars,
            author_only=getattr(args, "author_only", False),
            cutoff=cutoff,
            cursor=cursor,
            limit=limit,
        )

    if args.json:
        print(_fit_comment_search_json_budget(payload, cursor))
    else:
        warnings = payload["warnings"]
        if warnings:
            print(f"# warnings: {'; '.join(warnings)}")
        scope_label = scope or ",".join(expert_ids)
        print(
            f"# comment_search scope={scope_label} query={query!r} "
            f"candidates={payload['candidate_pool_size']} "
            f"next_cursor={payload['next_cursor']}"
        )
        for item in payload["results"]:
            print(
                f"- {item['comment_key']} [{item['created_at']}] "
                f"({item['evidence_role']}) {item['author']}: {item['snippet']}\n"
                f"  post {item['source_key']} [{item['post_created_at']}]: "
                f"{item['post_excerpt']}"
            )
    return 0


def _comment_search_payload(
    conn: sqlite3.Connection,
    *,
    query: str,
    expert_ids: list[str],
    unknown_experts: list[str],
    scope: str | None,
    min_chars: int,
    author_only: bool,
    cutoff: str | None,
    cursor: int,
    limit: int,
) -> dict[str, Any]:
    from src.services.fts5_retrieval_service import sanitize_fts5_query

    match_query = sanitize_fts5_query(_expand_fts_query(query))
    warnings: list[str] = []
    if unknown_experts:
        warnings.append(f"unknown_experts: {','.join(unknown_experts)}")
    base: dict[str, Any] = {
        "status": "partial" if warnings else "completed",
        "query": query,
        "warnings": warnings,
        "candidate_pool_size": 0,
        "next_cursor": None,
        "results": [],
    }
    if scope:
        base["scope"] = scope
    if not expert_ids:
        base["warnings"] = [*warnings, "no_known_experts_selected"]
        base["status"] = "partial"
        return base
    if not match_query:
        base["warnings"] = [*warnings, "fts_query_empty_after_sanitize"]
        return base

    placeholders = ",".join("?" for _ in expert_ids)
    where = [
        "comments_fts MATCH ?",
        f"f.expert_id IN ({placeholders})",
        "LENGTH(COALESCE(c.comment_text, '')) >= ?",
    ]
    params: list[Any] = [match_query, *expert_ids, min_chars]
    if cutoff:
        where.append("c.created_at >= ?")
        params.append(cutoff)
    if author_only:
        clause, author_params = _author_only_sql(expert_ids)
        where.append(clause)
        params.extend(author_params)
    where_sql = "\n          AND ".join(where)
    joins = """
        FROM comments_fts f
        JOIN comments c ON c.comment_id = f.rowid
        JOIN posts p ON p.post_id = c.post_id
    """

    try:
        total = int(
            conn.execute(
                f"SELECT COUNT(*) {joins} WHERE {where_sql}", params
            ).fetchone()[0]
        )
        rows = conn.execute(
            f"""
            SELECT c.comment_id,
                   c.comment_text,
                   c.author_name,
                   c.author_id,
                   c.created_at AS comment_created_at,
                   p.expert_id,
                   p.telegram_message_id,
                   p.author_name AS post_author_name,
                   p.author_id AS post_author_id,
                   p.channel_id,
                   p.created_at AS post_created_at,
                   p.message_text,
                   snippet(comments_fts, 0, '<<', '>>', ' … ', 32) AS snip
            {joins}
            WHERE {where_sql}
            ORDER BY f.rank ASC, c.comment_id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, cursor],
        ).fetchall()
    except sqlite3.OperationalError as exc:
        base["status"] = "partial"
        base["warnings"] = [*warnings, f"comments_fts_error: {exc}"]
        return base

    results: list[dict[str, Any]] = []
    for (
        comment_id,
        comment_text,
        comment_author_name,
        comment_author_id,
        comment_created_at,
        post_expert_id,
        telegram_message_id,
        post_author_name,
        post_author_id,
        channel_id,
        post_created_at,
        post_message_text,
        snip,
    ) in rows:
        is_author = is_author_comment(
            post_expert_id, comment_author_id, post_author_id, channel_id
        )
        source_key = f"{post_expert_id}:{telegram_message_id}"
        comment_key = f"{source_key}#c{int(comment_id)}"
        snippet = snip or _excerpt(comment_text or "", MAX_SNIPPET_CHARS)
        results.append(
            {
                "comment_id": int(comment_id),
                "source_key": source_key,
                "comment_key": comment_key,
                "expert_id": post_expert_id,
                "created_at": comment_created_at,
                "post_created_at": post_created_at,
                "author": _display_comment_author(
                    comment_author_name, post_author_name, is_author
                ),
                "is_author": bool(is_author),
                "evidence_role": "author" if is_author else "community",
                "snippet": _excerpt(snippet, MAX_SNIPPET_CHARS),
                "post_excerpt": _excerpt(str(post_message_text or ""), 200),
            }
        )
    next_cursor = cursor + len(results) if cursor + len(results) < total else None
    base.update(
        {
            "candidate_pool_size": total,
            "next_cursor": next_cursor,
            "results": results,
        }
    )
    return base


def _fit_comment_search_json_budget(
    payload: dict[str, Any], cursor: int, max_bytes: int = MAX_TOOL_JSON_BYTES
) -> str:
    """Serialize comment_search JSON within OpenCode's tool-output byte cap."""
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    results = payload.get("results") or []
    while len(results) > 1 and len(encoded.encode("utf-8")) > max_bytes:
        results.pop()
        payload["next_cursor"] = cursor + len(results)
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return encoded


def _fit_show_json_budget(
    payload: list[dict[str, Any]],
    requested_comment_ids: set[int],
    max_bytes: int = MAX_TOOL_JSON_BYTES,
) -> str:
    """Serialize show JSON within OpenCode's tool-output byte cap.

    Never drops posts or explicitly requested comment_ids, and never emits
    truncated JSON: trims excess community comments first (updating counters
    honestly), then excess author comments, then shrinks the longest post
    content while updating next_content_offset so the agent can continue.
    """
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    while len(encoded.encode("utf-8")) > max_bytes:
        trimmed = False
        for role, warning in (
            ("community", "community_comments_budget_trimmed"),
            ("author", "author_comments_budget_trimmed"),
        ):
            best_item = None
            best_idx = -1
            best_count = 0
            for item in payload:
                if "error" in item:
                    continue
                comments = item.get("comments") or []
                removable = [
                    idx
                    for idx, c in enumerate(comments)
                    if c.get("evidence_role") == role
                    and c.get("comment_id") not in requested_comment_ids
                ]
                if len(removable) > best_count:
                    best_count = len(removable)
                    best_item = item
                    best_idx = removable[-1]
            if best_item is not None and best_idx >= 0:
                best_item["comments"].pop(best_idx)
                if role == "community" and "community_returned" in best_item:
                    best_item["community_returned"] = max(
                        0, best_item["community_returned"] - 1
                    )
                    best_item["community_omitted"] = max(
                        0, best_item.get("community_total", 0) - best_item["community_returned"]
                    )
                warnings = best_item.setdefault("warnings", [])
                if warning not in warnings:
                    warnings.append(warning)
                trimmed = True
                break
        if not trimmed:
            candidates = [
                item
                for item in payload
                if "error" not in item and len(item.get("content") or "") > 500
            ]
            if not candidates:
                break
            longest = max(candidates, key=lambda item: len(item["content"]))
            longest["content"] = longest["content"][:-500]
            end = longest.get("content_offset", 0) + len(longest["content"])
            longest["content_end"] = end
            longest["truncated"] = end < longest.get("content_chars", end)
            longest["next_content_offset"] = end if longest["truncated"] else None
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return encoded


def _matrix_path(backend_dir: Path) -> Path:
    """Resolve the Knowledge Matrix path from the backend directory."""
    return (
        backend_dir.parent
        / "output"
        / "expert_admission"
        / "knowledge_matrix"
        / "knowledge_matrix.json"
    )


def _matrix_corpus_data_as_of(
    backend_dir: Path, expert_ids: list[str], raw_db: str | None = None
) -> str | None:
    """Newest post timestamp across the scoped experts; None if unavailable."""
    if not expert_ids:
        return None
    try:
        db_path = _resolve_db_path(backend_dir, raw_db)
        with _connect(db_path) as conn:
            return _scope_data_as_of(conn, expert_ids)
    except (sqlite3.Error, OSError, RuntimeError):
        return None


def _load_matrix(backend_dir: Path) -> dict[str, Any] | None:
    """Load the matrix without resolving passports; None means unavailable."""
    try:
        payload = json.loads(_matrix_path(backend_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("cells"), list):
        return None
    return payload


def _matrix_cell_experts(
    cell: dict[str, Any], ai_ids: set[str]
) -> tuple[list[str], list[str]]:
    """Return (primary, supporting) experts inside the AI scope for one cell."""
    primary: list[str] = []
    supporting: list[str] = []
    contributors = cell.get("contributors")
    if not isinstance(contributors, list):
        return primary, supporting
    for contributor in contributors:
        if not isinstance(contributor, dict):
            continue
        expert_id = contributor.get("expert_id")
        if not isinstance(expert_id, str) or expert_id not in ai_ids:
            continue
        target = primary if contributor.get("source_role") == "primary" else supporting
        if expert_id not in target:
            target.append(expert_id)
    if primary:
        supporting = [expert_id for expert_id in supporting if expert_id not in primary]
    return primary, supporting


def _matrix_scoped_cells(
    matrix: dict[str, Any], ai_ids: set[str]
) -> list[tuple[dict[str, Any], list[str], list[str]]]:
    scoped: list[tuple[dict[str, Any], list[str], list[str]]] = []
    for cell in matrix.get("cells", []):
        if not isinstance(cell, dict):
            continue
        primary, supporting = _matrix_cell_experts(cell, ai_ids)
        if primary or supporting:
            scoped.append((cell, primary, supporting))
    return scoped


def _matrix_as_of(created_at: Any) -> str | None:
    """Extract YYYY-MM-DD snapshot date from matrix `created_at`."""
    if not isinstance(created_at, str) or not created_at.strip():
        return None
    text = created_at.strip()
    return text[:10] if len(text) >= 10 else text


def _matrix_navigation_payload(
    matrix: dict[str, Any],
    *,
    scope: str,
    ai_ids: set[str],
    data_as_of: str | None,
) -> dict[str, Any]:
    domains: dict[str, dict[str, list[str]]] = {}
    scoped = _matrix_scoped_cells(matrix, ai_ids)
    for cell, primary, supporting in scoped:
        domain_id = str(cell.get("domain_id") or "unknown")
        entry = domains.setdefault(
            domain_id, {"subdomains": [], "primary": [], "supporting": []}
        )
        subdomain_id = cell.get("subdomain_id")
        if (
            isinstance(subdomain_id, str)
            and subdomain_id
            and subdomain_id not in entry["subdomains"]
        ):
            entry["subdomains"].append(subdomain_id)
        for expert_id in primary:
            if expert_id not in entry["primary"]:
                entry["primary"].append(expert_id)
        for expert_id in supporting:
            if expert_id not in entry["supporting"]:
                entry["supporting"].append(expert_id)

    domain_payload = []
    for domain_id in sorted(domains):
        entry = domains[domain_id]
        domain_payload.append(
            {
                "domain_id": domain_id,
                "subdomains": entry["subdomains"],
                "primary_experts": entry["primary"],
                "supporting_experts": [
                    expert_id
                    for expert_id in entry["supporting"]
                    if expert_id not in entry["primary"]
                ],
            }
        )
    created_at = matrix.get("created_at")
    return {
        "status": "completed",
        "scope": scope,
        "purpose": "navigation_only_not_evidence",
        "matrix_as_of": _matrix_as_of(created_at),
        "matrix_created_at": created_at,
        "corpus_data_as_of": data_as_of,
        "cell_count": len(scoped),
        "domains": domain_payload,
        "usage_note": MATRIX_USAGE_NOTE,
    }


def _matrix_domain_payload(
    matrix: dict[str, Any],
    *,
    scope: str,
    ai_ids: set[str],
    data_as_of: str | None,
    domain_id: str,
) -> dict[str, Any]:
    scoped = _matrix_scoped_cells(matrix, ai_ids)
    known_domains = {
        str(cell.get("domain_id") or "unknown")
        for cell, _, _ in scoped
    }
    cells = []
    for cell, primary, supporting in scoped:
        if str(cell.get("domain_id") or "unknown") != domain_id:
            continue
        intents = cell.get("query_intent_ids")
        cells.append(
            {
                "matrix_cell_id": cell.get("matrix_cell_id"),
                "subdomain_id": cell.get("subdomain_id"),
                "subdomain_name": cell.get("subdomain_name"),
                "query_intent_ids": intents if isinstance(intents, list) else [],
                "primary_experts": primary,
                "supporting_experts": supporting,
            }
        )
    created_at = matrix.get("created_at")
    payload: dict[str, Any] = {
        "status": "completed",
        "scope": scope,
        "purpose": "navigation_only_not_evidence",
        "matrix_as_of": _matrix_as_of(created_at),
        "matrix_created_at": created_at,
        "corpus_data_as_of": data_as_of,
        "domain": domain_id,
        "cell_count": len(cells),
        "cells": cells,
        "usage_note": MATRIX_USAGE_NOTE,
    }
    if not cells and domain_id not in known_domains:
        payload["warnings"] = [f"unknown_domain: {domain_id}"]
    return payload


def _matrix_unavailable_payload(
    *, scope: str, data_as_of: str | None, domain_id: str | None
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "status": "partial",
        "scope": scope,
        "purpose": "navigation_only_not_evidence",
        "matrix_as_of": None,
        "matrix_created_at": None,
        "corpus_data_as_of": data_as_of,
    }
    if domain_id is None:
        payload["cell_count"] = 0
        payload["domains"] = []
    else:
        payload["domain"] = domain_id
        payload["cell_count"] = 0
        payload["cells"] = []
    payload["warnings"] = ["matrix_unavailable"]
    payload["usage_note"] = MATRIX_USAGE_NOTE
    return payload


def _print_matrix_map(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        # Compact JSON keeps the navigation payload well under the 6 KiB cap
        # even when every domain is listed.
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if "domains" in payload and len(encoded.encode("utf-8")) > MATRIX_NAVIGATION_MAX_BYTES:
            # Honest degradation if the matrix ever grows past the navigation
            # budget: emit the envelope and a warning instead of oversized JSON.
            payload = {
                "status": "partial",
                "scope": payload.get("scope"),
                "purpose": payload.get("purpose"),
                "matrix_as_of": payload.get("matrix_as_of"),
                "matrix_created_at": payload.get("matrix_created_at"),
                "corpus_data_as_of": payload.get("corpus_data_as_of"),
                "cell_count": payload.get("cell_count"),
                "domains": [],
                "warnings": ["navigation_payload_too_large"],
                "usage_note": payload.get("usage_note"),
            }
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        print(encoded)
        return
    if payload.get("status") == "partial":
        print(
            f"# matrix_map {payload['status']} "
            f"warnings={', '.join(payload.get('warnings', []))}"
        )
        print(f"# {MATRIX_USAGE_NOTE}")
        return
    print(
        f"# matrix_map scope={payload['scope']} "
        f"cells={payload['cell_count']} "
        f"matrix_as_of={payload.get('matrix_as_of')} "
        f"created_at={payload['matrix_created_at']} "
        f"corpus_data_as_of={payload['corpus_data_as_of']}"
    )
    print(f"# {payload['usage_note']}")
    if "domains" in payload:
        for domain in payload["domains"]:
            primary = ",".join(domain["primary_experts"]) or "-"
            supporting = ",".join(domain["supporting_experts"]) or "-"
            subdomains = ",".join(domain["subdomains"]) or "-"
            print(
                f"- {domain['domain_id']} "
                f"[subdomains={subdomains}] "
                f"primary={primary} supporting={supporting}"
            )
        return
    for cell in payload["cells"]:
        intents = ",".join(cell["query_intent_ids"]) or "-"
        primary = ",".join(cell["primary_experts"]) or "-"
        supporting = ",".join(cell["supporting_experts"]) or "-"
        print(
            f"- {cell['matrix_cell_id']} "
            f"[{cell['subdomain_id']}] {cell['subdomain_name'] or ''}"
        )
        print(
            f"  intents={intents} primary={primary} supporting={supporting}"
        )
    if payload.get("warnings"):
        print(f"# warnings: {'; '.join(payload['warnings'])}")


def cmd_matrix_map(args: argparse.Namespace) -> int:
    backend_dir = _resolve_backend_dir()
    scope = getattr(args, "scope", None) or "ai"
    domain_id = getattr(args, "domain", None)
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    try:
        from src.expert_groups import resolve_expert_scope
    except ImportError as exc:  # pragma: no cover - broken checkout
        print(f"error: {exc}", file=sys.stderr)
        return 2
    try:
        ai_experts = resolve_expert_scope(scope)
    except KeyError:
        print(f"error: unknown scope: {scope}", file=sys.stderr)
        return 2
    ai_ids = set(ai_experts)
    data_as_of = _matrix_corpus_data_as_of(
        backend_dir, sorted(ai_ids), getattr(args, "db", None)
    )
    matrix = _load_matrix(backend_dir)
    if matrix is None:
        payload = _matrix_unavailable_payload(
            scope=scope, data_as_of=data_as_of, domain_id=domain_id
        )
    elif domain_id is None:
        payload = _matrix_navigation_payload(
            matrix, scope=scope, ai_ids=ai_ids, data_as_of=data_as_of
        )
    else:
        payload = _matrix_domain_payload(
            matrix,
            scope=scope,
            ai_ids=ai_ids,
            data_as_of=data_as_of,
            domain_id=domain_id,
        )
    _print_matrix_map(payload, as_json=bool(getattr(args, "json", False)))
    return 0


def _parse_source_key(raw: str) -> tuple[str, int]:
    expert_id, _, message_id = raw.partition(":")
    if not expert_id or not message_id.isdigit():
        raise ValueError(f"invalid source_key: {raw!r} (expected expert:message_id)")
    return expert_id, int(message_id)


def _parse_requested_comment_ids(raw: str | None) -> list[int]:
    """Parse `--comment-ids a,b,c` into a deduplicated list of positive ints."""
    if raw is None or str(raw).strip() == "":
        return []
    tokens = [token.strip() for token in str(raw).split(",")]
    if any(not token for token in tokens):
        raise ValueError(
            "--comment-ids must be a comma-separated list of positive integers"
        )
    requested: list[int] = []
    for token in tokens:
        if not token.isdigit() or int(token) <= 0:
            raise ValueError(
                f"invalid --comment-ids value: {token!r} (positive integer required)"
            )
        comment_id = int(token)
        if comment_id not in requested:
            requested.append(comment_id)
    if len(requested) > MAX_REQUESTED_COMMENT_IDS:
        raise ValueError(
            f"--comment-ids accepts at most {MAX_REQUESTED_COMMENT_IDS} ids per call "
            f"(got {len(requested)})"
        )
    return requested


def _collect_show_payload(
    conn: sqlite3.Connection,
    raw_keys: list[str],
    comments_limit: int,
    expand: int = 0,
    min_comment_chars: int = 0,
    comment_ids: list[int] | tuple[int, ...] = (),
) -> list[dict[str, Any]]:
    requested_comment_ids = list(dict.fromkeys(comment_ids or ()))
    payload: list[dict[str, Any]] = []
    for raw_key in raw_keys:
        try:
            expert_id, message_id = _parse_source_key(raw_key)
        except ValueError as exc:
            payload.append({"source_key": raw_key, "error": str(exc)})
            continue
        row = conn.execute(
            """
            SELECT post_id, expert_id, telegram_message_id, channel_username,
                   channel_id, created_at, author_name, author_id, message_text,
                   reply_count, view_count, media_metadata
            FROM posts WHERE expert_id = ? AND telegram_message_id = ?
            """,
            (expert_id, message_id),
        ).fetchone()
        if row is None:
            payload.append({"source_key": raw_key, "error": "not_found"})
            continue
        (
            post_id,
            _expert_id,
            _message_id,
            channel_username,
            channel_id,
            created_at,
            author_name,
            author_id,
            message_text,
            reply_count,
            view_count,
            media_metadata,
        ) = row
        # Posts store "channelXXX", comments store "XXX"; verified personal
        # accounts and allowlisted anonymous-admin solo channels are explicit,
        # evidence-backed additions in `backend/src/expert_comment_authors.py`.
        author_ids = author_ids_for_post(expert_id, author_id, channel_id)
        anon_admin_author = allows_anonymous_admin_author(expert_id)
        comment_columns = "comment_id, comment_text, author_name, author_id, created_at"
        # Author replies are fetched outside the chronological window so they
        # are not crowded out on high-traffic posts. Short author replies are
        # never hidden by the minimum-length filter.
        author_comments: list[tuple[Any, ...]] = []
        author_predicates: list[str] = []
        author_params: list[Any] = []
        if author_ids:
            placeholders = ",".join("?" for _ in author_ids)
            author_predicates.append(f"{_COMMENT_AUTHOR_ID_SQL} IN ({placeholders})")
            author_params.extend(author_ids)
        if anon_admin_author:
            author_predicates.append("COALESCE(TRIM(author_id), '') = ''")
        if author_predicates and comments_limit > 0:
            author_where = " OR ".join(author_predicates)
            author_comments = conn.execute(
                f"""
                SELECT {comment_columns}
                FROM comments
                WHERE post_id = ? AND ({author_where})
                ORDER BY created_at, comment_id
                LIMIT ?
                """,
                (post_id, *author_params, comments_limit),
            ).fetchall()
        if author_ids and anon_admin_author:
            placeholders = ",".join("?" for _ in author_ids)
            community_where = (
                "AND COALESCE(TRIM(author_id), '') <> '' "
                f"AND {_COMMENT_AUTHOR_ID_SQL} NOT IN ({placeholders})"
            )
            community_params: list[Any] = list(author_ids)
        elif author_ids:
            placeholders = ",".join("?" for _ in author_ids)
            community_where = (
                "AND (COALESCE(TRIM(author_id), '') = '' OR "
                f"{_COMMENT_AUTHOR_ID_SQL} NOT IN ({placeholders}))"
            )
            community_params = list(author_ids)
        elif anon_admin_author:
            community_where = "AND COALESCE(TRIM(author_id), '') <> ''"
            community_params = []
        else:
            community_where = ""
            community_params = []
        community_total = conn.execute(
            f"SELECT COUNT(*) FROM comments WHERE post_id = ? {community_where}",
            (post_id, *community_params),
        ).fetchone()[0]
        community_comments: list[tuple[Any, ...]] = []
        if comments_limit > 0:
            community_comments = conn.execute(
                f"""
                SELECT {comment_columns}
                FROM comments
                WHERE post_id = ? {community_where}
                  AND LENGTH(COALESCE(comment_text, '')) >= ?
                ORDER BY created_at, comment_id
                LIMIT ?
                """,
                (post_id, *community_params, min_comment_chars, comments_limit),
            ).fetchall()
        # Explicitly requested ids are always loaded for THIS parent post only,
        # regardless of the standard window or the community length filter.
        requested_comments: list[tuple[Any, ...]] = []
        if requested_comment_ids:
            placeholders = ",".join("?" for _ in requested_comment_ids)
            requested_comments = conn.execute(
                f"""
                SELECT {comment_columns}
                FROM comments
                WHERE post_id = ? AND comment_id IN ({placeholders})
                ORDER BY created_at, comment_id
                """,
                (post_id, *requested_comment_ids),
            ).fetchall()
        comments_by_id: dict[int, dict[str, Any]] = {}
        for comment_id, text, name, comment_author_id, created in [
            *author_comments,
            *community_comments,
            *requested_comments,
        ]:
            if comment_id in comments_by_id:
                continue
            is_author = is_author_comment(
                expert_id, comment_author_id, author_id, channel_id
            )
            comments_by_id[comment_id] = {
                "comment_id": comment_id,
                "text": text or "",
                "author": _display_comment_author(name, author_name, is_author),
                "created_at": created or "",
                "is_author": is_author,
                "evidence_role": "author" if is_author else "community",
            }
        comments = sorted(
            comments_by_id.values(),
            key=lambda comment: (comment["created_at"], comment["comment_id"]),
        )
        community_returned = sum(
            1 for comment in comments if comment["evidence_role"] == "community"
        )
        found_requested_ids = {row[0] for row in requested_comments}
        missing_comment_ids = sorted(
            set(requested_comment_ids) - found_requested_ids
        )
        linked = conn.execute(
            """
            SELECT p.expert_id, p.telegram_message_id, p.created_at,
                   substr(p.message_text, 1, 160)
            FROM links l JOIN posts p ON p.post_id = l.target_post_id
            WHERE l.source_post_id = ?
            LIMIT 10
            """,
            (post_id,),
        ).fetchall()
        neighbors: list[dict[str, Any]] = []
        if expand > 0 and not _video_fields(media_metadata):
            n = min(expand, MAX_EXPAND_NEIGHBORS)
            for side_sql, side_params in (
                (
                    "SELECT expert_id, telegram_message_id, created_at, "
                    "substr(message_text, 1, 200) FROM posts WHERE expert_id = ? AND "
                    "(created_at < ? OR (created_at = ? AND post_id < ?)) "
                    "ORDER BY created_at DESC, post_id DESC LIMIT ?",
                    (expert_id, created_at, created_at, post_id, n),
                ),
                (
                    "SELECT expert_id, telegram_message_id, created_at, "
                    "substr(message_text, 1, 200) FROM posts WHERE expert_id = ? AND "
                    "(created_at > ? OR (created_at = ? AND post_id > ?)) "
                    "ORDER BY created_at ASC, post_id ASC LIMIT ?",
                    (expert_id, created_at, created_at, post_id, n),
                ),
            ):
                neighbors.extend(
                    {
                        "source_key": f"{n_expert}:{n_mid}",
                        "created_at": n_created,
                        "excerpt": n_excerpt,
                    }
                    for n_expert, n_mid, n_created, n_excerpt in conn.execute(
                        side_sql, side_params
                    ).fetchall()
                )
        elif expand > 0:
            video_id = _video_fields(media_metadata).get("video_id")
            video_posts = _video_posts(conn, video_id) if video_id else []
            position = next((i for i, p in enumerate(video_posts) if p["source_key"] == raw_key), None)
            if position is not None:
                n = min(expand, MAX_EXPAND_NEIGHBORS)
                neighbors = [{"source_key": p["source_key"], "created_at": p["created_at"],
                              "excerpt": p["message_text"][:200], "video_id": video_id,
                              "video_timestamp_s": p.get("video_timestamp_s")}
                             for p in video_posts[max(0, position-n):position+n+1] if p["source_key"] != raw_key]
        source_text = message_text or ""
        segment_title = None
        if expert_id == "video_hub" and "\nCONTENT:\n" in source_text:
            header, _, source_text = source_text.partition("\nCONTENT:\n")
            segment_title = header.partition("\n")[0].removeprefix("TITLE: ")
        item = {
            "source_key": f"{expert_id}:{message_id}",
            "channel_username": channel_username,
            "created_at": created_at,
            "author_name": author_name,
            "reply_count": reply_count,
            "view_count": view_count,
            "content": source_text,
            "segment_title": segment_title,
            "content_kind": "transcript_and_screen_notes" if expert_id == "video_hub" else "expert_post",
            "editorial_note": "TITLE and SUMMARY are editorial aids, not quotations from the expert." if expert_id == "video_hub" else None,
            **_video_fields(media_metadata),
            "comments": comments,
            "community_total": community_total,
            "community_returned": community_returned,
            "community_omitted": max(0, community_total - community_returned),
            "neighbors": neighbors,
            "linked_context": [
                {
                    "source_key": f"{expert}:{mid}",
                    "created_at": created,
                    "excerpt": excerpt,
                }
                for expert, mid, created, excerpt in linked
            ],
        }
        if missing_comment_ids:
            item["missing_comment_ids"] = missing_comment_ids
            item["warnings"] = [
                "missing_comment_ids: "
                + ", ".join(str(comment_id) for comment_id in missing_comment_ids)
            ]
            item["status"] = "partial"
        payload.append(item)
    return payload


def cmd_digest(args: argparse.Namespace) -> int:
    """Windowed exhaustive read of a scoped collection (no retrieval).

    Long-context over a scope (one expert, a group, video_hub) beats chunk
    retrieval when the corpus slice fits the model's context. The agent pages
    through windows; each call is char-capped so one page cannot flood context.
    """
    backend_dir = _load_backend()
    db_path = _resolve_db_path(backend_dir, args.db)
    window = max(1, min(args.window, MAX_DIGEST_WINDOW))
    page = max(0, args.page)
    cutoff = _cutoff_iso(args.recent_days)

    with _connect(db_path) as conn:
        try:
            expert_ids, unknown_experts = _expert_ids(conn, args.experts, args.group)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        if not expert_ids:
            print("error: empty scope (use --experts or --group)", file=sys.stderr)
            return 2
        placeholders = ",".join("?" for _ in expert_ids)
        sql = (
            "SELECT post_id, expert_id, telegram_message_id, created_at, message_text, author_name, media_metadata "
            f"FROM posts WHERE expert_id IN ({placeholders})"
        )
        params: list[Any] = list(expert_ids)
        if cutoff:
            sql += " AND created_at >= ?"
            params.append(cutoff)
        offset = getattr(args, "cursor", None)
        offset = page * window if offset is None else max(0, offset)
        video_id = getattr(args, "video_id", None)
        author_filter = getattr(args, "author", None)
        cell_filter = getattr(args, "cell", None)
        if video_id or author_filter or cell_filter:
            if expert_ids != ["video_hub"]:
                print("error: video_id/author/cell require experts=video_hub", file=sys.stderr)
                return 2
            videos = _video_posts(conn, video_id, author=author_filter, cell=cell_filter)
            if cutoff:
                videos = [p for p in videos if p["created_at"] >= cutoff]
            rows = [(p["telegram_message_id"], p["expert_id"], p["telegram_message_id"],
                     p["created_at"], p["message_text"], p["author_name"],
                     json.dumps({"type": "video_segment", "video_url": p.get("video_url"),
                                 "video_title": p.get("video_title"), "timestamp_seconds": p.get("video_timestamp_s"),
                                 **{k: p[k] for k in ("scope", "scope_range_s", "published_at", "duration_seconds", "original_author", "timestamp_kind", "matrix_cells") if k in p}}))
                    for p in videos[offset:offset+window+1]]
        else:
            sql += " ORDER BY created_at DESC, post_id DESC LIMIT ? OFFSET ?"
            params.extend([window + 1, offset])
            rows = conn.execute(sql, params).fetchall()

    has_more = len(rows) > window
    rows = rows[:window]
    posts = []
    for post_id, expert_id, telegram_message_id, created_at, message_text, author_name, media_metadata in rows:
        text = (message_text or "").strip().replace("\n", " ")
        if len(text) > MAX_DIGEST_TEXT:
            text = text[: MAX_DIGEST_TEXT - 1] + "…"
        entry = {
            "source_key": f"{expert_id}:{telegram_message_id}",
            "created_at": created_at,
            "text": text,
            "author_name": (author_name or "")[:100],
            "preview_only": True,
            "content_chars": len(message_text or ""),
        }
        fields = _video_fields(media_metadata)
        for key in ("video_id", "video_timestamp_s", "timestamp_kind", "coverage", "matrix_cells"):
            if key in fields:
                entry[key] = fields[key]
        if fields.get("video_title"):
            entry["video_title"] = fields["video_title"][:100]
        posts.append(entry)

    payload = {
        "scope": expert_ids,
        "page": page,
        "window": window,
        "has_more": has_more,
        "next_cursor": offset + len(posts) if has_more else None,
        "status": "partial" if unknown_experts else "completed",
        "preview_only": True,
        "video_id": getattr(args, "video_id", None),
        "unknown_experts": unknown_experts,
        "posts": posts,
    }
    # Shrink previews rather than dropping rows: legacy page numbers must
    # remain safe as well as the next_cursor protocol.
    while len(json.dumps(payload, ensure_ascii=False)) > MAX_DIGEST_CHARS and any(p["text"] for p in posts):
        for post in posts:
            post["text"] = post["text"][:max(0, len(post["text"]) - 20)]
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print(f"# digest scope={','.join(expert_ids)} page={page} posts={len(posts)} has_more={has_more} next_cursor={payload['next_cursor']} preview_only=true")
        for post in posts:
            print(f"- {post['source_key']} [{post['created_at']}] author={post['author_name']} video_id={post.get('video_id')} keyframe={post.get('video_timestamp_s')} {post['text']}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    try:
        requested_comment_ids = _parse_requested_comment_ids(
            getattr(args, "comment_ids", None)
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    min_comment_chars = getattr(args, "min_comment_chars", 0)
    if min_comment_chars < 0:
        print("error: --min-comment-chars must be >= 0", file=sys.stderr)
        return 2
    comments_limit = max(0, min(args.comments_limit, MAX_COMMENTS_LIMIT))
    if len(args.source_keys) > MAX_SHOW_KEYS:
        print(f"error: show accepts at most {MAX_SHOW_KEYS} keys; split into batches", file=sys.stderr)
        return 2

    lesson_keys = [key for key in args.source_keys if key.startswith("lesson:")]
    expert_keys = [key for key in args.source_keys if not key.startswith("lesson:")]
    results = []
    if lesson_keys:
        from owner_lessons import show as show_lessons
        results.extend(show_lessons(lesson_keys))
    if expert_keys:
        backend_dir = _load_backend()
        db_path = _resolve_db_path(backend_dir, args.db)
        with _connect(db_path) as conn:
            results.extend(_collect_show_payload(
                conn,
                expert_keys,
                comments_limit,
                expand=getattr(args, "expand", 0),
                min_comment_chars=min_comment_chars,
                comment_ids=requested_comment_ids,
            ))
    by_key = {item["source_key"]: item for item in results}
    payload = [by_key[key] for key in args.source_keys]
    offset = max(0, getattr(args, "content_offset", 0))
    length = max(1, min(getattr(args, "max_chars", MAX_SHOW_CHARS), MAX_SHOW_CHARS))
    for item in payload:
        if "error" in item:
            continue
        total = len(item["content"] or "")
        item["content"] = (item["content"] or "")[offset:offset+length]
        end = min(total, offset+length)
        item.update(content_offset=offset, content_chars=total, content_end=end,
                    truncated=end < total, next_content_offset=end if end < total else None)

    if args.json:
        print(_fit_show_json_budget(payload, set(requested_comment_ids)))
    else:
        for item in payload:
            if "error" in item:
                print(f"# {item['source_key']}: {item['error']}")
                continue
            print(f"=== {item['source_key']} [{item['created_at']}] @{item.get('channel_username', item.get('project', ''))} ===")
            if item.get("video_link"):
                print(f"video: {item['video_link']}")
            print(f"AUTHOR: {item.get('author_name')}")
            print("VIDEO_METADATA: " + json.dumps({k: v for k, v in item.items() if k.startswith('video_') or k in {'timestamp_kind', 'coverage', 'scope', 'scope_range_s', 'segment_start_s', 'segment_end_s', 'published_at'}}, ensure_ascii=False))
            print("READ_STATE: " + json.dumps({k: item[k] for k in ('content_offset', 'content_chars', 'content_end', 'truncated', 'next_content_offset')}))
            print(item["content"])
            if item.get("neighbors"):
                print(f"--- neighbors ({len(item['neighbors'])}) ---")
                for neighbor in item["neighbors"]:
                    print(f"  {neighbor['source_key']} [{neighbor['created_at']}]: {neighbor['excerpt']}")
            author_comments = [c for c in item.get("comments", []) if c["is_author"]]
            community_comments = [c for c in item.get("comments", []) if not c["is_author"]]
            print(f"--- author comments ({len(author_comments)}) ---")
            for comment in author_comments:
                print(
                    f"  [{comment['created_at']}] [#c{comment['comment_id']}] "
                    f"[AUTHOR] {comment['author'] or item.get('author_name') or 'author'}: "
                    f"{comment['text']}"
                )
            print(f"--- community comments ({len(community_comments)}) ---")
            for comment in community_comments:
                print(
                    f"  [{comment['created_at']}] [#c{comment['comment_id']}] "
                    f"[COMMUNITY] {comment['author']}: {comment['text']}"
                )
            if item.get("linked_context"):
                print(f"--- linked context ({len(item['linked_context'])}) ---")
                for link in item["linked_context"]:
                    print(f"  {link['source_key']} [{link['created_at']}]: {link['excerpt']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="expert-scout",
        description="Read-only Expert Scout corpus helper (FTS5 + vector + source lookup).",
    )
    parser.add_argument("--db", help="Path to experts.db (default: backend/data/experts.db)")

    subparsers = parser.add_subparsers(dest="command", required=True)

    experts = subparsers.add_parser("experts", help="List experts and post counts")
    experts.add_argument("--json", action="store_true", help="Machine-readable JSON output")
    videos = subparsers.add_parser("videos", help="VideoHub catalog with authors, counts and coverage limits")
    videos.add_argument("--video-id", default=None)
    videos.add_argument("--author", default=None, help="Filter VideoHub catalog by author substring (case-insensitive)")
    videos.add_argument("--cell", default=None, help="Filter VideoHub catalog by matrix_cells substring (e.g. emotion_and_voice_consistency)")
    videos.add_argument("--cursor", type=int, default=0)
    videos.add_argument("--json", action="store_true")

    lessons_cmd = subparsers.add_parser("lessons", help="Compact table of contents of all published owner lessons")
    lessons_cmd.add_argument("--json", action="store_true", help="Machine-readable JSON output")

    matrix_map = subparsers.add_parser(
        "matrix_map",
        help="Compact AI navigation map of the Knowledge Matrix (not evidence)",
    )
    matrix_map.add_argument(
        "--scope",
        choices=["ai"],
        default="ai",
        help="Expert scope; only ai (21 tech/tech_business experts) is supported",
    )
    matrix_map.add_argument(
        "--domain",
        default=None,
        help="Return every AI cell of one domain_id instead of the domain overview",
    )
    matrix_map.add_argument("--json", action="store_true", help="Machine-readable JSON output")

    search = subparsers.add_parser("search", help="Hybrid FTS5 + vector search over posts")
    search.add_argument("query", help="Search query (natural language or keywords)")
    selection = search.add_mutually_exclusive_group()
    selection.add_argument("--experts", help="Comma-separated expert_id subset (default: all)")
    selection.add_argument(
        "--group",
        help="Canonical group name (tech, tech_business, visual); resolved from src/expert_groups.py",
    )
    selection.add_argument(
        "--scope",
        choices=["default", "ai"],
        help=(
            "Unified search scope: default = visual + video_hub + owner lessons "
            "(with lessons TOC); ai = all 21 tech/tech_business AI experts"
        ),
    )
    search.add_argument("--author", default=None, help="VideoHub filter: original author substring (case-insensitive)")
    search.add_argument("--cell", default=None, help="VideoHub filter: matrix_cells substring (e.g. emotion_and_voice_consistency)")
    search.add_argument("--recent-days", type=int, default=None, help="Only posts newer than N days")
    search.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help=f"Max results (default {DEFAULT_LIMIT}, max {MAX_LIMIT})")
    search.add_argument("--no-vector", action="store_true", help="FTS5 only, skip embeddings")
    search.add_argument(
        "--diversity",
        action="store_true",
        help="Opt-in: cap per-expert hits in the top window (DIVERSITY_CAP_TOP) to avoid single-author monoculture",
    )
    search.add_argument(
        "--freshness",
        choices=["tool", "craft", "any"],
        default="tool",
        help="tool = soft age penalty (fast-moving tooling); craft/any = no age penalty (durable craft knowledge)",
    )
    search.add_argument(
        "--now",
        help="ISO timestamp used as 'now' for the freshness decay (reproducible probes; default: system time)",
    )
    search.add_argument("--json", action="store_true", help="Machine-readable JSON output")
    search.add_argument("--cursor", type=int, default=0, help="Continue the same query using next_cursor")

    comment_search = subparsers.add_parser(
        "comment_search",
        help="BM25 search over expert comments (requires comments_fts; no LIKE fallback)",
    )
    comment_search.add_argument("query", help="Search query over comment text")
    comment_selection = comment_search.add_mutually_exclusive_group()
    comment_selection.add_argument(
        "--scope",
        choices=["default", "ai"],
        help=(
            "default = visual experts; ai = all 21 tech/tech_business AI experts; "
            "mutually exclusive with --experts and --group"
        ),
    )
    comment_selection.add_argument(
        "--group",
        help="Canonical group name (tech, tech_business, visual); resolved from src/expert_groups.py",
    )
    comment_selection.add_argument(
        "--experts", help="Comma-separated expert_id subset (default: all)"
    )
    comment_search.add_argument(
        "--min-chars",
        type=int,
        default=0,
        help="Only comments with at least N chars of text (default 0)",
    )
    comment_search.add_argument(
        "--author-only",
        action="store_true",
        help="Only verified author comments (channel author or verified personal id)",
    )
    comment_search.add_argument(
        "--recent-days", type=int, default=None, help="Only comments newer than N days"
    )
    comment_search.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"Max results (default {DEFAULT_LIMIT}, max {MAX_LIMIT})",
    )
    comment_search.add_argument(
        "--cursor", type=int, default=0, help="Continue the same query using next_cursor"
    )
    comment_search.add_argument("--json", action="store_true", help="Machine-readable JSON output")

    lesson_search = subparsers.add_parser("lesson_search", help="Search the private owner lessons")
    lesson_search.add_argument("query")
    lesson_search.add_argument("--limit", type=int, default=20)
    lesson_search.add_argument("--cursor", type=int, default=0)
    lesson_search.add_argument("--json", action="store_true")

    digest = subparsers.add_parser(
        "digest",
        help="Windowed exhaustive read of a scoped collection (expert/group), no retrieval",
    )
    digest_scope = digest.add_mutually_exclusive_group(required=True)
    digest_scope.add_argument("--experts", help="Comma-separated expert_id subset")
    digest_scope.add_argument("--group", help="Canonical group name (tech, tech_business, visual)")
    digest.add_argument("--recent-days", type=int, default=None, help="Only posts newer than N days")
    digest.add_argument("--window", type=int, default=15, help=f"Posts per page (default 15, max {MAX_DIGEST_WINDOW})")
    digest.add_argument("--page", type=int, default=0, help="Page number, 0-based")
    digest.add_argument("--cursor", type=int, default=None, help="Use next_cursor from the previous result")
    digest.add_argument("--video-id", default=None, help="Exact YouTube id, requires experts=video_hub")
    digest.add_argument("--author", default=None, help="VideoHub author substring filter, requires experts=video_hub")
    digest.add_argument("--cell", default=None, help="VideoHub matrix_cells substring filter, requires experts=video_hub")
    digest.add_argument("--json", action="store_true", help="Machine-readable JSON output")

    show = subparsers.add_parser("show", help="Show full source(s) with comments and linked context")
    show.add_argument("source_keys", nargs="+", help="source_key values like refat:238")
    show.add_argument("--comments-limit", type=int, default=DEFAULT_COMMENTS_LIMIT, help=f"Max comments per window (author / community) per source (default {DEFAULT_COMMENTS_LIMIT})")
    show.add_argument("--min-comment-chars", type=int, default=0, help="Hide community comments shorter than N chars; author replies are never hidden (default 0)")
    show.add_argument("--comment-ids", default=None, help="Comma-separated comment ids to load for this post regardless of window/filter (max 50)")
    show.add_argument("--expand", type=int, default=0, help=f"Also fetch up to N adjacent posts per source (same expert, +/- in time; max {MAX_EXPAND_NEIGHBORS})")
    show.add_argument("--json", action="store_true", help="Machine-readable JSON output")
    show.add_argument("--content-offset", type=int, default=0)
    show.add_argument("--max-chars", type=int, default=MAX_SHOW_CHARS)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "experts":
        return cmd_experts(args)
    if args.command == "videos":
        return cmd_videos(args)
    if args.command == "lessons":
        return cmd_lessons(args)
    if args.command == "matrix_map":
        return cmd_matrix_map(args)
    if args.command == "search":
        return cmd_search(args)
    if args.command == "comment_search":
        return cmd_comment_search(args)
    if args.command == "lesson_search":
        from owner_lessons import search as search_lessons
        try:
            result = search_lessons(args.query, limit=args.limit, cursor=args.cursor)
        except (FileNotFoundError, ValueError) as exc:
            result = {"status": "error", "error": "lesson_store_unavailable", "message": str(exc)}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "completed" else 2
    if args.command == "digest":
        return cmd_digest(args)
    if args.command == "show":
        return cmd_show(args)
    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
