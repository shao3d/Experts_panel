#!/usr/bin/env bash
# VM-side Expert Scout wrapper: runs the agentic corpus scout with a hard
# timeout, saves run artifacts (question, raw events, answer, meta) and prints
# only the final answer. Intended to be called from the Mac shim or locally.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OPENCODE_BIN="${OPENCODE_BIN:-$HOME/.opencode/bin/opencode}"
# Default engine: glm (Command Code GLM-5.3 Flash via headless OpenCode).
# sol (Codex GPT-6.1-Sol) and bunny stay available as explicit overrides.
SCOUT_ENGINE="${EXPERT_SCOUT_ENGINE:-glm}"
SCOUT_MODEL="${EXPERT_SCOUT_MODEL:-commandcode/z-ai/glm-5.3-flash}"
CODEX_BIN="${CODEX_BIN:-$(command -v codex || true)}"
PYTHON_BIN="${EXPERT_SCOUT_PYTHON:-$REPO_DIR/backend/.venv/bin/python}"
TIMEOUT_SECONDS="${EXPERT_SCOUT_TIMEOUT:-900}"
AUTO_REPAIR="${EXPERT_SCOUT_AUTO_REPAIR:-1}"
SCOUT_AGENT="${EXPERT_SCOUT_AGENT:-expert-scout}"
RUNS_DIR="${EXPERT_SCOUT_RUNS_DIR:-$REPO_DIR/output/scout_runs}"

if [[ $# -lt 1 || -z "${1// }" ]]; then
  echo "usage: expert_scout.sh \"<question>\"" >&2
  exit 2
fi
if [[ "$SCOUT_AGENT" != expert-scout && "$SCOUT_AGENT" != znakhar ]]; then
  echo "Error: EXPERT_SCOUT_AGENT must be expert-scout or znakhar" >&2
  exit 2
fi
if [[ "$SCOUT_AGENT" == znakhar && "$SCOUT_ENGINE" == sol ]]; then
  echo "Error: EXPERT_SCOUT_AGENT=znakhar is not supported with EXPERT_SCOUT_ENGINE=sol" >&2
  exit 2
fi

if [[ "$SCOUT_ENGINE" != sol && "$SCOUT_ENGINE" != bunny && "$SCOUT_ENGINE" != glm ]]; then
  echo "Error: EXPERT_SCOUT_ENGINE must be sol, bunny or glm" >&2
  exit 2
fi
if [[ "$SCOUT_ENGINE" == sol && ! -x "$CODEX_BIN" ]]; then
  echo "Error: codex not found" >&2
  exit 1
fi
if [[ "$SCOUT_ENGINE" != sol && ! -x "$OPENCODE_BIN" ]]; then
  echo "Error: opencode not found at $OPENCODE_BIN" >&2
  exit 1
fi
if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Error: backend python not found at $PYTHON_BIN" >&2
  exit 1
fi

cd "$REPO_DIR"

STAMP="$(date +%Y%m%d-%H%M%S)-$$"
RUN_DIR="$RUNS_DIR/$STAMP"
mkdir -p "$RUN_DIR"
printf '%s\n' "$*" > "$RUN_DIR/question.txt"

START_EPOCH="$(date +%s)"
ENGINE_EXIT=0
if [[ "$SCOUT_ENGINE" == sol ]]; then
  export CODEX_BIN
  ENGINE_COMMAND=("$PYTHON_BIN" "$REPO_DIR/scripts/expert_scout_codex.py")
elif [[ "$SCOUT_ENGINE" == glm ]]; then
  ENGINE_COMMAND=("$OPENCODE_BIN" run --agent "$SCOUT_AGENT" --model "$SCOUT_MODEL" --format json)
else
  ENGINE_COMMAND=("$OPENCODE_BIN" run --agent "$SCOUT_AGENT" --variant max --format json)
fi
if [[ "${SCOUT_WEB_PROGRESS:-0}" == 1 ]]; then
  ENGINE_COMMAND=("$PYTHON_BIN" "$REPO_DIR/scripts/scout_web_progress.py" "${ENGINE_COMMAND[@]}" --)
fi
timeout "$TIMEOUT_SECONDS" "${ENGINE_COMMAND[@]}" "$@" \
  </dev/null > "$RUN_DIR/events.jsonl" || ENGINE_EXIT=$?
DURATION=$(( $(date +%s) - START_EPOCH ))

# OpenCode 2 ends the JSON event stream with the final text part and never
# emits turn.completed / step_finish(reason=stop). A clean engine exit with a
# trailing answer is a completed turn, so mark it as one; killed or failed
# runs stay unfinished for the integrity gate.
if [[ "$ENGINE_EXIT" -eq 0 ]]; then
  "$PYTHON_BIN" - "$RUN_DIR/events.jsonl" <<'PYEOF' || ENGINE_EXIT=1
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "backend"))
from src.utils.scout_evidence import ensure_turn_completed
path = Path(sys.argv[1])
lines = []
for ln in path.read_text(encoding="utf-8").splitlines():
    if not ln.strip():
        continue
    try:
        lines.append(json.loads(ln))
    except ValueError:
        pass
out = ensure_turn_completed(lines)
if len(out) > len(lines):
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(out[-1]) + "\n")
PYEOF
fi

TOOL_CALLS="$("$PYTHON_BIN" -c 'import json,sys; from pathlib import Path; sys.path.insert(0,str(Path.cwd()/"backend")); from src.utils.scout_evidence import tool_calls; print(len(tool_calls([json.loads(line) for line in sys.stdin if line.strip()])))' < "$RUN_DIR/events.jsonl")"

FILTER_EXIT=0
"$PYTHON_BIN" "$REPO_DIR/scripts/expert_scout_filter.py" \
  < "$RUN_DIR/events.jsonl" > "$RUN_DIR/answer.md" || FILTER_EXIT=$?

# Deterministic integrity check: cited keys must exist, quotes must be real,
# repeated tool calls are flagged (docs/guides/expert-scout.md).
if [[ "${SCOUT_WEB_PROGRESS:-0}" == 1 ]]; then
  echo 'SCOUT_PROGRESS "Проверяю ответ и источники…"' >&2
fi
set +e
"$PYTHON_BIN" "$REPO_DIR/backend/scripts/verify_citations.py" \
  --answer "$RUN_DIR/answer.md" --events "$RUN_DIR/events.jsonl" \
  --json > "$RUN_DIR/integrity.json" 2> "$RUN_DIR/integrity.log"
INTEGRITY_EXIT=$?
set -e

REPAIR_STATUS=none
ANNOTATED=0

# One targeted auto-repair turn in the same OpenCode session when the integrity
# gate reports fixable citation/read/quote issues (never on tool loops or errors).
if [[ "$ENGINE_EXIT" -eq 0 && "$FILTER_EXIT" -eq 0 && "$INTEGRITY_EXIT" -ne 0 && \
      "$AUTO_REPAIR" == "1" && "$SCOUT_ENGINE" != "sol" && -s "$RUN_DIR/integrity.json" ]]; then
  SESSION_ID="$("$PYTHON_BIN" - "$RUN_DIR/events.jsonl" <<'PYEOF'
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "backend"))
from src.utils.scout_evidence import session_id_from_events
events = []
for ln in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    if not ln.strip():
        continue
    try:
        events.append(json.loads(ln))
    except ValueError:
        pass
print(session_id_from_events(events) or "")
PYEOF
)"
  "$PYTHON_BIN" - "$RUN_DIR/integrity.json" "$RUN_DIR/repair_prompt.txt" <<'PYEOF' || true
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "backend"))
from src.utils.scout_evidence import build_repair_prompt
try:
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except ValueError:
    raise SystemExit(0)
prompt = build_repair_prompt(report)
if prompt:
    Path(sys.argv[2]).write_text(prompt, encoding="utf-8")
PYEOF
  REMAINING=$(( TIMEOUT_SECONDS - ($(date +%s) - START_EPOCH) ))
  if [[ -n "$SESSION_ID" && -s "$RUN_DIR/repair_prompt.txt" && "$REMAINING" -ge 30 ]]; then
    cp "$RUN_DIR/answer.md" "$RUN_DIR/answer_pass1.md"
    cp "$RUN_DIR/integrity.json" "$RUN_DIR/integrity_pass1.json"
    REPAIR_PROMPT="$(cat "$RUN_DIR/repair_prompt.txt")"
    if [[ "$SCOUT_ENGINE" == glm ]]; then
      REPAIR_COMMAND=("$OPENCODE_BIN" run --session "$SESSION_ID" --agent "$SCOUT_AGENT" --model "$SCOUT_MODEL" --format json)
    else
      REPAIR_COMMAND=("$OPENCODE_BIN" run --session "$SESSION_ID" --agent "$SCOUT_AGENT" --variant max --format json)
    fi
    if [[ "${SCOUT_WEB_PROGRESS:-0}" == 1 ]]; then
      echo 'SCOUT_PROGRESS "Исправляю ссылки и цитаты…"' >&2
      REPAIR_COMMAND=("$PYTHON_BIN" "$REPO_DIR/scripts/scout_web_progress.py" "${REPAIR_COMMAND[@]}" --)
    fi
    REPAIR_EXIT=0
    timeout "$REMAINING" "${REPAIR_COMMAND[@]}" "$REPAIR_PROMPT" \
      </dev/null > "$RUN_DIR/events_repair.jsonl" || REPAIR_EXIT=$?
    if [[ "$REPAIR_EXIT" -eq 0 && -s "$RUN_DIR/events_repair.jsonl" ]]; then
      "$PYTHON_BIN" - "$RUN_DIR/events_repair.jsonl" "$RUN_DIR/events_repair_norm.jsonl" <<'PYEOF'
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "backend"))
from src.utils.scout_evidence import ensure_turn_completed
extra = []
for ln in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    if not ln.strip():
        continue
    try:
        extra.append(json.loads(ln))
    except ValueError:
        pass
norm = ensure_turn_completed(extra)
Path(sys.argv[2]).write_text("".join(json.dumps(ev, ensure_ascii=False) + "\n" for ev in norm), encoding="utf-8")
PYEOF
      REPAIR_FILTER_EXIT=0
      "$PYTHON_BIN" "$REPO_DIR/scripts/expert_scout_filter.py" \
        < "$RUN_DIR/events_repair_norm.jsonl" > "$RUN_DIR/answer_repaired.md" || REPAIR_FILTER_EXIT=$?
      if [[ "$REPAIR_FILTER_EXIT" -eq 0 && -s "$RUN_DIR/answer_repaired.md" ]]; then
        cp "$RUN_DIR/events.jsonl" "$RUN_DIR/events_pass1.jsonl"
        "$PYTHON_BIN" - "$RUN_DIR/events.jsonl" "$RUN_DIR/events_repair_norm.jsonl" <<'PYEOF'
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "backend"))
from src.utils.scout_evidence import strip_synthetic_completion
def load(path: Path) -> list[dict]:
    out = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out
base = strip_synthetic_completion(load(Path(sys.argv[1])))
extra = load(Path(sys.argv[2]))
merged = base + extra
Path(sys.argv[1]).write_text("".join(json.dumps(ev, ensure_ascii=False) + "\n" for ev in merged), encoding="utf-8")
PYEOF
        mv "$RUN_DIR/answer_repaired.md" "$RUN_DIR/answer.md"
        set +e
        "$PYTHON_BIN" "$REPO_DIR/backend/scripts/verify_citations.py" \
          --answer "$RUN_DIR/answer.md" --events "$RUN_DIR/events.jsonl" \
          --json --annotate > "$RUN_DIR/integrity.json" 2> "$RUN_DIR/integrity.log"
        INTEGRITY_EXIT=$?
        set -e
        ANNOTATED=1
        if [[ "$INTEGRITY_EXIT" -eq 0 ]]; then
          REPAIR_STATUS=fixed
        else
          REPAIR_STATUS=still_partial
        fi
      else
        rm -f "$RUN_DIR/answer_repaired.md" "$RUN_DIR/events_repair_norm.jsonl"
        REPAIR_STATUS=failed_empty
      fi
    else
      REPAIR_STATUS="failed_exit_${REPAIR_EXIT}"
    fi
    DURATION=$(( $(date +%s) - START_EPOCH ))
    TOOL_CALLS="$("$PYTHON_BIN" -c 'import json,sys; from pathlib import Path; sys.path.insert(0,str(Path.cwd()/"backend")); from src.utils.scout_evidence import tool_calls; print(len(tool_calls([json.loads(line) for line in sys.stdin if line.strip()])))' < "$RUN_DIR/events.jsonl")"
  fi
fi

if [[ "$INTEGRITY_EXIT" -ne 0 && "$ANNOTATED" -eq 0 && -s "$RUN_DIR/integrity.json" ]]; then
  set +e
  "$PYTHON_BIN" "$REPO_DIR/backend/scripts/verify_citations.py" \
    --answer "$RUN_DIR/answer.md" --events "$RUN_DIR/events.jsonl" \
    --json --annotate > "$RUN_DIR/integrity.json" 2> "$RUN_DIR/integrity.log"
  INTEGRITY_EXIT=$?
  set -e
fi
INTEGRITY_SUMMARY="$(tail -n 1 "$RUN_DIR/integrity.log" 2>/dev/null || true)"

{
  printf 'question: %s\n' "$*"
  printf 'agent: %s\n' "$SCOUT_AGENT"
  printf 'started_epoch: %s\n' "$START_EPOCH"
  printf 'duration_seconds: %s\n' "$DURATION"
  printf 'engine_exit: %s\n' "$ENGINE_EXIT"
  printf 'engine: %s\n' "$SCOUT_ENGINE"
  if [[ "$SCOUT_ENGINE" == sol ]]; then
    printf 'model: gpt-6.1-sol\nreasoning: low\nservice_tier_requested: fast\n'
  elif [[ "$SCOUT_ENGINE" == glm ]]; then
    printf 'model: %s\n' "$SCOUT_MODEL"
  fi
  printf 'tool_calls: %s\n' "$TOOL_CALLS"
  printf 'integrity_exit: %s\n' "$INTEGRITY_EXIT"
  printf 'filter_exit: %s\n' "$FILTER_EXIT"
  printf 'repair_status: %s\n' "$REPAIR_STATUS"
  printf 'integrity: %s\n' "$INTEGRITY_SUMMARY"
} > "$RUN_DIR/meta.txt"

STATUS=completed
if [[ "$ENGINE_EXIT" -ne 0 ]]; then STATUS=error
elif [[ "$FILTER_EXIT" -ne 0 || "$INTEGRITY_EXIT" -ne 0 ]]; then STATUS=partial
fi
REPAIR_NOTE=""
if [[ "$REPAIR_STATUS" != "none" ]]; then
  REPAIR_NOTE=", repair=${REPAIR_STATUS}"
fi
echo "# scout-run: ${DURATION}s, agent=${SCOUT_AGENT}, engine=${SCOUT_ENGINE}, exit=${ENGINE_EXIT}, tool_calls=${TOOL_CALLS}, integrity_exit=${INTEGRITY_EXIT}, status=${STATUS}${REPAIR_NOTE} ${INTEGRITY_SUMMARY}, artifacts=${RUN_DIR}" >&2

if [[ -s "$RUN_DIR/answer.md" ]]; then
  if [[ "$ENGINE_EXIT" -ne 0 ]]; then
    printf '# WARNING: scout engine failed (exit %s); this answer is partial.\n\n' "$ENGINE_EXIT"
  fi
  cat "$RUN_DIR/answer.md"
  if [[ "$ENGINE_EXIT" -ne 0 ]]; then exit "$ENGINE_EXIT"; fi
  if [[ "$FILTER_EXIT" -ne 0 ]]; then exit "$FILTER_EXIT"; fi
  if [[ "$INTEGRITY_EXIT" -ne 0 ]]; then exit 4; fi
elif [[ "$ENGINE_EXIT" -ne 0 ]]; then
  echo "scout: engine failed (exit ${ENGINE_EXIT}); events at ${RUN_DIR}/events.jsonl" >&2
  exit "$ENGINE_EXIT"
else
  echo "scout: empty answer (agent produced no text); events at ${RUN_DIR}/events.jsonl" >&2
  exit 3
fi
