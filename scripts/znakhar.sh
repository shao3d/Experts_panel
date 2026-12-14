#!/usr/bin/env bash
# Znakhar wrapper: the AI-corpus profile of the read-only Expert Scout.
# Runs the same hardened VM wrapper with the znakhar agent and its own runs dir.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ $# -lt 1 || -z "${1// }" ]]; then
  echo "usage: znakhar.sh \"<question>\"" >&2
  exit 2
fi

export EXPERT_SCOUT_AGENT=znakhar
export EXPERT_SCOUT_RUNS_DIR="${EXPERT_SCOUT_RUNS_DIR:-$REPO_DIR/output/znakhar_runs}"

exec "$REPO_DIR/scripts/expert_scout.sh" "$@"
