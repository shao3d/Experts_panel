"""Deterministic citation/loop verifier tests (improvement: no LLM grading)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
VERIFY_PATH = BACKEND / "scripts" / "verify_citations.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def verifier():
    return _load_module("verify_citations_under_test", VERIFY_PATH)


def test_extract_keys_filters_url_ports(verifier):
    keys = verifier.extract_keys("см. acidcrunch:1335 и localhost:56444, video_hub:47")
    assert keys == ["acidcrunch:1335", "video_hub:47"]


def test_extract_quotes_min_length(verifier):
    answer = 'Короткая «мало» и дословная «Extreme zoom in x 100 это достаточная цитата»'
    quotes = verifier.extract_quotes(answer)
    assert len(quotes) == 1
    assert "Extreme zoom" in quotes[0]


def test_quote_matching_ok_unverified_ellipsis(verifier):
    sources = {"a:1": "here is the Extreme zoom in x 100 text and more words after it and more words here done"}
    assert verifier.quote_in_sources("Extreme zoom in x 100 text and more", sources) == "ok"
    assert verifier.quote_in_sources("совсем другая цитата про кошки и молоко", sources) == "unverified"
    ellipsis = "Extreme zoom in x 100 text … words after it and more words here"
    assert verifier.quote_in_sources(ellipsis, sources) == "ok"
    assert verifier.quote_in_sources("мало", sources) == "skipped"


def test_quote_fragments_cannot_cross_sources_or_reverse_order(verifier):
    sources = {'a:1':'First long fragment about lighting', 'b:2':'Second long fragment about movement'}
    assert verifier.quote_in_sources('First long fragment about lighting … Second long fragment about movement',sources) == 'unverified'
    assert verifier.quote_in_sources('movement … lighting', {'a:1':'lighting comes before movement'}) == 'skipped'
    assert verifier.quote_in_sources('Second long fragment about movement … First long fragment about lighting',
                                     {'a:1':'First long fragment about lighting. Second long fragment about movement'}) == 'unverified'


def test_quote_must_match_its_local_source_and_not_summary(verifier):
    text = 'Exact primary source words about camera movement'
    sources = {'video_hub:1':text, 'video_hub:2':'Different words'}
    answer = f'«{text}» — video_hub:2.\n\nOther source: video_hub:1.'
    assert verifier.bound_quote_status(answer,sources)[text] == 'unverified'
    assert verifier.quote_in_sources(text, {'video_hub:1':f'TITLE: title\nSUMMARY: {text}\n---\nCONTENT:\nActual different words'}) == 'unverified'
    assert verifier.extract_quotes(f'“{text}”') == [text]


def test_table_quote_is_bound_to_its_row_not_closer_neighbor(verifier):
    quote='копировать траекторию камеры'
    sources={'acidcrunch:1320':'Different source', 'acidcrunch:1276':f'— {quote}'}
    answer=f'| Other | acidcrunch:1320 |\n| «{quote}» plus a lengthy explanation of limitations and testing | acidcrunch:1276 |'
    assert verifier.bound_quote_status(answer,sources)[quote]=='ok'
    wrong=answer.replace('acidcrunch:1276','acidcrunch:1320')
    assert verifier.bound_quote_status(wrong,sources)[quote]=='unverified'


@pytest.mark.parametrize('marker', ['-', '*', '+', '1.', '1)'])
def test_list_quote_is_bound_to_its_item(verifier, marker):
    quote = 'Exact camera path and lighting instruction'
    sources = {'video_hub:1': 'Different source', 'video_hub:2': quote}
    answer = (f'{marker} Previous item video_hub:1\n'
              f'{marker} “{quote}” with a long explanation of the source limitations.\n'
              '  Continuation with its citation: video_hub:2')
    assert verifier.bound_quote_status(answer, sources)[quote] == 'ok'
    wrong = answer.replace('video_hub:2', 'video_hub:1')
    assert verifier.bound_quote_status(wrong, sources)[quote] == 'unverified'
    unbound = answer.replace('video_hub:2', '') + '\n- Next item video_hub:2'
    assert verifier.bound_quote_status(unbound, sources)[quote] == 'unbound'


@pytest.mark.parametrize('returncode,output', [(1,'[]'),(0,'invalid'),(0,'[]')])
def test_source_lookup_cannot_silently_drop_keys(verifier, monkeypatch, returncode, output):
    monkeypatch.setattr(verifier.subprocess,'run',lambda *args,**kwargs: subprocess.CompletedProcess([],returncode,output,''))
    with pytest.raises(RuntimeError):
        verifier.fetch_sources(['video_hub:1'])


def test_preview_or_failed_show_never_validates_citation(verifier):
    source = {'source_key':'video_hub:1','content':'actual primary text','content_chars':19}
    def event(command,status='completed'):
        return {'type':'tool_use','part':{'tool':'scout','state':{'status':status,'input':{'command':command},'output':json.dumps([source])}}}
    stop = {'type':'step_finish','part':{'reason':'stop'}}
    for events in ([event('digest'),stop],[event('show','failed'),stop]):
        report = verifier.assess_answer('Answer video_hub:1',events,lookup_unread=False)
        assert report['status']=='partial' and report['keys_unread']==['video_hub:1']
    assert verifier.assess_answer('Answer video_hub:1',[event('show'),stop],lookup_unread=False)['status']=='completed'


def test_absence_needs_successful_searches_and_finished_run(verifier):
    answer='Не нашёл подтверждений в проверенных источниках.'
    def event(command,status='completed',query=''):
        return {'type':'tool_use','part':{'tool':'scout','state':{'status':status,'input':{'command':command,'query':query},'output':'{}'}}}
    events=[event('search',query=str(i)) for i in range(3)]+[event('digest')]
    assert verifier.assess_answer(answer,events,lookup_unread=False)['status']=='partial'
    events.append({'type':'step_finish','part':{'reason':'stop'}})
    assert verifier.assess_answer(answer,events,lookup_unread=False)['status']=='completed'
    events[0]=event('search','failed')
    assert verifier.assess_answer(answer,events,lookup_unread=False)['status']=='partial'


def test_roster_catalog_run_allows_keyless_answer(verifier):
    """Roster/catalog answers (experts/videos tools) carry no source keys."""
    def event(command):
        return {'type':'tool_use','part':{'tool':'scout','state':{'status':'completed','input':{'command':command},'output':'{}'}}}
    stop = {'type':'step_finish','part':{'reason':'stop'}}
    roster = 'В корпусе 28 источников-экспертов: acidcrunch, cgevent и другие.'
    events = [event('experts'), stop]
    report = verifier.assess_answer(roster, events, lookup_unread=False)
    assert report['status'] == 'completed'
    assert report['catalog_only_run'] is True and report['uncited_answer'] is False
    # Any content command restores the strict rule: corpus claims need citations.
    events = [event('experts'), event('search'), stop]
    strict = verifier.assess_answer(roster, events, lookup_unread=False)
    assert strict['status'] == 'partial' and strict['catalog_only_run'] is False


def test_matrix_map_is_navigation_and_never_grounds_a_keyless_answer(verifier):
    """The Knowledge Matrix is navigation, not a catalog the answer may cite."""
    def event(command):
        return {'type':'tool_use','part':{'tool':'scout','state':{'status':'completed','input':{'command':command},'output':'{}'}}}
    stop = {'type':'step_finish','part':{'reason':'stop'}}
    answer = 'Матрица Знаний — навигационная карта доменов и ячеек.'
    report = verifier.assess_answer(
        answer, [event('matrix_map'), stop], lookup_unread=False
    )
    assert report['status'] == 'partial'
    assert report['uncited_answer'] is True
    assert report['catalog_only_run'] is False


def test_detect_loops_flags_three_identical_calls(verifier, tmp_path):
    def ev(args, typ="tool_use"):
        return {"type": typ, "part": {"type": "tool", "tool": "scout", "state": {"input": args}}}

    events = [
        ev({"command": "search", "query": "x"}),
        ev({"command": "search", "query": "x"}),
        ev({"command": "search", "query": "x"}),
        ev({"command": "search", "query": "x"}, typ="tool"),  # result mirror, must not double-count
        ev({"command": "show", "source_keys": ["a:1"]}),
    ]
    path = tmp_path / "events.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
    loops = verifier.detect_loops(path)
    assert len(loops) == 1
    assert loops[0]["tool"] == "scout" and loops[0]["calls"] == 3

    events = events[:2]
    path.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
    assert verifier.detect_loops(path) == []


@pytest.mark.parametrize("matching_quote", [True, False])
def test_fixture_key_and_quote_validation(verifier, tmp_path, monkeypatch, capsys, matching_quote):
    """CLI validation accepts source text and rejects a fabricated quote offline."""
    quote = "Exact synthetic source words about camera movement"
    source_text = quote if matching_quote else "A different primary source about lighting"
    calls = []

    def lookup(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, json.dumps([
            {"source_key": "fixture_author:1", "content": source_text},
        ]), "")

    monkeypatch.setattr(verifier.subprocess, "run", lookup)
    answer = tmp_path / "answer.md"
    answer.write_text(f"Source fixture_author:1 — «{quote}».", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["verify", "--answer", str(answer), "--json"])
    assert verifier.main() == (0 if matching_quote else 1)
    report = json.loads(capsys.readouterr().out)
    assert report["keys_missing"] == []
    assert report["quotes_unverified"] == ([] if matching_quote else [quote])
    assert len(calls) == 1
    assert calls[0][2:] == ["show", "fixture_author:1", "--comments-limit", "0", "--json"]


def test_hallucinated_key_fails_and_annotates(verifier, tmp_path, monkeypatch, capsys):
    """A missing source must fail and annotate the answer without a live DB."""
    def lookup(command, **kwargs):
        assert command[2:] == ["show", "video_hub:47", "--comments-limit", "0", "--json"]
        return subprocess.CompletedProcess(command, 0, json.dumps([
            {"source_key": "video_hub:47", "error": "not_found"},
        ]), "")

    monkeypatch.setattr(verifier.subprocess, "run", lookup)
    answer = tmp_path / "answer.md"
    original = "Ключ `video_hub:47` я выдумал."
    answer.write_text(original, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["verify", "--answer", str(answer), "--annotate"])
    assert verifier.main() == 1
    assert "MISSING KEY: video_hub:47" in capsys.readouterr().out
    text = answer.read_text(encoding="utf-8")
    assert text.startswith("# WARNING:") and original in text


# ============================================================================
# expert:msg#c<comment_id> citations
# ============================================================================

Q_COMMUNITY = "Community comment about exact camera movement and lighting"
Q_AUTHOR = "Author comment about the exact lens choice for the scene"
Q_FAKE = "Completely fabricated words that never appeared in any comment"


def _comment(comment_id, text, *, is_author):
    return {
        "comment_id": comment_id,
        "text": text,
        "author": "Author" if is_author else "Community",
        "created_at": "2026-01-01 00:00:00",
        "is_author": is_author,
        "evidence_role": "author" if is_author else "community",
    }


def _show_event(key, comments=(), content="primary post text", status="completed"):
    source = {
        "source_key": key,
        "content": content,
        "content_offset": 0,
        "content_chars": len(content),
        "comments": list(comments),
    }
    return {
        "type": "tool_use",
        "part": {
            "tool": "scout",
            "state": {
                "status": status,
                "input": {"command": "show"},
                "output": json.dumps([source]),
            },
        },
    }


STOP = {"type": "step_finish", "part": {"reason": "stop"}}


def test_extract_comment_keys_is_unique_and_keeps_parent_keys(verifier):
    answer = (
        "См. expert:1#c7, expert:2#c9 и снова expert:1#c7; "
        "localhost:56444#c1 и expert:3."
    )
    assert verifier.extract_comment_keys(answer) == ["expert:1#c7", "expert:2#c9"]
    # Backwards compatibility: extract_keys still returns the parent post keys.
    assert verifier.extract_keys(answer) == ["expert:1", "expert:2", "expert:3"]


def test_read_comment_key_completes_the_answer(verifier):
    events = [_show_event("expert:1", [_comment(7, Q_COMMUNITY, is_author=False)]), STOP]
    report = verifier.assess_answer(
        "Смотри комментарий expert:1#c7.", events, lookup_unread=False
    )
    assert report["status"] == "completed"
    assert report["comment_keys_total"] == 1
    assert report["comments_unread"] == []
    assert report["comment_quotes_unverified"] == []


def test_unread_comment_key_makes_the_answer_partial(verifier):
    events = [_show_event("expert:1"), STOP]
    report = verifier.assess_answer(
        "Смотри комментарий expert:1#c99.", events, lookup_unread=False
    )
    assert report["status"] == "partial"
    assert report["comments_unread"] == ["expert:1#c99"]
    assert report["comment_keys_total"] == 1
    assert report["keys_unread"] == []


def test_comment_key_of_a_foreign_parent_is_unread(verifier):
    # The scout read expert:2, never expert:1, so expert:1#c5 is not evidence.
    events = [_show_event("expert:2", [_comment(5, Q_COMMUNITY, is_author=False)]), STOP]
    report = verifier.assess_answer(
        "Смотри комментарий expert:1#c5.", events, lookup_unread=False
    )
    assert report["status"] == "partial"
    assert report["comments_unread"] == ["expert:1#c5"]
    assert report["keys_unread"] == ["expert:1"]


def test_verbatim_author_and_community_comment_quotes_are_ok(verifier):
    events = [
        _show_event(
            "expert:1",
            [
                _comment(7, Q_COMMUNITY, is_author=False),
                _comment(8, Q_AUTHOR, is_author=True),
            ],
        ),
        STOP,
    ]
    answer = (
        f"Комментарий community: «{Q_COMMUNITY}» — expert:1#c7.\n\n"
        f"Комментарий автора: «{Q_AUTHOR}» — expert:1#c8."
    )
    report = verifier.assess_answer(answer, events, lookup_unread=False)
    assert report["status"] == "completed"
    assert report["quotes_unverified"] == []
    assert report["comment_quotes_unverified"] == []


def test_fabricated_comment_quote_is_flagged(verifier):
    events = [
        _show_event("expert:1", [_comment(7, Q_COMMUNITY, is_author=False)]),
        STOP,
    ]
    answer = f"Комментарий: «{Q_FAKE}» — expert:1#c7."
    report = verifier.assess_answer(answer, events, lookup_unread=False)
    assert report["status"] == "partial"
    assert Q_FAKE in report["quotes_unverified"]
    assert report["comment_quotes_unverified"] == ["expert:1#c7"]
    assert any(
        issue["reason"] == "unverified" and issue["bound_key"] == "expert:1#c7"
        for issue in report["quote_issues"]
    )


def test_post_level_comment_quote_stays_author_only(verifier):
    """A plain expert:msg citation may not pass community words off as author."""
    events = [
        _show_event(
            "expert:1",
            [
                _comment(7, Q_COMMUNITY, is_author=False),
                _comment(8, Q_AUTHOR, is_author=True),
            ],
        ),
        STOP,
    ]
    answer = f"Комментарий под постом: «{Q_COMMUNITY}» — expert:1."
    report = verifier.assess_answer(answer, events, lookup_unread=False)
    assert report["status"] == "partial"
    assert Q_COMMUNITY in report["quotes_unverified"]
    assert report["comment_quotes_unverified"] == []


def test_comment_key_without_events_is_not_falsely_flagged_unread(verifier):
    """Manual --answer checks without --events must mirror unread semantics."""
    report = verifier.assess_answer(
        "Смотри комментарий expert:1#c7.", events=None, lookup_unread=False
    )
    assert report["comment_keys_total"] == 1
    assert report["comments_unread"] == []
    assert report["keys_unread"] == []
    assert report["status"] == "completed"


def test_main_stderr_summary_reports_comment_counts_when_present(
    verifier, tmp_path, monkeypatch, capsys
):
    ans = tmp_path / "answer.md"
    ev = tmp_path / "events.jsonl"
    ans.write_text("Смотри комментарий expert:1#c99.", encoding="utf-8")
    ev.write_text(
        json.dumps(_show_event("expert:1")) + "\n" + json.dumps(STOP) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv", ["verify_citations.py", "--answer", str(ans), "--events", str(ev), "--json"]
    )
    rc = verifier.main()
    captured = capsys.readouterr()
    assert rc == 1
    assert "comments=1 comments_unread=1" in captured.err
