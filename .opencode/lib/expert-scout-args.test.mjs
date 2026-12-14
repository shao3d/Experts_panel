import assert from "node:assert/strict"
import test from "node:test"

import {
  ALLOWED_AGENTS,
  assertAllowedAgent,
  buildScoutArgv,
} from "./expert-scout-args.mjs"

const HELPER = "/repo/backend/scripts/expert_scout.py"

test("ALLOWED_AGENTS contains exactly expert-scout and znakhar", () => {
  assert.deepEqual([...ALLOWED_AGENTS].sort(), ["expert-scout", "znakhar"])
})

test("assertAllowedAgent accepts both read-only research profiles", () => {
  assert.doesNotThrow(() => assertAllowedAgent("expert-scout"))
  assert.doesNotThrow(() => assertAllowedAgent("znakhar"))
})

test("assertAllowedAgent rejects every other agent including empty and undefined", () => {
  for (const agent of ["drift", "general", "build", "", undefined, null, "expert-scout "]) {
    assert.throws(() => assertAllowedAgent(agent), /only available to the expert-scout and znakhar agents/)
  }
})

test("search --scope ai builds a hybrid AI scope argv", () => {
  assert.deepEqual(
    buildScoutArgv(HELPER, {
      command: "search",
      query: "RAG evals",
      scope: "ai",
      limit: 20,
      freshness: "craft",
      no_vector: true,
      diversity: true,
    }),
    [
      HELPER,
      "search",
      "RAG evals",
      "--scope",
      "ai",
      "--limit",
      "20",
      "--no-vector",
      "--diversity",
      "--freshness",
      "craft",
      "--json",
    ],
  )
})

test("search keeps the plain default scope and can omit json", () => {
  assert.deepEqual(
    buildScoutArgv(HELPER, { command: "search", query: "agents", json: false }),
    [HELPER, "search", "agents"],
  )
})

test("matrix_map --scope ai --domain agent_ops builds navigation argv", () => {
  assert.deepEqual(
    buildScoutArgv(HELPER, {
      command: "matrix_map",
      scope: "ai",
      domain: "agent_ops",
    }),
    [HELPER, "matrix_map", "--scope", "ai", "--domain", "agent_ops", "--json"],
  )
})

test("comment_search --scope ai carries min-chars and author-only", () => {
  assert.deepEqual(
    buildScoutArgv(HELPER, {
      command: "comment_search",
      query: "tool calling fix",
      scope: "ai",
      min_chars: 80,
      author_only: true,
    }),
    [
      HELPER,
      "comment_search",
      "tool calling fix",
      "--scope",
      "ai",
      "--min-chars",
      "80",
      "--author-only",
      "--json",
    ],
  )
})

test("show carries min-comment-chars and exact comment ids", () => {
  assert.deepEqual(
    buildScoutArgv(HELPER, {
      command: "show",
      source_keys: ["refat:238", "llm_under_hood:937"],
      min_comment_chars: 80,
      comment_ids: [10, 20],
      content_offset: 8000,
    }),
    [
      HELPER,
      "show",
      "refat:238",
      "llm_under_hood:937",
      "--min-comment-chars",
      "80",
      "--comment-ids",
      "10,20",
      "--content-offset",
      "8000",
      "--json",
    ],
  )
})

test("experts, group, and scope are mutually exclusive", () => {
  for (const args of [
    { experts: "refat", group: "tech" },
    { experts: "refat", scope: "ai" },
    { group: "tech", scope: "ai" },
  ]) {
    assert.throws(
      () => buildScoutArgv(HELPER, { command: "search", query: "q", ...args }),
      /experts, group, and scope are mutually exclusive/,
    )
  }
})

test("scope is rejected outside search, comment_search, and matrix_map", () => {
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "digest", scope: "ai" }),
    /scope is supported only by search, comment_search, and matrix_map/,
  )
})

test("matrix_map rejects experts, group, and non-ai scope", () => {
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "matrix_map", experts: "refat" }),
    /matrix_map supports only scope=ai/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "matrix_map", group: "tech" }),
    /matrix_map supports only scope=ai/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "matrix_map", scope: "default" }),
    /matrix_map supports only scope=ai/,
  )
})

test("domain, video_id, author, and cell are restricted to their commands", () => {
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "search", query: "q", domain: "agent_ops" }),
    /domain is supported only by matrix_map/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "search", query: "q", video_id: "abc" }),
    /video_id is supported by videos and digest/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "experts", author: "JOEY" }),
    /author and cell are supported by search, videos, and digest/,
  )
})

test("VideoHub author/cell filters cannot be combined with a non-video_hub scope", () => {
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "search", query: "q", scope: "ai", author: "JOEY" }),
    /author and cell apply only to video_hub/,
  )
  assert.doesNotThrow(() =>
    buildScoutArgv(HELPER, {
      command: "search",
      query: "q",
      experts: "video_hub",
      author: "JOEY",
    }),
  )
})

test("comment_search rejects show/digest-only flags", () => {
  for (const extra of [
    { min_comment_chars: 80 },
    { comment_ids: [1] },
    { domain: "agent_ops" },
    { video_id: "abc" },
    { author: "JOEY" },
    { cell: "lipsync" },
  ]) {
    assert.throws(
      () =>
        buildScoutArgv(HELPER, {
          command: "comment_search",
          query: "q",
          scope: "ai",
          ...extra,
        }),
      /comment_search does not support/,
    )
  }
})

test("show rejects comment_search-only flags and min-chars", () => {
  assert.throws(
    () =>
      buildScoutArgv(HELPER, {
        command: "show",
        source_keys: ["refat:238"],
        min_chars: 80,
      }),
    /min_chars is supported only by comment_search/,
  )
  assert.throws(
    () =>
      buildScoutArgv(HELPER, {
        command: "show",
        source_keys: ["refat:238"],
        author_only: true,
      }),
    /author_only is supported only by comment_search/,
  )
})

test("search rejects show-only flags", () => {
  for (const extra of [
    { min_comment_chars: 80 },
    { comment_ids: [1, 2] },
    { min_chars: 80 },
    { author_only: true },
  ]) {
    assert.throws(
      () => buildScoutArgv(HELPER, { command: "search", query: "q", ...extra }),
      /supported only by/,
    )
  }
})

test("show requires 1 to 3 source keys", () => {
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "show", source_keys: [] }),
    /requires at least one source_key/,
  )
  assert.throws(
    () =>
      buildScoutArgv(HELPER, {
        command: "show",
        source_keys: ["a:1", "a:2", "a:3", "a:4"],
      }),
    /source_keys must contain 1 to 3 keys/,
  )
})

test("digest requires experts or group", () => {
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "digest" }),
    /command=digest requires --experts or --group scope/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "digest", group: "tech", video_id: "abc" }),
    /requires experts='video_hub'/,
  )
})

test("query commands require a non-empty query", () => {
  for (const command of ["search", "comment_search", "lesson_search"]) {
    assert.throws(
      () => buildScoutArgv(HELPER, { command, query: "   " }),
      /requires a non-empty query/,
    )
  }
})

test("unknown commands and flags fail closed", () => {
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "shell", query: "q" }),
    /unsupported command: shell/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "experts", query: "q" }),
    /query is not supported by experts/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "search", query: "q", shell: true }),
    /shell is not supported by search/,
  )
})

test("typed flags are validated before spawning the helper", () => {
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "search", query: "q", limit: 0 }),
    /limit must be >= 1/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "search", query: "q", limit: 41 }),
    /limit must be <= 40/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "search", query: "q", freshness: "fast" }),
    /freshness must be tool, craft, or any/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "show", source_keys: ["a:1"], comment_ids: [0] }),
    /comment_ids must contain positive integers/,
  )
  assert.throws(
    () => buildScoutArgv(HELPER, { command: "show", source_keys: ["a:1"], max_chars: 9000 }),
    /max_chars must be <= 8000/,
  )
})
