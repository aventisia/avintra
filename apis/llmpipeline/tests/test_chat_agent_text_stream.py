"""Chat-agent replies stream the JSON ``text`` field live, whatever the token split.

Run from ``apis/llmpipeline``:

    ./venv/bin/python -m pytest tests/test_chat_agent_text_stream.py -q
"""

import json

import pytest

from app.features.langgraph.services.chat_agent_text_stream import ChatAgentTextStream


def _stream(raw: str, size: int) -> tuple[str, list[str]]:
    stream = ChatAgentTextStream()
    pieces = [stream.feed(raw[i : i + size]) for i in range(0, len(raw), size)]
    return stream.text, pieces


TEXT = 'Line "one"\n\ttab \\ slash / café \U0001f600 done'


@pytest.mark.parametrize("size", [1, 2, 3, 5, 7, 1000])
def test_streams_the_text_field_of_a_json_reply(size):
    raw = '{"tool_names": ["text"]}' + json.dumps(
        {"text": TEXT, "followup_messages": ['say "text": "no"']}
    )
    text, pieces = _stream(raw, size)
    assert text == TEXT
    if size == 1:
        assert sum(1 for p in pieces if p) > 10


def test_streams_plain_replies_as_they_are():
    text, pieces = _stream("  Hello there, {not json}", 4)
    assert text == "  Hello there, {not json}"
    assert pieces[0] == "  He"


def test_reads_a_fenced_json_reply():
    raw = '```json\n{"text": "fenced"}\n```'
    assert _stream(raw, 3)[0] == "fenced"


CHART = (
    '```chart\n{"type": "bar", "title": "Revenue by month", "x": "Month", '
    '"series": ["Revenue"], "data": [{"Month": "Jan", "Revenue": 120}]}\n```'
)


@pytest.mark.parametrize("size", [1, 3, 7, 1000])
def test_streams_a_fenced_chart_reply_as_is(size):
    assert _stream(CHART, size)[0] == CHART


def test_streams_a_fenced_code_reply_as_is():
    raw = '```python\nprint("hi")\n```'
    assert _stream(raw, 3)[0] == raw


def test_streams_prose_before_a_chart_fence_as_is():
    raw = "Here is the chart:\n" + CHART
    assert _stream(raw, 4)[0] == raw


def _normalize(output):
    from app.features.langgraph.services.chat_service import ChatService

    service = ChatService.__new__(ChatService)
    return service._normalize_chat_agent_output(output, include_followups=True).text


def test_normalize_wraps_a_bare_chart_object_in_its_fence():
    bare = CHART.splitlines()[1]
    text = _normalize(bare)
    assert text.startswith("```chart\n") and text.endswith("\n```")
    assert json.loads(text.splitlines()[1]) == json.loads(bare)


def test_normalize_keeps_a_fenced_chart_reply_unchanged():
    assert _normalize(CHART) == CHART
    prose = "Here is the chart:\n" + CHART
    assert _normalize(prose) == prose


def test_normalize_still_extracts_text_from_a_json_payload():
    raw = json.dumps({"text": "hello", "followup_messages": ["again"]})
    assert _normalize(raw) == "hello"


def test_normalize_wraps_a_chart_dict_in_its_fence():
    spec = {"type": "pie", "x": "team", "series": ["n"], "data": [{"team": "Ops", "n": 3}]}
    text = _normalize(spec)
    assert text.startswith("```chart\n")
    assert json.loads(text.splitlines()[1]) == spec


def test_normalize_keeps_plain_prose_unchanged():
    assert _normalize("Just a sentence with {braces}.") == "Just a sentence with {braces}."
