import { execFile } from "node:child_process"
import path from "node:path"
import { promisify } from "node:util"
import { Plugin } from "@opencode/plugin"

import { assertAllowedAgent, buildScoutArgv } from "../lib/expert-scout-args.mjs"

const execFileAsync = promisify(execFile)

// Registers the read-only `scout` tool for the Expert Scout contour (OpenCode 2
// plugin API). The helper is spawned with an argv array (no shell), so quotes
// and $() / backtick substitutions inside arguments stay inert — corpus
// content cannot pivot into command execution. Bash is denied for the agent,
// so this tool is its only way to touch the corpus.
export default Plugin.define({
  id: "expert-scout-tools",
  async setup(ctx) {
    // OpenCode 2 tool executors no longer receive the session directory, so
    // capture the project location once at plugin load.
    const directory = ctx.location.directory
    await ctx.tool.transform((editor) => {
      editor.add({
        name: "scout",
        description:
          "Read-only corpus: experts and VideoHub; private owner lessons via lesson_search; show source text with explicit continuation. Owner lessons are separate from expert claims.",
        // Code Mode wraps calls in a generic `execute` part, which hides the
        // scout inputs from the integrity checker. Call the tool directly.
        options: { codemode: false },
        input: {
          type: "object",
          properties: {
            command: {
              type: "string",
              enum: [
                "experts",
                "videos",
                "lessons",
                "search",
                "comment_search",
                "lesson_search",
                "digest",
                "show",
                "matrix_map",
              ],
              description:
                "experts = roster; videos = VideoHub catalog; lessons = compact TOC of all owner lessons; search = hybrid search (supports scope=default for visual+video_hub+lessons in one call); comment_search = BM25 search over comment text (requires comments_fts, no LIKE fallback); lesson_search = owner lesson text search; digest = previews; show = full source; matrix_map = compact AI navigation map of the Knowledge Matrix (navigation only, never evidence); supports scope=ai and domain",
            },
            query: {
              type: "string",
              description: "Search query; required for search and lesson_search",
            },
            experts: {
              type: "string",
              description: "Comma-separated expert_id subset for search/digest; mutually exclusive with group and scope",
            },
            group: {
              type: "string",
              description:
                "Canonical group name for search/digest (tech, tech_business, visual); mutually exclusive with experts and scope",
            },
            scope: {
              type: "string",
              enum: ["default", "ai"],
              description:
                "search/comment_search: scope=default searches visual experts (search also adds video_hub + owner lessons) in one call; scope=ai searches all 21 tech/tech_business AI experts; mutually exclusive with experts and group. matrix_map: only ai (or omit)",
            },
            domain: {
              type: "string",
              description:
                "matrix_map only: domain_id whose AI cells should be expanded (e.g. agent_ops); omit for the compact domain overview",
            },
            author: {
              type: "string",
              description:
                "VideoHub filter for search/videos/digest: original author substring (case-insensitive, e.g. JOEY or Max Novak)",
            },
            cell: {
              type: "string",
              description:
                "VideoHub filter for search/videos/digest: matrix_cells substring (e.g. emotion_and_voice_consistency or lipsync_dubbing)",
            },
            recent_days: {
              type: "integer",
              exclusiveMinimum: 0,
              description: "Only posts newer than N days",
            },
            limit: {
              type: "integer",
              minimum: 1,
              maximum: 40,
              description: "Max search results (default 20, max 40)",
            },
            diversity: {
              type: "boolean",
              description:
                "search: opt-in per-expert cap in the top window (avoids single-author monoculture)",
            },
            freshness: {
              type: "string",
              enum: ["tool", "craft", "any"],
              description:
                "search: age-penalty profile; tool = default soft decay (fast-moving tooling), craft/any = no age penalty (durable craft knowledge)",
            },
            no_vector: {
              type: "boolean",
              description: "FTS5 only: skip the vector search and its embedding API call",
            },
            json: {
              type: "boolean",
              description: "Machine-readable JSON output",
            },
            source_keys: {
              type: "array",
              items: { type: "string" },
              maxItems: 3,
              description: "show: 1-3 source_key values like expert:123; split larger lists into batches",
            },
            video_id: {
              type: "string",
              description: "videos/digest: exact YouTube id; digest requires experts=video_hub",
            },
            cursor: {
              type: "integer",
              minimum: 0,
              description:
                "search/comment_search/videos/digest: next_cursor from previous result; search/comment_search require the same query and scope",
            },
            content_offset: {
              type: "integer",
              minimum: 0,
              description: "show: next_content_offset from previous result; default 0",
            },
            max_chars: {
              type: "integer",
              minimum: 1,
              maximum: 8000,
              description: "show: source text characters per key, default/max 8000",
            },
            window: {
              type: "integer",
              minimum: 1,
              maximum: 30,
              description: "digest: posts per page (default 15, max 30)",
            },
            page: {
              type: "integer",
              minimum: 0,
              description: "digest: 0-based page number",
            },
            expand: {
              type: "integer",
              minimum: 1,
              maximum: 5,
              description: "show: also fetch up to N adjacent posts per source (same expert, +/- in time)",
            },
            comments_limit: {
              type: "integer",
              minimum: 0,
              maximum: 100,
              description:
                "Max comments per window per source for show: author and community windows are capped separately (default 20 each)",
            },
            min_comment_chars: {
              type: "integer",
              minimum: 0,
              description:
                "show only: hide community comments shorter than N chars (author replies are never hidden; default 0)",
            },
            comment_ids: {
              type: "array",
              items: { type: "integer", minimum: 1 },
              maxItems: 50,
              description:
                "show only: exact comment ids to load for the parent post, regardless of comments_limit or min_comment_chars (max 50)",
            },
            min_chars: {
              type: "integer",
              minimum: 0,
              description: "comment_search only: only comments with at least N chars of text (default 0)",
            },
            author_only: {
              type: "boolean",
              description:
                "comment_search only: only verified author comments (channel author or verified personal id)",
            },
          },
          required: ["command"],
          additionalProperties: false,
        },
        async execute(rawArgs, context) {
          assertAllowedAgent(context.agent)
          const python = path.join(directory, "backend/.venv/bin/python")
          const helper = path.join(directory, "backend/scripts/expert_scout.py")
          const argv = buildScoutArgv(helper, rawArgs as Record<string, unknown>)
          try {
            const { stdout } = await execFileAsync(python, argv, {
              cwd: directory,
              timeout: 120_000,
              maxBuffer: 16 * 1024 * 1024,
            })
            return { content: stdout }
          } catch (err: any) {
            // A failure is never an empty search result. Do not include raw
            // exception output, which may contain infrastructure details.
            return {
              content: JSON.stringify({
                status: "error",
                error: "helper_failed",
                exit_code: err?.code ?? null,
                message:
                  "Scout helper failed; retry or report an operational failure. This does not prove absence of sources.",
              }),
            }
          }
        },
      })
    })
  },
})
