"""Saved chat automations: read-only sources, the trial run, and Run again.

Run from ``apis/llmpipeline``:

    ENV=local venv/bin/python -m pytest tests/test_automation.py -q
"""

import asyncio
import json
from datetime import datetime, timezone

import pytest

from app.core.config import settings
from app.features.langgraph.tools.sandbox import automation_ee, sandbox_claim_ee, sandbox_tool_ee
from app.features.langgraph.tools.sandbox.backend_ee import ProducedFile, SandboxQuotaReached, SandboxUserBusy
from tests.test_sandbox_tool import (  # noqa: F401 - fixtures
    FakeBackend,
    _request,
    _result,
    _user,
    commercial,
    fast_audit_retries,
    no_staged_files,
)

CONNECTOR = {
    "user_tool_id": "entry-1",
    "tool": "gmail",
    "source": "platform",
    "credential_id": "cred-1",
    "actions": [{"action": name, "approval": "auto"} for name in ("gmail.messages.list", "gmail.messages.get")],
}
SOURCE = {"name": "emails", "tool": "gmail_api_messages_list", "arguments": {"q": "after:{{today-7d|%Y/%m/%d}}"}}


def _definition(**overrides):
    values = {"script": "print(1)", "files": ["report.html"], "sources": [SOURCE], "inputs": {}, "name": "Report"}
    return values | overrides


def _home(**overrides):
    return _request(tool_config=[CONNECTOR], **overrides)


def _produced(**overrides):
    values = {"files": [ProducedFile("report.html", 5)]} | overrides
    return FakeBackend(result=_result(**values), files={"outputs/report.html": b"<p/>x"})


@pytest.fixture
def reads(monkeypatch):
    calls = []

    async def fake_invoke(tool_name, arguments, request, user, read_only=False):
        calls.append((tool_name, arguments, request.tool_config[0].credential_id, read_only))
        if tool_name.endswith("messages.get"):
            return {"success": True, "data": {"subject": arguments["id"]}}
        return {"success": True, "data": {"messages": [{"id": "a"}, {"id": "b"}]}}

    monkeypatch.setattr(automation_ee, "invoke_corsair_tool", fake_invoke)
    return calls


def _run(backend, definition=None, request=None):
    return asyncio.run(
        automation_ee.run_saved_automation(request or _home(), _user(), definition or _definition(), backend)
    )


def test_a_run_reads_read_only_and_writes_only_data_into_the_sandbox(commercial, reads):
    backend = _produced()
    outcome = _run(backend)

    assert outcome["status"] == "succeeded" and outcome["files"][0]["outputName"] == "report.html"
    tool, arguments, credential, read_only = reads[0]
    assert (tool, credential, read_only) == ("gmail.api.messages.list", "cred-1", True)
    assert arguments["q"].startswith("after:2")
    assert json.loads(backend.written["inputs/sources/emails.json"])["messages"][0]["id"] == "a"
    assert backend.executed[0][0].startswith(automation_ee.AUDIT_MARKER)
    assert b"cred-1" not in b"".join(backend.written.values())


def test_for_each_reads_every_listed_item(commercial, reads):
    backend = _produced()
    source = SOURCE | {"for_each": {"items": "messages", "tool": "gmail_api_messages_get", "id": "id"}}
    _run(backend, _definition(sources=[source]))

    written = json.loads(backend.written["inputs/sources/emails.json"])
    assert [item["subject"] for item in written["items"]] == ["a", "b"]


def test_an_action_the_person_no_longer_has_fails_before_the_sandbox_is_touched(commercial, reads):
    backend = _produced()
    outcome = _run(backend, request=_request(tool_config=[]))

    assert outcome["status"] == "failed" and "gmail" in outcome["error"]
    assert not reads and not backend.executed


@pytest.mark.parametrize(
    "backend",
    [
        _produced(exit_code=1, stderr="boom"),
        _produced(timed_out=True),
        _produced(files=[]),
        FakeBackend(error=SandboxUserBusy("busy")),
    ],
)
def test_a_failed_run_returns_no_files(commercial, reads, backend):
    outcome = _run(backend)

    assert outcome["status"] == "failed" and outcome["error"] and outcome["files"] == []


def test_a_second_run_for_the_same_person_is_busy(commercial, reads):
    user, backend = _user(), _produced()
    with sandbox_claim_ee.automation_run(user):
        outcome = asyncio.run(automation_ee.run_saved_automation(_home(), user, _definition(), backend))

    assert outcome["error"] == automation_ee.BUSY_MESSAGE and not backend.executed


def test_a_run_never_clears_the_sandbox_under_a_chat_code_run(commercial, reads):
    user, backend = _user(), _produced()
    with sandbox_claim_ee.chat_run(user):
        outcome = asyncio.run(automation_ee.run_saved_automation(_home(), user, _definition(), backend))

    assert outcome["error"] == automation_ee.BUSY_MESSAGE and not backend.executed


def test_chat_code_is_busy_while_an_automation_runs(commercial):
    user, backend = _user(), _produced()
    with sandbox_claim_ee.automation_run(user):
        content, is_error = asyncio.run(sandbox_tool_ee.run_python_call(_home(), user, {"code": "print(1)"}, backend))

    assert is_error and "busy" in content and not backend.executed


def test_source_data_over_the_limit_is_named(commercial, reads, monkeypatch):
    monkeypatch.setattr(automation_ee, "MAX_SOURCE_BYTES", 10)
    outcome = _run(_produced())

    assert "emails" in outcome["error"] and "10 MB" in outcome["error"]


def test_arguments_that_are_not_objects_are_refused(commercial):
    for source in (SOURCE | {"label": 7}, SOURCE | {"arguments": "q"}, SOURCE | {"for_each": {"tool": "x", "arguments": ["a"]}}):
        with pytest.raises(automation_ee.AutomationError):
            automation_ee.validate_definition(_home(), _definition(sources=[source]))


def test_a_large_result_is_not_returned_whole_while_an_automation_runs(commercial):
    user, content = _user(), "x" * (sandbox_tool_ee.LARGE_RESULT_CHARS + 1)
    with sandbox_claim_ee.automation_run(user):
        note = asyncio.run(sandbox_tool_ee.save_connector_result(_home(), user, "t", content, _produced()))

    assert note and "busy" in note and len(note) < len(content)


def test_resume_rechecks_every_action_a_paused_save_would_read():
    source = SOURCE | {"for_each": {"tool": "gmail_api_messages_get"}}
    calls = [{"id": "c1", "name": "save_automation", "args": {"sources": [source]}}]

    expanded = automation_ee.expand_source_calls(calls)

    assert [call["name"] for call in expanded] == [
        "save_automation",
        "gmail_api_messages_list",
        "gmail_api_messages_get",
    ]
    assert automation_ee.expand_source_calls(None) is None


def test_a_failing_trial_run_saves_nothing(commercial, reads, monkeypatch):
    stored = []

    async def fake_store(*args):
        stored.append(args)
        return True

    monkeypatch.setattr(automation_ee, "_store", fake_store)
    content, is_error = asyncio.run(
        automation_ee.save_automation_call(_home(), _user(), _definition(), _produced(exit_code=1, stderr="boom"))
    )

    assert is_error and "boom" in content and not stored


def test_a_run_refused_by_a_limit_names_it_in_run_again_and_in_the_trial_run(commercial, reads):
    limit = "Limit reached: a workspace can run code 3 times at the same moment. Try again shortly."
    outcome = _run(FakeBackend(error=SandboxQuotaReached(limit)))
    content, is_error = asyncio.run(
        automation_ee.save_automation_call(_home(), _user(), _definition(), FakeBackend(error=SandboxQuotaReached(limit)))
    )

    assert outcome["status"] == "failed" and outcome["error"] == limit
    assert is_error and content == f"Not saved. {limit}"


def test_a_run_asks_for_a_cleared_sandbox_without_destroying_it(commercial, reads):
    class Keeps(FakeBackend):
        async def destroy(self, ref):
            raise AssertionError("the sandbox must be kept")

    backend = _produced()
    backend.__class__ = Keeps
    assert _run(backend)["status"] == "succeeded"
    assert [spec.fresh for spec in backend.specs] == [True]


def test_sources_are_pinned_to_the_connector_and_custom_tools_are_refused(commercial):
    pinned = automation_ee.validate_definition(_home(), _definition())
    assert pinned["sources"][0]["user_tool_id"] == "entry-1"

    with pytest.raises(automation_ee.AutomationError):
        automation_ee.validate_definition(_request(tool_config=[CONNECTOR | {"source": "custom"}]), _definition())


def test_placeholders_move_with_the_run():
    now = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
    resolved = automation_ee.resolve_placeholders(
        {"a": "{{today}}", "b": ["{{now-24h}}"], "c": "{{today-7d|%d}} {{input.word}}"}, {"word": "x"}, now
    )

    assert resolved == {"a": "2026-01-10", "b": ["2026-01-09T12:00:00Z"], "c": "03 x"}


def test_community_runs_nothing(reads, monkeypatch):
    monkeypatch.setattr(settings, "SANDBOX_ENABLED", False)
    outcome = _run(_produced(), request=_home())

    assert outcome["status"] == "failed" and not reads
