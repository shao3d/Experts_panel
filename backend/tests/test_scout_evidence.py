"""Only completed, fully returned source text is evidence."""
from src.utils.scout_evidence import read_evidence, finished
import json


def event(offset, text, total=10, status='completed'):
    source = {'source_key':'video_hub:1','content':text,'content_offset':offset,'content_chars':total}
    return {'type':'tool_use','part':{'tool':'scout','state':{'status':status,'input':{'command':'show'},'output':json.dumps([source])}}}


def test_source_pages_require_contiguous_complete_reading():
    assert not read_evidence([event(0,'abcd')])['video_hub:1']['fully_read']
    assert not read_evidence([event(0,'abcd'),event(6,'ghij')])['video_hub:1']['fully_read']
    source = read_evidence([event(0,'abcd'),event(4,'efghij')])['video_hub:1']
    assert source['fully_read'] and source['content'] == 'abcdefghij'


def test_failed_read_and_conflicting_pages_are_rejected():
    assert read_evidence([event(0,'abcdefghij',status='failed')]) == {}
    source = read_evidence([event(0,'abcdefghij'),event(0,'different!')])['video_hub:1']
    assert not source['fully_read'] and source['conflict']


def test_final_text_does_not_prove_finished_run():
    assert not finished([{'type':'text','part':{'text':'Answer'}}])
    assert finished([{'type':'step_finish','part':{'reason':'stop'}}])
    assert not finished([{'type':'step_finish','part':{'reason':'stop'}},{'type':'error'}])


def test_degraded_search_cannot_prove_absence():
    from src.utils.scout_evidence import tool_calls
    degraded={'type':'tool_use','part':{'tool':'scout','state':{'status':'completed','input':{'command':'search','query':'test'},'output':json.dumps({'status':'partial','warnings':['vector_failed'],'results':[]})}}}
    assert not tool_calls([degraded])[0]['successful']


def test_session_id_and_repair_prompt_helpers():
    from src.utils.scout_evidence import (
        build_repair_prompt,
        session_id_from_events,
        strip_synthetic_completion,
    )

    events = [
        {"type": "step_start", "sessionID": "ses_123", "part": {"sessionID": "ses_123"}},
        {"type": "turn.completed", "synthetic": True},
    ]
    assert session_id_from_events(events) == "ses_123"
    assert len(strip_synthetic_completion(events)) == 1

    prompt = build_repair_prompt({
        "status": "partial",
        "keys_missing": ["video_hub:999"],
        "keys_unread": ["acidcrunch:1"],
        "keys_incomplete": ["video_hub:2"],
        "incomplete_offsets": {"video_hub:2": 8000},
        "quote_issues": [
            {"quote": "some quote without nearby citation key", "reason": "unbound", "bound_key": None},
            {"quote": "some mismatched verbatim quote string", "reason": "unverified", "bound_key": "video_hub:2"},
        ],
        "tool_loops": [],
        "verification_error": None,
        "unfinished_run": False,
        "uncited_answer": False,
    })
    assert prompt is not None
    assert "video_hub:999" in prompt
    assert "acidcrunch:1" in prompt
    assert "video_hub:2 (content_offset=8000)" in prompt
    assert "нет source_key в том же абзаце" in prompt
    assert "источника video_hub:2" in prompt

    # Unrepairable cases must return None
    assert build_repair_prompt({"status": "completed"}) is None
    assert build_repair_prompt({"status": "partial", "tool_loops": [{"tool": "scout", "calls": 3}], "keys_unread": ["a:1"]}) is None
    assert build_repair_prompt({"status": "partial", "verification_error": "boom"}) is None
    assert build_repair_prompt({"status": "partial", "unfinished_run": True}) is None


def comment_event(comments, *, key="expert:1", text="abcdefghij", offset=0, total=10):
    source = {
        "source_key": key,
        "content": text,
        "content_offset": offset,
        "content_chars": total,
        "comments": comments,
    }
    return {
        "type": "tool_use",
        "part": {
            "tool": "scout",
            "state": {
                "status": "completed",
                "input": {"command": "show"},
                "output": json.dumps([source]),
            },
        },
    }


def comment(comment_id, text, *, is_author=True, created_at="2026-01-01"):
    return {
        "comment_id": comment_id,
        "text": text,
        "author": "Author" if is_author else "Community",
        "created_at": created_at,
        "is_author": is_author,
        "evidence_role": "author" if is_author else "community",
    }


def test_show_calls_merge_comments_by_id_without_duplicates():
    reads = read_evidence([
        comment_event([comment(1, "first author reply")]),
        comment_event([
            comment(2, "second community reply", is_author=False),
            comment(1, "first author reply"),
        ]),
    ])
    record = reads["expert:1"]

    assert set(record["comments_by_id"]) == {1, 2}
    assert isinstance(next(iter(record["comments_by_id"])), int)
    assert [item["comment_id"] for item in record["comments"]] == [1, 2]
    assert record["fully_read"] is True


def test_comment_search_snippets_are_not_read_evidence():
    search = {
        "type": "tool_use",
        "part": {
            "tool": "scout",
            "state": {
                "status": "completed",
                "input": {"command": "comment_search", "query": "camera"},
                "output": json.dumps({
                    "status": "completed",
                    "results": [{"comment_key": "expert:1#c7", "snippet": "<<camera>>"}],
                }),
            },
        },
    }
    assert read_evidence([search]) == {}


def test_repair_prompt_covers_unread_and_unverified_comments():
    from src.utils.scout_evidence import build_repair_prompt

    prompt = build_repair_prompt({
        "status": "partial",
        "comments_unread": ["expert:1#c99"],
        "comment_quotes_unverified": ["expert:1#c7"],
    })
    assert prompt is not None
    assert "expert:1#c99" in prompt
    assert "--comment-ids <id>" in prompt
    assert "expert:1#c7" in prompt
    assert "Цитаты из комментариев" in prompt
