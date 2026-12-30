"""Caller voice commands, holds, and the 30-second silence timeouts."""

from __future__ import annotations

import asyncio

import pytest
from livekit.agents import StopResponse, llm

from voice_agent import call_control
from voice_agent.call_control import (
    COMMAND_END,
    COMMAND_HOLD,
    COMMAND_RESUME,
    CallControlAgent,
    CallController,
    parse_call_command,
)


@pytest.mark.parametrize(
    "text",
    [
        "end call",
        "End the call!",
        "Hang up",
        "hang up please",
        "Can you hang up?",
        "Disconnect",
        "disconnect the call",
        "please end this call",
        "hang it up",
        "end it now",
    ],
)
def test_end_commands_are_parsed(text):
    command = parse_call_command(text)
    assert command is not None
    assert command.kind == COMMAND_END


@pytest.mark.parametrize(
    "text",
    [
        "hold my order",
        "don't hang up",
        "should I hang up",
        "I was on hold for an hour",
        "hold on, I have a question",
        "continue reading",
        "record this call",
        "end",
    ],
)
def test_partial_and_negated_phrases_stay_conversation(text):
    assert parse_call_command(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "hold",
        "Hold on",
        "hold on please",
        "Hold until I speak",
        "can you hold on until I speak?",
        "hold on a second",
        "hold on a moment",
        "hold for a moment",
    ],
)
def test_hold_until_speech_commands_are_parsed(text):
    command = parse_call_command(text)
    assert command is not None
    assert command.kind == COMMAND_HOLD
    assert command.duration_seconds is None


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("hold for 2 minutes", 120.0),
        ("Hold for 30 seconds please", 30.0),
        ("hold on for two minutes", 120.0),
        ("hold for a minute", 60.0),
        ("hold for an hour", 3600.0),
        ("hold for half an hour", 1800.0),
        ("hold for a half hour", 1800.0),
        ("hold for an hour and a half", 3600.0),
        ("hold for one hundred minutes", 3600.0),
        ("hold for a hundred minutes", 3600.0),
        ("hold for a hundred seconds", 100.0),
        ("hold for a hundred and twenty seconds", 120.0),
        ("hold for two hundred seconds", 200.0),
        ("hold for 1 hour and 30 minutes", 3600.0),
        ("hold for 90 minutes", 3600.0),
        ("hold for 2 hours", 3600.0),
        ("can you hold for 45 seconds", 45.0),
    ],
)
def test_timed_hold_commands_cap_at_one_hour(text, seconds):
    command = parse_call_command(text)
    assert command is not None
    assert command.kind == COMMAND_HOLD
    assert command.duration_seconds == seconds


@pytest.mark.parametrize(
    "text",
    ["resume", "Continue.", "I'm back", "go ahead", "please resume", "can you continue?"],
)
def test_resume_commands_are_parsed(text):
    command = parse_call_command(text)
    assert command is not None
    assert command.kind == COMMAND_RESUME


class _Events:
    def __init__(self) -> None:
        self.muted: list[bool] = []
        self.interrupted = 0
        self.spoken = 0
        self.ended: list[str] = []
        self.passive = False
        self.hold_allowed = True

    def controller(self) -> CallController:
        return CallController(
            on_end=self.ended.append,
            set_audio_enabled=self.muted.append,
            interrupt_agent=self._interrupt,
            speak=self._speak,
            is_passive=lambda: self.passive,
            hold_allowed=lambda: self.hold_allowed,
        )

    def _interrupt(self) -> None:
        self.interrupted += 1

    def _speak(self) -> None:
        self.spoken += 1


def test_end_command_ends_the_call_once_without_a_reply():
    events = _Events()
    controller = events.controller()

    assert controller.handle_caller_transcript("end call").kind == COMMAND_END
    assert events.ended == ["user_initiated"]
    assert events.muted == [False]
    assert events.interrupted == 1
    assert controller.should_stop_response("end call") is True

    assert controller.handle_caller_transcript("hang up") is None
    assert controller.should_stop_response("hang up") is True
    assert events.ended == ["user_initiated"]
    assert events.muted == [False]
    assert events.interrupted == 1


def test_closing_a_held_call_cancels_the_hold_timer(monkeypatch):
    monkeypatch.setattr(call_control, "MAX_HOLD_SECONDS", 0.02)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.handle_caller_transcript("hold for 2 minutes")
        controller.cancel()
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert events.spoken == 0
    assert events.ended == []


@pytest.mark.parametrize("reason", ["user_initiated", "inactivity", "no_response"])
def test_new_close_reasons_use_the_normal_close_code(reason):
    from voice_agent.events import close_code_for

    assert close_code_for(reason) == 1000


def test_hold_command_mutes_and_drops_the_reply_until_speech_resumes():
    events = _Events()
    controller = events.controller()

    controller.handle_caller_transcript("hold for 2 minutes")
    assert controller.held is True
    assert controller.hold_duration_seconds == 120.0
    assert events.muted == [False]
    assert events.interrupted == 1
    assert controller.should_stop_response("hold for 2 minutes") is True

    controller.on_user_state_changed("speaking")
    assert controller.held is False
    assert events.muted == [False, True]
    assert events.spoken == 0
    assert controller.should_stop_response("what is my order") is False


def test_resume_phrase_cancels_a_hold_and_is_ordinary_outside_it():
    events = _Events()
    controller = events.controller()
    controller.handle_caller_transcript("hold on")
    assert controller.held is True

    assert controller.handle_caller_transcript("I'm back").kind == COMMAND_RESUME
    assert controller.held is False
    assert events.muted == [False, True]
    assert events.spoken == 0

    assert controller.handle_caller_transcript("continue").kind == COMMAND_RESUME
    assert controller.held is False
    assert events.ended == []


def test_timed_hold_expires_with_a_spoken_notice(monkeypatch):
    monkeypatch.setattr(call_control, "MAX_HOLD_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.handle_caller_transcript("hold for 2 minutes")
        assert controller.held is True
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert controller.held is False
    assert events.muted == [False, True]
    assert events.spoken == 1


@pytest.mark.parametrize("hold", ["hold on", "hold for 2 minutes"])
def test_end_command_works_while_held(hold):
    events = _Events()
    controller = events.controller()
    controller.handle_caller_transcript(hold)

    controller.handle_caller_transcript("end call")

    assert events.ended == ["user_initiated"]
    assert controller.should_stop_response("end call") is True


def test_inactivity_timeout_ends_after_both_sides_are_silent(monkeypatch):
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert events.ended == ["inactivity"]


def test_a_long_agent_answer_is_never_cut_off_by_inactivity(monkeypatch):
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        controller.on_agent_state_changed("speaking", "listening")
        await asyncio.sleep(0.06)
        assert events.ended == []
        controller.on_agent_state_changed("listening", "speaking")
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert events.ended == ["inactivity"]


def test_no_response_timeout_ends_after_a_caller_turn_with_no_answer(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        controller.on_user_state_changed("speaking")
        controller.on_user_state_changed("listening")
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert events.ended == ["no_response"]


def test_an_agent_reply_clears_the_no_response_timeout(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.2)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        controller.on_user_state_changed("speaking")
        controller.on_user_state_changed("listening")
        controller.on_agent_state_changed("speaking", "listening")
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert events.ended == []


def test_a_slow_tool_does_not_pause_the_no_response_timeout(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        controller.on_user_state_changed("speaking")
        controller.on_user_state_changed("listening")
        controller.on_agent_state_changed("thinking", "listening")
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert events.ended == ["no_response"]


def test_a_barged_in_caller_turn_without_a_reply_ends_with_no_response(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        controller.on_agent_state_changed("speaking", "listening")
        await asyncio.sleep(0.005)
        controller.on_user_state_changed("speaking")
        controller.on_agent_state_changed("listening", "speaking")
        controller.on_user_state_changed("listening")
        controller.handle_caller_transcript("what is my order")
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert events.ended == ["no_response"]


def test_normalized_duplicate_transcripts_are_handled_once(monkeypatch):
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.handle_caller_transcript("hold for 2 minutes")
        hold_task = controller._hold_task
        assert hold_task is not None
        assert controller.should_stop_response("Hold for 2 minutes!") is True
        assert controller._hold_task is hold_task
        controller.cancel()
        await asyncio.sleep(0)

    asyncio.run(run())


def test_releasing_a_hold_does_not_speak_a_resume_notice():
    events = _Events()
    controller = events.controller()
    controller.handle_caller_transcript("hold on")

    assert controller.release_hold(announce=False) is True
    assert controller.held is False
    assert events.muted == [False, True]
    assert events.spoken == 0


def test_a_held_call_is_not_ended_by_either_timeout(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        controller.handle_caller_transcript("hold on")
        await asyncio.sleep(0.08)
        assert events.ended == []
        controller.on_user_state_changed("speaking")
        assert controller.held is False
        await asyncio.sleep(0.01)
        assert events.ended == []

    asyncio.run(run())


def test_commands_and_timeouts_stay_off_while_a_person_owns_the_call(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        events.passive = True
        controller.pause()
        controller.handle_caller_transcript("end call")
        controller.handle_caller_transcript("hold for 2 minutes")
        controller.on_user_state_changed("speaking")
        controller.on_user_state_changed("listening")
        await asyncio.sleep(0.06)
        assert events.ended == []
        assert controller.held is False
        events.passive = False
        controller.resume()
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert events.ended == ["inactivity"]


def test_a_timed_hold_pauses_with_the_call_and_finishes_after_resume(monkeypatch):
    monkeypatch.setattr(call_control, "MAX_HOLD_SECONDS", 0.04)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.handle_caller_transcript("hold for 2 minutes")
        await asyncio.sleep(0.015)
        controller.pause()
        await asyncio.sleep(0.06)
        assert controller.held is True
        assert events.spoken == 0
        controller.resume()
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert controller.held is False
    assert events.spoken == 1


def test_a_final_transcript_during_caller_speech_does_not_arm_no_response(
    monkeypatch,
):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 1.0)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        controller.on_user_state_changed("speaking")
        controller.handle_caller_transcript("a long answer")
        await asyncio.sleep(0.05)
        assert events.ended == []
        controller.on_user_state_changed("listening")
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert events.ended == ["no_response"]


def test_the_no_response_timer_cannot_fire_while_the_caller_is_speaking(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller._caller_speaking = True
        controller._awaiting_response = True
        controller._arm_no_response()
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert events.ended == []


def test_an_agent_reply_before_a_late_final_transcript_clears_no_response(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.on_agent_state_changed("speaking", "listening")
        controller.on_agent_state_changed("listening", "speaking")
        controller.handle_caller_transcript("what is my order")
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert events.ended == []


def test_a_hold_is_ignored_while_hold_is_disallowed(monkeypatch):
    events = _Events()
    events.hold_allowed = False
    controller = events.controller()

    assert controller.handle_caller_transcript("hold on") is None
    assert controller.held is False
    assert events.muted == []
    assert events.interrupted == 0

    assert controller.handle_caller_transcript("end call").kind == COMMAND_END
    assert events.ended == ["user_initiated"]


def test_the_call_control_agent_drops_held_command_and_end_turns():
    events = _Events()
    controller = events.controller()
    completed: list[str] = []
    agent = CallControlAgent(
        instructions="",
        controller=controller,
        on_turn_completed=completed.append,
    )

    async def run() -> None:
        with pytest.raises(StopResponse):
            await agent.on_user_turn_completed(
                llm.ChatContext.empty(),
                llm.ChatMessage(role="user", content=["hold for 2 minutes"]),
            )
        assert controller.held is True

        await agent.on_user_turn_completed(
            llm.ChatContext.empty(),
            llm.ChatMessage(role="user", content=["what is my order"]),
        )
        assert controller.held is False

        with pytest.raises(StopResponse):
            await agent.on_user_turn_completed(
                llm.ChatContext.empty(),
                llm.ChatMessage(role="user", content=["end call"]),
            )

    asyncio.run(run())

    assert events.ended == ["user_initiated"]
    assert completed == [
        "hold for 2 minutes",
        "what is my order",
        "end call",
    ]
