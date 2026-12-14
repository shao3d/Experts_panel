-- ============================================================================
-- Migration: 025_comments_fts.sql
-- Purpose: Standalone FTS5 mirror of expert comments, so the scout can search
--          comment text (BM25) and cite individual comments as
--          expert:message_id#c<comment_id>.
-- Notes:
--   - post_id / expert_id / created_at are UNINDEXED service columns: they are
--     stored in the FTS5 row and available for filtering, but are NEVER part of
--     the full-text index. Otherwise matching 'ai_architect' or '2026' would
--     return comments whose metadata (not text) contains those tokens.
--   - content mirrors comments.comment_text only.
--   - created_at is the comment date, not the parent post date.
-- Date: 2026-11-30
-- Idempotent: table creation and trigger creation are guarded; the operator
--             script (scripts/maintenance/migrate_comments_fts.py) drops and
--             rebuilds atomically on --apply / --rebuild.
-- ============================================================================

-- ============================================================================
-- 1. FTS5 virtual table
-- ============================================================================
CREATE VIRTUAL TABLE IF NOT EXISTS comments_fts USING fts5(
    content,
    post_id UNINDEXED,
    expert_id UNINDEXED,
    created_at UNINDEXED,
    tokenize='unicode61'
);

-- ============================================================================
-- 2. Backfill from comments joined with existing posts
-- ============================================================================
INSERT INTO comments_fts(rowid, content, post_id, expert_id, created_at)
SELECT c.comment_id, COALESCE(c.comment_text, ''), p.post_id, p.expert_id, c.created_at
FROM comments c JOIN posts p ON p.post_id = c.post_id;

-- ============================================================================
-- 3. Sync triggers (drop first so the migration is re-runnable)
-- ============================================================================
DROP TRIGGER IF EXISTS comments_fts_delete;
DROP TRIGGER IF EXISTS comments_fts_insert;
DROP TRIGGER IF EXISTS comments_fts_update;

CREATE TRIGGER comments_fts_delete AFTER DELETE ON comments
BEGIN
    DELETE FROM comments_fts WHERE rowid = old.comment_id;
END;

CREATE TRIGGER comments_fts_insert AFTER INSERT ON comments
BEGIN
    INSERT INTO comments_fts(rowid, content, post_id, expert_id, created_at)
    SELECT new.comment_id, COALESCE(new.comment_text, ''), p.post_id, p.expert_id, new.created_at
    FROM posts p WHERE p.post_id = new.post_id;
END;

CREATE TRIGGER comments_fts_update AFTER UPDATE OF comment_text, post_id, created_at ON comments
BEGIN
    DELETE FROM comments_fts WHERE rowid = old.comment_id;
    INSERT INTO comments_fts(rowid, content, post_id, expert_id, created_at)
    SELECT new.comment_id, COALESCE(new.comment_text, ''), p.post_id, p.expert_id, new.created_at
    FROM posts p WHERE p.post_id = new.post_id;
END;
