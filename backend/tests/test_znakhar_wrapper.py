#!/usr/bin/env python3
"""Wrapper-level tests for the Znakhar launch profile.

A fake OPENCODE_BIN records its argv and emits valid OpenCode 2 JSONL events,
so these tests exercise the real shell wrapper, event filter, integrity gate,
and one-step auto-repair without any live model or corpus writes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WRAPPER = REPO_ROOT / "scripts" / "expert_scout.sh"
ZNAKHAR = REPO_ROOT / "scripts" / "znakhar.sh"

FAKE_OPENCODE = r'''#!{python}
import json
import os
import sys
from pathlib import Path

argv = sys.argv[1:]
log = Path(os.environ["FAKE_OPENCODE_LOG"])
with log.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(argv, ensure_ascii=False) + "\n")

if "--session" in argv:
    content = "AI agents in production need an eval loop. Synthetic fixture source."
    show_payload = [
        {{
            "source_key": "refat:101",
            "created_at": "2026-05-01 12:00:00",
            "content": content,
            "content_chars": len(content),
            "content_offset": 0,
        }}
    ]
    events = [
        {{"type": "session", "sessionID": "session-znakhar"}},
        {{
            "type": "tool_use",
            "part": {{
                "tool": "scout",
                "state": {{
                    "input": {{"command": "show", "source_keys": ["refat:101"]}},
                    "status": "completed",
                    "output": json.dumps(show_payload, ensure_ascii=False),
                }},
            }},
        }},
        {{
            "type": "text",
            "part": {{
                "messageID": "m-repair",
                "text": "Практика: агенты в проде требуют eval-контура (refat:101).",
            }},
        }},
    ]
elif os.environ.get("FAKE_OPENCODE_MODE") == "uncited":
    events = [
        {{"type": "session", "sessionID": "session-znakhar"}},
        {{
            "type": "tool_use",
            "part": {{
                "tool": "scout",
                "state": {{
                    "input": {{"command": "search", "query": "tool calling production"}},
                    "status": "completed",
                    "output": json.dumps({{"status": "completed", "results": []}}),
                }},
            }},
        }},
        {{
            "type": "text",
            "part": {{
                "messageID": "m-pass1",
                "text": "Вопрос требует проверки источников, но ответ пока без ключей.",
            }},
        }},
    ]
else:
    events = [
        {{"type": "session", "sessionID": "session-catalog"}},
        {{
            "type": "tool_use",
            "part": {{
                "tool": "scout",
                "state": {{
                    "input": {{"command": "experts"}},
                    "status": "completed",
                    "output": "fixture experts catalog",
                }},
            }},
        }},
        {{
            "type": "text",
            "part": {{"messageID": "m-catalog", "text": "Каталог ИИ-экспертов получен."}},
        }},
    ]

for event in events:
    print(json.dumps(event, ensure_ascii=False))
'''


def _write_fake_opencode(tmp_path: Path) -> tuple[Path, Path]:
    log = tmp_path / "opencode-argv.jsonl"
    script = tmp_path / "fake-opencode"
    script.write_text(FAKE_OPENCODE.format(python=sys.executable), encoding="utf-8")
    script.chmod(0o755)
    return script, log


def _wrapper_env(tmp_path: Path, *, mode: str = "catalog") -> tuple[dict[str, str], Path, Path]:
    fake, log = _write_fake_opencode(tmp_path)
    runs = tmp_path / "runs"
    env = os.environ.copy()
    env.pop("EXPERT_SCOUT_AGENT", None)
    env.update(
        {
            "OPENCODE_BIN": str(fake),
            "FAKE_OPENCODE_LOG": str(log),
            "FAKE_OPENCODE_MODE": mode,
            "EXPERT_SCOUT_ENGINE": "glm",
            "EXPERT_SCOUT_PYTHON": sys.executable,
            "EXPERT_SCOUT_RUNS_DIR": str(runs),
            "EXPERT_SCOUT_AUTO_REPAIR": "1",
            "EXPERT_SCOUT_TIMEOUT": "120",
        }
    )
    return env, log, runs


def _calls(log: Path) -> list[list[str]]:
    if not log.exists():
        return []
    return [
        json.loads(line)
        for line in log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _agent(argv: list[str]) -> str | None:
    if "--agent" not in argv:
        return None
    return argv[argv.index("--agent") + 1]


def _run(script: Path, question: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [str(script), question],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


def test_default_wrapper_uses_expert_scout_agent_and_custom_runs_dir(tmp_path):
    env, log, runs = _wrapper_env(tmp_path)

    proc = _run(WRAPPER, "Что нового в tool calling?", env)

    assert proc.returncode == 0, proc.stderr
    calls = _calls(log)
    assert len(calls) == 1
    assert calls[0][:1] == ["run"]
    assert _agent(calls[0]) == "expert-scout"

    run_dirs = sorted(path for path in runs.iterdir() if path.is_dir())
    assert len(run_dirs) == 1
    run_dir = run_dirs[0]
    assert (run_dir / "question.txt").read_text(encoding="utf-8").strip() == (
        "Что нового в tool calling?"
    )
    for artifact in ("events.jsonl", "answer.md", "integrity.json", "meta.txt"):
        assert (run_dir / artifact).exists(), artifact
    meta = (run_dir / "meta.txt").read_text(encoding="utf-8")
    assert "agent: expert-scout" in meta
    assert "Каталог ИИ-экспертов получен." in proc.stdout
    assert f"artifacts={run_dir}" in proc.stderr


def test_znakhar_repairs_with_the_same_agent_and_session(tmp_path):
    env, log, runs = _wrapper_env(tmp_path, mode="uncited")

    proc = _run(ZNAKHAR, "Как чинить tool calling в проде?", env)

    assert proc.returncode == 0, proc.stderr
    calls = _calls(log)
    assert len(calls) == 2, calls
    assert [_agent(call) for call in calls] == ["znakhar", "znakhar"]

    repair = calls[1]
    assert "--session" in repair
    assert repair[repair.index("--session") + 1] == "session-znakhar"
    assert "--agent" in repair
    assert "refat:101" in proc.stdout

    run_dirs = sorted(path for path in runs.iterdir() if path.is_dir())
    assert len(run_dirs) == 1
    run_dir = run_dirs[0]
    meta = (run_dir / "meta.txt").read_text(encoding="utf-8")
    assert "agent: znakhar" in meta
    assert "repair_status: fixed" in meta
    assert (run_dir / "answer_pass1.md").exists()
    assert (run_dir / "repair_prompt.txt").read_text(encoding="utf-8").strip()
    assert "tool_calls:" in meta


def test_invalid_agent_is_rejected_before_opencode_starts(tmp_path):
    env, log, runs = _wrapper_env(tmp_path)
    env["EXPERT_SCOUT_AGENT"] = "evil"

    proc = _run(WRAPPER, "Что нового в tool calling?", env)

    assert proc.returncode == 2
    assert "EXPERT_SCOUT_AGENT must be expert-scout or znakhar" in proc.stderr
    assert _calls(log) == []
    assert not runs.exists() or not any(runs.iterdir())


def test_znakhar_usage_on_empty_question(tmp_path):
    env, log, runs = _wrapper_env(tmp_path)

    proc = _run(ZNAKHAR, "   ", env)

    assert proc.returncode == 2
    assert 'usage: znakhar.sh "<question>"' in proc.stderr
    assert _calls(log) == []
    assert not runs.exists() or not any(runs.iterdir())


def test_znakhar_rejects_sol_engine_fail_closed(tmp_path):
    env, log, runs = _wrapper_env(tmp_path)
    env["EXPERT_SCOUT_ENGINE"] = "sol"

    proc = _run(ZNAKHAR, "Что нового в tool calling?", env)

    assert proc.returncode == 2
    assert "EXPERT_SCOUT_AGENT=znakhar is not supported with EXPERT_SCOUT_ENGINE=sol" in proc.stderr
    assert _calls(log) == []
    assert not runs.exists() or not any(runs.iterdir())
