// Pure argument validation for the read-only `scout` plugin tool.
//
// The plugin lives in `.opencode/plugins/`, where OpenCode would try to load
// every module as a plugin. Keep this dependency-free logic in `.opencode/lib/`
// so it can be imported by the plugin and unit-tested with `node --test`.

export const ALLOWED_AGENTS = new Set(["expert-scout", "znakhar"])

const COMMANDS = new Set([
  "experts",
  "videos",
  "lessons",
  "matrix_map",
  "search",
  "comment_search",
  "lesson_search",
  "digest",
  "show",
])

const FLAGS = {
  experts: new Set(["json"]),
  videos: new Set(["video_id", "author", "cell", "cursor", "json"]),
  lessons: new Set(["json"]),
  matrix_map: new Set(["scope", "domain", "json"]),
  search: new Set([
    "query",
    "experts",
    "group",
    "scope",
    "author",
    "cell",
    "recent_days",
    "limit",
    "no_vector",
    "diversity",
    "freshness",
    "cursor",
    "json",
  ]),
  comment_search: new Set([
    "query",
    "experts",
    "group",
    "scope",
    "recent_days",
    "limit",
    "cursor",
    "min_chars",
    "author_only",
    "json",
  ]),
  lesson_search: new Set(["query", "limit", "cursor", "json"]),
  digest: new Set([
    "experts",
    "group",
    "recent_days",
    "window",
    "page",
    "cursor",
    "video_id",
    "author",
    "cell",
    "json",
  ]),
  show: new Set([
    "source_keys",
    "comments_limit",
    "min_comment_chars",
    "comment_ids",
    "expand",
    "content_offset",
    "max_chars",
    "json",
  ]),
}

const has = (args, key) => args[key] !== undefined

function requireString(args, key) {
  const value = args[key]
  if (typeof value !== "string" || value.trim() === "") {
    throw new Error(`${key} must be a non-empty string`)
  }
  return value
}

function requireBoolean(args, key) {
  const value = args[key]
  if (typeof value !== "boolean") {
    throw new Error(`${key} must be a boolean`)
  }
  return value
}

function requireInteger(args, key, { min, max } = {}) {
  const value = args[key]
  if (!Number.isInteger(value)) {
    throw new Error(`${key} must be an integer`)
  }
  if (min !== undefined && value < min) {
    throw new Error(`${key} must be >= ${min}`)
  }
  if (max !== undefined && value > max) {
    throw new Error(`${key} must be <= ${max}`)
  }
  return value
}

/**
 * Reject every agent except the two read-only research profiles. There is no
 * wildcard: undefined, an empty string, or any other agent must fail closed.
 */
export function assertAllowedAgent(agent) {
  if (typeof agent !== "string" || !ALLOWED_AGENTS.has(agent)) {
    throw new Error(
      `scout tool is only available to the expert-scout and znakhar agents (got ${JSON.stringify(agent)})`,
    )
  }
}

/**
 * Build the helper argv array (never a shell string) for one `scout` call.
 *
 * Validation mirrors the tool input schema and also enforces cross-command
 * rules, so a malformed call fails before the read-only helper is spawned.
 */
export function buildScoutArgv(helperPath, args) {
  if (typeof helperPath !== "string" || helperPath.trim() === "") {
    throw new Error("helperPath must be a non-empty string")
  }
  if (args === null || typeof args !== "object" || Array.isArray(args)) {
    throw new Error("args must be an object")
  }

  const command = args.command
  if (typeof command !== "string" || !COMMANDS.has(command)) {
    throw new Error(`unsupported command: ${String(command)}`)
  }

  // Commands and scalar flags that are shared across several commands.
  for (const key of ["experts", "group"]) {
    if (has(args, key)) requireString(args, key)
  }
  if (has(args, "scope")) {
    requireString(args, "scope")
    if (!["default", "ai"].includes(args.scope)) {
      throw new Error("scope must be default or ai")
    }
  }
  if (has(args, "query") && typeof args.query !== "string") {
    throw new Error("query must be a string")
  }
  if (has(args, "author")) requireString(args, "author")
  if (has(args, "cell")) requireString(args, "cell")
  if (has(args, "video_id")) requireString(args, "video_id")
  if (has(args, "domain")) requireString(args, "domain")
  if (has(args, "freshness")) {
    requireString(args, "freshness")
    if (!["tool", "craft", "any"].includes(args.freshness)) {
      throw new Error("freshness must be tool, craft, or any")
    }
  }

  if (has(args, "recent_days")) requireInteger(args, "recent_days", { min: 1 })
  if (has(args, "limit")) requireInteger(args, "limit", { min: 1, max: 40 })
  if (has(args, "cursor")) requireInteger(args, "cursor", { min: 0 })
  if (has(args, "content_offset")) requireInteger(args, "content_offset", { min: 0 })
  if (has(args, "max_chars")) requireInteger(args, "max_chars", { min: 1, max: 8000 })
  if (has(args, "window")) requireInteger(args, "window", { min: 1, max: 30 })
  if (has(args, "page")) requireInteger(args, "page", { min: 0 })
  if (has(args, "expand")) requireInteger(args, "expand", { min: 1, max: 5 })
  if (has(args, "comments_limit")) requireInteger(args, "comments_limit", { min: 0, max: 100 })
  if (has(args, "min_comment_chars")) requireInteger(args, "min_comment_chars", { min: 0 })
  if (has(args, "min_chars")) requireInteger(args, "min_chars", { min: 0 })

  for (const key of ["no_vector", "diversity", "author_only", "json"]) {
    if (has(args, key)) requireBoolean(args, key)
  }

  if (has(args, "comment_ids")) {
    if (!Array.isArray(args.comment_ids)) throw new Error("comment_ids must be an array")
    if (args.comment_ids.length > 50) throw new Error("comment_ids accepts at most 50 ids")
    for (const id of args.comment_ids) {
      if (!Number.isInteger(id) || id < 1) {
        throw new Error("comment_ids must contain positive integers")
      }
    }
  }
  if (has(args, "source_keys")) {
    if (!Array.isArray(args.source_keys)) throw new Error("source_keys must be an array")
    if (args.source_keys.length > 3) {
      throw new Error("source_keys must contain 1 to 3 keys")
    }
    for (const key of args.source_keys) {
      if (typeof key !== "string" || key.trim() === "") {
        throw new Error("source_keys must contain non-empty strings")
      }
    }
  }

  // Scope selectors are mutually exclusive. `scope` is only meaningful for the
  // commands that resolve an expert scope.
  const selectors = ["experts", "group", "scope"].filter((key) => has(args, key))
  if (selectors.length > 1) {
    throw new Error("experts, group, and scope are mutually exclusive")
  }
  if (has(args, "scope") && !["search", "matrix_map", "comment_search"].includes(command)) {
    throw new Error("scope is supported only by search, comment_search, and matrix_map")
  }

  if (command === "comment_search") {
    const forbidden = ["author", "cell", "video_id", "domain", "min_comment_chars", "comment_ids"].filter(
      (key) => has(args, key),
    )
    if (forbidden.length > 0) {
      throw new Error(`comment_search does not support ${forbidden.join(", ")}`)
    }
  }

  if (command === "matrix_map") {
    if (has(args, "experts") || has(args, "group")) {
      throw new Error("matrix_map supports only scope=ai; experts and group are not allowed")
    }
    if (has(args, "scope") && args.scope !== "ai") {
      throw new Error("matrix_map supports only scope=ai")
    }
  }

  if (has(args, "domain") && command !== "matrix_map") {
    throw new Error("domain is supported only by matrix_map")
  }
  if (has(args, "video_id") && !["videos", "digest"].includes(command)) {
    throw new Error("video_id is supported by videos and digest")
  }
  if ((has(args, "author") || has(args, "cell")) && !["videos", "digest", "search"].includes(command)) {
    throw new Error("author and cell are supported by search, videos, and digest")
  }
  if (
    (has(args, "author") || has(args, "cell")) &&
    (has(args, "scope") || has(args, "group") || (has(args, "experts") && args.experts !== "video_hub"))
  ) {
    throw new Error(
      "author and cell apply only to video_hub (use experts='video_hub' or omit experts/group/scope for search)",
    )
  }
  if (
    command === "digest" &&
    (has(args, "video_id") || has(args, "author") || has(args, "cell")) &&
    args.experts !== "video_hub"
  ) {
    throw new Error("digest with video_id/author/cell requires experts='video_hub'")
  }
  if (command !== "show") {
    if (has(args, "min_comment_chars")) throw new Error("min_comment_chars is supported only by show")
    if (has(args, "comment_ids")) throw new Error("comment_ids is supported only by show")
  }
  if (command !== "comment_search") {
    if (has(args, "min_chars")) throw new Error("min_chars is supported only by comment_search")
    if (has(args, "author_only")) throw new Error("author_only is supported only by comment_search")
  }

  // Reject flags that do not exist for this command at all (after the
  // command-specific diagnostics above, which are more actionable).
  const allowedFlags = FLAGS[command]
  for (const key of Object.keys(args)) {
    if (key === "command" || args[key] === undefined) continue
    if (!allowedFlags.has(key)) {
      throw new Error(`${key} is not supported by ${command}`)
    }
  }

  const argv = [helperPath, command]

  if (["search", "comment_search", "lesson_search"].includes(command)) {
    if (!has(args, "query") || typeof args.query !== "string" || args.query.trim() === "") {
      throw new Error(`${command} requires a non-empty query`)
    }
    argv.push(args.query)

    if (command === "lesson_search") {
      if (has(args, "limit")) argv.push("--limit", String(args.limit))
      if (has(args, "cursor")) argv.push("--cursor", String(args.cursor))
    } else if (command === "comment_search") {
      if (has(args, "experts")) argv.push("--experts", args.experts)
      if (has(args, "group")) argv.push("--group", args.group)
      if (has(args, "scope")) argv.push("--scope", args.scope)
      if (has(args, "recent_days")) argv.push("--recent-days", String(args.recent_days))
      if (has(args, "limit")) argv.push("--limit", String(args.limit))
      if (has(args, "cursor")) argv.push("--cursor", String(args.cursor))
      if (has(args, "min_chars")) argv.push("--min-chars", String(args.min_chars))
      if (args.author_only) argv.push("--author-only")
    } else {
      if (has(args, "experts")) argv.push("--experts", args.experts)
      if (has(args, "group")) argv.push("--group", args.group)
      if (has(args, "scope")) argv.push("--scope", args.scope)
      if (has(args, "author")) argv.push("--author", args.author)
      if (has(args, "cell")) argv.push("--cell", args.cell)
      if (has(args, "recent_days")) argv.push("--recent-days", String(args.recent_days))
      if (has(args, "limit")) argv.push("--limit", String(args.limit))
      if (args.no_vector) argv.push("--no-vector")
      if (args.diversity) argv.push("--diversity")
      if (has(args, "freshness")) argv.push("--freshness", args.freshness)
      if (has(args, "cursor")) argv.push("--cursor", String(args.cursor))
    }
  } else if (command === "matrix_map") {
    if (has(args, "scope")) argv.push("--scope", args.scope)
    if (has(args, "domain")) argv.push("--domain", args.domain)
  } else if (command === "digest") {
    if (!has(args, "experts") && !has(args, "group")) {
      throw new Error("command=digest requires --experts or --group scope")
    }
    if (has(args, "experts")) argv.push("--experts", args.experts)
    if (has(args, "group")) argv.push("--group", args.group)
    if (has(args, "recent_days")) argv.push("--recent-days", String(args.recent_days))
    if (has(args, "window")) argv.push("--window", String(args.window))
    if (has(args, "page")) argv.push("--page", String(args.page))
    if (has(args, "cursor")) argv.push("--cursor", String(args.cursor))
    if (has(args, "video_id")) argv.push("--video-id", args.video_id)
    if (has(args, "author")) argv.push("--author", args.author)
    if (has(args, "cell")) argv.push("--cell", args.cell)
  } else if (command === "videos") {
    if (has(args, "video_id")) argv.push("--video-id", args.video_id)
    if (has(args, "author")) argv.push("--author", args.author)
    if (has(args, "cell")) argv.push("--cell", args.cell)
    if (has(args, "cursor")) argv.push("--cursor", String(args.cursor))
  } else if (command === "show") {
    if (!has(args, "source_keys") || args.source_keys.length === 0) {
      throw new Error("command=show requires at least one source_key (expert:123)")
    }
    argv.push(...args.source_keys)
    if (has(args, "comments_limit")) argv.push("--comments-limit", String(args.comments_limit))
    if (has(args, "min_comment_chars")) {
      argv.push("--min-comment-chars", String(args.min_comment_chars))
    }
    if (has(args, "comment_ids") && args.comment_ids.length > 0) {
      argv.push("--comment-ids", args.comment_ids.join(","))
    }
    if (has(args, "expand")) argv.push("--expand", String(args.expand))
    if (has(args, "content_offset")) argv.push("--content-offset", String(args.content_offset))
    if (has(args, "max_chars")) argv.push("--max-chars", String(args.max_chars))
  }

  if (args.json !== false) argv.push("--json")
  return argv
}
