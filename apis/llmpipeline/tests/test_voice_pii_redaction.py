"""AI PII redaction for voice transcripts.

Run from ``apis/llmpipeline``:

    ./venv/Scripts/python.exe -m pytest tests/test_voice_pii_redaction.py -q
"""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.redaction import (
    RedactionAiConfig,
    RedactionPolicy,
    is_hidden,
    pending_redaction,
    redact_values,
    search_text,
)
from app.features.litellm.text_generation.openai_text import OpenAIText
from app.features.redaction import ai_detector
from app.features.redaction.ai_detector import AiPiiDetector, AiRedaction
from voice_agent import redaction_batcher
from voice_agent.metadata import VoiceJobClaims
from voice_agent.redaction_batcher import VoiceRedactionBatcher

FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")


def _user() -> User:
    return User(
        user_id=USER_ID,
        username="tester",
        roles=[],
        tenant_id=TENANT_ID,
    )


def _claims() -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id=str(uuid4()),
        mode="live",
        space_id="space-1",
        env_type="dev",
        worker_token="worker-token",
    )


def _policy(**overrides):
    payload = {
        "transcriptEnabled": True,
        "categories": [{"name": "Person Name"}],
        "ai": {"provider": "openai", "model": "gpt-4o-mini"},
    }
    payload.update(overrides)
    return RedactionPolicy.from_settings(payload)


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _FakeSession:
    def __init__(self, database):
        self._database = database

    async def execute(self, statement, params=None):
        if params is None:
            return _FakeResult(self._database.rows)
        return self._database.apply_update(params)

    async def commit(self):
        self._database.commits += 1


class _FakeContext:
    def __init__(self, database):
        self._database = database

    async def __aenter__(self):
        return _FakeSession(self._database)

    async def __aexit__(self, *_args):
        return False


class _FakeDatabase:
    def __init__(self, rows):
        self.rows = rows
        self.updates = []
        self.commits = 0
        self.rowcount_by_id = {}

    def context(self):
        return _FakeContext(self)

    def apply_update(self, params):
        self.updates.append(params)
        row = next((item for item in self.rows if item.id == params["id"]), None)
        rowcount = self.rowcount_by_id.get(params["id"], 1)
        if row is None or rowcount == 0:
            return SimpleNamespace(rowcount=0)

        patch = json.loads(params["patch"])
        metadata = dict(row.message_metadata or {})
        if "content" in params:
            metadata.update(patch)
            row.content = params["content"]
        else:
            block = dict(metadata.get("redaction") or {})
            block.update(patch)
            metadata["redaction"] = block
        row.message_metadata = metadata
        return SimpleNamespace(rowcount=1)


class _FakeDetector:
    def __init__(self, values=None, *, delay=0.0, failures=0):
        self.values = values or {}
        self.delay = delay
        self.failures = failures
        self.calls = []

    async def redact(self, records):
        self.calls.append(list(records))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.failures:
            self.failures -= 1
            raise RuntimeError("provider down")

        results = []
        for record in records:
            values = self.values.get(record)
            if values is None:
                values = next(
                    (
                        candidate
                        for text, candidate in self.values.items()
                        if text in record
                    ),
                    [],
                )
            content, counts = redact_values(record, values, mode="mask")
            results.append(AiRedaction(content, counts, tuple(values)))
        return results


def _row(content, metadata=None, role="user"):
    return SimpleNamespace(
        id=uuid4(),
        role=role,
        content=content,
        message_metadata=metadata,
    )


def _batcher(monkeypatch, database, detector, policy=None):
    batcher = VoiceRedactionBatcher(
        _claims(),
        {"agentName": "Test agent"},
        policy or _policy(),
        _user(),
    )
    batcher._detector = detector
    monkeypatch.setattr(
        redaction_batcher,
        "get_db_session_context",
        lambda _name: database.context(),
    )
    return batcher


def _stub_model(monkeypatch, items):
    captured = {}

    async def generate(request, messages, response_format, user):
        captured["request"] = request
        captured["messages"] = messages
        captured["response_format"] = response_format
        return OpenAIText(json.dumps({"items": items}), "stop", 0, 0)

    monkeypatch.setattr(ai_detector.openai_text, "generate", generate)
    return captured


def _detector(mode="mask"):
    return AiPiiDetector(
        RedactionAiConfig("openai", "gpt-4o-mini"),
        _user(),
        categories=(
            "person",
            "address",
            "date_of_birth",
        ),
        mode=mode,
        ref_id=str(FLOW_ID),
        ref_name="Test agent",
    )


def test_policy_parses_the_ai_block_and_snake_case_credential():
    policy = RedactionPolicy.from_settings(
        {
            "transcriptEnabled": True,
            "categories": [{"name": "Person Name"}],
            "ai": {
                "provider": " openai ",
                "model": " gpt-4o-mini ",
                "credential_name": " tenant-key ",
            },
        }
    )

    assert policy.ai == RedactionAiConfig(
        provider="openai",
        model="gpt-4o-mini",
        credential_name="tenant-key",
    )
    assert policy.ai_categories == ("Person Name",)
    assert policy.ai_active is True


def test_policy_parses_the_camel_case_credential():
    policy = RedactionPolicy.from_settings(
        {
            "categories": [],
            "ai": {
                "provider": "openai",
                "model": "gpt-4o-mini",
                "credentialName": "tenant-key",
            },
        }
    )

    assert policy.ai == RedactionAiConfig("openai", "gpt-4o-mini", "tenant-key")


def test_policy_parses_pascal_case_ai_block():
    policy = RedactionPolicy.from_settings(
        {
            "categories": [],
            "Ai": {
                "Provider": "openai",
                "Model": "gpt-4o-mini",
                "CredentialName": "tenant-key",
            },
        }
    )

    assert policy.ai == RedactionAiConfig("openai", "gpt-4o-mini", "tenant-key")


def test_incomplete_ai_model_protects_nothing():
    policy = RedactionPolicy.from_settings(
        {"categories": [], "ai": {"provider": "openai", "model": ""}}
    )

    assert policy.ai is None
    assert policy.ai_active is False


def test_ai_redaction_is_inactive_when_transcript_redaction_is_off():
    policy = _policy(transcriptEnabled=False)

    assert policy.ai is not None
    assert policy.ai_active is False


def test_ai_redaction_requires_a_configured_category():
    no_categories = _policy(categories=[])
    structured_only = _policy(categories=[{"name": "Email Address"}])

    assert no_categories.ai_active is False
    assert no_categories.ai_categories == ()
    assert structured_only.ai_active is True
    assert structured_only.ai_categories == ("Email Address",)


def test_ai_categories_keep_every_configured_label():
    policy = _policy(
        categories=[
            {"name": "Residential Address"},
            {"name": "Date of Birth"},
            {"name": "PAN Number"},
        ]
    )

    assert policy.ai_categories == (
        "Residential Address",
        "Date of Birth",
        "PAN Number",
    )


def test_a_configured_model_is_the_only_transcript_detector():
    policy = _policy(categories=[{"name": "Email Address"}])

    assert policy.ai_active is True
    assert policy.categories == ("Email Address",)


def test_detector_replaces_exact_values_and_reports_the_request(monkeypatch):
    captured = _stub_model(
        monkeypatch,
        [{"record": 1, "category": "person", "value": "Jane Doe"}],
    )

    detector = _detector()
    [result] = asyncio.run(detector.redact(["Caller Jane Doe asked about the order."]))

    assert result.content == "Caller [REDACTED:person] asked about the order."
    assert result.counts == {"person": 1}
    assert result.values == (("person", "Jane Doe"),)
    assert captured["request"].action == "VoicePiiRedaction"
    assert captured["request"].is_temp_chat is True
    assert captured["request"].credential_name is None
    assert captured["response_format"]["json_schema"]["name"] == "voice_pii"
    assert "one item for each detected value" in captured["messages"][0]["content"]


def test_detector_uses_configured_labels_and_ignores_unconfigured_categories(monkeypatch):
    captured = _stub_model(
        monkeypatch,
        [
            {"record": 1, "category": "Person Name", "value": "Jane Doe"},
            {"record": 1, "category": "address", "value": "12 Main Street"},
        ],
    )
    detector = AiPiiDetector(
        RedactionAiConfig("openai", "gpt-4o-mini"),
        _user(),
        categories=("Person Name",),
    )

    [result] = asyncio.run(
        detector.redact(["Jane Doe lives at 12 Main Street."])
    )

    assert result.content == "[REDACTED:Person Name] lives at 12 Main Street."
    assert result.counts == {"Person Name": 1}
    schema = captured["response_format"]["json_schema"]["schema"]
    enum = schema["properties"]["items"]["items"]["properties"]["category"]["enum"]
    assert enum == ["Person Name"]


def test_detector_accepts_any_configured_category(monkeypatch):
    captured = _stub_model(
        monkeypatch,
        [{"record": 1, "category": "Employee ID", "value": "EMP-1042"}],
    )
    detector = AiPiiDetector(
        RedactionAiConfig("openai", "gpt-4o-mini"),
        _user(),
        categories=("Employee ID",),
    )

    [result] = asyncio.run(detector.redact(["Badge EMP-1042 was used."]))

    assert result.content == "Badge [REDACTED:Employee ID] was used."
    assert result.counts == {"Employee ID": 1}
    assert "Employee ID" in captured["messages"][0]["content"]


def test_detector_matches_category_labels_case_insensitively(monkeypatch):
    _stub_model(
        monkeypatch,
        [{"record": 1, "category": "pan number", "value": "ABCDEF1234F"}],
    )
    detector = AiPiiDetector(
        RedactionAiConfig("openai", "gpt-4o-mini"),
        _user(),
        categories=("PAN Number",),
    )

    [result] = asyncio.run(detector.redact(["PAN ABCDEF1234F on file."]))

    assert result.content == "PAN [REDACTED:PAN Number] on file."
    assert result.counts == {"PAN Number": 1}


def test_detector_with_no_categories_never_calls_the_provider(monkeypatch):
    calls: list[int] = []

    async def chat_completion(*_args, **_kwargs):
        calls.append(1)

    monkeypatch.setattr(ai_detector.openai_text, "generate", chat_completion)
    detector = AiPiiDetector(
        RedactionAiConfig("openai", "gpt-4o-mini"),
        _user(),
        categories=(),
    )

    [result] = asyncio.run(detector.redact(["Jane Doe"]))

    assert calls == []
    assert result.content == "Jane Doe"
    assert result.counts == {}


def test_detector_maps_a_trimmed_value_case_insensitively(monkeypatch):
    items = [{"record": 1, "category": "person", "value": "  jane doe  "}]
    _stub_model(monkeypatch, items)

    detector = _detector()
    [result] = asyncio.run(detector.redact(["JANE DOE called."]))

    assert result.content == "[REDACTED:person] called."
    assert result.counts == {"person": 1}


def test_detector_redacts_the_punctuation_trimmed_value_it_found(monkeypatch):
    items = [{"record": 1, "category": "person", "value": "Jane Doe."}]
    _stub_model(monkeypatch, items)

    detector = _detector()
    [result] = asyncio.run(detector.redact(["Jane Doe called."]))

    assert result.content == "[REDACTED:person] called."
    assert result.counts == {"person": 1}


def test_detector_falls_back_to_the_only_record_containing_the_value(monkeypatch):
    items = [{"record": 1, "category": "address", "value": "12 Main Street"}]
    _stub_model(monkeypatch, items)

    detector = _detector()
    results = asyncio.run(
        detector.redact(["No address here.", "He lives at 12 Main Street."])
    )

    assert results[0].content == "No address here."
    assert results[0].counts == {}
    assert results[1].content == "He lives at [REDACTED:address]."
    assert results[1].counts == {"address": 1}


def test_detector_matches_a_formatted_value_returned_without_separators(monkeypatch):
    _stub_model(
        monkeypatch,
        [{"record": 1, "category": "Phone Number", "value": "14155552671"}],
    )
    detector = AiPiiDetector(
        RedactionAiConfig("openai", "gpt-4o-mini"),
        _user(),
        categories=("Phone Number",),
    )

    [result] = asyncio.run(
        detector.redact(["Call me on +1 (415) 555-2671 tomorrow."])
    )

    assert result.content == "Call me on [REDACTED:Phone Number] tomorrow."
    assert result.counts == {"Phone Number": 1}


def test_detector_matches_a_value_with_different_spacing(monkeypatch):
    _stub_model(
        monkeypatch,
        [{"record": 1, "category": "Person Name", "value": "Rahul  Sharma"}],
    )
    detector = AiPiiDetector(
        RedactionAiConfig("openai", "gpt-4o-mini"),
        _user(),
        categories=("Person Name",),
    )

    [result] = asyncio.run(detector.redact(["Rahul Sharma called."]))

    assert result.content == "[REDACTED:Person Name] called."


def test_model_category_matching_tolerates_case_and_punctuation(monkeypatch):
    _stub_model(
        monkeypatch,
        [{"record": 1, "category": "BANK-ACCOUNT number", "value": "123456789012"}],
    )
    detector = AiPiiDetector(
        RedactionAiConfig("openai", "gpt-4o-mini"),
        _user(),
        categories=("Bank Account Number",),
    )

    [result] = asyncio.run(detector.redact(["Account 123456789012 is active."]))

    assert result.content == "Account [REDACTED:Bank Account Number] is active."


def test_prompt_prefers_the_most_specific_configured_category(monkeypatch):
    captured = _stub_model(monkeypatch, [])
    detector = AiPiiDetector(
        RedactionAiConfig("openai", "gpt-4o-mini"),
        _user(),
        categories=("Email Address", "UPI ID"),
    )

    asyncio.run(detector.redact(["Pay me at rahul@exampleupi."]))

    prompt = captured["messages"][0]["content"]
    assert "most specific category" in prompt
    assert "payment/UPI category" in prompt


def test_detector_redacts_a_value_reported_for_another_record(monkeypatch):
    items = [{"record": 1, "category": "person", "value": "Jane Doe"}]
    _stub_model(monkeypatch, items)

    detector = _detector()
    results = asyncio.run(
        detector.redact(["Nothing.", "Jane Doe called.", "Jane Doe left."])
    )

    assert [result.counts for result in results] == [
        {},
        {"person": 1},
        {"person": 1},
    ]
    assert [result.content for result in results] == [
        "Nothing.",
        "[REDACTED:person] called.",
        "[REDACTED:person] left.",
    ]


def test_detector_rejects_short_long_and_marker_values(monkeypatch):
    long_value = "a" * 201
    items = [
        {"record": 1, "category": "person", "value": "J"},
        {"record": 1, "category": "person", "value": long_value},
        {"record": 1, "category": "person", "value": "[REDACTED:person]"},
    ]
    _stub_model(monkeypatch, items)

    detector = _detector()
    [result] = asyncio.run(detector.redact(["J " + long_value + " [REDACTED:person]"]))

    assert result.counts == {}
    assert result.values == ()


def test_overlapping_values_are_redacted_once(monkeypatch):
    items = [
        {"record": 1, "category": "person", "value": "Jane Doe"},
        {"record": 1, "category": "person", "value": "Doe"},
    ]
    _stub_model(monkeypatch, items)

    detector = _detector()
    [result] = asyncio.run(detector.redact(["Jane Doe called."]))

    assert result.content == "[REDACTED:person] called."
    assert result.counts == {"person": 1}


def test_detector_applies_each_configured_mode(monkeypatch):
    items = [{"record": 1, "category": "person", "value": "Jane Doe"}]
    _stub_model(monkeypatch, items)

    masked = asyncio.run(_detector("mask").redact(["Jane Doe"]))[0]
    partial = asyncio.run(_detector("partial_mask").redact(["Jane Doe"]))[0]
    removed = asyncio.run(_detector("remove").redact(["Jane Doe"]))[0]

    assert masked.content == "[REDACTED:person]"
    assert partial.content == "[REDACTED:person:***oe]"
    assert removed.content == ""


def test_detector_without_a_model_never_calls_the_provider(monkeypatch):
    calls: list[int] = []

    async def chat_completion(*_args, **_kwargs):
        calls.append(1)

    monkeypatch.setattr(ai_detector.openai_text, "generate", chat_completion)
    detector = AiPiiDetector(
        RedactionAiConfig("", ""),
        _user(),
        categories=("person",),
    )

    [result] = asyncio.run(detector.redact(["Jane Doe"]))

    assert calls == []
    assert result.content == "Jane Doe"
    assert result.counts == {}


def test_detector_rejects_an_invalid_response(monkeypatch):
    async def generate(*_args, **_kwargs):
        return OpenAIText("not json", "stop", 0, 0)

    monkeypatch.setattr(ai_detector.openai_text, "generate", generate)

    detector = _detector()
    try:
        asyncio.run(detector.redact(["Jane Doe"]))
    except ValueError as error:
        assert str(error) == "invalid_response"
    else:
        raise AssertionError("an invalid response must be retryable")


def test_message_count_triggers_a_batch(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_PII_BATCH_MAX_MESSAGES", 2)
    database = _FakeDatabase([_row("one"), _row("two")])
    batcher = _batcher(monkeypatch, database, _FakeDetector())

    rows = asyncio.run(batcher._fetch_pending())

    assert batcher._batch_ready(rows, time.monotonic()) is True


def test_character_count_triggers_a_batch(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_PII_BATCH_MAX_CHARS", 5)
    database = _FakeDatabase([_row("abc"), _row("def")])
    batcher = _batcher(monkeypatch, database, _FakeDetector())

    rows = asyncio.run(batcher._fetch_pending())

    assert batcher._batch_ready(rows, time.monotonic()) is True


def test_age_triggers_a_batch(monkeypatch):
    database = _FakeDatabase([_row("one")])
    batcher = _batcher(monkeypatch, database, _FakeDetector())
    rows = asyncio.run(batcher._fetch_pending())
    batcher._pending_since[rows[0].id] = time.monotonic() - 31

    assert batcher._batch_ready(rows, time.monotonic()) is True


def test_an_oversized_row_is_processed_alone(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_PII_BATCH_MAX_CHARS", 5)
    database = _FakeDatabase([_row("abcdefgh"), _row("b")])
    batcher = _batcher(monkeypatch, database, _FakeDetector())
    rows = asyncio.run(batcher._fetch_pending())

    assert [row.content for row in batcher._select_batch(rows)] == ["abcdefgh"]


def test_session_end_flush_processes_remaining_rows(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_PII_BATCH_MAX_MESSAGES", 100)
    monkeypatch.setattr(settings, "VOICE_PII_BATCH_MAX_CHARS", 10_000)
    monkeypatch.setattr(settings, "VOICE_PII_BATCH_MAX_AGE_SECONDS", 3600.0)
    monkeypatch.setattr(settings, "VOICE_PII_BATCH_POLL_SECONDS", 3600.0)
    row = _row("Call Jane Doe")
    database = _FakeDatabase([row])
    detector = _FakeDetector({"Call Jane Doe": [("person", "Jane Doe")]})
    batcher = _batcher(monkeypatch, database, detector)

    async def run():
        batcher.start()
        await asyncio.sleep(0)
        await batcher.aclose(flush=True)

    asyncio.run(run())

    assert len(detector.calls) == 1
    assert row.content == "Call [REDACTED:person]"
    assert database.commits == 1


def test_retry_then_success_updates_the_row(monkeypatch):
    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(redaction_batcher.asyncio, "sleep", no_sleep)
    row = _row("Call Jane Doe")
    database = _FakeDatabase([row])
    detector = _FakeDetector(
        {"Call Jane Doe": [("person", "Jane Doe")]}, failures=1
    )
    batcher = _batcher(monkeypatch, database, detector)
    rows = asyncio.run(batcher._fetch_pending())

    asyncio.run(batcher._process_batch(rows))

    assert len(detector.calls) == 2
    assert row.content == "Call [REDACTED:person]"


def test_terminal_failure_keeps_the_row_pending_for_a_later_retry(monkeypatch):
    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(redaction_batcher.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(settings, "VOICE_PII_MAX_ATTEMPTS", 2)
    row = _row("Call Jane Doe")
    database = _FakeDatabase([row])
    detector = _FakeDetector(
        {"Call Jane Doe": [("person", "Jane Doe")]}, failures=99
    )
    batcher = _batcher(monkeypatch, database, detector)
    rows = asyncio.run(batcher._fetch_pending())

    assert asyncio.run(batcher._process_batch(rows)) == 0

    assert len(detector.calls) == 2
    assert row.content == "Call Jane Doe"
    assert row.id not in batcher._seen_ids
    assert database.updates == []


def test_the_seen_set_prevents_duplicate_ai_calls(monkeypatch):
    row = _row("Call Jane Doe")
    database = _FakeDatabase([row])
    detector = _FakeDetector({"Call Jane Doe": [("person", "Jane Doe")]})
    batcher = _batcher(monkeypatch, database, detector)

    async def run():
        await batcher._poll_once(force=True)
        await batcher._poll_once(force=True)

    asyncio.run(run())

    assert len(detector.calls) == 1
    assert len(database.updates) == 1


def test_content_guard_retries_a_row_changed_by_another_writer(monkeypatch):
    row = _row("Call Jane Doe")
    database = _FakeDatabase([row])
    database.rowcount_by_id[row.id] = 0
    detector = _FakeDetector({"Call Jane Doe": [("person", "Jane Doe")]})
    batcher = _batcher(monkeypatch, database, detector)
    rows = asyncio.run(batcher._fetch_pending())

    asyncio.run(batcher._process_batch(rows))

    assert row.content == "Call Jane Doe"
    assert row.id not in batcher._seen_ids


def test_stale_rows_are_not_counted_as_processed(monkeypatch):
    row = _row("Call Jane Doe")
    database = _FakeDatabase([row])
    database.rowcount_by_id[row.id] = 0
    detector = _FakeDetector({"Call Jane Doe": [("person", "Jane Doe")]})
    batcher = _batcher(monkeypatch, database, detector)
    rows = asyncio.run(batcher._fetch_pending())

    assert asyncio.run(batcher._process_batch(rows)) == 0


def test_mark_failed_marks_only_rows_still_pending(monkeypatch):
    row = _row("Call Jane Doe")
    database = _FakeDatabase([row])
    detector = _FakeDetector()
    batcher = _batcher(monkeypatch, database, detector)
    asyncio.run(batcher._fetch_pending())

    asyncio.run(batcher.mark_failed())

    assert [params["id"] for params in database.updates] == [row.id]
    assert json.loads(database.updates[-1]["patch"]) == {
        "status": "failed",
        "failed": True,
    }
    assert row.message_metadata["redaction"] == {
        "status": "failed",
        "failed": True,
    }


def test_search_text_excludes_timing_redaction_and_frames():
    text = search_text(
        "hello",
        {
            "voice_turn_timing": {"stt_ms": 123},
            "redaction": {"status": "pending"},
            "frames": [{"type": "delta", "output": "hello"}],
            "tool_calls": [{"name": "lookup"}],
        },
    )

    assert "123" not in text
    assert "pending" not in text
    assert "frames" not in text
    assert "lookup" in text


def test_a_row_with_only_timing_is_redacted_without_a_model_call(monkeypatch):
    row = _row("", {"voice_turn_timing": {"turn_total_ms": 700}})
    database = _FakeDatabase([row])
    detector = _FakeDetector()
    batcher = _batcher(monkeypatch, database, detector)
    rows = asyncio.run(batcher._fetch_pending())

    processed = asyncio.run(batcher._process_batch(rows))

    assert processed == 1
    assert detector.calls == []
    assert row.message_metadata["redaction"]["status"] == "redacted"
    assert row.message_metadata["redaction"]["categories"] == {}


def test_pending_and_failed_rows_stay_hidden():
    assert is_hidden({"redaction": {"status": "pending"}}) is True
    assert is_hidden({"redaction": {"status": "failed", "failed": True}}) is True
    assert is_hidden({"redaction": {"failed": True}}) is True
    assert is_hidden({"redaction": {"status": "redacted"}}) is False
    assert is_hidden({"redaction": {"categories": {"Email": 1}}}) is False
    assert is_hidden(None) is False


def test_pending_marker_covers_only_roles_the_policy_redacts():
    settings = {
        "categories": [{"name": "Email"}],
        "ai": {"provider": "openai", "model": "gpt-4o-mini"},
    }
    policy = RedactionPolicy.from_settings(settings)

    assert pending_redaction(settings, role="user", env_type="prod") == {
        "status": "pending",
        "policy": settings,
        "envType": "prod",
    }
    assert pending_redaction(settings, role="assistant", env_type="dev") is not None
    assert pending_redaction(settings, role="tool", env_type="dev") is not None
    assert pending_redaction(settings, role="system", env_type="dev") is None
    assert policy.ai_active is True

    off = {
        "categories": [{"name": "Email"}],
        "ai": {"provider": "openai", "model": "gpt-4o-mini"},
        "conversation": {"user_messages": False},
    }
    assert pending_redaction(off, role="user", env_type="dev") is None

    no_model = {"categories": [{"name": "Email"}]}
    assert pending_redaction(no_model, role="user", env_type="dev") is None


def test_metadata_audit_merge_preserves_other_keys(monkeypatch):
    row = _row(
        "Jane Doe met Jane Doe",
        {
            "voice_turn_timing": {"turn_total_ms": 700},
            "redaction": {"categories": {"Email": 1}, "total": 1},
        },
    )
    database = _FakeDatabase([row])
    detector = _FakeDetector(
        {"Jane Doe met Jane Doe": [("person", "Jane Doe")]}
    )
    batcher = _batcher(monkeypatch, database, detector)
    rows = asyncio.run(batcher._fetch_pending())

    asyncio.run(batcher._process_batch(rows))

    patch = json.loads(database.updates[-1]["patch"])
    assert patch["redaction"] == {
        "status": "redacted",
        "categories": {"Email": 1, "person": 2},
        "total": 3,
    }
    assert "voice_turn_timing" not in patch
    assert row.message_metadata["voice_turn_timing"] == {"turn_total_ms": 700}
    assert row.message_metadata["redaction"]["categories"] == {
        "Email": 1,
        "person": 2,
    }


def test_tool_call_metadata_is_redacted_and_counted(monkeypatch):
    row = _row(
        "",
        {
            "tool_calls": [
                {
                    "id": "call_1",
                    "name": "lookup",
                    "args": {"email": "jane@example.com"},
                }
            ]
        },
        role="assistant",
    )
    database = _FakeDatabase([row])
    detector = _FakeDetector()
    batcher = _batcher(monkeypatch, database, detector)
    [pending] = asyncio.run(batcher._fetch_pending())
    detector.values[pending.search_text] = [("Email Address", "jane@example.com")]

    asyncio.run(batcher._process_batch([pending]))

    patch = json.loads(database.updates[-1]["patch"])
    assert patch["tool_calls"][0]["args"]["email"] == "[REDACTED:Email Address]"
    assert patch["tool_calls"][0]["id"] == "call_1"
    assert patch["redaction"]["categories"] == {"Email Address": 1}


def test_tool_results_are_redacted(monkeypatch):
    row = _row("Tool returned jane@example.com", role="tool")
    database = _FakeDatabase([row])
    detector = _FakeDetector(
        {"Tool returned jane@example.com": [("Email Address", "jane@example.com")]}
    )
    batcher = _batcher(monkeypatch, database, detector)

    asyncio.run(batcher._poll_once(force=True))

    assert row.content == "Tool returned [REDACTED:Email Address]"


def test_ui_transcript_frames_are_redacted_without_double_counting(monkeypatch):
    row = _row(
        "Call Jane Doe",
        {
            "ui_transcript": True,
            "frames": [
                {"type": "delta", "output": "Call "},
                {"type": "delta", "output": "Jane Doe"},
            ],
        },
    )
    database = _FakeDatabase([row])
    detector = _FakeDetector({"Call Jane Doe": [("person", "Jane Doe")]})
    batcher = _batcher(monkeypatch, database, detector)
    rows = asyncio.run(batcher._fetch_pending())

    asyncio.run(batcher._process_batch(rows))

    patch = json.loads(database.updates[-1]["patch"])
    assert [frame["output"] for frame in patch["frames"]] == [
        "",
        "Call [REDACTED:person]",
    ]
    assert patch["redaction"]["categories"] == {"person": 1}
    assert patch["redaction"]["total"] == 1


def test_a_slow_detector_does_not_block_a_turn(monkeypatch):
    monkeypatch.setattr(settings, "VOICE_PII_BATCH_MAX_MESSAGES", 1)
    monkeypatch.setattr(settings, "VOICE_PII_BATCH_POLL_SECONDS", 0.01)
    monkeypatch.setattr(settings, "VOICE_PII_MAX_ATTEMPTS", 1)
    row = _row("Call Jane Doe")
    database = _FakeDatabase([row])
    detector = _FakeDetector(
        {"Call Jane Doe": [("person", "Jane Doe")]}, delay=0.5
    )
    batcher = _batcher(monkeypatch, database, detector)

    async def run():
        started = time.perf_counter()
        batcher.start()
        await asyncio.sleep(0.05)
        turn_elapsed = time.perf_counter() - started
        assert turn_elapsed < 0.3
        assert batcher._task is not None and not batcher._task.done()
        await batcher.aclose(flush=False)

    asyncio.run(run())


def test_no_ai_redaction_without_a_model_or_with_transcript_redaction_off():
    empty = RedactionPolicy.from_settings(
        {"categories": [], "ai": {"provider": "", "model": ""}}
    )
    disabled = _policy(transcriptEnabled=False)

    assert empty.ai_active is False
    assert disabled.ai_active is False


def test_failed_batch_never_logs_the_detected_value(monkeypatch, caplog):
    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(redaction_batcher.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(settings, "VOICE_PII_MAX_ATTEMPTS", 1)
    row = _row("Call Jane Doe")
    database = _FakeDatabase([row])
    detector = _FakeDetector(
        {"Call Jane Doe": [("person", "Jane Doe")]}, failures=1
    )
    batcher = _batcher(monkeypatch, database, detector)
    rows = asyncio.run(batcher._fetch_pending())

    with caplog.at_level("WARNING"):
        asyncio.run(batcher._process_batch(rows))

    assert "Jane Doe" not in caplog.text
    assert row.content == "Call Jane Doe"


def test_a_non_openai_detector_model_still_goes_through_litellm(monkeypatch):
    seen = {}

    async def chat_completion(request, *, messages, response_format, user):
        seen["provider"] = request.provider
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"items": []})))]
        )

    async def refuse(*_args, **_kwargs):
        raise AssertionError("only OpenAI goes through the OpenAI library")

    monkeypatch.setattr(ai_detector.litellm_service, "chat_completion", chat_completion)
    monkeypatch.setattr(ai_detector.openai_text, "generate", refuse)
    detector = AiPiiDetector(
        RedactionAiConfig("gemini", "gemini-2.5-flash"),
        _user(),
        categories=("person",),
        mode="mask",
        ref_id=str(FLOW_ID),
        ref_name="Test agent",
    )

    asyncio.run(detector.redact(["Jane Doe"]))

    assert seen["provider"] == "gemini"


def test_openrouter_detector_model_uses_the_openrouter_adapter(monkeypatch):
    seen = {}

    async def generate(request, messages, response_format, user):
        seen["provider"] = request.provider
        seen["model"] = request.model
        return SimpleNamespace(output=json.dumps({"items": []}))

    async def refuse(*_args, **_kwargs):
        raise AssertionError("OpenRouter must not go through LiteLLM")

    monkeypatch.setattr(ai_detector.openrouter_text, "generate", generate)
    monkeypatch.setattr(ai_detector.litellm_service, "chat_completion", refuse)
    detector = AiPiiDetector(
        RedactionAiConfig("openrouter", "openai/gpt-4o-mini"),
        _user(),
        categories=("person",),
        mode="mask",
        ref_id=str(FLOW_ID),
        ref_name="Test agent",
    )

    asyncio.run(detector.redact(["Jane Doe"]))

    assert seen == {"provider": "openrouter", "model": "openai/gpt-4o-mini"}


@pytest.mark.parametrize("provider", ["openrouter/foo", "openai/foo"])
def test_detector_rejects_prefixed_provider_aliases_before_calling_a_provider(monkeypatch, provider):
    async def refuse(*_args, **_kwargs):
        raise AssertionError("an invalid provider must not reach any model call")

    monkeypatch.setattr(ai_detector.litellm_service, "chat_completion", refuse)
    monkeypatch.setattr(ai_detector.openai_text, "generate", refuse)
    monkeypatch.setattr(ai_detector.openrouter_text, "generate", refuse)
    detector = AiPiiDetector(
        RedactionAiConfig(provider, "openai/gpt-4o-mini", "attacker-cred"),
        _user(),
        categories=("person",),
        mode="mask",
        ref_id=str(FLOW_ID),
        ref_name="Test agent",
    )

    with pytest.raises(HTTPException) as error:
        asyncio.run(detector.redact(["Jane Doe"]))

    assert error.value.status_code == 400
    assert "Unsupported provider" in error.value.detail
