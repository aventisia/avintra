"""Voice call control: hold state, resume, and silence timeouts."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

from app.core.logger import logger

MAX_HOLD_SECONDS = 3600.0
INACTIVITY_TIMEOUT_SECONDS = 30.0
NO_RESPONSE_TIMEOUT_SECONDS = 30.0
HOLD_RESUMED_NOTICE = "I'm back. How can I help?"


class CallController:
    """Owns hold state, the two 30-second silence timers, and the idempotent end."""

    def __init__(
        self,
        *,
        on_end: Callable[[str], None] | None = None,
        set_audio_enabled: Callable[[bool], None] | None = None,
        interrupt_agent: Callable[[], Any] | None = None,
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
        self._silenced_since: float | None = None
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

    @property
    def silenced_since(self) -> float | None:
        """Wall-clock time the current hold or hang-up silenced the agent."""

        return self._silenced_since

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

    def start_hold(self, duration_seconds: float | None = None) -> bool:
        """Mute the agent and suspend silence timers until speech or the timer resumes."""

        if (
            self._closed
            or self._ended
            or self._paused
            or self._is_passive()
            or not self._hold_allowed()
        ):
            return False
        if duration_seconds is not None:
            if isinstance(duration_seconds, bool):
                return False
            try:
                duration = float(duration_seconds)
            except (TypeError, ValueError):
                return False
            if duration <= 0:
                return False
            hold_duration: float | None = min(duration, MAX_HOLD_SECONDS)
        else:
            hold_duration = None
        self._cancel_task("_inactivity_task")
        self._cancel_task("_no_response_task")
        self._cancel_task("_hold_task")
        self._awaiting_response = False
        self._held = True
        self._hold_duration = hold_duration
        self._hold_remaining = None
        self._mark_silenced()
        self._mute_and_interrupt()
        if self._hold_duration is not None:
            self._schedule_hold(self._hold_duration)
        return True

    def end(self, reason: str = "user_initiated") -> None:
        if self._ended or self._closed:
            return
        self._ended = True
        self._cancel_task("_inactivity_task")
        self._cancel_task("_no_response_task")
        self._cancel_task("_hold_task")
        self._hold_deadline = None
        self._mark_silenced()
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
        if self._closed or self._ended or self._is_passive() or self._held:
            return
        self._awaiting_response = False
        self._cancel_task("_no_response_task")
        if not self._caller_speaking and not self._agent_speaking:
            self._arm_inactivity()

    def on_caller_interim(self) -> None:
        """Count interim speech as activity without expecting an end-of-speech event."""

        # IMPORTANT NOTE: a transcript can arrive after the hold it asked for has
        # started, so only a new speech start ends a hold.
        if self._closed or self._ended or self._paused or self._held:
            return
        if self._is_passive() or self._caller_speaking or self._agent_speaking:
            return
        elif self._awaiting_response:
            self._arm_no_response()
        else:
            self._arm_inactivity()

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
        self._silenced_since = None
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

    def _mark_silenced(self) -> None:
        if self._silenced_since is None:
            self._silenced_since = time.time()

    def _mute_and_interrupt(self) -> None:
        interrupted: Any = None
        if self._interrupt_agent is not None:
            try:
                interrupted = self._interrupt_agent()
            except Exception:
                logger.exception("[voice-agent] interrupting call speech failed")
        # IMPORTANT NOTE: muting detaches LiveKit's playback tracking, so mute only
        # once the cut-off reply is reported, or its transcript (which times the
        # recording redaction) would include words that never played.
        if isinstance(interrupted, asyncio.Future) and not interrupted.done():
            interrupted.add_done_callback(lambda _: self._mute())
            return
        self._mute()

    def _mute(self) -> None:
        if self._set_audio_enabled is None or not (self._held or self._ended):
            return
        try:
            self._set_audio_enabled(False)
        except Exception:
            logger.exception("[voice-agent] muting call audio failed")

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
