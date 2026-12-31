"""Tool-driven call holds and the 30-second silence timeouts."""

from __future__ import annotations

import asyncio

import pytest
from livekit.agents import llm

from voice_agent import call_control
from voice_agent.call_control import CallControlAgent, CallController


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


def test_start_hold_mutes_and_resumes_until_speech():
    events = _Events()
    controller = events.controller()

    assert controller.start_hold(None) is True
    assert controller.held is True
    assert controller.hold_duration_seconds is None
    assert events.muted == [False]
    assert events.interrupted == 1

    controller.on_user_state_changed("speaking")
    assert controller.held is False
    assert events.muted == [False, True]
    assert events.spoken == 0


@pytest.mark.parametrize(
    ("requested", "expected"),
    [(120, 120.0), (3600, 3600.0), (7200, 3600.0), (0.5, 0.5)],
)
def test_timed_hold_caps_at_one_hour(requested, expected):
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        assert controller.start_hold(requested) is True
        assert controller.hold_duration_seconds == expected
        controller.cancel()
        await asyncio.sleep(0)

    asyncio.run(run())


@pytest.mark.parametrize("requested", [0, -1, "soon", True])
def test_invalid_hold_duration_is_rejected(requested):
    events = _Events()
    controller = events.controller()

    assert controller.start_hold(requested) is False
    assert controller.held is False
    assert events.muted == []
    assert events.interrupted == 0


def test_closing_a_held_call_cancels_the_hold_timer(monkeypatch):
    monkeypatch.setattr(call_control, "MAX_HOLD_SECONDS", 0.02)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start_hold(120)
        controller.cancel()
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert events.spoken == 0
    assert events.ended == []


@pytest.mark.parametrize("reason", ["user_initiated", "inactivity", "no_response"])
def test_new_close_reasons_use_the_normal_close_code(reason):
    from voice_agent.events import close_code_for

    assert close_code_for(reason) == 1000


def test_timed_hold_expires_with_a_spoken_notice(monkeypatch):
    monkeypatch.setattr(call_control, "MAX_HOLD_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start_hold(120)
        assert controller.held is True
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert controller.held is False
    assert events.muted == [False, True]
    assert events.spoken == 1


def test_ending_a_held_call_cancels_the_hold(monkeypatch):
    monkeypatch.setattr(call_control, "MAX_HOLD_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start_hold(120)
        controller.on_user_state_changed("speaking")
        controller.end("inactivity")
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert controller.held is False
    assert events.ended == ["inactivity"]
    assert events.spoken == 0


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
        await asyncio.sleep(0.06)

    asyncio.run(run())

    assert events.ended == ["no_response"]


def test_releasing_a_hold_does_not_speak_a_resume_notice():
    events = _Events()
    controller = events.controller()
    controller.start_hold(None)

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
        controller.start_hold(None)
        await asyncio.sleep(0.08)
        assert events.ended == []
        controller.on_user_state_changed("speaking")
        assert controller.held is False
        await asyncio.sleep(0.04)

    asyncio.run(run())

    assert events.ended == []


def test_holds_and_timeouts_stay_off_while_a_person_owns_the_call(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.03)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.03)
    events = _Events()
    controller = events.controller()

    async def run() -> None:
        controller.start()
        events.passive = True
        controller.pause()
        assert controller.start_hold(120) is False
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
        controller.start_hold(120)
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


def test_a_hold_is_ignored_while_hold_is_disallowed():
    events = _Events()
    events.hold_allowed = False
    controller = events.controller()

    assert controller.start_hold(None) is False
    assert controller.held is False
    assert events.muted == []
    assert events.interrupted == 0


def test_literal_call_words_do_not_end_or_hold_without_a_tool_call():
    events = _Events()
    controller = events.controller()
    completed: list[str] = []
    agent = CallControlAgent(
        instructions="",
        on_turn_completed=completed.append,
    )

    async def run() -> None:
        for text in ("end call", "hang up", "hold on", "hold for 2 minutes"):
            await agent.on_user_turn_completed(
                llm.ChatContext.empty(),
                llm.ChatMessage(role="user", content=[text]),
            )
            assert controller.held is False
            assert controller.ended is False

    asyncio.run(run())

    assert events.ended == []
    assert events.muted == []
    assert completed == ["end call", "hang up", "hold on", "hold for 2 minutes"]
