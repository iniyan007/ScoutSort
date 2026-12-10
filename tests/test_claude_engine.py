"""The Claude engine against a fake server, so request shape and recovery are covered without a key."""

import json

import anthropic
import httpx2
import pytest

from scoutsort.engines import ClaudeEngine, EngineError, excludes_limit
from scoutsort.models import Need

GOOD = json.dumps({"priorities": [{"metric": "tackles_won", "importance": 3, "because": "wins the ball"}],
                   "approach": "I'll favour ball winners."})


def engine(*replies):
    """Replies are (status, text, stop_reason), used in order. The last one repeats."""
    seen = []

    def handle(request):
        status, text, stop = replies[min(len(seen), len(replies) - 1)]
        seen.append(json.loads(request.content))
        body = {"type": "error", "error": {"type": "x", "message": text}} if status != 200 else {
            "id": "m", "type": "message", "role": "assistant", "model": "m", "stop_reason": stop, "stop_sequence": None,
            "content": [{"type": "text", "text": text}] if text else [], "usage": {"input_tokens": 1, "output_tokens": 1}}
        return httpx2.Response(status, json=body)

    client = anthropic.Anthropic(api_key="test", base_url="https://gateway.test/", max_retries=0,
                                 http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle)))
    return ClaudeEngine(client, "claude-opus-5-5"), seen


def plan(e):
    return e.plan(Need(role="midfielder", style="wins the ball"), {"tackles_won": "tackles won"})


def test_uses_structured_output():
    e, seen = engine((200, GOOD, "end_turn"))
    assert plan(e).priorities[0].metric == "tackles_won"
    assert seen[0]["output_config"]["format"]["type"] == "json_schema" and seen[0]["output_config"]["effort"] == "low"
    assert not {"temperature", "thinking", "tool_choice"} & seen[0].keys()


@pytest.mark.parametrize("first", [(400, "output_config not supported", ""), (200, f"Here you go:\n{GOOD}", "end_turn")])
def test_gateway_without_structured_output_still_works(first):
    e, seen = engine(first, (200, f"```json\n{GOOD}\n```", "end_turn"))
    assert plan(e).priorities and "JSON schema" in seen[1]["system"] and "output_config" not in seen[1]
    plan(e)
    assert len(seen) == 3  # it remembers, and doesn't try the rejected form again


@pytest.mark.parametrize(("reply", "message"), [
    ((401, "bad key", ""), "key was rejected"), ((404, "no model", ""), "not found"), ((500, "down", ""), "500"),
    ((200, "", "refusal"), "declined"), ((200, "not json", "end_turn"), "expected format"),
])
def test_failures_become_engine_errors(reply, message):
    with pytest.raises(EngineError, match=message):
        plan(engine(reply)[0])


@pytest.mark.parametrize(("number", "excludes", "expected"), [(23, True, 22), (23, False, 23), (None, False, None)])
def test_code_works_out_the_age_limit(number, excludes, expected):
    reply = {"in_scope": True, "scope_note": "", "need": {"role": "winger", "max_age": 23}, "changed": [], "open_fields": [],
             "other_roles": [], "cannot_check": [], "clarifications": [],
             "age_limit_number": number, "age_limit_excludes_number": excludes}
    got = engine((200, json.dumps(reply), "end_turn"))[0].understand({"request": "winger"}, [])
    assert got.need.max_age == expected


@pytest.mark.parametrize(("messages", "expected"), [
    (["striker under 25, up to 10k a week"], True), (["U25 winger"], True), (["25 or younger"], False),
    (["max age 25"], False), (["under 25", "25 or under is fine"], False), (["up to 25", "make it under 25"], True),
    (["up to 25k a week"], None), (["under 25,000 a week"], None), (["contract under 25 months"], None),
    (["undr 25"], None), (["under 25", "25 is fine too"], None), (["under 25", "up to 25k a week"], True),
])
def test_plain_age_wording_is_read_by_code(messages, expected):
    assert excludes_limit(25, messages) is expected


def test_plain_wording_beats_the_model():
    reply = {"in_scope": True, "scope_note": "", "need": {"role": "striker"}, "changed": [], "open_fields": [],
             "other_roles": [], "cannot_check": [], "clarifications": [],
             "age_limit_number": 25, "age_limit_excludes_number": False}
    got = engine((200, json.dumps(reply), "end_turn"))[0].understand({"request": "striker under 25"}, [])
    assert got.need.max_age == 24
