"""Voice call control: end and hold commands, resume, and silence timeouts."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from livekit.agents import Agent, StopResponse, llm

from app.core.logger import logger

COMMAND_END = "end_call"
COMMAND_HOLD = "hold"
COMMAND_RESUME = "resume"

HOLD_UNTIL_SPEECH = None
MAX_HOLD_SECONDS = 3600.0
INACTIVITY_TIMEOUT_SECONDS = 30.0
NO_RESPONSE_TIMEOUT_SECONDS = 30.0
HOLD_RESUMED_NOTICE = "I'm back. How can I help?"

_END_PHRASES = {
    "end it",
    "end call",
    "end the call",
    "end this call",
    "end the phone call",
    "hang up",
    "hang it up",
    "hang up the call",
    "hang up this call",
    "hang up the phone",
    "disconnect",
    "disconnect the call",
    "disconnect this call",
    "disconnect me",
    "stop the call",
    "stop call",
}
_HOLD_UNTIL_SPEECH_PHRASES = {
    "hold",
    "hold on",
    "hold until i speak",
    "hold on until i speak",
    "hold until i talk",
    "hold on until i talk",
    "hold on a second",
    "hold on one second",
    "hold on a moment",
    "hold on one moment",
    "hold on a minute",
    "hold on one minute",
    "hold on for a second",
    "hold on for a moment",
    "hold on for a minute",
    "hold for a second",
    "hold for a moment",
    "hold a second",
    "hold a moment",
}
_RESUME_PHRASES = {
    "resume",
    "continue",
    "im back",
    "i am back",
    "go ahead",
}
_FILLER_PREFIXES = (
    "please",
    "can you",
    "could you",
    "would you",
    "will you",
    "kindly",
    "just",
    "hey",
    "ok",
    "okay",
    "um",
    "uh",
)
_FILLER_SUFFIXES = (
    "please",
    "now",
    "for me",
    "thanks",
    "thank you",
    "ok",
    "okay",
)
_NUMBER_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
_UNIT_SECONDS = {
    "s": 1.0,
    "sec": 1.0,
    "secs": 1.0,
    "second": 1.0,
    "seconds": 1.0,
    "m": 60.0,
    "min": 60.0,
    "mins": 60.0,
    "minute": 60.0,
    "minutes": 60.0,
    "h": 3600.0,
    "hr": 3600.0,
    "hrs": 3600.0,
    "hour": 3600.0,
    "hours": 3600.0,
}
_DURATION_PART = re.compile(
    r"(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>[a-z]+)"
)
_HOLD_DURATION_PREFIXES = ("hold for", "hold on for", "hold the call for")


@dataclass(frozen=True)
class CallCommand:
    """A caller command with its optional hold duration in seconds."""

    kind: str
    duration_seconds: float | None = None


def _normalize(text: str | None) -> str:
    lowered = (text or "").lower().replace("'", "").replace("\u2019", "")
    lowered = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", lowered)
    return " ".join(re.sub(r"[^a-z0-9.]+", " ", lowered).split())


def _strip_fillers(text: str) -> str:
    changed = True
    while changed and text:
        changed = False
        for prefix in _FILLER_PREFIXES:
            if text == prefix:
                return ""
            if text.startswith(f"{prefix} "):
                text = text[len(prefix) + 1 :].strip()
                changed = True
        for suffix in _FILLER_SUFFIXES:
            if text == suffix:
                return ""
            if text.endswith(f" {suffix}"):
                text = text[: -(len(suffix) + 1)].strip()
                changed = True
    return text


def _consume_number(tokens: list[str], index: int) -> tuple[int, int]:
    current = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "hundred":
            current = max(current, 1) * 100
            index += 1
            continue
        if token == "and" and current >= 100 and index + 1 < len(tokens):
            if tokens[index + 1] in _NUMBER_WORDS or tokens[index + 1] == "hundred":
                index += 1
                continue
        if token not in _NUMBER_WORDS:
            break
        value = _NUMBER_WORDS[token]
        if current == 0:
            current = value
        elif value < 10 and current >= 20 and current % 10 == 0:
            current += value
        elif value >= 10 and value % 10 == 0 and current < 10:
            current += value
        elif 100 <= current < 1000 and value < 100:
            current += value
        else:
            break
        index += 1
    return current, index


def _words_to_digits(text: str) -> str:
    tokens = text.split()
    result: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in _NUMBER_WORDS or token == "hundred":
            value, index = _consume_number(tokens, index)
            result.append(str(value))
            continue
        if token in ("a", "an"):
            if index + 1 < len(tokens) and tokens[index + 1] == "hundred":
                index += 1
                continue
            result.append("1")
            index += 1
            continue
        result.append(token)
        index += 1
    return " ".join(result)


def _parse_duration(text: str) -> float | None:
    raw = " ".join(text.lower().split())
    raw = re.sub(r"\band\s+a\s+half\b", "and half", raw)
    raw = raw.replace(",", " ")
    half = re.fullmatch(
        r"(?:(?:a|an)\s+)?half\s+(?:(?:a|an)\s+)?([a-z]+)", raw
    )
    if half:
        unit = _UNIT_SECONDS.get(half.group(1))
        return 0.5 * unit if unit is not None else None
    cleaned = _words_to_digits(raw)
    half_after = re.fullmatch(r"(\d+(?:\.\d+)?)\s+([a-z]+)\s+and\s+half", cleaned)
    if half_after:
        unit = _UNIT_SECONDS.get(half_after.group(2))
        if unit is None:
            return None
        return (float(half_after.group(1)) + 0.5) * unit
    half_before = re.fullmatch(r"(\d+(?:\.\d+)?)\s+and\s+half\s+([a-z]+)", cleaned)
    if half_before:
        unit = _UNIT_SECONDS.get(half_before.group(2))
        if unit is None:
            return None
        return (float(half_before.group(1)) + 0.5) * unit
    cleaned = re.sub(r"\band\b", " ", cleaned)
    parts = list(_DURATION_PART.finditer(cleaned))
    if not parts:
        return None
    remainder = cleaned
    total = 0.0
    for part in parts:
        unit = _UNIT_SECONDS.get(part.group("unit"))
        if unit is None:
            return None
        total += float(part.group("number")) * unit
        remainder = remainder.replace(part.group(0), " ", 1)
    if remainder.strip():
        return None
    return total if total > 0 else None


def parse_call_command(text: str | None) -> CallCommand | None:
    """Return the call command the whole utterance names, if any."""

    normalized = _normalize(text)
    if not normalized:
        return None
    core = _strip_fillers(normalized)
    if not core:
        return None
    if core in _END_PHRASES:
        return CallCommand(COMMAND_END)
    if core in _RESUME_PHRASES:
        return CallCommand(COMMAND_RESUME)
    if core in _HOLD_UNTIL_SPEECH_PHRASES:
        return CallCommand(COMMAND_HOLD, HOLD_UNTIL_SPEECH)
    for prefix in _HOLD_DURATION_PREFIXES:
        if core.startswith(f"{prefix} "):
            seconds = _parse_duration(core[len(prefix) + 1 :])
            if seconds is not None:
                return CallCommand(COMMAND_HOLD, min(seconds, MAX_HOLD_SECONDS))
            return None
    return None


class CallController:
    """Owns hold state, the two 30-second silence timers, and the idempotent end."""

    def __init__(
        self,
        *,
        on_end: Callable[[str], None] | None = None,
        set_audio_enabled: Callable[[bool], None] | None = None,
        interrupt_agent: Callable[[], None] | None = None,
        speak: Callable[[], None] | None = None,
        is_passive: Callable[[], bool] | None = None,
        hold_allowed: Callable[[], bool] | None = None,
    ) -> None:
        self._on_end = on_end
        self._set_audio_enabled = set_audio_enabled
        self._interrupt_agent = interrupt_agent
        self._speak = speak
        self._is_passive = is_passive or (lambda: False)
        self._hold_allowed = hold_allowed or (lambda: True)
        self._held = False
        self._hold_duration: float | None = None
        self._hold_deadline: float | None = None
        self._hold_remaining: float | None = None
        self._hold_task: asyncio.Task[None] | None = None
        self._inactivity_task: asyncio.Task[None] | None = None
        self._no_response_task: asyncio.Task[None] | None = None
        self._ended = False
        self._closed = False
        self._paused = False
        self._caller_speaking = False
        self._agent_speaking = False
        self._awaiting_response = False
        self._caller_turn_started_at: float | None = None
        self._last_agent_activity_at: float | None = None
        self._last_handled_final: str | None = None
        self._last_command: CallCommand | None = None

    @property
    def held(self) -> bool:
        return self._held

    @property
    def ended(self) -> bool:
        return self._ended

    @property
    def caller_speaking(self) -> bool:
        return self._caller_speaking

    @property
    def hold_duration_seconds(self) -> float | None:
        return self._hold_duration

    def start(self) -> None:
        if self._closed or self._ended or self._paused or self._is_passive():
            return
        if not self._caller_speaking and not self._agent_speaking:
            self._arm_inactivity()

    def cancel(self) -> None:
        """Stop all timers when the call closes without ending through the controller."""

        self._closed = True
        self._cancel_task("_inactivity_task")
        self._cancel_task("_no_response_task")
        self._cancel_task("_hold_task")
        self._hold_deadline = None

    def pause(self) -> None:
        if self._paused or self._closed or self._ended:
            return
        self._paused = True
        if self._hold_task is not None:
            if self._hold_deadline is not None:
                try:
                    loop = asyncio.get_running_loop()
                    remaining = max(0.0, self._hold_deadline - loop.time())
                    self._hold_remaining = remaining
                except RuntimeError:
                    self._hold_remaining = self._hold_duration
            self._cancel_task("_hold_task")
        self._caller_speaking = False
        self._agent_speaking = False
        self._awaiting_response = False
        self._cancel_task("_inactivity_task")
        self._cancel_task("_no_response_task")
        self._hold_deadline = None

    def resume(self) -> None:
        if not self._paused or self._closed or self._ended or self._is_passive():
            return
        self._paused = False
        if self._held:
            if self._hold_duration is not None:
                remaining = self._hold_remaining
                if remaining is None:
                    remaining = self._hold_duration
                self._hold_remaining = None
                if remaining <= 0:
                    self._resume_hold(announce=True)
                else:
                    self._schedule_hold(remaining)
            return
        if self._awaiting_response:
            self._arm_no_response()
        elif not self._caller_speaking and not self._agent_speaking:
            self._arm_inactivity()

    def release_hold(self, *, announce: bool = False) -> bool:
        """End an active hold without resuming the paused call."""

        return self._resume_hold(announce=announce)

    def end(self, reason: str = "user_initiated") -> None:
        if self._ended or self._closed:
            return
        self._ended = True
        self._cancel_task("_inactivity_task")
        self._cancel_task("_no_response_task")
        self._cancel_task("_hold_task")
        self._hold_deadline = None
        if reason == "user_initiated":
            self._mute_and_interrupt()
        if self._on_end is not None:
            try:
                self._on_end(reason)
            except Exception:
                logger.exception("[voice-agent] call control end failed")

    def on_user_state_changed(self, state: str, _old_state: str | None = None) -> None:
        if state == "speaking":
            if self._caller_speaking:
                return
            if self._closed or self._ended or self._is_passive():
                return
            self._caller_speaking = True
            self._caller_turn_started_at = time.perf_counter()
            self._last_handled_final = None
            self._awaiting_response = False
            self._cancel_task("_inactivity_task")
            self._cancel_task("_no_response_task")
            if self._held:
                self._resume_hold(announce=False)
        elif state == "listening" and self._caller_speaking:
            self._caller_speaking = False
            if self._closed or self._ended or self._is_passive() or self._held:
                return
            if self._agent_speaking:
                self._awaiting_response = False
                return
            self._awaiting_response = True
            self._cancel_task("_inactivity_task")
            self._arm_no_response()

    def on_agent_state_changed(self, state: str, old_state: str | None = None) -> None:
        if state == "speaking":
            self._last_agent_activity_at = time.perf_counter()
            if self._closed or self._ended or self._is_passive():
                return
            if self._held:
                self._mute_and_interrupt()
                return
            if self._agent_speaking:
                return
            self._agent_speaking = True
            self._awaiting_response = False
            self._cancel_task("_no_response_task")
            self._cancel_task("_inactivity_task")
            return
        if self._agent_speaking or old_state == "speaking":
            self._agent_speaking = False
            if self._closed or self._ended or self._is_passive() or self._held:
                return
            if not self._caller_speaking and not self._awaiting_response:
                self._arm_inactivity()

    def on_agent_transcript(self) -> None:
        self._last_agent_activity_at = time.perf_counter()
        if self._closed or self._ended or self._is_passive() or self._held:
            return
        self._awaiting_response = False
        self._cancel_task("_no_response_task")
        if not self._caller_speaking and not self._agent_speaking:
            self._arm_inactivity()

    def on_caller_interim(self) -> None:
        if self._closed or self._ended or self._is_passive():
            return
        self._last_handled_final = None
        if not self._caller_speaking:
            self.on_user_state_changed("speaking")

    def handle_caller_transcript(self, text: str) -> CallCommand | None:
        """Apply a final caller transcript's command and update the timers."""

        if self._closed or self._ended:
            return None
        if self._is_passive():
            return None
        transcript = (text or "").strip()
        if not transcript:
            return None
        final_key = _normalize(transcript)
        if not final_key:
            return None
        if final_key == self._last_handled_final:
            return self._last_command
        self._last_handled_final = final_key
        command = parse_call_command(transcript)
        if (
            command is not None
            and command.kind == COMMAND_HOLD
            and not self._hold_allowed()
        ):
            command = None
        self._last_command = command
        if command is not None and command.kind == COMMAND_END:
            self.end("user_initiated")
            return command
        if self._held:
            if command is not None and command.kind == COMMAND_HOLD:
                self._start_hold(command.duration_seconds)
                return command
            self._resume_hold(announce=False)
            self._arm_no_response_after_caller_turn()
            return command
        if command is not None and command.kind == COMMAND_HOLD:
            self._start_hold(command.duration_seconds)
            return command
        self._arm_no_response_after_caller_turn()
        return command

    def should_stop_response(self, text: str) -> bool:
        if self._closed or self._ended:
            return True
        if self._is_passive():
            return False
        if (text or "").strip():
            self.handle_caller_transcript(text)
        return self._ended or self._held

    def _start_hold(self, duration_seconds: float | None) -> None:
        if (
            self._closed
            or self._ended
            or self._is_passive()
            or not self._hold_allowed()
        ):
            return
        self._cancel_task("_inactivity_task")
        self._cancel_task("_no_response_task")
        self._cancel_task("_hold_task")
        self._awaiting_response = False
        self._held = True
        self._hold_duration = (
            None
            if duration_seconds is None
            else min(float(duration_seconds), MAX_HOLD_SECONDS)
        )
        self._hold_remaining = None
        self._mute_and_interrupt()
        if self._hold_duration is not None:
            self._schedule_hold(self._hold_duration)

    def _schedule_hold(self, delay: float) -> None:
        self._cancel_task("_hold_task")
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self._hold_deadline = None
            return
        self._hold_deadline = loop.time() + delay
        task = loop.create_task(self._hold_expired(delay))
        self._hold_task = task
        task.add_done_callback(self._log_task_failure)

    async def _hold_expired(self, delay: float) -> None:
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
        self._hold_task = None
        self._hold_deadline = None
        if (
            self._closed
            or self._ended
            or self._paused
            or not self._held
            or self._is_passive()
        ):
            return
        self._resume_hold(announce=True)

    def _resume_hold(self, *, announce: bool) -> bool:
        if not self._held:
            return False
        self._held = False
        self._hold_duration = None
        self._hold_deadline = None
        self._hold_remaining = None
        self._cancel_task("_hold_task")
        if self._closed or self._ended:
            return True
        if self._set_audio_enabled is not None:
            try:
                self._set_audio_enabled(True)
            except Exception:
                logger.exception("[voice-agent] restoring call audio failed")
        if self._awaiting_response:
            self._arm_no_response()
        elif not self._caller_speaking and not self._agent_speaking:
            self._arm_inactivity()
        if announce and self._speak is not None:
            try:
                self._speak()
            except Exception:
                logger.exception("[voice-agent] hold resume notice failed")
        return True

    def _arm_no_response_after_caller_turn(self) -> None:
        if (
            self._closed
            or self._ended
            or self._is_passive()
            or self._held
            or self._caller_speaking
        ):
            return
        started_at = self._caller_turn_started_at
        already_answered = self._last_agent_activity_at is not None and (
            started_at is None or self._last_agent_activity_at >= started_at
        )
        self._caller_turn_started_at = None
        if already_answered or self._agent_speaking:
            self._awaiting_response = False
            self._cancel_task("_no_response_task")
            if not self._caller_speaking:
                self._arm_inactivity()
            return
        self._awaiting_response = True
        self._cancel_task("_inactivity_task")
        self._arm_no_response()

    def _mute_and_interrupt(self) -> None:
        if self._set_audio_enabled is not None:
            try:
                self._set_audio_enabled(False)
            except Exception:
                logger.exception("[voice-agent] muting call audio failed")
        if self._interrupt_agent is not None:
            try:
                self._interrupt_agent()
            except Exception:
                logger.exception("[voice-agent] interrupting call speech failed")

    def _arm_inactivity(self) -> None:
        if (
            self._closed
            or self._ended
            or self._paused
            or self._held
            or self._is_passive()
            or self._awaiting_response
            or self._agent_speaking
            or self._caller_speaking
        ):
            return
        self._cancel_task("_inactivity_task")
        task = self._create_task(self._inactivity_expired())
        if task is not None:
            self._inactivity_task = task

    async def _inactivity_expired(self) -> None:
        try:
            await asyncio.sleep(INACTIVITY_TIMEOUT_SECONDS)
        except asyncio.CancelledError:
            raise
        self._inactivity_task = None
        if (
            self._closed
            or self._ended
            or self._paused
            or self._held
            or self._is_passive()
            or self._awaiting_response
            or self._agent_speaking
            or self._caller_speaking
        ):
            return
        self.end("inactivity")

    def _arm_no_response(self) -> None:
        if (
            self._closed
            or self._ended
            or self._paused
            or self._held
            or self._is_passive()
            or not self._awaiting_response
        ):
            return
        self._cancel_task("_no_response_task")
        task = self._create_task(self._no_response_expired())
        if task is not None:
            self._no_response_task = task

    async def _no_response_expired(self) -> None:
        try:
            await asyncio.sleep(NO_RESPONSE_TIMEOUT_SECONDS)
        except asyncio.CancelledError:
            raise
        self._no_response_task = None
        if (
            self._closed
            or self._ended
            or self._paused
            or self._held
            or self._is_passive()
            or not self._awaiting_response
            or self._caller_speaking
        ):
            return
        self.end("no_response")

    def _create_task(self, coro: Any) -> asyncio.Task[None] | None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            coro.close()
            return None
        task = loop.create_task(coro)
        task.add_done_callback(self._log_task_failure)
        return task

    def _log_task_failure(self, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error(
                "[voice-agent] call control timer failed error=%s",
                type(error).__name__,
            )

    def _cancel_task(self, name: str) -> None:
        task = getattr(self, name, None)
        setattr(self, name, None)
        if task is not None and not task.done():
            task.cancel()


class CallControlAgent(Agent):
    """Agent that drops the model reply on held or command turns."""

    def __init__(
        self,
        *args: Any,
        controller: CallController | None = None,
        on_turn_completed: Callable[[str], None] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._call_controller = controller
        self._on_turn_completed = on_turn_completed

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        controller = self._call_controller
        if controller is None:
            return
        text = getattr(new_message, "text_content", None) or ""
        try:
            if controller.should_stop_response(text):
                raise StopResponse()
        finally:
            if self._on_turn_completed is not None:
                self._on_turn_completed(text)
