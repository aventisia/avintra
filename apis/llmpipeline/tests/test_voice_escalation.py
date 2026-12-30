"""Escalation-to-a-person tests for Voice Agent Phase 5, Phase 2.

These cover the worker side of the escalation contract: the resolved settings
the Workspace APIs hand over, rule selection, the Twilio request payload, test
mode simulation, and the primary/fallback spoken fallback chain. No network or
LiveKit room is touched.

Run from ``apis/llmpipeline``:

    ./.venv/Scripts/python.exe -m pytest tests/test_voice_escalation.py -q
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import UUID

import pytest

from voice_agent.chat_bridge import voice_system_prompt
from voice_agent.escalation import coordinator as coordinator_module
from voice_agent.escalation import telephony_client
from voice_agent.escalation.coordinator import (
    DEFAULT_FALLBACK_MESSAGE,
    END_MESSAGE,
    REPROMPT_MESSAGE,
    WORKING_LINE,
    TransferCoordinator,
)
from voice_agent.escalation.last_fallback import (
    LAST_FALLBACK_CONFIRMATION,
    last_fallback_prompt,
    last_fallback_tool_instruction,
)
from voice_agent.escalation.models import (
    Destination,
    EscalationSettings,
    LastFallback,
    LastFallbackRequest,
    PhoneDestination,
    SipDestination,
    TransferOutcome,
    parse_settings,
)
from voice_agent.escalation.rules import select_rule
from voice_agent.escalation.telephony_client import TelephonyClient, TransferStart
from voice_agent.escalation.tool import pipeline_transfer_tool, realtime_transfer_tool
from voice_agent.escalation.twilio import HUMAN_LEG_TIMEOUT_SECONDS, TwilioTransferHandler
from voice_agent.handover import manager_instructions
from voice_agent.metadata import VoiceJobClaims

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")

SIP_DESTINATION = {
    "type": "sip",
    "sip": {"sipCallTo": "sip:7001@acme.sip.twilio.com", "dtmf": "wwww7001#"},
}


def _claims(*, mode: str = "live") -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id="conversation-1",
        mode=mode,
        space_id="space-1",
        env_type="dev",
        worker_token="worker-token",
        username="voice-tester",
        email="voice-tester@example.com",
    )


def _instructions(
    *,
    fallback: str = "reprompt",
    message: str = "",
    last_fallback: dict | None = None,
) -> dict:
    instructions = {
        "enabled": True,
        "rules": [
            {
                "id": "rule-1",
                "type": "phone",
                "label": "Billing",
                "condition": "Caller asks about invoices",
                "phone": {"number": "+60123456789"},
                "fallbackDestination": SIP_DESTINATION,
            }
        ],
        "fallback": fallback,
        "fallbackMessage": message,
    }
    if last_fallback is not None:
        instructions["lastFallback"] = last_fallback
    return instructions


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def __getattr__(self, name: str):
        def record(*args, **kwargs) -> None:
            self.calls.append((name, args, kwargs))

        return record

    def names(self) -> list[str]:
        return [name for name, _, _ in self.calls]

    def only(self, name: str) -> dict:
        matching = [kwargs for event, _, kwargs in self.calls if event == name]
        assert len(matching) == 1, matching
        return matching[0]


class _Playback:
    async def wait_for_playout(self) -> None:
        return None


class _Session:
    def __init__(
        self,
        escalation: dict,
        *,
        mode: str = "test",
        playback: bool = False,
    ) -> None:
        self.agent_settings = {"escalation": escalation}
        self.claims = _claims(mode=mode)
        self.events = _Recorder()
        self.caller_identity = "caller-1"
        self.agent_session = None
        self.spoken: list[str] = []
        self.closed_reason: str | None = None
        self.passive = False
        self._playback = _Playback() if playback else None

    def speak_verbatim(self, text: str):
        self.spoken.append(text)
        return self._playback

    def mark_closed(self, reason: str) -> None:
        self.closed_reason = reason

    def enter_passive_mode(self) -> None:
        self.passive = True

    def dialed(self) -> list[Destination]:
        return [args[1] for name, args, _ in self.events.calls if name == "escalation_dialing"]


class _Handler:
    def __init__(self, outcomes: list[TransferOutcome]) -> None:
        self._outcomes = list(outcomes)
        self.attempts: list[tuple[str, Destination, str]] = []
        self.cancelled = 0

    async def transfer(self, rule_id: str, destination: Destination, summary: str):
        self.attempts.append((rule_id, destination, summary))
        return self._outcomes.pop(0)

    async def cancel_pending(self) -> None:
        self.cancelled += 1


def _coordinator(session: _Session, outcomes: list[TransferOutcome] | None = None):
    coordinator = TransferCoordinator(session)
    coordinator._handler = _Handler(outcomes or [])
    return coordinator


def test_parse_settings_keeps_resolved_destinations_only() -> None:
    settings = parse_settings(_instructions(fallback="message", message=" No one is free. "))

    assert settings.enabled is True
    assert settings.fallback == "message"
    assert settings.fallback_message == "No one is free."
    rule = settings.rules[0]
    assert rule.destination == Destination(
        type="phone", phone=PhoneDestination(number="+60123456789")
    )
    assert rule.fallback == Destination(
        type="sip",
        sip=SipDestination(
            sip_call_to="sip:7001@acme.sip.twilio.com",
            dtmf="wwww7001#",
        ),
    )


def test_parse_settings_caps_rules_and_disables_an_empty_set() -> None:
    many = {
        "enabled": True,
        "rules": [
            {
                "id": f"rule-{index}",
                "type": "phone",
                "label": f"Rule {index}",
                "condition": "condition",
                "phone": {"number": "+60123456789"},
            }
            for index in range(12)
        ],
    }
    assert len(parse_settings(many).rules) == 10
    assert parse_settings({"enabled": True, "rules": []}).active is False
    assert parse_settings({"enabled": False, "rules": many["rules"]}).active is False
    assert parse_settings(None).active is False


def test_parse_settings_reads_a_valid_last_fallback() -> None:
    settings = parse_settings(
        _instructions(
            fallback="message",
            message="No one is free.",
            last_fallback={"enabled": True, "email": " support@company.com "},
        )
    )

    assert settings.last_fallback == LastFallback(email="support@company.com")
    assert parse_settings(
        _instructions(last_fallback={"enabled": False, "email": "support@company.com"})
    ).last_fallback is None
    assert parse_settings(
        _instructions(last_fallback={"enabled": True, "email": "not-an-email"})
    ).last_fallback is None
    assert parse_settings(
        _instructions(last_fallback={"enabled": True, "email": "support@company"})
    ).last_fallback is None
    assert parse_settings(
        _instructions(
            last_fallback={"enabled": True, "email": f"{'a' * 243}@company.com"}
        )
    ).last_fallback is None
    for email in (
        "support@.com",
        "support@company.com\u007f",
        "support@company.com\u0080",
        "support@company.com\u009f",
    ):
        assert parse_settings(
            _instructions(last_fallback={"enabled": True, "email": email})
        ).last_fallback is None
    assert parse_settings(
        {
            "enabled": False,
            "rules": settings.rules,
            "lastFallback": {"enabled": True, "email": "support@company.com"},
        }
    ).last_fallback is None


def test_all_destinations_failing_hands_off_to_last_fallback_without_speaking(
) -> None:
    session = _Session(
        _instructions(
            fallback="message",
            message="A teammate will call you back.",
            last_fallback={"enabled": True, "email": "support@company.com"},
        ),
        mode="live",
    )
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(False, "sip_rejected", "sip"),
        ],
    )

    outcome = asyncio.run(coordinator.transfer("caller asked for billing", "rule-1"))

    assert outcome.ok is False
    assert outcome.last_fallback == LastFallbackRequest(
        support_email="support@company.com",
        fallback_message="A teammate will call you back.",
    )
    assert session.spoken == [WORKING_LINE]
    assert coordinator.suppresses_reply is False
    assert coordinator.is_idle is True


def test_a_connected_transfer_does_not_trigger_last_fallback() -> None:
    session = _Session(
        _instructions(
            last_fallback={"enabled": True, "email": "support@company.com"}
        ),
        mode="live",
    )
    coordinator = _coordinator(
        session,
        [TransferOutcome(True, "connected", "phone")],
    )

    outcome = asyncio.run(coordinator.transfer("caller asked for billing", "rule-1"))

    assert outcome.ok is True
    assert outcome.last_fallback is None
    assert session.spoken == [WORKING_LINE]


def test_test_mode_simulation_does_not_trigger_last_fallback(monkeypatch) -> None:
    monkeypatch.setattr(coordinator_module, "SIMULATED_DELAY_SECONDS", 0)
    session = _Session(
        _instructions(
            last_fallback={"enabled": True, "email": "support@company.com"}
        ),
        mode="test",
    )
    coordinator = _coordinator(session)

    outcome = asyncio.run(coordinator.transfer("caller asked for billing", "rule-1"))

    assert outcome.code == "simulated"
    assert outcome.last_fallback is None
    assert session.spoken == [WORKING_LINE, REPROMPT_MESSAGE]


def test_last_fallback_uses_the_configured_spoken_fallback_on_email_failure() -> None:
    session = _Session(
        _instructions(
            fallback="end",
            last_fallback={"enabled": True, "email": "support@company.com"},
        ),
        mode="live",
    )
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(False, "timeout", "sip"),
        ],
    )

    outcome = asyncio.run(coordinator.transfer("caller asked for billing", "rule-1"))

    assert outcome.last_fallback == LastFallbackRequest(
        support_email="support@company.com",
        fallback_message=END_MESSAGE,
        ends_call=True,
    )
    instruction = last_fallback_tool_instruction(outcome.last_fallback)
    assert "end_call" in instruction
    assert END_MESSAGE in instruction


def test_last_fallback_end_call_guidance_is_only_for_end_fallback() -> None:
    end_prompt = last_fallback_prompt(
        _instructions(
            fallback="end",
            last_fallback={"enabled": True, "email": "support@company.com"},
        )
    )
    assert end_prompt is not None
    assert "end_call" in end_prompt

    reprompt_prompt = last_fallback_prompt(
        _instructions(
            fallback="reprompt",
            last_fallback={"enabled": True, "email": "support@company.com"},
        )
    )
    assert reprompt_prompt is not None
    assert "end_call" not in reprompt_prompt

    reprompt_instruction = last_fallback_tool_instruction(
        LastFallbackRequest(
            support_email="support@company.com",
            fallback_message=REPROMPT_MESSAGE,
        )
    )
    assert "end_call" not in reprompt_instruction


def test_last_fallback_guidance_and_tool_instruction_name_the_support_email_and_confirmation() -> None:
    raw = _instructions(
        last_fallback={"enabled": True, "email": "support@company.com"}
    )
    prompt = last_fallback_prompt(raw)
    assert prompt is not None
    assert "support@company.com" in prompt
    assert LAST_FALLBACK_CONFIRMATION in prompt
    assert last_fallback_prompt(None) is None
    assert last_fallback_prompt(
        _instructions(last_fallback={"enabled": False, "email": "support@company.com"})
    ) is None

    instruction = last_fallback_tool_instruction(
        LastFallbackRequest(
            support_email="support@company.com",
            fallback_message="Please try again later.",
        )
    )
    assert "support@company.com" in instruction
    assert LAST_FALLBACK_CONFIRMATION in instruction
    assert "Please try again later." in instruction

    agent = {
        "persona": {"systemPrompt": "Help the caller."},
        "escalation": raw,
    }
    assert "support@company.com" in (voice_system_prompt(agent) or "")
    manager = {"escalation": raw}
    assert "support@company.com" in manager_instructions(manager, "Context")


def test_pipeline_transfer_tool_returns_the_last_fallback_instruction() -> None:
    session = _Session(
        _instructions(
            last_fallback={"enabled": True, "email": "support@company.com"}
        ),
        mode="live",
    )
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(False, "timeout", "sip"),
        ],
    )
    tool = pipeline_transfer_tool(coordinator)

    result = asyncio.run(
        tool.ainvoke({"reason": "caller asked for billing", "rule_id": "rule-1"})
    )

    assert isinstance(result, str)
    assert "support@company.com" in result
    assert LAST_FALLBACK_CONFIRMATION in result
    assert session.spoken == [WORKING_LINE]


def test_realtime_transfer_tool_requests_a_reply_only_for_last_fallback() -> None:
    session = _Session(
        _instructions(
            last_fallback={"enabled": True, "email": "support@company.com"}
        ),
        mode="live",
    )
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(False, "timeout", "sip"),
        ],
    )
    tool = realtime_transfer_tool(coordinator)

    result = asyncio.run(
        tool(reason="caller asked for billing", rule_id="rule-1")
    )

    assert "support@company.com" in result.output
    assert result.reply_required is True


def test_parse_settings_skips_unknown_or_missing_phone_destinations_but_keeps_an_unresolved_sip_rule() -> None:
    settings = parse_settings(
        {
            "enabled": True,
            "rules": [
                {"id": "phone-missing", "type": "phone", "phone": {}},
                {"id": "sip-missing", "type": "sip", "sip": {}},
                {"id": "unknown", "type": "carrier-pigeon"},
                {
                    "id": "kept",
                    "type": "sip",
                    "sip": {"sipCallTo": "sip:7001@acme.sip.twilio.com"},
                },
            ],
        }
    )

    assert [rule.id for rule in settings.rules] == ["sip-missing", "kept"]
    assert settings.rules[0].label == "sip"
    assert settings.rules[0].destination.sip.sip_call_to == ""


def test_unresolved_sip_destination_reports_sip_not_configured() -> None:
    session = _Session(_instructions(), mode="live")
    handler = TwilioTransferHandler(session)

    sip = asyncio.run(
        handler.transfer(
            "rule-1",
            Destination(type="sip", sip=SipDestination(sip_call_to="")),
            "",
        )
    )
    phone = asyncio.run(
        handler.transfer(
            "rule-1",
            Destination(type="phone", phone=PhoneDestination(number="")),
            "",
        )
    )

    assert sip == TransferOutcome(False, "sip_not_configured", "sip")
    assert phone == TransferOutcome(False, "destination_missing", "phone")


def test_human_leg_budget_covers_ringing_briefing_and_gather() -> None:
    # 30 s ringing + spoken briefing + 15 s accept gather; the worker cannot see those phases.
    assert HUMAN_LEG_TIMEOUT_SECONDS >= 75


def test_transfer_times_out_and_cancels_the_human_leg(monkeypatch) -> None:
    session = _Session(_instructions(), mode="live")
    handler = TwilioTransferHandler(session)
    cancelled: list[str] = []

    async def fake_start(**_kwargs) -> TransferStart:
        return TransferStart(code="dialing", call_sid="CA1")

    async def fake_wait() -> bool:
        return False

    async def fake_cancel(call_sid: str) -> None:
        cancelled.append(call_sid)

    monkeypatch.setattr(handler._client, "start", fake_start)
    monkeypatch.setattr(handler, "_wait_for_human", fake_wait)
    monkeypatch.setattr(handler._client, "cancel", fake_cancel)

    outcome = asyncio.run(
        handler.transfer(
            "rule-1",
            Destination(type="phone", phone=PhoneDestination(number="+60123456789")),
            "Billing request",
        )
    )

    assert outcome == TransferOutcome(False, "timeout", "phone")
    assert cancelled == ["CA1"]


def test_transfer_fails_fast_when_dialing_has_no_call_sid(monkeypatch) -> None:
    session = _Session(_instructions(), mode="live")
    handler = TwilioTransferHandler(session)
    waited: list[bool] = []

    async def fake_start(**_kwargs) -> TransferStart:
        return TransferStart(code="dialing", transfer_id="transfer-1", call_sid=None)

    async def fail_if_waiting() -> bool:
        waited.append(True)
        return True

    monkeypatch.setattr(handler._client, "start", fake_start)
    monkeypatch.setattr(handler, "_wait_for_human", fail_if_waiting)

    outcome = asyncio.run(
        handler.transfer(
            "rule-1",
            Destination(type="phone", phone=PhoneDestination(number="+60123456789")),
            "",
        )
    )

    assert outcome == TransferOutcome(False, "twilio_rejected", "phone")
    assert waited == []


def test_human_identity_is_unique_per_transfer(monkeypatch) -> None:
    session = _Session(_instructions(), mode="live")
    handler = TwilioTransferHandler(session)
    seen: list[str] = []

    async def fake_start(**_kwargs) -> TransferStart:
        return TransferStart(code="dialing", transfer_id="transfer-9", call_sid="CA1")

    async def fake_wait() -> bool:
        seen.append(handler._human_identity)
        return False

    async def fake_cancel(_call_sid: str) -> None:
        return None

    monkeypatch.setattr(handler._client, "start", fake_start)
    monkeypatch.setattr(handler, "_wait_for_human", fake_wait)
    monkeypatch.setattr(handler._client, "cancel", fake_cancel)

    asyncio.run(
        handler.transfer(
            "rule-1",
            Destination(type="phone", phone=PhoneDestination(number="+60123456789")),
            "",
        )
    )

    assert seen == ["human-transfer-9"]


def test_a_second_failed_transfer_still_speaks_and_dials() -> None:
    session = _Session(
        _instructions(fallback="message", message="No one is free."),
        mode="live",
    )
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(False, "timeout", "sip"),
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(False, "timeout", "sip"),
        ],
    )

    asyncio.run(coordinator.transfer("caller asked", "rule-1"))
    asyncio.run(coordinator.transfer("caller asked again", "rule-1"))

    assert session.spoken == [
        WORKING_LINE,
        "No one is free.",
        WORKING_LINE,
        "No one is free.",
    ]
    assert len(coordinator._handler.attempts) == 4


def test_transfer_returns_the_backend_error_code_without_waiting(monkeypatch) -> None:
    session = _Session(_instructions(), mode="live")
    handler = TwilioTransferHandler(session)

    async def fake_start(**_kwargs) -> TransferStart:
        return TransferStart(code="telephony_not_configured")

    async def fail_if_waiting() -> bool:
        raise AssertionError("a rejected transfer must not wait for a human")

    monkeypatch.setattr(handler._client, "start", fake_start)
    monkeypatch.setattr(handler, "_wait_for_human", fail_if_waiting)

    outcome = asyncio.run(
        handler.transfer(
            "rule-1",
            Destination(type="phone", phone=PhoneDestination(number="+60123456789")),
            "",
        )
    )

    assert outcome == TransferOutcome(False, "telephony_not_configured", "phone")


def test_select_rule_prefers_the_requested_id_and_falls_back_to_the_first() -> None:
    settings = parse_settings(_instructions())
    first = settings.rules[0]
    requested = EscalationSettings(
        enabled=True,
        rules=(first,),
    )

    assert select_rule(requested, "RULE-1", conversation_id="conversation-1") is first
    assert select_rule(requested, "missing", conversation_id="conversation-1") is first
    assert select_rule(EscalationSettings(), "rule-1", conversation_id="conversation-1") is None


def test_transfer_returns_escalation_disabled_when_inactive() -> None:
    session = _Session({"enabled": False, "rules": []})
    coordinator = _coordinator(session)

    outcome = asyncio.run(coordinator.transfer("caller asked"))

    assert outcome == TransferOutcome(False, "escalation_disabled", "")
    assert session.spoken == []
    assert session.events.calls == []


def test_transfer_rejects_a_second_call_while_one_is_running() -> None:
    session = _Session(_instructions())
    coordinator = _coordinator(session)
    coordinator._transferring = True

    outcome = asyncio.run(coordinator.transfer("caller asked"))

    assert outcome == TransferOutcome(False, "in_progress", "")
    assert session.spoken == []


def test_declined_transfer_emits_declined_not_failed() -> None:
    session = _Session(_instructions(), mode="live")
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "declined", "phone"),
            TransferOutcome(False, "declined", "sip"),
        ],
    )

    outcome = asyncio.run(coordinator.transfer("caller asked", "rule-1"))

    assert outcome == TransferOutcome(False, "declined", "sip")
    declined = [entry for entry in session.events.calls if entry[0] == "escalation_declined"]
    assert len(declined) == 2
    assert declined[0][1] == ("rule-1", "phone")
    assert [entry for entry in session.events.calls if entry[0] == "escalation_failed"] == []


def test_test_mode_simulates_without_dialing_and_runs_the_spoken_fallback(monkeypatch) -> None:
    monkeypatch.setattr(coordinator_module, "SIMULATED_DELAY_SECONDS", 0)
    session = _Session(_instructions())
    coordinator = _coordinator(session)

    outcome = asyncio.run(coordinator.transfer("caller asked for billing", "rule-1"))

    assert outcome == TransferOutcome(False, "simulated", "phone")
    assert coordinator._handler.attempts == []
    assert session.spoken == [WORKING_LINE, REPROMPT_MESSAGE]
    assert session.events.names() == ["escalation_simulated"]
    simulated = session.events.only("escalation_simulated")
    assert simulated["label"] == "Billing"
    assert simulated["fallback_chain"] == ["phone", "sip", "reprompt"]
    assert session.passive is False


def test_transfer_tries_the_fallback_destination_and_connects() -> None:
    session = _Session(_instructions(), mode="live")
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(True, "connected", "sip"),
        ],
    )

    outcome = asyncio.run(coordinator.transfer("caller asked for billing", "rule-1"))

    assert outcome.ok is True
    assert [(destination.type) for _, destination, _ in coordinator._handler.attempts] == [
        "phone",
        "sip",
    ]
    assert coordinator._handler.attempts[0][1].phone == PhoneDestination(number="+60123456789")
    assert coordinator._handler.attempts[1][1].sip.sip_call_to == (
        "sip:7001@acme.sip.twilio.com"
    )
    assert session.events.names() == [
        "escalation_dialing",
        "escalation_failed",
        "escalation_dialing",
        "escalation_connected",
    ]
    assert [event["fallback"] for event in _event_kwargs(session, "escalation_dialing")] == [
        False,
        True,
    ]
    assert session.spoken == [WORKING_LINE]
    assert session.passive is True


def _event_kwargs(session: _Session, name: str) -> list[dict]:
    return [kwargs for event, _, kwargs in session.events.calls if event == name]


def test_transfer_speaks_the_configured_message_after_both_destinations_fail() -> None:
    session = _Session(
        _instructions(fallback="message", message="A teammate will call you back."),
        mode="live",
    )
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "twilio_rejected", "phone"),
            TransferOutcome(False, "sip_rejected", "sip"),
        ],
    )

    outcome = asyncio.run(coordinator.transfer("caller asked for billing"))

    assert outcome.ok is False
    assert session.spoken == [WORKING_LINE, "A teammate will call you back."]
    assert session.passive is False


def test_transfer_ends_the_call_after_playout_when_the_fallback_is_end() -> None:
    session = _Session(_instructions(fallback="end"), mode="live", playback=True)
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(False, "sip_rejected", "sip"),
        ],
    )

    async def run() -> TransferOutcome:
        result = await coordinator.transfer("caller asked for billing")
        await asyncio.sleep(0)
        return result

    outcome = asyncio.run(run())

    assert outcome.ok is False
    assert session.closed_reason == "task_completed"


def test_default_message_is_used_when_message_fallback_is_empty() -> None:
    session = _Session(_instructions(fallback="message"), mode="live")
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(False, "sip_rejected", "sip"),
        ],
    )

    asyncio.run(coordinator.transfer("caller asked for billing"))

    assert session.spoken[-1] == DEFAULT_FALLBACK_MESSAGE


def test_aclose_cancels_a_pending_leg_that_never_connected() -> None:
    session = _Session(_instructions(), mode="live")
    coordinator = _coordinator(session)

    asyncio.run(coordinator.aclose())

    assert coordinator._handler.cancelled == 1


def test_telephony_client_sends_only_the_resolved_destination(monkeypatch) -> None:
    captured: dict[str, object] = {}

    async def fake_post(claims, path, payload):
        captured["path"] = path
        captured["payload"] = payload
        return {"code": "dialing", "transferToken": "transfer-token", "callSid": "CA1"}

    monkeypatch.setattr(telephony_client, "_post", fake_post)

    start = asyncio.run(
        TelephonyClient(_claims()).start(
            rule_id="rule-1",
            destination_type="sip",
            destination="sip:7001@acme.sip.twilio.com",
            dtmf="wwww7001#",
            summary="Billing request",
            caller_identity="caller-1",
        )
    )

    assert start == TransferStart(code="dialing", transfer_token="transfer-token", call_sid="CA1")
    assert captured["path"] == "transfer"
    assert captured["payload"] == {
        "conversationId": "conversation-1",
        "roomName": "voice-room",
        "callerIdentity": "caller-1",
        "ruleId": "rule-1",
        "destinationType": "sip",
        "destination": "sip:7001@acme.sip.twilio.com",
        "dtmf": "wwww7001#",
        "summary": "Billing request",
    }


def test_telephony_client_maps_failures_to_the_destination_error_code(monkeypatch) -> None:
    async def fake_post(claims, path, payload):
        return None

    monkeypatch.setattr(telephony_client, "_post", fake_post)
    client = TelephonyClient(_claims())

    sip = asyncio.run(
        client.start(
            rule_id="rule-1",
            destination_type="sip",
            destination="sip:7001@acme.sip.twilio.com",
            dtmf=None,
            summary="",
            caller_identity="caller-1",
        )
    )
    phone = asyncio.run(
        client.start(
            rule_id="rule-1",
            destination_type="phone",
            destination="+60123456789",
            dtmf=None,
            summary="",
            caller_identity="caller-1",
        )
    )

    assert sip.code == "sip_rejected"
    assert phone.code == "twilio_rejected"


def test_telephony_client_maps_worker_auth_to_a_distinct_code(monkeypatch) -> None:
    async def fake_post(claims, path, payload):
        return {"code": telephony_client.WORKER_AUTH_FAILED}

    monkeypatch.setattr(telephony_client, "_post", fake_post)
    client = TelephonyClient(_claims())

    sip = asyncio.run(
        client.start(
            rule_id="rule-1",
            destination_type="sip",
            destination="sip:7001@acme.sip.twilio.com",
            dtmf=None,
            summary="",
            caller_identity="caller-1",
        )
    )
    phone = asyncio.run(
        client.start(
            rule_id="rule-1",
            destination_type="phone",
            destination="+60123456789",
            dtmf=None,
            summary="",
            caller_identity="caller-1",
        )
    )

    assert sip.code == "worker_auth_failed"
    assert phone.code == "worker_auth_failed"


def test_post_maps_401_and_403_to_worker_auth_failed(monkeypatch) -> None:
    import httpx

    from voice_agent.escalation import telephony_client as client_module

    for status in (401, 403):
        response = SimpleNamespace(
            status_code=status,
            is_success=False,
            json=lambda: {"data": {"code": "dialing"}},
        )

        class _Client:
            async def post(self, *args, **kwargs):
                return response

        monkeypatch.setattr(
            client_module, "async_httpx_client", lambda: _Client()
        )
        monkeypatch.setattr(
            client_module, "workspace_api_url", lambda: "https://workspace.example"
        )

        data = asyncio.run(
            client_module._post(_claims(), "transfer", {"conversationId": "c"})
        )

        assert data == {"code": "worker_auth_failed"}

    rejected = SimpleNamespace(
        status_code=500,
        is_success=False,
        json=lambda: {"data": {"code": "dialing"}},
    )

    class _FailingClient:
        async def post(self, *args, **kwargs):
            return rejected

    monkeypatch.setattr(client_module, "async_httpx_client", lambda: _FailingClient())

    assert (
        asyncio.run(client_module._post(_claims(), "transfer", {})) is None
    )


def test_coordinator_human_left_restores_audio_and_emits_escalation_ended() -> None:
    session = _Session(_instructions(), mode="live")
    coordinator = _coordinator(session)
    audio: list[bool] = []
    coordinator._handler.set_caller_audio_enabled = audio.append
    coordinator._handler.human_identity = "human-transfer-1"
    coordinator._connected = True
    coordinator._connected_rule = coordinator.settings.rules[0]

    assert asyncio.run(coordinator.human_left()) is True

    assert coordinator.is_connected is False
    assert coordinator.is_idle is True
    assert audio == [True]
    ended = [entry for entry in session.events.calls if entry[0] == "escalation_ended"]
    assert ended == [
        (
            "escalation_ended",
            ("rule-1", "phone"),
            {"label": "Billing"},
        )
    ]


def test_transfer_pauses_call_control_while_dialing_and_resumes_on_failure() -> None:
    session = _Session(_instructions(), mode="live")
    calls: list[str] = []

    class _Controller:
        def pause(self) -> None:
            calls.append("pause")

        def resume(self) -> None:
            calls.append("resume")

    session.call_controller = _Controller()
    coordinator = _coordinator(
        session,
        [
            TransferOutcome(False, "timeout", "phone"),
            TransferOutcome(False, "sip_rejected", "sip"),
        ],
    )

    asyncio.run(coordinator.transfer("caller asked for billing", "rule-1"))
    assert calls == ["pause", "resume"]
    assert session.passive is False

    calls.clear()
    coordinator._handler._outcomes = [TransferOutcome(True, "connected", "phone")]
    asyncio.run(coordinator.transfer("caller asked for billing", "rule-1"))
    assert calls == ["pause"]
    assert session.passive is True


def test_coordinator_human_left_is_a_noop_when_no_human_is_connected() -> None:
    session = _Session(_instructions(), mode="live")
    coordinator = _coordinator(session)

    assert asyncio.run(coordinator.human_left()) is False

    assert [entry for entry in session.events.calls if entry[0] == "escalation_ended"] == []


def test_twilio_handler_exposes_identity_and_reenables_caller_audio() -> None:
    session = _Session(_instructions(), mode="live")
    audio: list[bool] = []
    session.agent_session = SimpleNamespace(
        input=SimpleNamespace(set_audio_enabled=audio.append)
    )
    handler = TwilioTransferHandler(session)
    handler._human_identity = "human-transfer-2"

    assert handler.human_identity == "human-transfer-2"
    handler.set_caller_audio_enabled(True)

    assert audio == [True]


def test_coordinator_exposes_idle_transferring_and_connected() -> None:
    session = _Session(_instructions(), mode="live")
    coordinator = _coordinator(session)

    assert coordinator.is_idle is True
    assert coordinator.is_transferring is False
    assert coordinator.is_connected is False

    coordinator._transferring = True
    assert coordinator.is_idle is False
    assert coordinator.is_transferring is True

    coordinator._transferring = False
    coordinator._connected = True
    assert coordinator.is_idle is False
    assert coordinator.is_connected is True


def test_unknown_rule_id_uses_the_first_rule(monkeypatch) -> None:
    session = _Session(_instructions(), mode="live")
    coordinator = _coordinator(session, [TransferOutcome(True, "connected", "phone")])

    asyncio.run(coordinator.transfer("caller asked", "does-not-exist"))

    assert coordinator._handler.attempts[0][0] == "rule-1"


def test_simulated_fallback_chain_includes_message_mode(monkeypatch) -> None:
    monkeypatch.setattr(coordinator_module, "SIMULATED_DELAY_SECONDS", 0)
    session = _Session(_instructions(fallback="message", message="Bye."))
    coordinator = _coordinator(session)

    asyncio.run(coordinator.transfer("caller asked"))

    assert session.events.only("escalation_simulated")["fallback_chain"] == [
        "phone",
        "sip",
        "message",
    ]


def test_telephony_transfer_endpoints_accept_the_voice_worker_scheme() -> None:
    from pathlib import Path

    workspace = Path(__file__).resolve().parents[2] / "WorcBackend-legacy" / "WorkspaceAPIs"
    controller = (
        workspace / "Features" / "VoiceTelephony" / "VoiceTelephonyController.cs"
    ).read_text(encoding="utf-8")
    attribute = (
        Path(__file__).resolve().parents[2]
        / "WorcBackend-legacy"
        / "AspNetToolkit"
        / "Attributes"
        / "AllowVoiceWorkerAttribute.cs"
    ).read_text(encoding="utf-8")

    assert "AuthenticationSchemes = $\"{JwtBearerDefaults.AuthenticationScheme},{Scheme}\"" in attribute
    for method in ("InsertTransfer", "DeleteTransfer"):
        marker = f"[AllowVoiceWorker]\n    public async Task<ActionResult"
        assert marker in controller
        method_index = controller.index(f" {method}(")
        attribute_index = controller.rindex("[AllowVoiceWorker]", 0, method_index)
        assert method_index - attribute_index < 220


@pytest.mark.parametrize("fallback", ["reprompt", "message", "end"])
def test_every_spoken_fallback_runs_in_test_mode(monkeypatch, fallback: str) -> None:
    monkeypatch.setattr(coordinator_module, "SIMULATED_DELAY_SECONDS", 0)
    session = _Session(_instructions(fallback=fallback, message="Bye."), playback=True)
    coordinator = _coordinator(session)

    async def run() -> TransferOutcome:
        result = await coordinator.transfer("caller asked")
        await asyncio.sleep(0)
        return result

    asyncio.run(run())

    assert session.spoken[0] == WORKING_LINE
    assert len(session.spoken) == 2
