"""Stable session events for one LiveKit voice call.

The worker publishes these on the ``avintra.voice`` data topic so the caller UI
does not have to depend on LiveKit's internal event shapes. Event names,
error codes, and close codes stay fixed across pipeline versions.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from livekit import rtc

from app.core.logger import logger
from app.features.langgraph.tools.tool_executor import TOOL_STATUS_SUCCESS
from app.features.langgraph.tools.voice.voice_tools import END_CALL_TOOL_NAME
from app.features.redaction import sanitize_log_value
from .contracts import (
    ERROR_CODE_CREDENTIALS_UNAVAILABLE,
    ERROR_CODE_INVALID_CONFIG,
    ERROR_CODE_UNSUPPORTED_PROVIDER,
    ERROR_CODE_UPSTREAM,
    WS_CLOSE_BAD_CONFIG,
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_NORMAL,
    WS_CLOSE_UPSTREAM_FAILURE,
)

VOICE_EVENT_TOPIC = "avintra.voice"

SessionEventPublisher = Callable[[dict[str, Any]], None]
TurnTimingRecorder = Callable[[int, dict[str, Any]], Awaitable[None]]
AssistantSpeechRecorder = Callable[[str, bool], None]

_CLOSE_CODES = {
    "participant_disconnected": WS_CLOSE_NORMAL,
    "user_initiated": WS_CLOSE_NORMAL,
    "task_completed": WS_CLOSE_NORMAL,
    "job_shutdown": WS_CLOSE_NORMAL,
    "inactivity": WS_CLOSE_NORMAL,
    "no_response": WS_CLOSE_NORMAL,
    "error": WS_CLOSE_UPSTREAM_FAILURE,
}

_ERROR_CLOSE_CODES = {
    ERROR_CODE_INVALID_CONFIG: WS_CLOSE_BAD_CONFIG,
    ERROR_CODE_UNSUPPORTED_PROVIDER: WS_CLOSE_BAD_CONFIG,
    ERROR_CODE_CREDENTIALS_UNAVAILABLE: WS_CLOSE_FORBIDDEN,
}

_AGENT_STATES = {
    "initializing": "connecting",
    "idle": "idle",
    "listening": "listening",
    "thinking": "processing",
    "speaking": "speaking",
}


def configuration_error_code(
    *,
    provider: str | None,
    model: str | None,
) -> str | None:
    """Map a missing provider setting to the S4 error-code taxonomy."""

    if not provider or not model:
        return ERROR_CODE_INVALID_CONFIG
    return None


def close_code_for(reason: str, *, error: bool = False, code: str | None = None) -> int:
    """Map a session close reason to the S4 close-code taxonomy."""

    if code in _ERROR_CLOSE_CODES:
        return _ERROR_CLOSE_CODES[code]
    if error:
        return WS_CLOSE_UPSTREAM_FAILURE
    return _CLOSE_CODES.get(reason, WS_CLOSE_NORMAL)


class RoomEventPublisher:
    """Publish session events in emission order without blocking the audio path."""

    def __init__(self, room: rtc.Room) -> None:
        self._room = room
        self._queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._closed = False

    def __call__(self, payload: dict[str, Any]) -> None:
        if self._closed:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        if self._worker is None or self._worker.done():
            self._worker = loop.create_task(self._run())
        self._queue.put_nowait(payload)

    async def _run(self) -> None:
        while True:
            payload = await self._queue.get()
            try:
                if payload is None:
                    return
                await self._publish(payload)
            finally:
                self._queue.task_done()

    async def _publish(self, payload: dict[str, Any]) -> None:
        try:
            await self._room.local_participant.publish_data(
                json.dumps(payload, default=str).encode("utf-8"),
                reliable=True,
                topic=VOICE_EVENT_TOPIC,
            )
        except Exception as error:
            logger.debug(
                "[voice-agent] session event publish failed: %s",
                type(error).__name__,
            )

    async def aclose(self) -> None:
        self._closed = True
        if self._worker is None:
            return
        self._queue.put_nowait(None)
        await self._worker
        self._worker = None


@dataclass
class _Turn:
    id: int
    started_at: float
    has_reference: bool
    index: int
    kind: str = "caller"
    stt_ms: int | None = None
    stt_detail: dict[str, Any] = field(default_factory=dict)
    llm_marks: dict[str, float] = field(default_factory=dict)
    tts_streamed: bool | None = None
    caller_stopped_at: float | None = None
    caller_final_at: float | None = None
    stt_final_at: float | None = None
    llm_started_at: float | None = None
    first_delta_at: float | None = None
    tts_started_at: float | None = None
    first_tts_frame_at: float | None = None
    first_audio_at: float | None = None
    text_completed_at: float | None = None
    persisted: bool = False
    spoken: bool = False
    parts: list[str] = field(default_factory=list)
    agent: dict[str, Any] | None = None


class VoiceSessionEvents:
    """Build and publish the stable event stream for one conversation."""

    def __init__(
        self,
        conversation_id: str,
        *,
        publish: SessionEventPublisher | None = None,
        persist_turn: TurnTimingRecorder | None = None,
        engine: str = "pipeline",
    ) -> None:
        self._conversation_id = conversation_id
        self._publish = publish
        self._persist_turn = persist_turn
        self._engine = engine
        self.on_end_call: Callable[[], None] | None = None
        self._started_at = time.perf_counter()
        self._state: str | None = None
        self._agent: dict[str, Any] | None = None
        self._turn: _Turn | None = None
        self._realtime_turn: _Turn | None = None
        self._realtime_turns: dict[int, _Turn] = {}
        self._next_turn_id = 0
        self._next_caller_turn_index = 0
        self._closed = False
        self._speech_end_at: float | None = None
        self._stt_ms: int | None = None
        self._stt_detail: dict[str, Any] = {}
        self._caller_speaking = False
        self._caller_speaking_since: float | None = None
        self._caller_stopped_at: float | None = None
        self._caller_final_at: float | None = None
        self._turn_tasks: set[asyncio.Task[None]] = set()
        # A reply whose text completed before its first audio frame is pushed.
        self._audio_owner: _Turn | None = None
        # Text of the last spoken turn cut off by the caller, kept so the
        # adapter can persist it even if a newer turn already began.
        self._last_cancelled_turn: tuple[int, str] | None = None
        # IMPORTANT NOTE: pipeline turns publish their final assistant text here;
        # recording redaction listens instead of the realtime-only item event.
        self.assistant_speech: AssistantSpeechRecorder | None = None

    def state(self, state: str, previous: str | None = None) -> None:
        stable = _AGENT_STATES.get(state, state)
        if stable == "speaking" and self._turn is not None:
            self._turn.spoken = True
        self._set_state(stable, _AGENT_STATES.get(previous or "", previous))

    def consent_state(self, purpose: str, decision: str, method: str) -> None:
        """Publish the server's consent state so the caller UI never guesses."""

        self._emit(
            "consent.state",
            purpose=purpose,
            decision=decision,
            method=method,
        )

    def set_engine(self, engine: str) -> None:
        """Update the engine label after a pipeline<->realtime switch."""

        if engine != self._engine:
            self._realtime_turn = None
        self._engine = engine

    def set_agent(self, agent: dict[str, Any] | None) -> None:
        """Record the identity of the agent that answers from now on."""

        self._agent = dict(agent) if agent else None
        # IMPORTANT NOTE: a handover can land after the turn opened but before any
        # text, so rewrite that turn instead of crediting the manager's first
        # reply to the primary.
        for turn in (self._turn, self._realtime_turn):
            if (
                turn is not None
                and turn.first_delta_at is None
                and not turn.parts
                and self._agent is not None
            ):
                turn.agent = dict(self._agent)

    def agent_state(self, reason: str) -> None:
        """Publish the identity of the agent that owns the call now."""

        if self._agent is None:
            return
        self._emit("agent.state", agent=dict(self._agent), reason=reason)

    def handover_started(
        self,
        request_id: str,
        from_agent: dict[str, Any],
        to_agent: dict[str, Any],
        reason: str,
    ) -> None:
        self._emit(
            "handover.started",
            requestId=request_id,
            **{"from": dict(from_agent), "to": dict(to_agent)},
            reason=reason,
        )

    def handover_completed(
        self,
        request_id: str,
        from_agent: dict[str, Any],
        to_agent: dict[str, Any],
    ) -> None:
        self._emit(
            "handover.completed",
            requestId=request_id,
            **{"from": dict(from_agent), "to": dict(to_agent)},
        )

    def handover_failed(
        self,
        request_id: str,
        from_agent: dict[str, Any],
        to_agent: dict[str, Any],
        *,
        code: str,
        message: str,
    ) -> None:
        self._emit(
            "handover.failed",
            requestId=request_id,
            **{"from": dict(from_agent), "to": dict(to_agent)},
            code=code,
            message=message,
        )

    def handover_expired(
        self,
        request_id: str,
        from_agent: dict[str, Any],
        to_agent: dict[str, Any],
    ) -> None:
        self._emit(
            "handover.expired",
            requestId=request_id,
            **{"from": dict(from_agent), "to": dict(to_agent)},
        )

    def handover_reask(
        self,
        request_id: str,
        from_agent: dict[str, Any],
        to_agent: dict[str, Any],
        *,
        attempt: int,
        question: str,
    ) -> None:
        self._emit(
            "handover.reask",
            requestId=request_id,
            **{"from": dict(from_agent), "to": dict(to_agent)},
            attempt=attempt,
            question=question,
        )

    def connection_timing(
        self, timing: dict[str, int | None], *, noise_cancellation: str | None = None
    ) -> None:
        """Publish the startup stages, and whether a requested noise filter started."""

        extra = {} if noise_cancellation is None else {"noiseCancellation": noise_cancellation}
        self._emit(
            "timing",
            stage="connection",
            durationMs=timing.get("total_ms"),
            voice_connection_timing=timing,
            **extra,
        )

    def noise_cancellation_state(self, state: str) -> None:
        """Publish whether the caller's audio is being filtered right now."""

        self._emit("noise_cancellation.state", state=state)

    def user_state(self, state: str, *, at: float | None = None) -> None:
        """Reflect microphone activity before LiveKit commits the caller's turn.

        LiveKit reports ``thinking`` only once the final transcript arrives, which
        can be many seconds after the caller stopped speaking. ``at`` is the
        caller's real stop on the ``perf_counter`` clock, before VAD's silence wait.
        """

        if state == "speaking":
            if not self._caller_speaking:
                self._caller_speaking_since = time.perf_counter()
            self._caller_speaking = True
            if self._state == "processing":
                self._set_state("listening", "processing")
            return
        if state == "listening":
            if self._caller_speaking:
                self._caller_speaking = False
                self._record_caller_stop(at if at is not None else time.perf_counter())
            if self._state in ("idle", "listening"):
                self._set_state("processing", self._state)

    def _record_caller_stop(self, stopped_at: float) -> None:
        # IMPORTANT NOTE: a streaming final transcript (and the preemptive reply on
        # it) can arrive before VAD's end of speech; the stop then belongs to the
        # turn already open for this utterance, not to the next one.
        turn = self._turn
        since = self._caller_speaking_since
        if (
            turn is not None
            and turn.caller_stopped_at is None
            and since is not None
            and turn.llm_started_at is not None
            and turn.llm_started_at >= since
        ):
            turn.caller_stopped_at = stopped_at
            return
        self._caller_stopped_at = stopped_at

    def empty_transcript(self) -> None:
        """Return to listening when the caller's utterance produced no transcript."""

        self._caller_stopped_at = None
        self._caller_final_at = None
        if self._state == "processing":
            self._set_state("listening", "processing")

    def resume_listening(self) -> None:
        """Return to listening when no assistant speech will follow."""

        if self._state in (None, "connecting", "processing"):
            self._set_state("listening", self._state)

    def human_resumed(self) -> None:
        """Return from the transferred state once the human leg has ended."""

        self._set_state("listening", self._state)

    def take_caller_stopped_at(self) -> float | None:
        """Return LiveKit's caller stop speaking for the current turn, once."""

        stopped_at = self._caller_stopped_at
        self._caller_stopped_at = None
        return stopped_at

    def _set_state(self, stable: str, previous: str | None) -> None:
        if stable == self._state:
            return
        self._state = stable
        self._emit("session.state", state=stable, previousState=previous)

    def caller_interim(self, text: str) -> None:
        """Publish the in-progress caller transcript a streaming STT reports."""

        text = self._transcript_text(text)
        if not text:
            return
        self._emit("transcript.interim", role="user", text=text)

    def caller_transcript(self, text: str) -> None:
        text = self._transcript_text(text)
        if not text:
            return
        self._caller_final_at = time.perf_counter()
        if self._turn is not None and self._turn.caller_final_at is None:
            self._turn.caller_final_at = self._caller_final_at
            self._turn.has_reference = True
        self._emit("transcript.final", role="user", text=text)

    def assistant_transcript(self, text: str, *, turn_id: int | None = None) -> None:
        """Publish a finalized assistant transcript."""

        text = self._transcript_text(text)
        if not text:
            return
        self._emit(
            "transcript.final",
            role="assistant",
            text=text,
            turnId=turn_id,
            agent=dict(self._agent) if self._agent else None,
        )

    def realtime_response_timing(
        self,
        timing: dict[str, int],
        *,
        caller_stopped_at: float | None = None,
        caller_final_at: float | None = None,
        first_audio_at: float | None = None,
        turn_id: int | None = None,
        interrupted: bool = False,
        tts_streamed: bool | None = None,
    ) -> dict[str, Any]:
        """Publish a realtime response's latency against the caller's speech end.

        The provider's ``ttft_ms`` has no caller-speech-end reference, so it stays
        provider data. First audio and end-to-end come from the call's own
        timestamps; without a caller-stop signal they are reported against the
        final transcript, under a separate key, so the two are never averaged.
        """

        timing = timing or {}
        turn = self._realtime_turn if turn_id is None else self._realtime_turns.get(turn_id)
        if turn is not None:
            if turn_id is None:
                turn_id = turn.id
            if caller_stopped_at is None:
                caller_stopped_at = turn.caller_stopped_at
            if caller_final_at is None:
                caller_final_at = turn.caller_final_at
            turn_kind, turn_index = turn.kind, turn.index
        else:
            is_caller_turn = (
                caller_stopped_at is not None or caller_final_at is not None
            )
            turn_kind = "caller" if is_caller_turn else "intro"
            turn_index = self._next_caller_turn_index if is_caller_turn else 0
        acoustic = caller_stopped_at is not None
        caller_to_speaking = (
            _elapsed_ms(caller_stopped_at, first_audio_at) if acoustic else None
        )
        endpointing = _elapsed_ms(caller_stopped_at, caller_final_at)
        provider_duration = timing.get("duration_ms")
        voice_timing: dict[str, int | None | str | bool] = {
            "engine": self._engine,
            "reference": (
                "speech_end" if acoustic else "transcript" if caller_final_at else None
            ),
            "stt_ms": None,
            "llm_first_token_ms": None,
            # IMPORTANT NOTE: only the acoustic reference measures caller latency;
            # a transcript-referenced number includes the provider's finalize lag.
            "tts_first_audio_ms": caller_to_speaking,
            "turn_total_ms": None,
            "endpointing_ms": endpointing,
            "caller_to_speaking_ms": caller_to_speaking,
            "transcript_to_speaking_ms": _elapsed_ms(caller_final_at, first_audio_at),
            "ttft_ms": timing.get("ttft_ms"),
            "duration_ms": provider_duration,
            "turn_kind": turn_kind,
            "turn_index": turn_index,
            "t1_vad_end_ms": 0 if caller_stopped_at is not None else None,
            "t2_eot_ms": endpointing,
            "t3_stt_final_ms": endpointing,
            "t4_llm_start_ms": None,
            "t5_first_token_ms": None,
            "t6_tts_start_ms": None,
            "t7_first_tts_frame_ms": None,
            "t8_first_publish_ms": caller_to_speaking,
            "tts_streamed": tts_streamed,
        }
        self._emit(
            "timing",
            stage="turn",
            turnId=turn_id,
            durationMs=provider_duration,
            firstDeltaMs=None,
            interrupted=interrupted,
            voice_turn_timing=voice_timing,
        )
        return voice_timing

    def stt_final(self, duration_ms: int, **detail: int) -> None:
        """Record the end and duration of the final speech-to-text call."""

        self._speech_end_at = time.perf_counter()
        self._stt_ms = max(0, round(duration_ms))
        self._stt_detail = detail

    def begin_realtime_turn(
        self,
        *,
        caller_stopped_at: float | None = None,
        caller_final_at: float | None = None,
    ) -> int:
        """Allocate the turn a realtime caller utterance and response belong to."""

        if self._turn is not None:
            self.cancel_turn(self._turn.id)
        reference_at = caller_stopped_at or caller_final_at
        self._next_turn_id += 1
        self._next_caller_turn_index += 1
        turn = _Turn(
            id=self._next_turn_id,
            index=self._next_caller_turn_index,
            started_at=reference_at or time.perf_counter(),
            has_reference=reference_at is not None,
            caller_stopped_at=caller_stopped_at,
            caller_final_at=caller_final_at,
            agent=dict(self._agent) if self._agent else None,
        )
        self._realtime_turn = turn
        self._realtime_turns[turn.id] = turn
        return turn.id

    def begin_turn(self) -> int:
        self._realtime_turn = None
        if self._turn is not None:
            self.cancel_turn(self._turn.id)
        reference_at = self._speech_end_at or self._caller_final_at
        self._next_turn_id += 1
        self._next_caller_turn_index += 1
        self._turn = _Turn(
            id=self._next_turn_id,
            index=self._next_caller_turn_index,
            started_at=reference_at or time.perf_counter(),
            has_reference=reference_at is not None,
            stt_ms=self._stt_ms,
            stt_detail=self._stt_detail,
            caller_stopped_at=self._caller_stopped_at,
            caller_final_at=self._caller_final_at,
            stt_final_at=self._speech_end_at,
            llm_started_at=time.perf_counter(),
            agent=dict(self._agent) if self._agent else None,
        )
        self._speech_end_at = None
        self._stt_ms = None
        self._stt_detail = {}
        self._caller_stopped_at = None
        self._caller_final_at = None
        return self._turn.id

    def record_llm_marks(self, turn_id: int, marks: dict[str, float]) -> None:
        """Keep the chat engine's stage marks for the turn's timing report."""

        turn = self._matching_turn(turn_id)
        if turn is not None:
            turn.llm_marks = dict(marks)

    def tts_path(self, turn_id: int | None, *, streamed: bool) -> None:
        """Record whether the turn's first sentence streamed or fell back to a whole clip."""

        turn = self._resolve_turn(turn_id)
        if turn is not None and turn.tts_streamed is None:
            turn.tts_streamed = streamed

    def current_turn_id(self) -> int | None:
        """The turn a new speech synthesis or tool call belongs to."""

        turn = self._active_turn()
        if turn is not None:
            return turn.id
        if self._engine == "realtime" and self._realtime_turn is not None:
            return self._realtime_turn.id
        return None

    def assistant_delta(self, turn_id: int, text: str) -> None:
        turn = self._matching_turn(turn_id)
        if turn is None or not text:
            return
        if turn.first_delta_at is None:
            turn.first_delta_at = time.perf_counter()
        turn.parts.append(text)

    def tts_synthesis_started(
        self, turn_id: int | None = None, *, at: float | None = None
    ) -> None:
        turn = self._resolve_turn(turn_id)
        if turn is not None and turn.tts_started_at is None:
            turn.tts_started_at = at if at is not None else time.perf_counter()

    def tts_first_frame(self, turn_id: int | None = None) -> None:
        turn = self._resolve_turn(turn_id)
        if turn is not None and turn.first_tts_frame_at is None:
            turn.first_tts_frame_at = time.perf_counter()

    def tts_first_audio(self, turn_id: int | None = None) -> None:
        """Record the first audio frame of the turn.

        A short reply finishes its text before the first frame is pushed, so the
        frame still belongs to the turn that just closed; without that fallback
        the caller-to-speaking number would be missing for short answers.
        """

        turn = self._resolve_turn(turn_id)
        if turn is None:
            return
        if turn is not self._audio_owner:
            if turn.first_audio_at is None:
                turn.first_audio_at = time.perf_counter()
            return

        if turn.first_audio_at is not None:
            return
        self._audio_owner = None
        turn.first_audio_at = time.perf_counter()
        timing = self._emit_turn_timing(turn, interrupted=False)
        if turn.persisted:
            self._persist_timing(turn, timing)

    def finish_turn(self, turn_id: int, *, persist: bool = True) -> None:
        turn = self._matching_turn(turn_id)
        if turn is None:
            return
        self._turn = None
        turn.text_completed_at = time.perf_counter()
        turn.persisted = persist
        text = self._transcript_text("".join(turn.parts))
        if text:
            self._emit(
                "transcript.final",
                role="assistant",
                text=text,
                turnId=turn.id,
                agent=turn.agent,
            )
        if text and self.assistant_speech is not None:
            self.assistant_speech(text, False)
        # IMPORTANT NOTE: the recorder keeps the first timing row per turn, and a
        # persisted reply waits for its first audio frame so caller_to_speaking_ms is set.
        if turn.first_audio_at is not None or not persist:
            timing = self._emit_turn_timing(turn, interrupted=False)
            if persist:
                self._persist_timing(turn, timing)

        orphaned = self._audio_owner
        if orphaned is not None and orphaned is not turn:
            orphaned_timing = self._emit_turn_timing(orphaned, interrupted=False)
            if orphaned.persisted:
                self._persist_timing(orphaned, orphaned_timing)
        self._audio_owner = turn if persist and turn.first_audio_at is None else None

    def cancel_turn(self, turn_id: int) -> str | None:
        """Close a turn cut off by the caller, or drop one that was never spoken.

        Returns the text the caller heard, ``""`` when the turn was discarded
        before any audio, and ``None`` when the turn is no longer active.
        """

        turn = self._matching_turn(turn_id)
        if turn is None:
            if (
                self._last_cancelled_turn is not None
                and self._last_cancelled_turn[0] == turn_id
            ):
                return self._last_cancelled_turn[1]
            return None
        self._turn = None
        if self._audio_owner is turn:
            self._audio_owner = None
        if not turn.spoken:
            self._discard_turn(turn)
            return ""
        text = self._transcript_text("".join(turn.parts))
        self._last_cancelled_turn = (turn.id, text)
        if text and self.assistant_speech is not None:
            self.assistant_speech(text, True)
        self._emit_turn_timing(turn, interrupted=True)
        return text

    def _discard_turn(self, turn: _Turn) -> None:
        if turn.index == self._next_caller_turn_index:
            self._next_caller_turn_index -= 1
        if self._caller_stopped_at is None:
            self._caller_stopped_at = turn.caller_stopped_at
        if self._caller_final_at is None:
            self._caller_final_at = turn.caller_final_at
        if self._speech_end_at is None:
            self._speech_end_at = turn.stt_final_at
            self._stt_ms = turn.stt_ms
            self._stt_detail = turn.stt_detail

    def tool_call(self, payload: Any, *, turn_id: int | None = None) -> None:
        self._emit("tool.call", tool=sanitize_log_value(payload), turnId=turn_id)
        if (
            self.on_end_call is not None
            and isinstance(payload, dict)
            and payload.get("name") == END_CALL_TOOL_NAME
            and payload.get("status") == TOOL_STATUS_SUCCESS
        ):
            self.on_end_call()

    def skill_call(self, name: str, *, turn_id: int | None = None) -> None:
        name = name.strip()
        if not name:
            return
        self._emit("skill.call", skill=name, turnId=turn_id)

    def escalation_dialing(
        self,
        rule_id: str,
        destination_type: str,
        *,
        label: str,
        fallback: bool,
        reason: str | None = None,
    ) -> None:
        """A human leg is being dialed for the selected rule."""

        self._emit(
            "escalation.dialing",
            ruleId=rule_id,
            destinationType=destination_type,
            label=label,
            fallback=fallback,
            reason=reason,
        )

    def escalation_simulated(
        self,
        rule_id: str,
        destination_type: str,
        *,
        label: str,
        fallback_chain: list[str],
        reason: str | None = None,
    ) -> None:
        """A test call would have escalated, but nothing was dialed."""

        self._emit(
            "escalation.simulated",
            ruleId=rule_id,
            destinationType=destination_type,
            label=label,
            fallbackChain=fallback_chain,
            reason=reason,
        )

    def escalation_connected(
        self,
        rule_id: str,
        destination_type: str,
        *,
        label: str,
        fallback: bool,
        identity: str | None = None,
    ) -> None:
        """The human joined the caller room for the selected rule."""

        self._emit(
            "escalation.connected",
            ruleId=rule_id,
            destinationType=destination_type,
            label=label,
            fallback=fallback,
            humanIdentity=identity,
        )

    def escalation_ended(
        self,
        rule_id: str,
        destination_type: str,
        *,
        label: str,
    ) -> None:
        """The connected human left the call and the agent has it back."""

        self._emit(
            "escalation.ended",
            ruleId=rule_id,
            destinationType=destination_type,
            label=label,
        )

    def escalation_failed(
        self,
        rule_id: str,
        destination_type: str,
        *,
        label: str,
        fallback: bool,
        reason: str,
    ) -> None:
        """One destination attempt failed; the fallback chain continues."""

        self._emit(
            "escalation.failed",
            ruleId=rule_id,
            destinationType=destination_type,
            label=label,
            fallback=fallback,
            reason=reason,
        )

    def escalation_declined(
        self,
        rule_id: str,
        destination_type: str,
        *,
        label: str,
        fallback: bool,
    ) -> None:
        """The human declined the transfer; the fallback chain continues."""

        self._emit(
            "escalation.declined",
            ruleId=rule_id,
            destinationType=destination_type,
            label=label,
            fallback=fallback,
        )

    def error(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        turn_id: int | None = None,
    ) -> None:
        self._emit(
            "error",
            code=code,
            message=message,
            retryable=retryable,
            turnId=turn_id,
        )

    def close(
        self,
        reason: str,
        *,
        error: bool = False,
        code: str | None = None,
    ) -> None:
        if self._closed:
            return
        self._closed = True
        self._emit(
            "timing",
            stage="session",
            durationMs=milliseconds(time.perf_counter() - self._started_at),
        )
        self._emit(
            "session.closed",
            reason=reason,
            code=close_code_for(reason, error=error, code=code),
        )

    async def aclose(self, *, wait_for_turns: bool = True) -> None:
        if wait_for_turns and self._turn_tasks:
            await asyncio.gather(*list(self._turn_tasks), return_exceptions=True)
        closer = getattr(self._publish, "aclose", None)
        if closer is not None:
            await closer()

    async def drain_turn_tasks(self) -> None:
        """Wait for turn-timing writes still running after an early close."""

        while pending := [task for task in self._turn_tasks if not task.done()]:
            await asyncio.gather(*pending, return_exceptions=True)

    def _matching_turn(self, turn_id: int) -> _Turn | None:
        return self._turn if self._turn is not None and self._turn.id == turn_id else None

    def _active_turn(self) -> _Turn | None:
        return self._turn if self._turn is not None else self._audio_owner

    def _resolve_turn(self, turn_id: int | None) -> _Turn | None:
        if turn_id is None:
            return self._active_turn()
        for turn in (self._turn, self._audio_owner):
            if turn is not None and turn.id == turn_id:
                return turn
        return None

    def _emit_turn_timing(
        self,
        turn: _Turn,
        *,
        interrupted: bool,
    ) -> dict[str, Any]:
        completed_at = turn.text_completed_at or time.perf_counter()
        has_reference = turn.has_reference
        first_delta_ms = (
            milliseconds(turn.first_delta_at - turn.started_at)
            if has_reference and turn.first_delta_at is not None
            else None
        )

        # IMPORTANT NOTE: t1 is the caller's acoustic stop; every later mark is
        # measured from it, so the whole turn reads on one timeline.
        reference_at = turn.caller_stopped_at

        def mark(at: float | None) -> int | None:
            return _elapsed_ms(reference_at, at)

        timing = {
            "engine": self._engine,
            "reference": "speech_end" if reference_at is not None else None,
            "stt_ms": turn.stt_ms,
            "llm_first_token_ms": first_delta_ms,
            "tts_first_audio_ms": (
                milliseconds(turn.first_audio_at - turn.started_at)
                if has_reference and turn.first_audio_at is not None
                else None
            ),
            "turn_total_ms": (
                milliseconds(completed_at - turn.started_at) if has_reference else None
            ),
            "endpointing_ms": _elapsed_ms(turn.caller_stopped_at, turn.caller_final_at),
            "caller_to_speaking_ms": _elapsed_ms(
                turn.caller_stopped_at, turn.first_audio_at
            ),
            "turn_kind": turn.kind,
            "turn_index": turn.index,
            "t1_vad_end_ms": 0 if reference_at is not None else None,
            "t2_eot_ms": mark(turn.caller_final_at),
            "t3_stt_final_ms": mark(turn.stt_final_at),
            "t4_llm_start_ms": mark(turn.llm_started_at),
            "t5_first_token_ms": mark(turn.first_delta_at),
            "t6_tts_start_ms": mark(turn.tts_started_at),
            "t7_first_tts_frame_ms": mark(turn.first_tts_frame_at),
            "t8_first_publish_ms": mark(turn.first_audio_at),
        }
        if turn.stt_detail:
            timing["stt_detail"] = turn.stt_detail
        if turn.llm_marks:
            timing["llm_marks_ms"] = {
                name: _elapsed_ms(turn.llm_started_at, at)
                for name, at in turn.llm_marks.items()
            }
        if turn.tts_streamed is not None:
            timing["tts_streamed"] = turn.tts_streamed
        self._emit(
            "timing",
            stage="turn",
            turnId=turn.id,
            durationMs=timing["turn_total_ms"],
            firstDeltaMs=first_delta_ms,
            interrupted=interrupted,
            voice_turn_timing=timing,
        )
        return timing

    def _persist_timing(self, turn: _Turn, timing: dict[str, Any]) -> None:
        if self._persist_turn is None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        task = loop.create_task(self._persist_turn(turn.id, timing))
        self._turn_tasks.add(task)

        def _done(completed: asyncio.Task[None]) -> None:
            self._turn_tasks.discard(completed)
            if not completed.cancelled() and completed.exception() is not None:
                logger.warning(
                    "[voice-agent] turn timing persistence failed: %s",
                    type(completed.exception()).__name__,
                )

        task.add_done_callback(_done)

    def _transcript_text(self, text: str) -> str:
        return (text or "").strip()

    def _emit(self, event_type: str, **fields: Any) -> None:
        payload = {
            "type": event_type,
            "conversationId": self._conversation_id,
            "timestamp": time.time(),
            **fields,
        }
        if self._publish is not None:
            self._publish(payload)


def milliseconds(seconds: float) -> int:
    return max(0, round(seconds * 1000))


def _elapsed_ms(start: float | None, end: float | None) -> int | None:
    if start is None or end is None or end < start:
        return None
    return milliseconds(end - start)


def error_code_for_source(_source: Any) -> str:
    """LiveKit provider failures are upstream errors in the S4 taxonomy."""

    return ERROR_CODE_UPSTREAM
