"""Worker runtime for one dispatched voice session.

S5 joins the room and binds the caller. The configured engine then owns the
conversation: pipeline mode transcribes each utterance, calls the LangGraph chat
engine, and speaks the answer through LiteLLM providers; realtime mode runs a
LiveKit provider plugin end to end. Both publish the same stable events and
leave no room or task behind when a call ends or fails.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable
from dataclasses import dataclass, field

from livekit.agents import (
    Agent,
    AgentSession,
    AutoSubscribe,
    JobContext,
    llm,
)
from livekit.agents.voice.room_io import RoomOptions
from livekit.plugins import silero
from livekit.rtc import RemoteParticipant

from app.core.logger import logger
from app.features.redaction import RedactionPolicy, redaction_spans

from .chat_bridge import (
    VoiceChatBridge,
    load_realtime_chat_context,
    load_realtime_skill_prompt,
    pronunciation_instruction,
    voice_system_prompt,
)
from .events import (
    RoomEventPublisher,
    VoiceSessionEvents,
    configuration_error_code,
    error_code_for_source,
    milliseconds,
)
from .llm_adapter import VoiceEngineLLM
from .metadata import VoiceJobClaims
from .recording import (
    VoiceRecording,
    recording_announcement,
    start_recording,
)
from .recording_redaction import (
    STATUS_FAILED,
    STATUS_NOT_REQUIRED,
    STATUS_PROCESSING,
    RecordingSegment,
    finalize_recording,
    write_recording_status,
)
from .settings_client import claims_with_tenant_container
from .persistence import (
    VoiceConversationLifecycle,
    VoiceRealtimeTranscriptWriter,
    VoiceTurnTimingRecorder,
)
from .realtime_adapters import RealtimeConfigurationError, build_realtime_model
from .stt_adapter import (
    STTConfigurationError,
    build_stt,
    build_stt_request,
    build_user,
    uses_streaming_stt,
)
from .tool_bridge import KNOWLEDGE_SYSTEM_INSTRUCTION, RealtimeToolBridge
from .tts_adapter import LiteLLMTTS, build_tts_request
from .usage import RealtimeUsageRecorder, StreamingSTTUsageRecorder

USAGE_FLUSH_INTERVAL_SECONDS = 60.0
CALLER_JOIN_TIMEOUT_SECONDS = 30.0
RECORDING_START_TIMEOUT_SECONDS = 5.0
RECORDING_FINALIZE_TIMEOUT_SECONDS = 60.0
SPEAKING_RATE_CHARS_PER_SECOND = 15.0
RECORDING_MUTE_MARGIN_SECONDS = 0.15
MIN_MUTE_SECONDS = 0.25
MIN_SPEAKING_WINDOW_SECONDS = 1.0
MIN_SPEECH_DURATION_SECONDS = 0.2

# IMPORTANT NOTE: a provider or LiveKit close that never returns holds the job
# process forever; the default pool has two, so two such calls starve every
# later dispatch. Bound teardown so the process always returns to the pool.
# Redaction finalization gets its own shorter bound so a timeout can still write
# a terminal status before teardown ends.
FINISH_TIMEOUT_SECONDS = 75.0
DELETE_ROOM_TIMEOUT_SECONDS = 5.0
MAX_CALL_DURATION_SECONDS = 3600.0


def introduction_for(agent_settings: dict) -> str | None:
    """Return the resolved introduction only when the agent speaks first."""

    if str(agent_settings.get("firstSpeaker") or "human").strip().lower() != "ai":
        return None
    introduction = (agent_settings.get("introduction") or "").strip()
    return introduction or None


def introduction_instruction(
    introduction: str,
    *,
    has_pronunciations: bool = False,
) -> str:
    """Return the realtime reply instruction that speaks the introduction verbatim."""

    # IMPORTANT NOTE: a realtime model has no TTS path in this SDK, so its reply
    # cannot carry fixed text; the instruction has to rule out every paraphrase.
    pronunciation = (
        " Apply your pronunciation guide when you reach a matching term."
        if has_pronunciations
        else ""
    )
    return (
        "Your first turn is a scripted opening. Say the text below exactly as written, "
        "word for word, and nothing else: do not add a greeting, a question, or a "
        f"closing line, and do not continue the conversation.{pronunciation} Then stop "
        f"and wait for the caller.\n\n{introduction}"
    )


def engine_mode(agent_settings: dict) -> str:
    """Return the resolved engine mode, defaulting to the pipeline."""

    return str(agent_settings.get("engineMode") or "pipeline").strip().lower()


def _pipeline_configuration_problems(
    claims: VoiceJobClaims,
    agent_settings: dict,
) -> list[tuple[str, str]]:
    """Return every missing pipeline provider setting before the worker joins."""

    stt_request = build_stt_request(claims, agent_settings)
    llm_settings = agent_settings.get("llm") or {}
    tts_request = build_tts_request(claims, agent_settings)

    components = (
        (
            "speech-to-text",
            stt_request.provider,
            stt_request.model,
        ),
        (
            "language model",
            llm_settings.get("provider"),
            llm_settings.get("model"),
        ),
        (
            "text-to-speech",
            tts_request.provider,
            tts_request.model,
        ),
    )

    problems: list[tuple[str, str]] = []
    for label, provider, model in components:
        code = configuration_error_code(
            provider=provider,
            model=model,
        )
        if code is not None:
            problems.append((code, f"voice agent {label} is not configured"))
    return problems


@dataclass
class VoiceConnectionTiming:
    started_at_ms: int | None = None
    connect_ms: int | None = None
    settings_ms: int | None = None
    joined_at: float | None = None
    agent_started_at: float | None = None


@dataclass
class VoiceSession:
    """One joined call, shared by the pipeline and realtime engines."""

    ctx: JobContext
    claims: VoiceJobClaims
    agent_settings: dict
    started_at: float
    events: VoiceSessionEvents
    lifecycle: VoiceConversationLifecycle
    caller_identity: str
    timing: VoiceConnectionTiming = field(default_factory=VoiceConnectionTiming)
    agent_session: AgentSession | None = None
    pipeline_bridge: VoiceChatBridge | None = None
    realtime_usage: RealtimeUsageRecorder | None = None
    stt_usage: StreamingSTTUsageRecorder | None = None
    realtime_transcript: VoiceRealtimeTranscriptWriter | None = None
    recording: VoiceRecording | None = None
    recording_uncertain: bool = False
    # IMPORTANT NOTE: this is a perf_counter base for mute offsets, distinct from
    # recording.started_at, which is wall-clock time for the status sidecar.
    recording_started_at: float | None = None
    recording_segments: list[RecordingSegment] = field(default_factory=list)
    recording_redaction_active: bool = False
    redaction_policy: RedactionPolicy = field(default_factory=RedactionPolicy)
    caller_speaking_started_at: float | None = None
    caller_spoken_at: float | None = None
    agent_speaking_started_at: float | None = None
    agent_spoken_at: float | None = None
    pending_assistant_text: str = ""
    disconnected: asyncio.Event = field(default_factory=asyncio.Event)
    close_reason: str = ""
    close_failed: bool = False
    close_code: str | None = None
    failed: bool = False
    realtime_caller_stopped_at: float | None = None
    realtime_caller_final_at: float | None = None
    realtime_first_audio_at: float | None = None

    def mark_closed(self, reason: str, *, error: bool = False) -> None:
        if error:
            self.failed = True
        if self.close_reason:
            return
        self.close_reason = reason
        self.close_failed = error
        self.disconnected.set()

    def on_agent_state_changed(self, event) -> None:
        state = str(getattr(event.new_state, "value", event.new_state))
        old_state = str(getattr(event.old_state, "value", event.old_state))
        if state == "speaking":
            self.agent_speaking_started_at = time.perf_counter()
            self.agent_spoken_at = None
            if self.realtime_caller_final_at is not None:
                self.realtime_first_audio_at = self.agent_speaking_started_at
        elif old_state == "speaking" or self.agent_speaking_started_at is not None:
            self.agent_spoken_at = time.perf_counter()
            self._capture_pending_assistant_text()
        self.events.state(event.new_state, event.old_state)

    def on_user_state_changed(self, event) -> None:
        state = str(getattr(event.new_state, "value", event.new_state))
        if state == "speaking":
            if self.caller_speaking_started_at is None:
                self.caller_speaking_started_at = time.perf_counter()
            self.caller_spoken_at = None
        elif state == "listening" and self.caller_speaking_started_at is not None:
            self.caller_spoken_at = time.perf_counter()
        self.events.user_state(event.new_state)

    def on_user_input_transcribed(self, event) -> None:
        if event.is_final:
            transcript = event.transcript or ""
            if transcript.strip():
                if self.realtime_usage is not None:
                    self.realtime_usage.discard_response_timing()
                    self.realtime_caller_stopped_at = self.events.take_caller_stopped_at()
                    self.realtime_caller_final_at = time.perf_counter()
                    self.realtime_first_audio_at = None
                start_at = self.caller_speaking_started_at
                end_at = self.caller_spoken_at
                self.caller_speaking_started_at = None
                self.caller_spoken_at = None
                self._capture_recording_window(start_at, end_at, transcript)
            self.events.caller_transcript(event.transcript)
        else:
            self.events.caller_interim(event.transcript)
            if self.pipeline_bridge is not None:
                self.pipeline_bridge.prefetch_kb(event.transcript)

    def _capture_recording_window(
        self,
        start_at: float | None,
        end_at: float | None,
        transcript: str,
    ) -> None:
        if not self.recording_redaction_active:
            return
        spans = redaction_spans(transcript, self.redaction_policy, speech=True)
        if not spans:
            return
        if self.recording_started_at is None:
            # IMPORTANT NOTE: PII was detected but the recording clock is unknown;
            # the negative sentinel makes finalization fail closed instead of shipping audio.
            self.recording_segments.append(RecordingSegment(start_s=-1.0, end_s=-1.0))
            return

        end_at = end_at or time.perf_counter()
        if start_at is None or start_at >= end_at:
            start_at = end_at - max(
                MIN_SPEAKING_WINDOW_SECONDS,
                len(transcript) / SPEAKING_RATE_CHARS_PER_SECOND,
            )
        duration = max(MIN_SPEECH_DURATION_SECONDS, end_at - start_at)
        text_length = max(1, len(transcript))
        for span in spans:
            span_start = start_at + duration * (span.start / text_length)
            span_end = start_at + duration * (span.end / text_length)
            # IMPORTANT NOTE: text position only estimates playout time; a small
            # margin keeps the edge of a spoken value inside the muted range.
            start_s = max(
                0.0,
                span_start - self.recording_started_at - RECORDING_MUTE_MARGIN_SECONDS,
            )
            end_s = max(
                start_s + MIN_MUTE_SECONDS,
                span_end - self.recording_started_at + RECORDING_MUTE_MARGIN_SECONDS,
            )
            self.recording_segments.append(RecordingSegment(start_s=start_s, end_s=end_s))

    def _capture_assistant_text(self, text: str) -> None:
        text = " ".join(part for part in (self.pending_assistant_text, text) if part)
        self.pending_assistant_text = ""
        if not text:
            return
        start_at = self.agent_speaking_started_at
        end_at = self.agent_spoken_at
        self.agent_speaking_started_at = None
        self.agent_spoken_at = None
        self._capture_recording_window(start_at, end_at, text)

    def _capture_pending_assistant_text(self) -> None:
        if self.pending_assistant_text:
            self._capture_assistant_text("")

    def on_assistant_speech(self, text: str, interrupted: bool) -> None:
        if not text or not self.recording_redaction_active:
            return
        if interrupted:
            self._capture_assistant_text(text)
            return
        self.pending_assistant_text = " ".join(
            part for part in (self.pending_assistant_text, text) if part
        )

    def on_conversation_item_added(self, event) -> None:
        item = event.item
        if not isinstance(item, llm.ChatMessage) or item.role not in ("user", "assistant"):
            return

        text = item.text_content or ""
        if item.role == "assistant":
            self.events.assistant_transcript(text)
            self._capture_assistant_text(text)

        timing = None
        if item.role == "assistant" and self.realtime_usage is not None:
            # IMPORTANT NOTE: LiveKit emits the assistant item after playout, so
            # the first-audio mark is already set; provider metrics can arrive
            # later and are dropped at the next caller turn, not carried over.
            (
                caller_stopped_at,
                caller_final_at,
                first_audio_at,
            ) = self._consume_realtime_turn_marks()
            response_timing = self.realtime_usage.take_response_timing() or {}
            if first_audio_at is not None or response_timing:
                timing = self.events.realtime_response_timing(
                    response_timing,
                    caller_stopped_at=caller_stopped_at,
                    caller_final_at=caller_final_at,
                    first_audio_at=first_audio_at,
                )

        if self.realtime_transcript is not None:
            self.realtime_transcript.add(item.role, text, item.id, timing)

    def _consume_realtime_turn_marks(
        self,
    ) -> tuple[float | None, float | None, float | None]:
        if self.realtime_first_audio_at is None:
            return None, None, None
        marks = (
            self.realtime_caller_stopped_at,
            self.realtime_caller_final_at,
            self.realtime_first_audio_at,
        )
        self.realtime_caller_stopped_at = None
        self.realtime_caller_final_at = None
        self.realtime_first_audio_at = None
        return marks

    def on_metrics_collected(self, event) -> None:
        if self.realtime_usage is not None:
            self.realtime_usage.on_metrics_collected(event)
        if self.stt_usage is not None:
            self.stt_usage.on_metrics_collected(event)

    def on_session_error(self, event) -> None:
        self.failed = True
        self.events.error(
            error_code_for_source(event.source),
            str(event.error) or type(event.error).__name__,
        )

    def on_session_close(self, event) -> None:
        reason = getattr(event.reason, "value", str(event.reason))
        self.mark_closed(reason, error=event.error is not None or reason == "error")


async def delete_room(ctx: JobContext) -> None:
    try:
        await ctx.delete_room()
    except Exception:
        logger.exception("[voice-agent] room deletion failed")


async def _reject(
    ctx: JobContext,
    claims: VoiceJobClaims,
    events: VoiceSessionEvents,
    lifecycle: VoiceConversationLifecycle,
    code: str,
    message: str,
) -> None:
    logger.warning(
        "[voice-agent] %s conversation=%s",
        message,
        claims.conversation_id,
    )
    events.error(code, message)
    events.close("error", error=True, code=code)
    await events.aclose()
    await delete_room(ctx)
    await lifecycle.finish(failed=True)
    ctx.shutdown(message)


async def _join(
    session: VoiceSession,
    started_at: float,
) -> bool:
    """Wait for the bound caller, tearing the session down when they never arrive."""

    ctx = session.ctx
    claims = session.claims
    events = session.events
    lifecycle = session.lifecycle
    try:
        await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
        await asyncio.wait_for(
            ctx.wait_for_participant(identity=session.caller_identity),
            timeout=CALLER_JOIN_TIMEOUT_SECONDS,
        )
        session.timing.joined_at = time.perf_counter()
        logger.info(
            "[voice-timing] participant ready room=%s total_ms=%d",
            ctx.room.name,
            round((time.perf_counter() - started_at) * 1000),
        )
        return True
    except asyncio.CancelledError:
        raise
    except TimeoutError:
        logger.warning(
            "[voice-agent] caller did not join conversation=%s",
            claims.conversation_id,
        )
        events.error(
            error_code_for_source(None),
            "The caller did not join the voice session.",
        )
        events.close("error", error=True)
        await events.aclose()
        await delete_room(ctx)
        await lifecycle.finish(failed=True)
        logger.info(
            "[voice-agent] ended conversation=%s", claims.conversation_id
        )
        ctx.shutdown("caller did not join")
        return False
    except Exception:
        logger.exception(
            "[voice-agent] join failed conversation=%s",
            claims.conversation_id,
        )
        events.error(error_code_for_source(None), "The voice session could not start.")
        events.close("error", error=True)
        await events.aclose()
        await delete_room(ctx)
        await lifecycle.finish(failed=True)
        raise


def _room_options(session: VoiceSession) -> RoomOptions:
    return RoomOptions(
        participant_identity=session.caller_identity,
        audio_output=True,
    )


def _wire_agent_session(session: VoiceSession, agent_session: AgentSession) -> None:
    agent_session.on("agent_state_changed", session.on_agent_state_changed)
    agent_session.on("user_state_changed", session.on_user_state_changed)
    agent_session.on("user_input_transcribed", session.on_user_input_transcribed)
    agent_session.on("error", session.on_session_error)
    agent_session.on("close", session.on_session_close)


async def _start_agent_session(
    session: VoiceSession, start: Awaitable[None]
) -> bool:
    """Start the agent session unless the caller leaves while it is starting."""

    # IMPORTANT NOTE: RoomIO waits for a linked participant without a timeout, so
    # a hang-up between the join wait and its participant scan would hang the job.
    start_task = asyncio.create_task(start)
    left_task = asyncio.create_task(session.disconnected.wait())
    done, pending = await asyncio.wait(
        {start_task, left_task}, return_when=asyncio.FIRST_COMPLETED
    )
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    if start_task not in done:
        return False
    start_task.result()
    return True


def _publish_connection_timing(session: VoiceSession, engine: str) -> None:
    ready_at = session.timing.agent_started_at or time.perf_counter()
    joined_at = session.timing.joined_at

    def elapsed(start: float | None, end: float) -> int | None:
        return milliseconds(end - start) if start is not None else None

    dispatch_wait_ms = None
    if session.timing.started_at_ms is not None and session.claims.dispatched_at_ms is not None:
        dispatch_wait_ms = max(0, session.timing.started_at_ms - session.claims.dispatched_at_ms)

    timing = {
        "dispatch_wait_ms": dispatch_wait_ms,
        "connect_ms": session.timing.connect_ms,
        "settings_ms": session.timing.settings_ms,
        "caller_join_ms": elapsed(session.started_at, joined_at)
        if joined_at is not None
        else None,
        "agent_start_ms": elapsed(joined_at, ready_at),
        "total_ms": elapsed(session.started_at, ready_at),
    }
    session.events.connection_timing(timing)
    logger.info(
        "[voice-timing] connection engine=%s room=%s dispatch_wait_ms=%s "
        "connect_ms=%s settings_ms=%s caller_join_ms=%s agent_start_ms=%s total_ms=%s",
        engine,
        session.ctx.room.name,
        timing["dispatch_wait_ms"],
        timing["connect_ms"],
        timing["settings_ms"],
        timing["caller_join_ms"],
        timing["agent_start_ms"],
        timing["total_ms"],
    )


async def run_session(
    ctx: JobContext,
    claims: VoiceJobClaims,
    agent_settings: dict,
    *,
    started_at: float | None = None,
    started_at_ms: int | None = None,
    connect_ms: int | None = None,
    settings_ms: int | None = None,
) -> None:
    """Validate the engine, join the room, run the call, and clean up once."""

    # IMPORTANT NOTE: the recording destination comes from the tenant-scoped settings
    # response, never from the caller's request, so it cannot point at another tenant.
    claims = claims_with_tenant_container(claims, agent_settings)
    started_at = time.perf_counter() if started_at is None else started_at
    redaction_policy = RedactionPolicy.from_settings(agent_settings.get("redaction"))
    events = VoiceSessionEvents(
        claims.conversation_id,
        publish=RoomEventPublisher(ctx.room),
        persist_turn=VoiceTurnTimingRecorder(claims),
        redaction_policy=redaction_policy,
    )
    lifecycle = VoiceConversationLifecycle(claims)

    realtime_model = None
    if engine_mode(agent_settings) == "realtime":
        try:
            realtime_model = build_realtime_model(agent_settings, build_user(claims))
        except RealtimeConfigurationError as error:
            await _reject(ctx, claims, events, lifecycle, error.code, str(error))
            return
    else:
        problems = _pipeline_configuration_problems(claims, agent_settings)
        if problems:
            code, message = problems[0]
            await _reject(ctx, claims, events, lifecycle, code, message)
            return

    session = VoiceSession(
        ctx=ctx,
        claims=claims,
        agent_settings=agent_settings,
        started_at=started_at,
        events=events,
        lifecycle=lifecycle,
        caller_identity=f"user-{claims.user_id}",
        redaction_policy=redaction_policy,
        timing=VoiceConnectionTiming(
            started_at_ms=started_at_ms,
            connect_ms=connect_ms,
            settings_ms=settings_ms,
        ),
    )

    def _on_participant_disconnected(participant: RemoteParticipant) -> None:
        if participant.identity == session.caller_identity:
            session.mark_closed("participant_disconnected")

    async def _on_shutdown(_reason: str) -> None:
        session.mark_closed("job_shutdown")

    # IMPORTANT NOTE: the handler is registered before the join wait, so a caller
    # who connects and leaves while the agent is still starting cannot be missed.
    ctx.room.on("participant_disconnected", _on_participant_disconnected)
    ctx.add_shutdown_callback(_on_shutdown)

    if not await _join(session, started_at):
        return

    try:
        session.recording = await asyncio.wait_for(
            start_recording(ctx.room.name, claims, agent_settings),
            timeout=RECORDING_START_TIMEOUT_SECONDS,
        )
        if session.recording is not None:
            session.recording_started_at = time.perf_counter()
            session.recording_redaction_active = redaction_policy.recording_active
            await asyncio.to_thread(
                write_recording_status,
                claims,
                STATUS_PROCESSING if session.recording_redaction_active else STATUS_NOT_REQUIRED,
                started_at=session.recording.started_at,
            )
    except TimeoutError:
        session.recording_uncertain = True
        logger.error(
            "[voice-agent] call recording start timed out conversation=%s",
            claims.conversation_id,
        )
        if redaction_policy.recording_active:
            await asyncio.to_thread(
                write_recording_status,
                claims,
                STATUS_FAILED,
                reason="recording_start_timeout",
            )

    logger.info(
        "[voice-agent] joined room=%s conversation=%s flow_version=%s agent=%s",
        ctx.room.name,
        claims.conversation_id,
        claims.flow_version_id,
        agent_settings.get("agentName"),
    )

    try:
        if session.disconnected.is_set():
            logger.info(
                "[voice-agent] caller left before the session started conversation=%s",
                claims.conversation_id,
            )
        elif realtime_model is None:
            await run_pipeline_session(session)
        else:
            await run_realtime_session(session, realtime_model)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception(
            "[voice-agent] session failed conversation=%s",
            claims.conversation_id,
        )
        session.mark_closed("error", error=True)
    finally:
        try:
            await asyncio.wait_for(_finish(session), timeout=FINISH_TIMEOUT_SECONDS)
        except TimeoutError:
            logger.error(
                "[voice-agent] teardown timed out conversation=%s",
                claims.conversation_id,
            )
            # IMPORTANT NOTE: the timed-out `_finish` never reached its own room
            # deletion, so retry it best-effort; an abandoned room would keep
            # occupying LiveKit and pile dispatches up behind the caller cap.
            try:
                await asyncio.wait_for(
                    delete_room(session.ctx), timeout=DELETE_ROOM_TIMEOUT_SECONDS
                )
            except TimeoutError:
                logger.error(
                    "[voice-agent] room deletion timed out conversation=%s",
                    claims.conversation_id,
                )


async def run_pipeline_session(session: VoiceSession) -> None:
    """Run one call through Silero VAD, LiteLLM STT/TTS, and the chat engine."""

    claims = session.claims
    agent_settings = session.agent_settings
    request = build_stt_request(claims, agent_settings)
    llm_settings = agent_settings.get("llm") or {}
    tts_request = build_tts_request(claims, agent_settings)

    vad = session.ctx.proc.userdata.get("vad") or silero.VAD.load()
    user = build_user(claims)
    bridge = VoiceChatBridge(claims=claims, agent_settings=agent_settings)
    session.pipeline_bridge = bridge
    engine_llm = VoiceEngineLLM(
        bridge=bridge,
        model=llm_settings.get("model") or "",
        provider=llm_settings.get("provider") or "",
        events=session.events,
    )
    try:
        pipeline_stt = build_stt(
            request=request,
            user=user,
            vad=vad,
            events=session.events,
        )
    except STTConfigurationError as error:
        session.events.error(error.code, str(error))
        session.close_code = error.code
        session.mark_closed("error", error=True)
        return
    if uses_streaming_stt(request):
        session.stt_usage = StreamingSTTUsageRecorder(claims, request)

    preemptive = bool(agent_settings.get("preemptiveGeneration"))
    session.agent_session = AgentSession(
        vad=vad,
        stt=pipeline_stt,
        llm=engine_llm,
        tts=LiteLLMTTS(
            request=tts_request,
            user=user,
            events=session.events,
        ),
        turn_handling={
            "turn_detection": "vad",
            "endpointing": {"min_delay": 0.5, "max_delay": 3.0},
            "interruption": {
                "enabled": True,
                "mode": "vad",
                "resume_false_interruption": False,
                "false_interruption_timeout": None,
            },
            "preemptive_generation": {
                "enabled": preemptive,
                "preemptive_tts": preemptive,
            },
        },
    )
    _wire_agent_session(session, session.agent_session)
    session.events.assistant_speech = session.on_assistant_speech
    session.agent_session.on("metrics_collected", session.on_metrics_collected)

    try:
        if not await _start_agent_session(
            session,
            session.agent_session.start(
                agent=Agent(instructions=""),
                room=session.ctx.room,
                room_options=_room_options(session),
            ),
        ):
            return
        session.timing.agent_started_at = time.perf_counter()
        _publish_connection_timing(session, "pipeline")
        if session.recording is not None or session.recording_uncertain:
            session.agent_session.say(
                recording_announcement(agent_settings),
                add_to_chat_ctx=False,
            )
        introduction = introduction_for(agent_settings)
        if introduction:
            # IMPORTANT NOTE: `say(add_to_chat_ctx=False)` never emits
            # `conversation_item_added`, so recording capture waits for the
            # speaking state to end instead of the assistant-item listener.
            session.pending_assistant_text = introduction
            session.agent_session.say(introduction, add_to_chat_ctx=False)
            # IMPORTANT NOTE: the caller would not see the spoken introduction
            # without this event. Turn IDs start at 1; id 0 keeps the
            # introduction from being replaced by the first reply.
            session.events.assistant_transcript(introduction, turn_id=0)
        for skill_name in agent_settings.get("skills") or []:
            session.events.skill_call(str(skill_name))
        await _wait_for_disconnect(session)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception(
            "[voice-agent] session failed conversation=%s",
            claims.conversation_id,
        )
        session.mark_closed("error", error=True)


async def run_realtime_session(
    session: VoiceSession,
    model: llm.RealtimeModel,
) -> None:
    """Run one call through a provider's speech-to-speech realtime model."""

    agent_settings = session.agent_settings
    session.agent_session = AgentSession(llm=model)
    _wire_agent_session(session, session.agent_session)
    session.agent_session.on(
        "conversation_item_added", session.on_conversation_item_added
    )
    session.agent_session.on("metrics_collected", session.on_metrics_collected)

    session.realtime_usage = RealtimeUsageRecorder(session.claims, agent_settings)
    session.realtime_transcript = VoiceRealtimeTranscriptWriter(
        session.claims, agent_settings
    )
    session.realtime_transcript.start()

    chat_ctx = await _realtime_chat_context(session)
    tool_bridge = RealtimeToolBridge(
        session.claims,
        agent_settings,
        session.events,
        on_tool_call=session.realtime_transcript.add_tool_call,
    )
    tools = await tool_bridge.build()
    instructions = voice_system_prompt(agent_settings) or ""
    pronunciation_prompt = pronunciation_instruction(
        agent_settings.get("pronunciations") or []
    )
    if pronunciation_prompt:
        instructions = f"{instructions}\n\n{pronunciation_prompt}".strip()
    skill_prompt = await load_realtime_skill_prompt(session.claims, agent_settings)
    if skill_prompt:
        instructions = f"{instructions}\n\n{skill_prompt}".strip()
    if tool_bridge.has_knowledge_search:
        instructions = (
            f"{instructions}\n\n{KNOWLEDGE_SYSTEM_INSTRUCTION}".strip()
        )

    try:
        if not await _start_agent_session(
            session,
            session.agent_session.start(
                agent=Agent(
                    instructions=instructions,
                    chat_ctx=chat_ctx,
                    tools=tools,
                ),
                room=session.ctx.room,
                room_options=_room_options(session),
            ),
        ):
            return
        session.timing.agent_started_at = time.perf_counter()
        _publish_connection_timing(session, "realtime")
        opening = introduction_for(agent_settings)
        if session.recording is not None or session.recording_uncertain:
            opening = f"{recording_announcement(agent_settings)} {opening or ''}".strip()
        if opening:
            session.agent_session.generate_reply(
                instructions=introduction_instruction(
                    opening,
                    has_pronunciations=pronunciation_prompt is not None,
                )
            )
        for skill_name in agent_settings.get("skills") or []:
            session.events.skill_call(str(skill_name))
        await _wait_for_disconnect(session)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception(
            "[voice-agent] session failed conversation=%s",
            session.claims.conversation_id,
        )
        session.mark_closed("error", error=True)


async def _realtime_chat_context(session: VoiceSession) -> llm.ChatContext | None:
    if session.claims.mode == "test":
        return None

    try:
        return await load_realtime_chat_context(
            session.claims, session.agent_settings
        )
    except Exception:
        logger.exception(
            "[voice-agent] history load failed conversation=%s",
            session.claims.conversation_id,
        )
        return None


async def _wait_for_disconnect(session: VoiceSession) -> None:
    """Wait for the call, flushing usage and refreshing its heartbeat while it lasts."""

    recorders = [
        recorder
        for recorder in (session.realtime_usage, session.stt_usage)
        if recorder is not None
    ]
    deadline = session.started_at + MAX_CALL_DURATION_SECONDS

    while not session.disconnected.is_set():
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            logger.info(
                "[voice-agent] call reached the maximum duration conversation=%s",
                session.claims.conversation_id,
            )
            session.mark_closed("max_duration")
            return
        try:
            await asyncio.wait_for(
                session.disconnected.wait(),
                timeout=min(USAGE_FLUSH_INTERVAL_SECONDS, remaining),
            )
            return
        except TimeoutError:
            for recorder in recorders:
                await recorder.flush()
            await session.lifecycle.touch()


async def _finish(session: VoiceSession) -> None:
    # IMPORTANT NOTE: persist the terminal status before the slow closes, so a
    # hung provider or room close still frees the per-user session cap.
    await session.lifecycle.finish(failed=session.failed or session.close_failed)
    if session.recording is not None:
        await session.recording.stop()
    recording_started_at = getattr(session.recording, "started_at", None)
    had_recording = session.recording is not None or session.recording_uncertain
    if had_recording:
        if session.recording_uncertain and session.redaction_policy.recording_active:
            await asyncio.to_thread(
                write_recording_status,
                session.claims,
                STATUS_FAILED,
                reason="recording_uncertain",
                started_at=recording_started_at,
            )
        else:
            try:
                await asyncio.wait_for(
                    finalize_recording(
                        session.claims,
                        session.agent_settings,
                        session.recording_segments,
                        had_recording=session.recording is not None,
                        started_at=recording_started_at,
                    ),
                    timeout=RECORDING_FINALIZE_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                logger.error(
                    "[voice-agent] call recording redaction timed out conversation=%s",
                    session.claims.conversation_id,
                )
                await asyncio.to_thread(
                    write_recording_status,
                    session.claims,
                    STATUS_FAILED,
                    reason="redaction_timeout",
                    started_at=recording_started_at,
                )
            except Exception:
                logger.exception(
                    "[voice-agent] call recording redaction failed conversation=%s",
                    session.claims.conversation_id,
                )
                await asyncio.to_thread(
                    write_recording_status,
                    session.claims,
                    STATUS_FAILED,
                    reason="redaction_error",
                    started_at=recording_started_at,
                )
    else:
        await asyncio.to_thread(
            write_recording_status,
            session.claims,
            STATUS_NOT_REQUIRED,
            reason="not_recorded",
        )
    if session.agent_session is not None:
        await session.agent_session.aclose()
    if session.pipeline_bridge is not None:
        await session.pipeline_bridge.aclose()
    if session.realtime_transcript is not None:
        await session.realtime_transcript.aclose()
    if session.realtime_usage is not None:
        await session.realtime_usage.flush()
    if session.stt_usage is not None:
        await session.stt_usage.flush()
    session.events.close(
        session.close_reason or "job_shutdown",
        error=session.close_failed,
        code=session.close_code,
    )
    await session.events.aclose()
    await delete_room(session.ctx)
    logger.info(
        "[voice-agent] ended conversation=%s",
        session.claims.conversation_id,
    )
