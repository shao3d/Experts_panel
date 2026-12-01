"""The CLI must not turn partial engine output into a successful result."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT=Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('engine_exit,finished,integrity_exit,expected',[(0,True,0,0),(124,True,0,124),(0,False,0,3),(0,True,1,4)])
@pytest.mark.parametrize('engine_name',['sol','bunny','glm'])
def test_wrapper_preserves_failure_status(tmp_path,engine_exit,finished,integrity_exit,expected,engine_name):
    scripts=tmp_path/'scripts'; scripts.mkdir()
    backend=tmp_path/'backend'; (backend/'scripts').mkdir(parents=True)
    (backend/'.venv/bin').mkdir(parents=True)
    (backend/'.venv/bin/python').symlink_to(shutil.which('python3'))
    shutil.copy(ROOT/'scripts/expert_scout.sh',scripts/'expert_scout.sh')
    shutil.copy(ROOT/'scripts/expert_scout_filter.py',scripts/'expert_scout_filter.py')
    shutil.copy(ROOT/'scripts/expert_scout_codex.py',scripts/'expert_scout_codex.py')
    (tmp_path/'.opencode/agents').mkdir(parents=True)
    shutil.copy(ROOT/'.opencode/agents/expert-scout.md',tmp_path/'.opencode/agents/expert-scout.md')
    shutil.copytree(ROOT/'backend/src/utils',backend/'src/utils',ignore=shutil.ignore_patterns('__pycache__'))
    (backend/'scripts/verify_citations.py').write_text(f'raise SystemExit({integrity_exit})\n')
    engine=tmp_path/'engine'
    text_event={'type':'item.completed','item':{'type':'agent_message','text':'Test answer'}} if engine_name=='sol' else {'type':'text','part':{'text':'Test answer'}}
    finish_event={'type':'turn.completed'} if engine_name=='sol' else {'type':'step_finish','part':{'reason':'stop'}}
    import json
    engine.write_text('#!/usr/bin/env python3\nimport json,os,sys\n'+
                      'open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"engine-args.txt"),"w").write("\\n".join(sys.argv[1:]))\n'+
                      f'print({json.dumps(text_event)!r})\n'+
                      (f'print({json.dumps(finish_event)!r})\n' if finished else '')+
                      f'raise SystemExit({engine_exit})\n')
    engine.chmod(0o700)
    proc=subprocess.run(['bash',str(scripts/'expert_scout.sh'),'Synthetic question'],env={**os.environ,'EXPERT_SCOUT_ENGINE':engine_name,'OPENCODE_BIN':str(engine),'CODEX_BIN':str(engine)},capture_output=True,text=True)
    # OpenCode 2 streams end with the answer text and no terminal event; the
    # wrapper normalizes that to a completed turn (ensure_turn_completed), so
    # the v1 "unfinished" failure only applies to explicit-terminal engines.
    if engine_name!='sol' and (engine_exit,finished,integrity_exit)==(0,False,0):
        expected=0
    assert proc.returncode==expected,proc.stderr
    assert 'Test answer' in proc.stdout
    assert ('status=completed' in proc.stderr)==(expected==0)
    if engine_name=='glm':
        args=(tmp_path/'engine-args.txt').read_text()
        assert '--model' in args and 'commandcode/z-ai/glm-5.3-flash' in args


def test_wrapper_openv2_stream_without_answer_still_unfinished(tmp_path):
    """A clean OpenCode 2 exit with no answer text must stay a failure."""
    scripts=tmp_path/'scripts'; scripts.mkdir()
    backend=tmp_path/'backend'; (backend/'scripts').mkdir(parents=True)
    (backend/'.venv/bin').mkdir(parents=True)
    (backend/'.venv/bin/python').symlink_to(shutil.which('python3'))
    shutil.copy(ROOT/'scripts/expert_scout.sh',scripts/'expert_scout.sh')
    shutil.copy(ROOT/'scripts/expert_scout_filter.py',scripts/'expert_scout_filter.py')
    shutil.copytree(ROOT/'backend/src/utils',backend/'src/utils',ignore=shutil.ignore_patterns('__pycache__'))
    (tmp_path/'.opencode/agents').mkdir(parents=True)
    shutil.copy(ROOT/'.opencode/agents/expert-scout.md',tmp_path/'.opencode/agents/expert-scout.md')
    (backend/'scripts/verify_citations.py').write_text('raise SystemExit(0)\n')
    engine=tmp_path/'engine'
    engine.write_text('#!/usr/bin/env python3\n'
                      'print(\'{"type":"step_start","part":{}}\')\n'
                      'raise SystemExit(0)\n')
    engine.chmod(0o700)
    proc=subprocess.run(['bash',str(scripts/'expert_scout.sh'),'Synthetic question'],env={**os.environ,'EXPERT_SCOUT_ENGINE':'glm','OPENCODE_BIN':str(engine)},capture_output=True,text=True)
    assert proc.returncode==3,proc.stderr
    assert 'empty answer' in proc.stderr


def test_wrapper_default_engine_is_glm(tmp_path):
    scripts=tmp_path/'scripts'; scripts.mkdir()
    backend=tmp_path/'backend'; (backend/'scripts').mkdir(parents=True)
    (backend/'.venv/bin').mkdir(parents=True)
    (backend/'.venv/bin/python').symlink_to(shutil.which('python3'))
    shutil.copy(ROOT/'scripts/expert_scout.sh',scripts/'expert_scout.sh')
    shutil.copy(ROOT/'scripts/expert_scout_filter.py',scripts/'expert_scout_filter.py')
    (tmp_path/'.opencode/agents').mkdir(parents=True)
    shutil.copy(ROOT/'.opencode/agents/expert-scout.md',tmp_path/'.opencode/agents/expert-scout.md')
    shutil.copytree(ROOT/'backend/src/utils',backend/'src/utils',ignore=shutil.ignore_patterns('__pycache__'))
    (backend/'scripts/verify_citations.py').write_text('raise SystemExit(0)\n')
    import json
    engine=tmp_path/'engine'
    engine.write_text('#!/usr/bin/env python3\nimport json\n'+
                      'print(json.dumps({"type":"text","part":{"text":"Test answer"}}))\n'+
                      'print(json.dumps({"type":"step_finish","part":{"reason":"stop"}}))\n')
    engine.chmod(0o700)
    env={key:value for key,value in os.environ.items() if key!='EXPERT_SCOUT_ENGINE'}
    proc=subprocess.run(['bash',str(scripts/'expert_scout.sh'),'Synthetic question'],
                        env={**env,'OPENCODE_BIN':str(engine)},capture_output=True,text=True)
    assert proc.returncode==0,proc.stderr
    meta=next((tmp_path/'output/scout_runs').glob('*/meta.txt')).read_text()
    assert 'engine: glm' in meta
    assert 'model: commandcode/z-ai/glm-5.3-flash' in meta


def _setup_wrapper_sandbox(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    backend = tmp_path / "backend"
    (backend / "scripts").mkdir(parents=True)
    (backend / ".venv/bin").mkdir(parents=True)
    (backend / ".venv/bin/python").symlink_to(shutil.which("python3"))
    shutil.copy(ROOT / "scripts/expert_scout.sh", scripts / "expert_scout.sh")
    shutil.copy(ROOT / "scripts/expert_scout_filter.py", scripts / "expert_scout_filter.py")
    (tmp_path / ".opencode/agents").mkdir(parents=True)
    shutil.copy(ROOT / ".opencode/agents/expert-scout.md", tmp_path / ".opencode/agents/expert-scout.md")
    shutil.copytree(ROOT / "backend/src/utils", backend / "src/utils", ignore=shutil.ignore_patterns("__pycache__"))
    return scripts, backend


def test_wrapper_auto_repair_fixes_partial_in_same_session(tmp_path):
    import json

    scripts, backend = _setup_wrapper_sandbox(tmp_path)
    (backend / "scripts/verify_citations.py").write_text(
        """
import argparse, json, sys
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument("--answer", required=True)
p.add_argument("--events")
p.add_argument("--json", action="store_true")
p.add_argument("--annotate", action="store_true")
args = p.parse_args()
text = Path(args.answer).read_text(encoding="utf-8")
if "BAD_QUOTE" in text:
    report = {
        "status": "partial", "keys_total": 1, "keys_missing": [],
        "keys_unread": [], "keys_incomplete": [], "incomplete_offsets": {},
        "quotes_total": 1, "quotes_unverified": ["BAD_QUOTE_LONG_ENOUGH_FOR_CHECK"],
        "quote_issues": [{"quote": "BAD_QUOTE_LONG_ENOUGH_FOR_CHECK", "reason": "unverified", "bound_key": "video_hub:1"}],
        "tool_loops": [], "verification_error": None, "uncited_answer": False,
        "catalog_only_run": False, "unfinished_run": False,
    }
    print("# integrity: keys=1 missing=0 quotes=1 unverified=1 loops=0 unread=0 incomplete=0 status=partial", file=sys.stderr)
    print(json.dumps(report))
    if args.annotate:
        Path(args.answer).write_text("# WARNING: bad\\n\\n" + text, encoding="utf-8")
    raise SystemExit(1)
report = {
    "status": "completed", "keys_total": 1, "keys_missing": [],
    "keys_unread": [], "keys_incomplete": [], "incomplete_offsets": {},
    "quotes_total": 0, "quotes_unverified": [], "quote_issues": [],
    "tool_loops": [], "verification_error": None, "uncited_answer": False,
    "catalog_only_run": False, "unfinished_run": False,
}
print("# integrity: keys=1 missing=0 quotes=0 unverified=0 loops=0 unread=0 incomplete=0 status=completed", file=sys.stderr)
print(json.dumps(report))
raise SystemExit(0)
""",
        encoding="utf-8",
    )
    engine = tmp_path / "engine"
    engine.write_text(
        """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
log = Path(__file__).parent / "calls.jsonl"
with log.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
if "--session" in sys.argv:
    print(json.dumps({"type": "text", "sessionID": "ses_abc123", "part": {"messageID": "m2", "text": "Fixed clean answer video_hub:1"}}))
else:
    print(json.dumps({"type": "text", "sessionID": "ses_abc123", "part": {"messageID": "m1", "text": "Draft with BAD_QUOTE video_hub:1"}}))
""",
        encoding="utf-8",
    )
    engine.chmod(0o700)
    proc = subprocess.run(
        ["bash", str(scripts / "expert_scout.sh"), "Test question"],
        env={**os.environ, "EXPERT_SCOUT_ENGINE": "glm", "OPENCODE_BIN": str(engine)},
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "Fixed clean answer video_hub:1" in proc.stdout
    assert "status=completed, repair=fixed" in proc.stderr
    calls = [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]
    assert len(calls) == 2
    assert "--session" in calls[1] and "ses_abc123" in calls[1]
    assert "BAD_QUOTE_LONG_ENOUGH_FOR_CHECK" in calls[1][-1]


def test_wrapper_skips_auto_repair_on_tool_loops(tmp_path):
    import json

    scripts, backend = _setup_wrapper_sandbox(tmp_path)
    (backend / "scripts/verify_citations.py").write_text(
        """
import argparse, json, sys
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument("--answer", required=True)
p.add_argument("--events")
p.add_argument("--json", action="store_true")
p.add_argument("--annotate", action="store_true")
args = p.parse_args()
report = {
    "status": "partial", "keys_total": 1, "keys_missing": [],
    "keys_unread": ["video_hub:1"], "keys_incomplete": [], "incomplete_offsets": {},
    "quotes_total": 0, "quotes_unverified": [], "quote_issues": [],
    "tool_loops": [{"tool": "scout", "calls": 3, "args": "{}"}],
    "verification_error": None, "uncited_answer": False,
    "catalog_only_run": False, "unfinished_run": False,
}
print("# integrity: status=partial", file=sys.stderr)
print(json.dumps(report))
if args.annotate:
    text = Path(args.answer).read_text(encoding="utf-8")
    Path(args.answer).write_text("# WARNING: repeated tool calls\\n\\n" + text, encoding="utf-8")
raise SystemExit(1)
""",
        encoding="utf-8",
    )
    engine = tmp_path / "engine"
    engine.write_text(
        """#!/usr/bin/env python3
import json, sys
from pathlib import Path
with (Path(__file__).parent / "calls.jsonl").open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
print(json.dumps({"type": "text", "sessionID": "ses_loop", "part": {"messageID": "m1", "text": "Loop answer video_hub:1"}}))
""",
        encoding="utf-8",
    )
    engine.chmod(0o700)
    proc = subprocess.run(
        ["bash", str(scripts / "expert_scout.sh"), "Test question"],
        env={**os.environ, "EXPERT_SCOUT_ENGINE": "glm", "OPENCODE_BIN": str(engine)},
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 4, proc.stderr
    assert "# WARNING:" in proc.stdout
    calls = [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]
    assert len(calls) == 1


def test_wrapper_auto_repair_empty_turn_falls_back_to_pass1(tmp_path):
    """If the repair turn emits no text, keep pass 1 annotated as partial instead of reusing pass 1 as repaired."""
    scripts, backend = _setup_wrapper_sandbox(tmp_path)
    (backend / "scripts/verify_citations.py").write_text(
        """
import argparse, json, sys
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument("--answer", required=True)
p.add_argument("--events")
p.add_argument("--json", action="store_true")
p.add_argument("--annotate", action="store_true")
args = p.parse_args()
report = {
    "status": "partial", "keys_total": 1, "keys_missing": [],
    "keys_unread": ["video_hub:1"], "keys_incomplete": [], "incomplete_offsets": {},
    "quotes_total": 0, "quotes_unverified": [], "quote_issues": [],
    "tool_loops": [], "verification_error": None, "uncited_answer": False,
    "catalog_only_run": False, "unfinished_run": False,
}
print("# integrity: status=partial", file=sys.stderr)
print(json.dumps(report))
if args.annotate:
    text = Path(args.answer).read_text(encoding="utf-8")
    Path(args.answer).write_text("# WARNING: sources not opened: video_hub:1\\n\\n" + text, encoding="utf-8")
raise SystemExit(1)
""",
        encoding="utf-8",
    )
    engine = tmp_path / "engine"
    engine.write_text(
        """#!/usr/bin/env python3
import json, sys
if "--session" in sys.argv:
    # Repair turn emits only step_start with no text
    print(json.dumps({"type": "step_start", "sessionID": "ses_empty", "part": {}}))
else:
    print(json.dumps({"type": "text", "sessionID": "ses_empty", "part": {"messageID": "m1", "text": "Pass 1 draft video_hub:1"}}))
    print(json.dumps({"type": "step_finish", "sessionID": "ses_empty", "part": {"reason": "stop"}}))
""",
        encoding="utf-8",
    )
    engine.chmod(0o700)
    proc = subprocess.run(
        ["bash", str(scripts / "expert_scout.sh"), "Test question"],
        env={**os.environ, "EXPERT_SCOUT_ENGINE": "glm", "OPENCODE_BIN": str(engine)},
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 4, proc.stderr
    assert "repair=failed_empty" in proc.stderr
    assert "# WARNING: sources not opened: video_hub:1" in proc.stdout
    assert "Pass 1 draft video_hub:1" in proc.stdout
