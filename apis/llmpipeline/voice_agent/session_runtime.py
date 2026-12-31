"""Worker runtime for one dispatched voice session.

S5 joins the room and binds the caller. The configured engine then owns the
conversation: pipeline mode transcribes each utterance, calls the LangGraph chat
engine, and speaks the answer through LiteLLM providers; realtime mode runs a
LiveKit provider plugin end to end. Both publish the same stable events and
leave no room or task behind when a call ends or fails.
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from livekit.agents import (
    Agent,
    AgentSession,
    AutoSubscribe,
    JobContext,
    StopResponse,
    llm,
)
from livekit.agents.voice.room_io import AudioInputOptions, RoomOptions
from livekit.plugins import silero
from livekit.rtc import RemoteParticipant

from app.core.config import settings
from app.core.logger import logger
from app.features.langgraph.services.chat_service import chat_service
from app.features.langgraph.tools.sandbox.sandbox_tool_ee import release_call_sandbox
from app.features.litellm.core.background_usage import drain_usage_posts
from app.features.langgraph.tools.tool_executor import TOOL_STATUS_SUCCESS
from app.features.langgraph.tools.voice.voice_tools import (
    END_CALL_TOOL_NAME,
    HOLD_CALL_TOOL_NAME,
)
from app.features.litellm.tts.litellm_tts_provider import LiteLLMTTSProvider, supports_streaming
from app.features.redaction import RedactionPolicy
from app.features.voice_sessions.worker_token import MAX_CALL_DURATION_SECONDS

from .call_analysis import CallAnalysis
from .call_control import (
    HOLD_RESUMED_NOTICE,
    CallControlAgent,
    CallController,
)
from .chat_bridge import (
    KnowledgePrefetcher,
    VoiceChatBridge,
    VoiceTurnFrame,
    load_realtime_chat_context,
    load_realtime_skill_prompt,
    pronunciation_instruction,
    voice_system_prompt,
)
from .activation import (
    ACTIVATION_DONE,
    ACTIVATION_FAILED,
    AgentActivation,
    activation_direction,
    greeting_instruction,
)
from .agent_switch import (
    ENGINE_PIPELINE,
    ENGINE_REALTIME,
    PipelineRuntime,
    RealtimeRuntime,
    build_pipeline_runtime,
    build_realtime_runtime,
    clear_pipeline_kickoff,
    close_pipeline_runtime,
    close_realtime_runtime,
    engine_mode,
    realtime_in_place,
    start_pipeline_kickoff,
    switch_agent,
    turn_end_waits,
    wait_for_turn_end,
)
from .consent import (
    ConsentGate,
    ConsentOutcome,
    VoiceConsentService,
)
from .consent.classifier import classify_deterministic
from .consent.state import DECLINED, PURPOSE_AUDIO
from .escalation.coordinator import TransferCoordinator
from .escalation.models import TRANSFER_TOOL_NAME
from .escalation.tool import pipeline_transfer_tool, realtime_transfer_tool
from .escalation.twilio import HUMAN_IDENTITY
from .events import (
    RoomEventPublisher,
    VoiceSessionEvents,
    configuration_error_code,
    error_code_for_source,
    milliseconds,
)
from .handover import (
    DELEGATE_UNAVAILABLE,
    HANDOVER_FALLBACK_APOLOGY,
    ManagerHandover,
    agent_identity,
    build_handover_context,
    load_call_history,
    realtime_history,
)
from app.features.langgraph.services.handover_confirmation import (
    ANSWER_NO,
    ANSWER_UNCLEAR,
    ANSWER_YES,
    HANDOVER_ALREADY_PENDING,
    MAX_HANDOVER_CONFIRMATION_ATTEMPTS,
    PendingHandover,
    classify_handover_answer,
    confirmation_instruction,
    fallback_confirmation_question,
    new_pending_handover,
)
from .human_leg_transcript import (
    HumanLegTranscript,
    HumanLegUtterance,
    transfer_id_from_identity,
)
from .llm_adapter import VoiceEngineLLM
from .metadata import VoiceJobClaims
from .noise_cancellation import (
    STANDARD_MODE,
    NoiseCancellation,
    standard_requested,
    start_noise_cancellation,
)
from .recording import (
    RecordingManager,
    recording_announcement,
    recording_filename,
    start_recording,
)
from .recording_redaction import (
    STATUS_FAILED,
    STATUS_NOT_REQUIRED,
    STATUS_PROCESSING,
    RecordingSegment,
    discard_recording,
    finalize_recording,
    recording_file_ready,
    upload_raw_recording,
    write_recording_status,
)
from .settings_client import claims_with_tenant_container, notify_transcript_webhook_ready
from .persistence import (
    VoiceConversationLifecycle,
    VoiceRealtimeTranscriptWriter,
    VoiceTurnTimingRecorder,
    persist_human_handoff_marker,
    persist_voice_introduction,
)
from .realtime_adapters import (
    RealtimeConfigurationError,
    build_realtime_model,
    provider_auto_answers,
)
from .recording_redaction_batcher import (
    MIN_SPEAKING_WINDOW_SECONDS,
    SPEAKING_RATE_CHARS_PER_SECOND,
    RecordingRedactionBatcher,
)
from .redaction_batcher import VoiceRedactionBatcher
from .stt_adapter import (
    STTConfigurationError,
    build_human_leg_stt_request,
    build_stt,
    build_stt_request,
    build_user,
    human_leg_credential_binding,
    is_streaming_adapter,
)
from .tool_bridge import KNOWLEDGE_SYSTEM_INSTRUCTION, RealtimeToolBridge
from .tts_adapter import LiteLLMTTS, build_tts_request
from .usage import (
    RealtimeCallTokens,
    RealtimeUsageRecorder,
    StreamingSTTUsageRecorder,
)

if TYPE_CHECKING:
    from livekit.agents.voice.speech_handle import SpeechHandle

USAGE_FLUSH_INTERVAL_SECONDS = 60.0
END_CALL_MAX_WAIT_SECONDS = 12.0
END_CALL_TAIL_SECONDS = 0.6
CALLER_JOIN_TIMEOUT_SECONDS = 30.0
RECORDING_START_TIMEOUT_SECONDS = 5.0
RECORDING_STOP_TIMEOUT_SECONDS = 15.0
AGENT_SESSION_CLOSE_TIMEOUT_SECONDS = 10.0
RECORDING_UPLOAD_TIMEOUT_SECONDS = 30.0
CONSENT_RESOLUTION_TIMEOUT_SECONDS = 10.0
RECORDING_FINALIZE_TIMEOUT_SECONDS = 60.0
# IMPORTANT NOTE: the initial consent wait is a conversation pause; the second one
# follows an audible re-ask, so a long one reads as a hung call.
CONSENT_REASK_GRACE_SECONDS = 10.0
# IMPORTANT NOTE: a realtime provider only finalizes the caller's transcript when
# its own reply to that utterance ends, which costs seconds. A short quiet window
# keeps a partial "no" from resolving before the caller has finished. Only a clear
# refusal resolves on the interim; a grant waits for the final transcript.
CONSENT_INTERIM_GRACE_SECONDS = 0.4
# IMPORTANT NOTE: a handover decline has the same late final transcript, and the
# provider starts its own reply to the answer before that final arrives. Only a
# clear refusal resolves on the interim; yes and unclear wait for the final. The
# quiet window keeps the first word of a refusal from clearing the request before
# the caller has finished.
HANDOVER_INTERIM_GRACE_SECONDS = 0.4
# IMPORTANT NOTE: an abandoned human leg must not keep the caller in a silent
# passive call forever; the default allows a real conversation and is overridable
# per environment.
HUMAN_HANDOFF_MAX_SECONDS = float(
    os.getenv("VOICE_HUMAN_HANDOFF_MAX_SECONDS", "") or 1800.0
)
HUMAN_LEFT_MESSAGE = (
    "The person you were speaking with has left the call. I'm back with you. "
    "How can I help?"
)

# IMPORTANT NOTE: a provider or LiveKit close that never returns holds the job
# process forever; the default pool has two, so two such calls starve every
# later dispatch. Bound teardown so the process always returns to the pool.
# Redaction finalization gets its own shorter bound so a timeout can still write
# a terminal status before teardown ends. The bound covers a recording flush plus
# finalize (recording and transcript flushes run concurrently).
FINISH_TIMEOUT_SECONDS = 120.0
DELETE_ROOM_TIMEOUT_SECONDS = 5.0
STT_USAGE_DRAIN_TIMEOUT_SECONDS = 5.0
TURN_TIMING_DRAIN_TIMEOUT_SECONDS = 5.0

def _perf_counter_at(wall_clock_at: float | None) -> float | None:
    if not isinstance(wall_clock_at, (int, float)):
        return None
    return time.perf_counter() - max(0.0, time.time() - wall_clock_at)


async def _wait_for_playout(handle: Any) -> None:
    wait = getattr(handle, "wait_for_playout", None)
    if wait is None:
        return
    result = wait()
    if isinstance(result, Awaitable):
        await result


def _scripted_text_key(text: str) -> str:
    return "".join(char for char in (text or "").casefold() if char.isalnum())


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


@dataclass(slots=True)
class HandoverPlan:
    """Everything a manager switch needs, built before the active agent changes."""

    request_id: str
    from_identity: dict
    to_identity: dict
    reason: str
    settings: dict
    engine: str
    target_id: str = ""
    pipeline: PipelineRuntime | None = None
    realtime: RealtimeRuntime | None = None
    in_place: bool = False


class PassiveAgent(Agent):
    """Ignore caller turns once a human takes the conversation."""

    def __init__(self) -> None:
        super().__init__(instructions="")

    async def on_user_turn_completed(self, turn_ctx: llm.ChatContext, new_message) -> None:
        raise StopResponse()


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
    engine: str = ENGINE_PIPELINE
    timing: VoiceConnectionTiming = field(default_factory=VoiceConnectionTiming)
    agent_session: AgentSession | None = None
    handover: ManagerHandover | None = None
    vad: Any = None
    noise_cancellation: NoiseCancellation | None = None
    handover_task: asyncio.Task[None] | None = None
    activation: AgentActivation | None = None
    realtime_items_wired: bool = False
    pipeline_bridge: VoiceChatBridge | None = None
    knowledge_prefetcher: KnowledgePrefetcher | None = None
    realtime_usage: RealtimeUsageRecorder | None = None
    realtime_tokens: RealtimeCallTokens = field(default_factory=RealtimeCallTokens)
    stt_usage: StreamingSTTUsageRecorder | None = None
    tts_warm_up_task: asyncio.Task[None] | None = None
    realtime_transcript: VoiceRealtimeTranscriptWriter | None = None
    handoff_transcript_writer: VoiceRealtimeTranscriptWriter | None = None
    human_leg_transcript: HumanLegTranscript | None = None
    human_leg_stt_usage: StreamingSTTUsageRecorder | None = None
    human_leg_stt_warned: bool = False
    human_leg_closed: bool = False
    consent: VoiceConsentService | None = None
    consent_gate: ConsentGate | None = None
    consent_timeout: asyncio.Task[None] | None = None
    consent_turn: asyncio.Task[None] | None = None
    consent_interim_task: asyncio.Task[None] | None = None
    consent_interim_text: str | None = None
    consent_answer_text: str | None = None
    consent_answer_pending_final: bool = False
    consent_resolution_task: asyncio.Task[set[str]] | None = None
    introduction_task: asyncio.Task[None] | None = None
    opening_speech_task: asyncio.Task[None] | None = None
    opening_pending: bool = False
    consent_exchange: bool = False
    consent_speaking: bool = False
    withdrawal_task: asyncio.Task[None] | None = None
    recording: RecordingManager | None = None
    recording_uncertain: bool = False
    recording_withdrawn: bool = False
    recording_status_task: asyncio.Task[bool] | None = None
    # IMPORTANT NOTE: this is a perf_counter base for mute offsets, distinct from
    # recording.started_at, which is wall-clock time for the status sidecar.
    recording_started_at: float | None = None
    recording_redaction_active: bool = False
    recording_redaction_batcher: RecordingRedactionBatcher | None = None
    redaction_policy: RedactionPolicy = field(default_factory=RedactionPolicy)
    redaction_batcher: VoiceRedactionBatcher | None = None
    caller_speaking_started_at: float | None = None
    caller_spoken_at: float | None = None
    agent_speaking_started_at: float | None = None
    agent_spoken_at: float | None = None
    pending_assistant_text: str = ""
    disconnected: asyncio.Event = field(default_factory=asyncio.Event)
    agent_state: str = ""
    end_call_requested: bool = False
    end_call_spoke: bool = False
    end_call_task: asyncio.Task[None] | None = None
    close_reason: str = ""
    close_failed: bool = False
    close_code: str | None = None
    transcript_webhook_notified: bool = False
    failed: bool = False
    realtime_turn_id: int | None = None
    realtime_caller_stopped_at: float | None = None
    realtime_caller_final_at: float | None = None
    realtime_first_audio_at: float | None = None
    realtime_scripted_opening: list[str] = field(default_factory=list)
    escalation: TransferCoordinator | None = None
    pre_passive_agent: Agent | None = None
    human_handoff_task: asyncio.Task[None] | None = None
    human_left_task: asyncio.Task[None] | None = None
    handover_question_captured: bool = False
    handover_switching: bool = False
    handover_speaking: bool = False
    handover_gate_task: asyncio.Task[None] | None = None
    handover_reask_task: asyncio.Task[None] | None = None
    handover_answer_text: str | None = None
    handover_interim_task: asyncio.Task[None] | None = None
    analysis: CallAnalysis | None = None
    is_transcript_written: bool = False
    transcript_redaction_close: asyncio.Task[None] | None = None
    call_controller: CallController | None = None
    handled_control_calls: set[str] = field(default_factory=set)
    caller_turn_segments: list[str] = field(default_factory=list)
    observed_caller_turn_text: str | None = None
    room_deleted: bool = False
    teardown_task: asyncio.Task[None] | None = None

    def __post_init__(self) -> None:
        if self.call_controller is None:
            self.call_controller = CallController(
                on_end=self._end_from_call_control,
                set_audio_enabled=self._set_agent_audio_enabled,
                interrupt_agent=self._interrupt_unscripted_speech,
                speak=self._speak_hold_resumed,
                is_passive=self._agent_is_passive,
                hold_allowed=lambda: not self.consent_pending(),
            )
        self.events.on_control_tool = self.handle_control_tool

    def _end_from_call_control(self, reason: str) -> None:
        self.mark_closed(reason)

    def _set_agent_audio_enabled(self, enabled: bool) -> None:
        output = getattr(self.agent_session, "output", None)
        setter = getattr(output, "set_audio_enabled", None)
        if not callable(setter):
            return
        try:
            setter(enabled)
        except Exception:
            logger.exception("[voice-agent] call audio toggle failed")

    def _speak_hold_resumed(self) -> None:
        self.speak_verbatim(HOLD_RESUMED_NOTICE)

    def _agent_is_passive(self) -> bool:
        if self.pre_passive_agent is not None:
            return True
        escalation = self.escalation
        if escalation is not None and (
            getattr(escalation, "is_transferring", False)
            or getattr(escalation, "is_connected", False)
        ):
            return True
        try:
            current_agent = getattr(self.agent_session, "current_agent", None)
        except RuntimeError:
            return False
        return isinstance(current_agent, PassiveAgent)

    def handle_control_tool(self, payload: dict[str, Any]) -> None:
        """Apply hold/end after an AI control tool succeeds."""

        name = payload.get("name")
        if name not in (END_CALL_TOOL_NAME, HOLD_CALL_TOOL_NAME):
            return
        if payload.get("status") != TOOL_STATUS_SUCCESS or self.close_reason:
            return
        call_id = str(payload.get("tool_call_id") or "")
        if call_id and call_id in self.handled_control_calls:
            return
        if self.consent_pending() or self._agent_is_passive():
            return
        if call_id:
            self.handled_control_calls.add(call_id)
        if name == END_CALL_TOOL_NAME:
            self.request_end_call()
            return
        controller = self.call_controller
        if controller is None:
            return
        args = payload.get("args")
        duration = args.get("duration_seconds") if isinstance(args, dict) else None
        if duration is not None and (
            isinstance(duration, bool) or not isinstance(duration, (int, float))
        ):
            return
        controller.start_hold(duration)

    def _clear_caller_turn(self) -> None:
        self.caller_turn_segments.clear()
        self.observed_caller_turn_text = None

    def _append_caller_turn(self, transcript: str) -> None:
        segment = (transcript or "").strip()
        if segment:
            self.caller_turn_segments.append(segment)

    def _flush_caller_turn(self, *, force: bool = False) -> None:
        controller = self.call_controller
        if not self.caller_turn_segments:
            return
        if not force and controller is not None and controller.caller_speaking:
            return
        text = " ".join(self.caller_turn_segments).strip()
        if text != self.observed_caller_turn_text:
            self.observed_caller_turn_text = text
            self._observe_consent(text)
            self._observe_handover_answer(text)

    def _complete_caller_turn(self, text: str) -> None:
        segment = (text or "").strip()
        if segment:
            self.caller_turn_segments = [segment]
            self._flush_caller_turn(force=True)
        self._clear_caller_turn()

    def mark_closed(self, reason: str, *, error: bool = False) -> None:
        if error:
            self.failed = True
        if self.call_controller is not None:
            self.call_controller.cancel()
        if self.close_reason:
            return
        self.close_reason = reason
        self.close_failed = error
        self.disconnected.set()

    def ensure_vad(self) -> Any:
        """Return the job's shared VAD, loading it only for a late pipeline switch."""

        if self.vad is None:
            self.vad = self.ctx.proc.userdata.get("vad") or silero.VAD.load()
            self.ctx.proc.userdata["vad"] = self.vad
        return self.vad

    def _on_pipeline_bridge(self, bridge: VoiceChatBridge) -> None:
        self.pipeline_bridge = bridge
        self.knowledge_prefetcher = bridge.knowledge_prefetcher

    def _handover_row(self, plan: HandoverPlan) -> dict:
        return {
            "requestId": plan.request_id,
            "from": plan.from_identity,
            "to": plan.to_identity,
            "reason": plan.reason,
            "at": datetime.now(timezone.utc).isoformat(),
        }

    async def prepare_handover(
        self,
        manager: dict,
        reason: str,
        history: Any,
        *,
        settings: dict | None = None,
        request_id: str | None = None,
    ) -> HandoverPlan | None:
        """Build a manager's runtime without changing the active agent."""

        handover = self.handover
        if handover is None or self.agent_session is None:
            return None

        resolved = settings if settings is not None else handover.manager_settings(manager)
        from_identity = handover.active_identity
        to_identity = agent_identity(resolved)
        request_id = request_id or str(uuid4())
        self.events.handover_started(request_id, from_identity, to_identity, reason)
        target_engine = engine_mode(resolved)
        target_name = str(resolved.get("agentName") or "")
        target_variables = resolved.get("variables")

        try:
            context = build_handover_context(
                claims=self.claims,
                from_agent=handover.active_name,
                to_agent=target_name,
                reason=reason,
                variables=target_variables,
                history=history,
            )
            if target_engine == ENGINE_REALTIME:
                in_place = self.engine == ENGINE_REALTIME and realtime_in_place(
                    handover.active_settings, resolved
                )
                transcript = (
                    None
                    if in_place
                    else VoiceRealtimeTranscriptWriter(self.claims, resolved)
                )
                usage = (
                    None
                    if in_place
                    else RealtimeUsageRecorder(self.claims, resolved)
                )
                tool_sink = transcript or self.realtime_transcript
                runtime = await build_realtime_runtime(
                    claims=self.claims,
                    agent_settings=resolved,
                    events=self.events,
                    user=build_user(self.claims),
                    context=context,
                    on_delegate=self.delegate,
                    delegate_candidates=handover.candidates_for(resolved),
                    on_tool_call=(
                        tool_sink.add_tool_call if tool_sink is not None else None
                    ),
                    blocked=self.consent_turn_blocked,
                    transcript=transcript,
                    usage=usage,
                    escalation=self.escalation,
                )
                return HandoverPlan(
                    request_id=request_id,
                    from_identity=from_identity,
                    to_identity=to_identity,
                    reason=reason,
                    settings=resolved,
                    engine=ENGINE_REALTIME,
                    target_id=str(to_identity.get("id") or ""),
                    realtime=runtime,
                    in_place=in_place,
                )

            cross_engine = self.engine != ENGINE_PIPELINE
            if cross_engine:
                # IMPORTANT NOTE: realtime has no frame row, so the manager's
                # first pipeline row carries the divider metadata instead.
                resolved["handoverRowMetadata"] = {
                    "requestId": request_id,
                    "from": from_identity,
                    "to": to_identity,
                    "reason": reason,
                    "at": datetime.now(timezone.utc).isoformat(),
                }
            bridge = VoiceChatBridge(
                claims=self.claims,
                agent_settings=resolved,
                context_block=context,
                handover_targets=handover.candidates_for(resolved),
                suppress_reply=(
                    (lambda: self.escalation.suppresses_reply)
                    if self.escalation is not None
                    else None
                ),
                release_suppression=(
                    self.escalation.release_reply_suppression
                    if self.escalation is not None
                    else None
                ),
            )
            engine = (
                self.agent_session.llm
                if self.engine == ENGINE_PIPELINE
                else VoiceEngineLLM(
                    bridge=bridge,
                    model=str((resolved.get("llm") or {}).get("model") or ""),
                    provider=str((resolved.get("llm") or {}).get("provider") or ""),
                    events=self.events,
                    gate=self.consent_gate,
                    handover=self.handover,
                    on_bridge=self._on_pipeline_bridge,
                    wait_for_activation=self.wait_for_activation,
                )
            )
            if self.engine != ENGINE_PIPELINE:
                engine.set_handover_runner(PipelineHandoverRunner(self))
            runtime = build_pipeline_runtime(
                engine=engine,
                bridge=bridge,
                claims=self.claims,
                agent_settings=resolved,
                events=self.events,
                user=build_user(self.claims),
                vad=self.ensure_vad(),
            )
            return HandoverPlan(
                request_id=request_id,
                from_identity=from_identity,
                to_identity=to_identity,
                reason=reason,
                settings=resolved,
                engine=ENGINE_PIPELINE,
                target_id=str(to_identity.get("id") or ""),
                pipeline=runtime,
            )
        except Exception:
            logger.exception(
                "[voice-agent] manager runtime build failed conversation=%s",
                self.claims.conversation_id,
            )
            self.events.handover_failed(
                request_id,
                from_identity,
                to_identity,
                code="manager_unavailable",
                message="The other agent could not be reached.",
            )
            return None

    def fail_pending_handover(self, pending, *, code: str, message: str) -> None:
        """Emit handover.failed for the pending request both engines share."""

        if pending is None:
            handover = self.handover
            pending = handover.pending if handover is not None else None
        if pending is None:
            return
        self.events.handover_failed(
            pending.request_id,
            pending.from_identity,
            pending.target,
            code=code,
            message=message,
        )

    def fail_handover(self, plan: HandoverPlan, *, code: str, message: str) -> None:
        self.events.handover_failed(
            plan.request_id,
            plan.from_identity,
            plan.to_identity,
            code=code,
            message=message,
        )

    def _wire_realtime_items(self) -> None:
        if self.agent_session is None or self.realtime_items_wired:
            return
        self.agent_session.on(
            "conversation_item_added", self.on_conversation_item_added
        )
        self.realtime_items_wired = True

    def _unwire_realtime_items(self) -> None:
        if self.agent_session is None or not self.realtime_items_wired:
            return
        self.agent_session.off(
            "conversation_item_added", self.on_conversation_item_added
        )
        self.realtime_items_wired = False

    async def apply_handover(self, plan: HandoverPlan) -> None:
        """Make the prepared manager current and publish its identity."""

        if self.handover is None:
            return
        previous_engine = self.engine
        self.handover.activate(plan.to_identity)
        self.handover.pending = None
        self.handover_switching = False
        self.handover_question_captured = False
        self.handover_speaking = False
        self.handover_answer_text = None

        if plan.engine == ENGINE_PIPELINE:
            runtime = plan.pipeline
            if runtime is None:
                return
            await self._retire_engine_resources(
                keep_bridge=runtime.bridge,
                keep_stt_usage=runtime.stt_usage,
                keep_knowledge=runtime.bridge.knowledge_prefetcher,
            )
            self.pipeline_bridge = runtime.bridge
            self.knowledge_prefetcher = runtime.bridge.knowledge_prefetcher
            self.stt_usage = runtime.stt_usage
            self.tts_warm_up_task = runtime.tts_warm_up
            self.realtime_usage = None
            self.realtime_transcript = None
            self._unwire_realtime_items()
        else:
            runtime = plan.realtime
            if runtime is None:
                return
            keep_writer = runtime.transcript or self.realtime_transcript
            keep_usage = runtime.usage or self.realtime_usage
            await self._retire_engine_resources(
                keep_writer=keep_writer,
                keep_usage=keep_usage,
                keep_knowledge=runtime.knowledge,
            )
            self.pipeline_bridge = None
            # IMPORTANT NOTE: a pipeline confirmation turn already persisted the
            # handover frame on its transcript row, so only a realtime
            # confirmation needs the metadata divider on the first row.
            divider = (
                self._handover_row(plan)
                if previous_engine == ENGINE_REALTIME
                else None
            )
            if runtime.transcript is not None:
                runtime.transcript.set_agent_settings(plan.settings)
                if divider is not None:
                    runtime.transcript.set_pending_handover(divider)
                runtime.transcript.start()
                self.realtime_transcript = runtime.transcript
            elif self.realtime_transcript is not None:
                self.realtime_transcript.set_agent_settings(plan.settings)
                if divider is not None:
                    self.realtime_transcript.set_pending_handover(divider)
            if runtime.usage is not None:
                runtime.usage.set_agent_settings(plan.settings)
                self.realtime_usage = runtime.usage
            elif self.realtime_usage is not None:
                self.realtime_usage.set_agent_settings(plan.settings)
            self.knowledge_prefetcher = runtime.knowledge
            self._wire_realtime_items()

        self.engine = plan.engine
        self.events.set_engine(plan.engine)
        self.events.set_agent(plan.to_identity)
        self.events.agent_state("handover")
        self.events.handover_completed(
            plan.request_id, plan.from_identity, plan.to_identity
        )
        for skill_name in plan.settings.get("skills") or []:
            self.events.skill_call(str(skill_name))

    async def _retire_engine_resources(
        self,
        *,
        keep_bridge: VoiceChatBridge | None = None,
        keep_stt_usage: Any | None = None,
        keep_writer: Any | None = None,
        keep_usage: Any | None = None,
        keep_knowledge: KnowledgePrefetcher | None = None,
    ) -> None:
        bridge = self.pipeline_bridge
        bridge_knowledge = getattr(bridge, "knowledge_prefetcher", None)
        if bridge is not None and bridge is not keep_bridge:
            self.pipeline_bridge = None
            try:
                await bridge.aclose()
            except Exception:
                logger.exception("[voice-agent] retired bridge close failed")
        if (
            self.knowledge_prefetcher is not None
            and self.knowledge_prefetcher is not keep_knowledge
            and self.knowledge_prefetcher is not bridge_knowledge
        ):
            try:
                await self.knowledge_prefetcher.aclose()
            except Exception:
                logger.exception("[voice-agent] retired knowledge close failed")
        if self.stt_usage is not None and self.stt_usage is not keep_stt_usage:
            await self.stt_usage.flush()
            self.stt_usage = None
        if self.tts_warm_up_task is not None and not self.tts_warm_up_task.done():
            self.tts_warm_up_task.cancel()
            await asyncio.gather(self.tts_warm_up_task, return_exceptions=True)
        self.tts_warm_up_task = None
        if self.realtime_transcript is not None and (
            self.realtime_transcript is not keep_writer
        ):
            await self.realtime_transcript.aclose()
            self.realtime_transcript = None
        if self.realtime_usage is not None and self.realtime_usage is not keep_usage:
            await self.realtime_usage.flush()
            self.realtime_usage = None

    async def delegate(self, target_id: str, reason: str) -> str:
        """Ask the caller for permission; never switch on the tool call itself."""

        handover = self.handover
        if handover is None or not handover.has_targets or self.agent_session is None:
            return DELEGATE_UNAVAILABLE
        if self.escalation is not None and (
            getattr(self.escalation, "is_transferring", False)
            or getattr(self.escalation, "is_connected", False)
        ):
            return "A human handoff is already in progress. Keep helping the caller."
        if self.handover_in_progress():
            return "A handover is already in progress. Keep helping the caller."

        if handover.pending is not None:
            pending = handover.pending
            question = (
                pending.question.strip()
                or fallback_confirmation_question(pending.target)
            )
            return f"{HANDOVER_ALREADY_PENDING} Ask: {question}"

        resolved = handover.resolve_target(target_id)
        if resolved is None and not str(target_id or "").strip():
            candidates = handover.candidates()
            if len(candidates) == 1:
                resolved = handover.resolve_target(
                    str(candidates[0].get("id") or "")
                )
        if resolved is None:
            catalog = ", ".join(
                str(candidate.get("id") or "")
                for candidate in handover.candidates()
                if candidate.get("id")
            )
            return (
                "Unknown target_agent_id. Choose one of: "
                f"{catalog}. Ask the caller again with a valid target."
            )

        settings, identity = resolved
        handover.pending = new_pending_handover(
            target=identity,
            from_identity=handover.active_identity,
            reason=reason,
        )
        self.handover_question_captured = False
        self.handover_switching = False
        self.handover_answer_text = None
        return confirmation_instruction(identity)

    def clear_pending_handover(self) -> None:
        """Drop an unanswered request and any re-ask still waiting to speak."""

        if self.handover is not None:
            self.handover.pending = None
        self.handover_switching = False
        self.handover_question_captured = False
        if self.handover_reask_task is not None:
            self.handover_reask_task.cancel()
            self.handover_reask_task = None
        self.handover_answer_text = None
        if self.handover_interim_task is not None:
            self.handover_interim_task.cancel()
            self.handover_interim_task = None

    def handover_decline_heard(self) -> bool:
        """Whether the caller's in-progress transcript is a clear decline."""

        return (
            self.handover is not None
            and self.handover.pending is not None
            and classify_handover_answer(self.handover_answer_text or "") == ANSWER_NO
        )

    def _capture_handover_question(self, text: str, *, interrupted: bool) -> None:
        pending = self.handover.pending if self.handover is not None else None
        if pending is None or self.handover_question_captured:
            return
        question = "" if interrupted else " ".join((text or "").split())
        if question:
            pending.question = question
        self.handover_question_captured = True

    def _observe_handover_answer(self, transcript: str) -> None:
        """Classify a realtime caller answer; the pipeline gate lives in chat_service."""

        if self.engine != ENGINE_REALTIME:
            return
        handover = self.handover
        if handover is None or handover.pending is None:
            return
        if self.consent_pending() or self.consent_exchange:
            return
        if not (transcript or "").strip():
            return
        if self.handover_gate_task is not None and not self.handover_gate_task.done():
            return
        if self.handover_interim_task is not None:
            self.handover_interim_task.cancel()
            self.handover_interim_task = None
        self.handover_answer_text = transcript.strip()
        # The caller has answered, so the question turn cannot still be running.
        self.handover_question_captured = True
        answer = classify_handover_answer(transcript)
        if answer == ANSWER_NO:
            # IMPORTANT NOTE: a realtime provider starts its own reply from the
            # caller's audio before this final transcript arrives. Clearing the
            # decline here keeps a pending request from cutting that reply off and
            # leaving the call without an answer.
            self.clear_pending_handover()
            self.events.resume_listening()
            return
        self.handover_gate_task = asyncio.create_task(
            self._handle_handover_answer(transcript.strip(), answer=answer)
        )
        self.handover_gate_task.add_done_callback(self._log_background_failure)

    def _observe_handover_interim(self, transcript: str) -> None:
        """Resolve an early realtime decline so the model's own reply survives."""

        if self.engine != ENGINE_REALTIME:
            return
        handover = self.handover
        if handover is None or handover.pending is None:
            return
        if self.consent_pending() or self.consent_exchange:
            return
        if not self.handover_question_captured:
            return
        transcript = (transcript or "").strip()
        if not transcript:
            return
        self.handover_answer_text = transcript
        if classify_handover_answer(transcript) != ANSWER_NO:
            return
        if self.handover_interim_task is not None:
            self.handover_interim_task.cancel()
        self.handover_interim_task = asyncio.create_task(
            self._resolve_handover_decline()
        )
        self.handover_interim_task.add_done_callback(self._log_background_failure)

    async def _resolve_handover_decline(self) -> None:
        try:
            await asyncio.sleep(HANDOVER_INTERIM_GRACE_SECONDS)
            handover = self.handover
            if handover is None or handover.pending is None:
                return
            if self.consent_pending() or self.consent_exchange:
                return
            if classify_handover_answer(self.handover_answer_text or "") != ANSWER_NO:
                return
            # IMPORTANT NOTE: the resolved task must not cancel itself while
            # clear_pending_handover tears it down with the rest of the state.
            self.handover_interim_task = None
            self.clear_pending_handover()
            self.events.resume_listening()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "[voice-agent] handover decline resolution failed conversation=%s",
                self.claims.conversation_id,
            )

    async def _handle_handover_answer(
        self, transcript: str, *, answer: str | None = None
    ) -> None:
        handover = self.handover
        pending = handover.pending if handover is not None else None
        if pending is None:
            return
        if self.handover_in_progress():
            return
        if self.escalation is not None and (
            getattr(self.escalation, "is_transferring", False)
            or getattr(self.escalation, "is_connected", False)
        ):
            self.clear_pending_handover()
            self.events.resume_listening()
            return
        if pending.expired():
            self.events.handover_expired(
                pending.request_id, pending.from_identity, pending.target
            )
            self.clear_pending_handover()
            self.events.resume_listening()
            return

        verdict = answer or classify_handover_answer(transcript)
        if verdict == ANSWER_NO:
            self.clear_pending_handover()
            self.events.resume_listening()
            return

        if verdict == ANSWER_UNCLEAR:
            if pending.attempts >= MAX_HANDOVER_CONFIRMATION_ATTEMPTS:
                self.events.handover_expired(
                    pending.request_id, pending.from_identity, pending.target
                )
                self.clear_pending_handover()
                self.events.resume_listening()
                return
            pending.attempts += 1
            question = (
                pending.question.strip()
                or fallback_confirmation_question(pending.target)
            )
            self.events.handover_reask(
                pending.request_id,
                pending.from_identity,
                pending.target,
                attempt=pending.attempts,
                question=question,
            )
            self._schedule_handover_reask(question)
            return

        handover.pending = None
        self.handover_switching = True
        resolved = handover.resolve_target(pending.target_id)
        if resolved is None:
            self.handover_switching = False
            self.fail_pending_handover(
                pending,
                code="manager_unavailable",
                message="The other agent could not be reached.",
            )
            await self._speak_handover_failure()
            return

        settings, _identity = resolved
        plan = await self.prepare_handover(
            settings,
            pending.reason,
            (
                realtime_history(self.agent_session.current_agent.chat_ctx)
                if self.agent_session is not None
                else []
            ),
            settings=settings,
            request_id=pending.request_id,
        )
        if plan is None:
            self.handover_switching = False
            # IMPORTANT NOTE: prepare_handover already emitted handover.failed,
            # so this only speaks the fallback without a second event.
            await self._speak_handover_failure()
            return
        self.schedule_switch(plan)

    def _schedule_handover_reask(self, question: str) -> None:
        if self.handover_reask_task is not None and not self.handover_reask_task.done():
            return
        self.handover_reask_task = asyncio.create_task(
            self._reask_handover_question(question)
        )
        self.handover_reask_task.add_done_callback(self._log_background_failure)

    async def _reask_handover_question(self, question: str) -> None:
        if self.agent_session is None:
            return
        self._interrupt_unscripted_speech()
        try:
            await wait_for_turn_end(self.agent_session)
        except Exception:
            logger.exception(
                "[voice-agent] handover re-ask turn did not end conversation=%s",
                self.claims.conversation_id,
            )
        self.handover_speaking = True
        try:
            handle = self.speak_verbatim(question)
            if handle is not None:
                await handle.wait_for_playout()
        except Exception:
            logger.exception(
                "[voice-agent] handover re-ask failed conversation=%s",
                self.claims.conversation_id,
            )
        finally:
            self.handover_speaking = False

    async def _speak_handover_failure(self) -> None:
        self._interrupt_unscripted_speech()
        if self.agent_session is not None:
            try:
                await wait_for_turn_end(self.agent_session)
            except Exception:
                logger.exception(
                    "[voice-agent] handover failure turn did not end conversation=%s",
                    self.claims.conversation_id,
                )
        self.speak_verbatim(HANDOVER_FALLBACK_APOLOGY)

    def schedule_switch(self, plan: HandoverPlan) -> None:
        existing = getattr(self, "handover_task", None)
        if existing is not None and not existing.done():
            logger.warning(
                "[voice-agent] ignoring a second concurrent handover conversation=%s",
                self.claims.conversation_id,
            )
            close = asyncio.create_task(self._close_plan(plan))
            close.add_done_callback(self._log_background_failure)
            return
        task = asyncio.create_task(self._complete_switch(plan))
        self.handover_task = task
        task.add_done_callback(self._log_background_failure)

    def handover_in_progress(self) -> bool:
        task = getattr(self, "handover_task", None)
        return bool(
            getattr(self, "handover_switching", False)
            or self._active_activation() is not None
            or (task is not None and not task.done())
        )

    def _active_activation(self) -> AgentActivation | None:
        activation = getattr(self, "activation", None)
        return activation if activation is not None and activation.active else None

    def _activation_is_current(self, activation: AgentActivation) -> bool:
        current = getattr(self, "activation", None)
        return current is activation and activation.active

    def _new_activation(self, plan: HandoverPlan) -> AgentActivation:
        direction = activation_direction(plan.to_identity)
        activation = AgentActivation(
            request_id=plan.request_id,
            id=plan.request_id or uuid4().hex,
            direction=direction,
            identity=dict(plan.to_identity),
            settings=plan.settings,
            instruction=greeting_instruction(plan.settings, direction=direction),
        )
        self.activation = activation
        return activation

    async def wait_for_activation(self) -> None:
        """Gate a caller turn until the destination's greeting finishes."""

        while True:
            activation = self._active_activation()
            if activation is None:
                return
            await activation.ready.wait()

    def _realtime_provider_auto_answers(self) -> bool:
        if self.engine != ENGINE_REALTIME or self.agent_session is None:
            return False
        agent = getattr(self.agent_session, "current_agent", None)
        model = getattr(agent, "llm", None) if agent is not None else None
        if getattr(model, "capabilities", None) is None:
            model = getattr(self.agent_session, "llm", None)
        return provider_auto_answers(model)

    def _activation_defers_caller(self) -> bool:
        if self.engine == ENGINE_REALTIME and self._realtime_provider_auto_answers():
            return False
        return True

    async def _complete_switch(self, plan: HandoverPlan) -> None:
        if self.agent_session is None:
            return
        try:
            await wait_for_turn_end(self.agent_session)
        except Exception:
            logger.exception(
                "[voice-agent] handover turn did not end conversation=%s",
                self.claims.conversation_id,
            )
            await self._close_plan(plan)
            self.clear_pending_handover()
            self.fail_handover(
                plan,
                code="manager_timeout",
                message="The other agent could not take over in time.",
            )
            return

        activation = self._new_activation(plan)
        try:
            await switch_agent(
                session=self.agent_session,
                current_engine=self.engine,
                target_engine=plan.engine,
                pipeline=plan.pipeline,
                realtime=plan.realtime,
                in_place=plan.in_place,
                commit=lambda: self.apply_handover(plan),
                cleanup=lambda: self._close_plan(plan),
            )
        except asyncio.CancelledError:
            activation.mark_finished(ACTIVATION_FAILED)
            raise
        except Exception:
            activation.mark_finished(ACTIVATION_FAILED)
            logger.exception(
                "[voice-agent] manager switch failed conversation=%s",
                self.claims.conversation_id,
            )
            self.clear_pending_handover()
            self.fail_handover(
                plan,
                code="manager_unavailable",
                message="The other agent could not be reached.",
            )
            return

        await self._run_activation(plan, activation)

    async def _run_activation(
        self, plan: HandoverPlan, activation: AgentActivation
    ) -> None:
        """Greet once as the destination, then release deferred caller turns."""

        if not self._activation_is_current(activation):
            if activation.active:
                activation.mark_finished(ACTIVATION_FAILED)
            return
        status = ACTIVATION_DONE
        try:
            if plan.engine == ENGINE_REALTIME:
                await self._greet_realtime(activation)
            else:
                await self._greet_pipeline(plan, activation)
        except asyncio.CancelledError:
            status = ACTIVATION_FAILED
            raise
        except Exception:
            status = ACTIVATION_FAILED
            logger.exception(
                "[voice-agent] destination greeting failed conversation=%s",
                self.claims.conversation_id,
            )
        finally:
            current = self._activation_is_current(activation)
            if current:
                activation.mark_finished(status)
            else:
                if activation.active:
                    activation.mark_finished(ACTIVATION_FAILED)
                status = ACTIVATION_FAILED
        deferred = (
            activation.deferred_transcript
            if current
            and status == ACTIVATION_DONE
            and plan.engine == ENGINE_REALTIME
            and not self._realtime_provider_auto_answers()
            and getattr(self, "agent_session", None) is not None
            else None
        )
        if deferred:
            activation.deferred_transcript = None
            try:
                self.agent_session.generate_reply()
            except Exception:
                logger.exception(
                    "[voice-agent] deferred caller turn failed conversation=%s",
                    self.claims.conversation_id,
                )

    async def _greet_pipeline(
        self, plan: HandoverPlan, activation: AgentActivation
    ) -> None:
        if self.agent_session is None or not self._activation_is_current(activation):
            return
        engine = (
            plan.pipeline.engine
            if plan.pipeline is not None
            else getattr(self.agent_session, "llm", None)
        )
        if engine is None:
            raise RuntimeError("The destination pipeline engine is unavailable.")
        if not activation.mark_started():
            return
        try:
            start_pipeline_kickoff(engine, activation.instruction)
            handle = self.agent_session.generate_reply()
            activation.handle = handle
            await _wait_for_playout(handle)
        finally:
            clear_pipeline_kickoff(engine)

    async def _greet_realtime(self, activation: AgentActivation) -> None:
        if self.agent_session is None or not self._activation_is_current(activation):
            return
        if not activation.mark_started():
            return
        activation.speaking = True
        try:
            handle = self.agent_session.generate_reply(
                instructions=activation.instruction
            )
            activation.handle = handle
            await _wait_for_playout(handle)
            if not self._activation_is_current(activation):
                interrupt = getattr(handle, "interrupt", None)
                if callable(interrupt):
                    try:
                        interrupt()
                    except Exception:
                        logger.debug(
                            "[voice-agent] stale greeting interrupt failed conversation=%s",
                            self.claims.conversation_id,
                        )
                return
        finally:
            activation.speaking = False

    async def _close_plan(self, plan: HandoverPlan) -> None:
        if plan.pipeline is not None:
            await close_pipeline_runtime(plan.pipeline)
        elif plan.realtime is not None:
            await close_realtime_runtime(plan.realtime)

    def request_end_call(self) -> None:
        if self.close_reason or self.end_call_requested:
            return
        if self.call_controller is not None:
            self.call_controller.release_hold(announce=False)
        self.end_call_requested = True
        self.end_call_spoke = self.agent_state == "speaking"
        self._schedule_end_call(END_CALL_MAX_WAIT_SECONDS)

    def cancel_end_call(self) -> None:
        self.end_call_requested = False
        if self.end_call_task is not None:
            self.end_call_task.cancel()
            self.end_call_task = None

    def _schedule_end_call(self, delay_seconds: float) -> None:
        if self.end_call_task is not None:
            self.end_call_task.cancel()
        self.end_call_task = asyncio.create_task(self._end_call_after(delay_seconds))

    def _end_call_when_goodbye_finishes(self, state: str) -> None:
        if state == "speaking":
            self.end_call_spoke = True
        elif state in ("listening", "idle") and self.end_call_spoke:
            self._schedule_end_call(END_CALL_TAIL_SECONDS)

    async def _end_call_after(self, delay_seconds: float) -> None:
        await asyncio.sleep(delay_seconds)
        if self.end_call_requested:
            logger.info(
                "[voice-agent] agent ended the call conversation=%s",
                self.claims.conversation_id,
            )
            self.mark_closed("agent_ended_call")

    def consent_pending(self) -> bool:
        return self.consent_gate is not None and self.consent_gate.awaiting

    def resume_preemptive_generation(self) -> None:
        if (
            self.agent_session is None
            or self.engine != ENGINE_PIPELINE
            or not self.agent_settings.get("preemptiveGeneration")
        ):
            return
        # IMPORTANT NOTE: LiveKit has no public setter; its agent activity reads
        # this live dict for every turn, so the change applies from the next one.
        options = self.agent_session.options.preemptive_generation
        options["enabled"] = True
        options["preemptive_tts"] = True

    def consent_turn_blocked(self) -> bool:
        """Whether realtime items still belong to the consent exchange."""

        return self.consent_pending() or self.consent_exchange

    def consent_answer_resolves_silently(self) -> bool:
        """Whether a clear yes/no answer resolves the gate without a scripted reply."""

        return (
            self.consent_gate is not None
            and self.consent_pending()
            and not self.consent_gate.introduction_pending
            and classify_deterministic(self.consent_answer_text or "") is not None
        )

    def persist_introduction(self) -> None:
        """Publish and persist the configured opening once it is spoken."""

        if self.introduction_task is not None:
            return
        introduction = introduction_for(self.agent_settings)
        if not introduction:
            return
        # IMPORTANT NOTE: both engines persist the opening outside the normal
        # turn pipeline with turn 0 so the first reply cannot replace it. A
        # realtime provider echoes the scripted reply as an item, so suppress
        # that duplicate here.
        if self.engine == ENGINE_REALTIME:
            self._suppress_realtime_scripted_text(introduction)
        self.events.assistant_transcript(introduction, turn_id=0)
        self.introduction_task = asyncio.create_task(
            persist_voice_introduction(self.claims, self.agent_settings, introduction)
        )

    def _suppress_realtime_scripted_text(self, text: str) -> None:
        normalized = " ".join((text or "").split()).strip()
        if normalized:
            pending = getattr(self, "realtime_scripted_opening", None)
            if pending is None:
                self.realtime_scripted_opening = pending = []
            pending.append(normalized)

    def _consume_realtime_scripted_item(self, text: str) -> bool:
        key = _scripted_text_key(text)
        if not key:
            return False
        pending = getattr(self, "realtime_scripted_opening", None)
        if not pending:
            return False
        for index, opening in enumerate(pending):
            if _scripted_text_key(opening) == key:
                del pending[index]
                return True
        if getattr(self, "realtime_turn_id", None) is None:
            # IMPORTANT NOTE: providers transcribe scripted openings imperfectly
            # (for example spelling a brand name out), so before the caller's
            # first turn the next assistant item is still the scripted echo.
            pending.pop(0)
            return True
        return False

    def _log_background_failure(self, task: asyncio.Task) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error(
                "[voice-agent] background task failed conversation=%s error=%s",
                self.claims.conversation_id,
                type(error).__name__,
            )

    def discard_realtime_marks(self) -> None:
        self.realtime_turn_id = None
        self.realtime_caller_stopped_at = None
        self.realtime_caller_final_at = None
        self.realtime_first_audio_at = None
        self.events.take_caller_stopped_at()
        if self.realtime_usage is not None:
            self.realtime_usage.discard_response_timing()

    def on_agent_state_changed(self, event) -> None:
        state = str(getattr(event.new_state, "value", event.new_state))
        old_state = str(getattr(event.old_state, "value", event.old_state))
        self.agent_state = state
        if self.call_controller is not None:
            self.call_controller.on_agent_state_changed(state, old_state)
        if self.end_call_requested:
            self._end_call_when_goodbye_finishes(state)
        if state == "speaking":
            self.opening_pending = False
            # IMPORTANT NOTE: a realtime model answers on its own; until the
            # caller's first post-consent turn, only the audited script may
            # reach the caller. A clear yes/no ends the gate without a script,
            # so its natural answer is the only thing that keeps the call going.
            if (
                self.consent_turn_blocked()
                and self.engine == ENGINE_REALTIME
                and not self.consent_speaking
                and not self.consent_answer_resolves_silently()
            ):
                self._interrupt_unscripted_speech()
            # IMPORTANT NOTE: a decline keeps the current agent, so its natural
            # reply is the answer the caller must hear. Only a yes (the switch owns
            # the turn) or an unresolved answer may be cut off.
            if (
                self.engine == ENGINE_REALTIME
                and not self.handover_speaking
                and (
                    self.handover_switching
                    or (
                        self.handover is not None
                        and self.handover.pending is not None
                        and self.handover_question_captured
                        and not self.handover_decline_heard()
                    )
                )
            ):
                self._interrupt_unscripted_speech()
            activation = self._active_activation()
            if (
                self.engine == ENGINE_REALTIME
                and activation is not None
                and not activation.speaking
                and not self.handover_speaking
            ):
                self._interrupt_unscripted_speech()
            self.agent_speaking_started_at = time.perf_counter()
            self.agent_spoken_at = None
            if getattr(self, "realtime_caller_final_at", None) is not None:
                self.realtime_first_audio_at = self.agent_speaking_started_at
        elif old_state == "speaking" or self.agent_speaking_started_at is not None:
            self.agent_spoken_at = time.perf_counter()
            self._capture_pending_assistant_text()
        if state == "listening" and self.opening_pending:
            return
        self.events.state(event.new_state, event.old_state)

    def consent_speech_done(self, _handle) -> None:
        self.consent_speaking = False

    def _interrupt_unscripted_speech(self) -> None:
        if self.agent_session is None:
            return
        interrupt = getattr(self.agent_session, "interrupt", None)
        if not callable(interrupt):
            return
        try:
            interrupt(force=True)
        except (RuntimeError, AttributeError):
            return

    def on_user_state_changed(self, event) -> None:
        state = str(getattr(event.new_state, "value", event.new_state))
        if state == "speaking":
            # IMPORTANT NOTE: a caller who talks over the goodbye still has something to say,
            # but the provider's delayed VAD events from the utterance that triggered
            # end_call arrive before that goodbye starts and must not cancel the hang-up.
            if self.end_call_requested and self.end_call_spoke:
                self.cancel_end_call()
            self._clear_caller_turn()
            if self.caller_speaking_started_at is None:
                self.caller_speaking_started_at = time.perf_counter()
            self.caller_spoken_at = None
        elif state == "listening" and self.caller_speaking_started_at is not None:
            self.caller_spoken_at = time.perf_counter()
        if self.call_controller is not None:
            self.call_controller.on_user_state_changed(state)
        if state == "listening":
            self._flush_caller_turn()
        if state == "listening" and self.consent_answer_pending_final:
            # IMPORTANT NOTE: the provider's end-of-turn for the consent answer
            # arrives with its delayed final transcript, not as a new caller turn.
            return
        self.events.user_state(
            event.new_state, at=_perf_counter_at(getattr(event, "created_at", None))
        )

    def on_user_input_transcribed(self, event) -> None:
        if event.is_final:
            transcript = event.transcript or ""
            self._append_caller_turn(transcript)
            if self.consent_pending() and transcript.strip():
                self.consent_answer_text = transcript
            if self.consent_answer_pending_final:
                self.consent_answer_pending_final = False
                self._cancel_consent_interim()
                start_at = self.caller_speaking_started_at
                end_at = self.caller_spoken_at
                self.caller_speaking_started_at = None
                self.caller_spoken_at = None
                if transcript.strip():
                    self._capture_recording_window(start_at, end_at, transcript)
                self.discard_realtime_marks()
                self.events.caller_transcript(transcript)
                self.events.resume_listening()
                self._flush_caller_turn()
                return
            self._cancel_consent_interim()
            if self.knowledge_prefetcher is not None:
                self.knowledge_prefetcher.start_turn()
            activation = self._active_activation()
            if activation is not None and self._activation_defers_caller():
                if transcript.strip():
                    activation.defer_transcript(transcript)
                    if self.engine == ENGINE_REALTIME:
                        self.discard_realtime_marks()
                    start_at = self.caller_speaking_started_at
                    end_at = self.caller_spoken_at
                    self.caller_speaking_started_at = None
                    self.caller_spoken_at = None
                    self._capture_recording_window(start_at, end_at, transcript)
                self.events.caller_transcript(event.transcript)
                self._flush_caller_turn()
                return
            if transcript.strip():
                if self.consent_exchange and not self.consent_pending():
                    self.consent_exchange = False
                if self.consent_pending():
                    self.discard_realtime_marks()
                elif self.engine == ENGINE_REALTIME:
                    if self.realtime_usage is not None:
                        self.realtime_usage.discard_response_timing()
                    self.realtime_caller_stopped_at = (
                        self.events.take_caller_stopped_at()
                    )
                    self.realtime_caller_final_at = time.perf_counter()
                    self.realtime_first_audio_at = None
                    self.realtime_turn_id = self.events.begin_realtime_turn(
                        caller_stopped_at=self.realtime_caller_stopped_at,
                        caller_final_at=self.realtime_caller_final_at,
                    )
                start_at = self.caller_speaking_started_at
                end_at = self.caller_spoken_at
                self.caller_speaking_started_at = None
                self.caller_spoken_at = None
                self._capture_recording_window(start_at, end_at, transcript)
            self.events.caller_transcript(event.transcript)
            self._flush_caller_turn()
        else:
            if self.call_controller is not None:
                was_speaking = self.call_controller.caller_speaking
                self.call_controller.on_caller_interim()
                if not was_speaking and self.call_controller.caller_speaking:
                    self._clear_caller_turn()
            self.events.caller_interim(event.transcript)
            if self.knowledge_prefetcher is not None and not self.consent_pending():
                self.knowledge_prefetcher.prefetch(event.transcript)
            self._observe_consent_interim(event.transcript or "")
            self._observe_handover_interim(event.transcript or "")

    def _capture_recording_window(
        self,
        start_at: float | None,
        end_at: float | None,
        transcript: str,
    ) -> None:
        batcher = self.recording_redaction_batcher
        if not self.recording_redaction_active or batcher is None:
            return
        transcript = (transcript or "").strip()
        if not transcript:
            return
        if self.recording_started_at is None:
            # IMPORTANT NOTE: speech exists but the recording clock is unknown;
            # finalization fails closed instead of shipping unaligned audio.
            self.recording_uncertain = True
            return

        end_at = end_at or time.perf_counter()
        if start_at is None or start_at >= end_at:
            start_at = end_at - max(
                MIN_SPEAKING_WINDOW_SECONDS,
                len(transcript) / SPEAKING_RATE_CHARS_PER_SECOND,
            )
        start_s = max(0.0, start_at - self.recording_started_at)
        end_s = max(0.0, end_at - self.recording_started_at)
        batcher.add_window(start_s, end_s, transcript)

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
        if text and not interrupted and self.call_controller is not None:
            self.call_controller.on_agent_transcript()
        if not text or not self.recording_redaction_active:
            return
        if interrupted:
            self._capture_assistant_text(text)
            return
        self.pending_assistant_text = " ".join(
            part for part in (self.pending_assistant_text, text) if part
        )

    def on_conversation_item_added(self, event) -> None:
        if self.engine != ENGINE_REALTIME:
            return

        item = event.item
        if not isinstance(item, llm.ChatMessage) or item.role not in ("user", "assistant"):
            return

        text = item.text_content or ""
        interrupted = bool(getattr(item, "interrupted", False))
        if item.role == "assistant":
            controller = self.call_controller
            if controller is not None and (controller.held or controller.ended):
                self.discard_realtime_marks()
                return
            if controller is not None and not interrupted:
                controller.on_agent_transcript()
        if item.role == "assistant" and self._consume_realtime_scripted_item(text):
            # IMPORTANT NOTE: scripted openings are suppressed here because the
            # explicit persistence path already emits and stores the opening.
            self._capture_assistant_text(text)
            return

        # IMPORTANT NOTE: the consent exchange is voice-only. While the decision
        # is pending nothing may enter the transcript queue, and the model's own
        # reply to the answer may finalize just after the gate resolves.
        if self.consent_turn_blocked():
            if item.role == "assistant":
                self.discard_realtime_marks()
            return

        activation = self._active_activation()
        if (
            activation is not None
            and not activation.speaking
            and item.role == "assistant"
        ):
            self.discard_realtime_marks()
            return

        current_turn_id = getattr(self, "realtime_turn_id", None)
        turn_id = current_turn_id
        timing = None
        if item.role == "assistant":
            if self.handover is not None and self.handover.pending is not None:
                self._capture_handover_question(
                    text,
                    interrupted=interrupted,
                )

            # IMPORTANT NOTE: LiveKit emits the assistant item after playout, so
            # the first-audio mark is already set; provider metrics can arrive
            # later and are dropped at the next caller turn, not carried over.
            marks_turn_id, caller_stopped_at, caller_final_at, first_audio_at = (
                self._consume_realtime_turn_marks()
            )
            if marks_turn_id is not None:
                turn_id = marks_turn_id
            self.events.assistant_transcript(text, turn_id=turn_id)
            self._capture_assistant_text(text)

            response_timing = (
                self.realtime_usage.take_response_timing()
                if self.realtime_usage is not None
                else None
            ) or {}
            if (
                marks_turn_id is not None
                or first_audio_at is not None
                or caller_stopped_at is not None
                or caller_final_at is not None
                or response_timing
            ):
                timing = self.events.realtime_response_timing(
                    response_timing,
                    caller_stopped_at=caller_stopped_at,
                    caller_final_at=caller_final_at,
                    first_audio_at=first_audio_at,
                    turn_id=turn_id,
                )

        if self.realtime_transcript is not None:
            self.realtime_transcript.add(
                item.role,
                text,
                item.id,
                timing,
                turn_id=turn_id,
                interrupted=True if bool(getattr(item, "interrupted", False)) else None,
            )

    def _consume_realtime_turn_marks(
        self,
    ) -> tuple[int | None, float | None, float | None, float | None]:
        caller_stopped_at = getattr(self, "realtime_caller_stopped_at", None)
        caller_final_at = getattr(self, "realtime_caller_final_at", None)
        first_audio_at = getattr(self, "realtime_first_audio_at", None)
        has_marks = (
            caller_stopped_at is not None
            or caller_final_at is not None
            or first_audio_at is not None
        )
        marks = (
            getattr(self, "realtime_turn_id", None) if has_marks else None,
            caller_stopped_at,
            caller_final_at,
            first_audio_at,
        )
        self.realtime_caller_stopped_at = None
        self.realtime_caller_final_at = None
        self.realtime_first_audio_at = None
        return marks

    def on_metrics_collected(self, event) -> None:
        self.realtime_tokens.add(
            event, self.realtime_usage.model if self.realtime_usage is not None else ""
        )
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

    def _observe_consent(self, transcript: str) -> None:
        if self.consent is None:
            return
        if self.consent.begin_withdrawal(transcript):
            # IMPORTANT NOTE: stop-first — the state and the flag flip before the
            # recording stop and the blob delete run in the background task.
            self.recording_withdrawn = True
            self.withdrawal_task = asyncio.create_task(self._withdraw_recording())
            return
        # IMPORTANT NOTE: the pipeline gate runs inside its LLM adapter; only a
        # realtime provider needs the transcript callback to drive the gate.
        if (
            self.engine != ENGINE_REALTIME
            or self.consent_gate is None
            or not self.consent_gate.awaiting
        ):
            return
        if self.consent_turn is not None and not self.consent_turn.done():
            return
        self.consent_turn = asyncio.create_task(
            self._realtime_consent_turn(transcript)
        )

    def _observe_consent_interim(self, transcript: str) -> None:
        if (
            self.engine != ENGINE_REALTIME
            or not self.consent_pending()
            or self.consent_speaking
            or not transcript.strip()
        ):
            return
        self.consent_interim_text = transcript
        self.consent_answer_text = transcript
        if self.consent_interim_task is not None:
            self.consent_interim_task.cancel()
        self.consent_interim_task = asyncio.create_task(
            self._consent_interim_turn()
        )

    def _cancel_consent_interim(self) -> None:
        self.consent_interim_text = None
        if self.consent_interim_task is not None:
            self.consent_interim_task.cancel()
            self.consent_interim_task = None

    async def _consent_interim_turn(self) -> None:
        try:
            await asyncio.sleep(CONSENT_INTERIM_GRACE_SECONDS)
            transcript = self.consent_interim_text
            verdict = classify_deterministic(transcript) if transcript else None
            # IMPORTANT NOTE: interim text can still grow into a refusal, so only
            # a clear refusal resolves early; a grant waits for the final transcript.
            if (
                verdict is None
                or verdict.decision(PURPOSE_AUDIO).decision != DECLINED
                or self.consent_speaking
                or not self.consent_pending()
            ):
                return
            await self._realtime_consent_turn(transcript, interim=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "[voice-agent] realtime consent interim turn failed conversation=%s",
                self.claims.conversation_id,
            )

    async def _realtime_consent_turn(
        self, transcript: str, *, interim: bool = False
    ) -> None:
        try:
            reply = await self.consent_gate.handle_turn(transcript)
            if not self.consent_gate.awaiting:
                # IMPORTANT NOTE: a scripted reply leaves the exchange voice-only;
                # a silent resolution must let the model's answer through or the
                # caller is left with no agent turn at all.
                self.consent_exchange = reply is not None
                if interim:
                    self.consent_answer_pending_final = True
                if reply is None:
                    self.events.resume_listening()
            if reply is not None:
                await self.speak_scripted(reply)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "[voice-agent] realtime consent turn failed conversation=%s",
                self.claims.conversation_id,
            )

    async def _withdraw_recording(self) -> None:
        if self.recording is not None:
            await self.recording.discard()
        if self.recording_status_task is not None:
            await asyncio.gather(self.recording_status_task, return_exceptions=True)
        await discard_recording(self.claims)
        if self.consent is not None:
            self.publish_consent_state()

    async def speak_scripted(self, text: str) -> None:
        # IMPORTANT NOTE: the consent disclosure and its re-ask are the audited
        # script. A realtime model has no TTS path here, so the verbatim wrapper is
        # the only way to stop it rewording what the caller is asked.
        if self.agent_session is None or not text:
            return
        if self.engine == ENGINE_REALTIME:
            self.consent_speaking = True
            handle = self.agent_session.generate_reply(
                instructions=introduction_instruction(text)
            )
            if handle is not None:
                handle.add_done_callback(self.consent_speech_done)
            return
        self.agent_session.say(text, add_to_chat_ctx=False)

    def speak_verbatim(self, text: str) -> SpeechHandle | None:
        """Speak fixed text without letting either engine reword it."""

        if self.agent_session is None or not text:
            return None
        if self.engine == ENGINE_REALTIME:
            return self.agent_session.generate_reply(
                instructions=introduction_instruction(text)
            )
        return self.agent_session.say(text, add_to_chat_ctx=False)

    def enter_passive_mode(self) -> None:
        """Stop answering caller turns while the human owns the call."""

        if self.agent_session is None:
            return
        self.clear_pending_handover()
        if self.call_controller is not None:
            self.call_controller.pause()
        # IMPORTANT NOTE: keep the agent that was speaking so a human who hangs up
        # hands the call back instead of leaving the caller in silence.
        if not isinstance(self.agent_session.current_agent, PassiveAgent):
            self.pre_passive_agent = self.agent_session.current_agent
        self.events.state("transferred")
        self.agent_session.update_agent(PassiveAgent())
        self.start_human_handoff_timer()
        transfer_id = (
            getattr(self.escalation, "human_transfer_id", None)
            if self.escalation is not None
            else None
        )
        marker = asyncio.create_task(
            persist_human_handoff_marker(
                self.claims,
                self.agent_settings,
                transfer_id=transfer_id,
            )
        )
        marker.add_done_callback(self._log_background_failure)

    async def start_human_leg_transcript(
        self,
        *,
        transfer_id: str | None = None,
        human_identity: str | None = None,
    ) -> None:
        """Start transcribing the connected human and caller on the same call."""

        if self.human_leg_transcript is not None:
            await self.stop_human_leg_transcript(flush_writer=False)
        resolved_transfer_id = transfer_id or transfer_id_from_identity(
            human_identity
        )
        try:
            request = build_human_leg_stt_request(self.claims, self.agent_settings)
        except Exception:
            logger.exception(
                "[voice-agent] human leg STT request failed conversation=%s",
                self.claims.conversation_id,
            )
            request = None
        if request is None:
            if not self.human_leg_stt_warned:
                self.human_leg_stt_warned = True
                logger.info(
                    "[voice-agent] human leg transcription skipped; no STT configured conversation=%s",
                    self.claims.conversation_id,
                )
            return
        credential_model, credential_capability = (
            human_leg_credential_binding(self.agent_settings) or (None, None)
        )
        try:
            vad = self.ensure_vad()
            stt_provider = await asyncio.to_thread(
                build_stt,
                request=request,
                user=build_user(self.claims),
                vad=vad,
                credential_model=credential_model,
                credential_capability=credential_capability,
            )
        except Exception as error:
            logger.warning(
                "[voice-agent] human leg STT unavailable conversation=%s error=%s",
                self.claims.conversation_id,
                type(error).__name__,
            )
            return
        # IMPORTANT NOTE: building STT yields to the event loop, so the human
        # may have left or the call closed in the meantime.
        if (
            self.human_leg_closed
            or self.disconnected.is_set()
            or (self.escalation is not None and not self.escalation.is_connected)
        ):
            return
        if is_streaming_adapter(stt_provider):
            usage = self.stt_usage or self.human_leg_stt_usage
            if usage is None:
                usage = StreamingSTTUsageRecorder(self.claims, request)
                self.human_leg_stt_usage = usage
            try:
                stt_provider.on("metrics_collected", usage.on_metrics_collected)
            except Exception:
                logger.debug(
                    "[voice-agent] human leg STT usage hook failed conversation=%s",
                    self.claims.conversation_id,
                )
        if self.handoff_transcript_writer is None:
            self.handoff_transcript_writer = VoiceRealtimeTranscriptWriter(
                self.claims, self.agent_settings
            )
            self.handoff_transcript_writer.start()

        def on_utterance(utterance: HumanLegUtterance) -> None:
            self._capture_recording_window(
                utterance.started_at, utterance.ended_at, utterance.text
            )
            writer = self.handoff_transcript_writer
            if writer is None:
                return
            writer.add(
                "user",
                utterance.text,
                utterance.stable_id,
                metadata={
                    "voice_speaker": utterance.speaker,
                    "voice_handoff_transcript": {
                        "transferId": utterance.transfer_id,
                        "speaker": utterance.speaker,
                        "participant": utterance.participant_identity,
                    },
                },
            )

        transcriber = HumanLegTranscript(
            room=self.ctx.room,
            caller_identity=self.caller_identity,
            human_identity=human_identity,
            transfer_id=resolved_transfer_id,
            stt_provider=stt_provider,
            on_utterance=on_utterance,
            conversation_id=self.claims.conversation_id,
            vad_provider=vad,
        )
        self.human_leg_transcript = transcriber
        try:
            transcriber.start()
        except Exception:
            self.human_leg_transcript = None
            logger.exception(
                "[voice-agent] human leg transcriber failed to start conversation=%s",
                self.claims.conversation_id,
            )

    async def stop_human_leg_transcript(self, *, flush_writer: bool) -> None:
        transcriber = self.human_leg_transcript
        self.human_leg_transcript = None
        if transcriber is not None:
            try:
                await transcriber.aclose()
            except Exception:
                logger.exception(
                    "[voice-agent] human leg transcriber close failed conversation=%s",
                    self.claims.conversation_id,
                )
        if flush_writer and self.handoff_transcript_writer is not None:
            try:
                await self.handoff_transcript_writer.flush()
            except Exception:
                logger.exception(
                    "[voice-agent] human leg transcript flush failed conversation=%s",
                    self.claims.conversation_id,
                )

    def start_human_handoff_timer(self) -> None:
        """Bound how long a connected human may keep the caller in passive mode."""

        self.cancel_human_handoff_timer()
        self.human_handoff_task = asyncio.create_task(
            self._end_human_handoff_after_timeout()
        )
        self.human_handoff_task.add_done_callback(self._log_background_failure)

    def cancel_human_handoff_timer(self) -> None:
        task = self.human_handoff_task
        self.human_handoff_task = None
        if task is not None and not task.done():
            task.cancel()

    async def _end_human_handoff_after_timeout(self) -> None:
        try:
            await asyncio.sleep(HUMAN_HANDOFF_MAX_SECONDS)
            if self.disconnected.is_set():
                return
            if self.escalation is None or not self.escalation.is_connected:
                return
            # IMPORTANT NOTE: the timer owns this task, so it must drop the handle
            # before human_left cancels the timer or it cancels itself.
            self.human_handoff_task = None
            logger.info(
                "[voice-agent] human handoff reached its limit conversation=%s",
                self.claims.conversation_id,
            )
            await self.human_left(reason="handoff_timeout")
        except asyncio.CancelledError:
            raise

    async def human_left(self, *, reason: str) -> None:
        """Give the call back to the agent when the connected human hangs up."""

        if self.escalation is None or not self.escalation.is_connected:
            return
        self.cancel_human_handoff_timer()
        await self.stop_human_leg_transcript(flush_writer=True)
        await self.escalation.human_left()
        agent = self.pre_passive_agent
        self.pre_passive_agent = None
        if agent is not None and self.agent_session is not None:
            self.agent_session.update_agent(agent)
        if self.call_controller is not None:
            self.call_controller.release_hold(announce=False)
            self.call_controller.resume()
        logger.info(
            "[voice-agent] human left the call conversation=%s reason=%s",
            self.claims.conversation_id,
            reason,
        )
        self.events.human_resumed()
        self.speak_verbatim(HUMAN_LEFT_MESSAGE)

    def start_consent_timeout(self) -> None:
        if self.consent_gate is None:
            return
        self.consent_timeout = asyncio.create_task(self._consent_timeout())

    async def _consent_timeout(self) -> None:
        try:
            await asyncio.sleep(settings.VOICE_CONSENT_TIMEOUT_SECONDS)
            if self.consent_gate is None or not self.consent_gate.awaiting:
                return
            await self.speak_scripted(self.consent_gate.reask_text)
            await asyncio.sleep(CONSENT_REASK_GRACE_SECONDS)
            if self.consent_gate is None or not self.consent_gate.awaiting:
                return
            expired = await self.consent.expire_pending()
            if not expired:
                return
            self.resume_preemptive_generation()
            self.consent_exchange = True
            self.publish_consent_state()
            await self.speak_scripted(
                self.consent_gate.reply_for(ConsentOutcome(expired=expired))
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "[voice-agent] consent timeout failed conversation=%s",
                self.claims.conversation_id,
            )

    async def apply_consent_resolution(self) -> set[str]:
        """Start the side effects a resolved consent allows, behind the reply."""

        active: set[str] = set()
        if self.consent is None:
            return active
        try:
            if self.consent.audio_granted:
                if await self._start_recording():
                    active.add(PURPOSE_AUDIO)
                else:
                    await self.consent.demote(PURPOSE_AUDIO)
        except Exception:
            # IMPORTANT NOTE: this runs as a background task, so an uncaught
            # failure would leave the caller UI showing a grant with no recording.
            logger.exception(
                "[voice-agent] consent side effects failed conversation=%s",
                self.claims.conversation_id,
            )
            await self.consent.demote(PURPOSE_AUDIO)
            await asyncio.to_thread(
                write_recording_status,
                self.claims,
                STATUS_FAILED,
                reason="recording_start_error",
            )
        finally:
            self.publish_consent_state()
        return active

    def speak_after_recording_starts(self, text: str) -> bool:
        """Speak the opening once the recorder is attached so the recording holds it.

        LiveKit binds a reply to the audio output that exists when the reply
        starts, so a reply spoken from the turn that grants consent would play
        past a recorder attached while it is being produced.
        """

        task = self.consent_resolution_task
        if (
            task is None
            or self.agent_session is None
            or self.realtime_usage is not None
            or self.consent is None
            or not self.consent.audio_granted
        ):
            return False

        async def speak() -> None:
            await asyncio.wait({task}, timeout=RECORDING_START_TIMEOUT_SECONDS)
            if self.disconnected.is_set() or self.agent_session is None:
                return
            self.pending_assistant_text = text
            self.agent_session.say(text, add_to_chat_ctx=False)

        self.opening_speech_task = asyncio.create_task(speak())
        self.opening_speech_task.add_done_callback(self._log_background_failure)
        return True

    def waived_recording(self) -> bool:
        return (
            self.consent is not None
            and not self.consent.requires_disclosure
            and self.consent.audio_granted
        )

    def record_after_notice(
        self, notice, *, then: Callable[[], None] | None = None
    ) -> None:
        """Start the waived recording once the recording notice has played."""

        async def record() -> set[str]:
            if notice is not None:
                await notice.wait_for_playout()
            if self.disconnected.is_set():
                return set()
            active = await self.apply_consent_resolution()
            if then is not None and not self.disconnected.is_set():
                then()
            return active

        self.consent_resolution_task = asyncio.create_task(record())
        self.consent_resolution_task.add_done_callback(self._log_background_failure)

    async def _start_recording(self) -> bool:
        if self.recording is not None:
            return True
        grant = (
            self.consent.authorize(PURPOSE_AUDIO) if self.consent is not None else None
        )
        try:
            self.recording = await asyncio.wait_for(
                start_recording(
                    self.agent_session,
                    # IMPORTANT NOTE: the job's session_directory is a temporary
                    # directory the SDK removes when the job is dispatched down.
                    self.ctx.session_directory / recording_filename(self.claims),
                    self.claims,
                    self.agent_settings,
                    grant,
                    self.ctx.room,
                    self.caller_identity,
                ),
                timeout=RECORDING_START_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            self.recording_uncertain = True
            logger.error(
                "[voice-agent] call recording start timed out conversation=%s",
                self.claims.conversation_id,
            )
            if self.redaction_policy.recording_required:
                await asyncio.to_thread(
                    write_recording_status,
                    self.claims,
                    STATUS_FAILED,
                    reason="recording_start_timeout",
                )
            return False

        if self.recording is None:
            await asyncio.to_thread(
                write_recording_status,
                self.claims,
                STATUS_FAILED,
                reason="recording_start_failed",
            )
            return False

        self.recording_started_at = time.perf_counter()
        self.recording_redaction_active = self.redaction_policy.recording_active
        if self.recording_redaction_active:
            self.recording_redaction_batcher = RecordingRedactionBatcher(
                self.claims,
                self.agent_settings,
                self.redaction_policy,
            )
            self.recording_redaction_batcher.start()
        # IMPORTANT NOTE: the status blob gates the download, but the audio only
        # exists after the recorder stops; never make the caller wait for this upload.
        self.recording_status_task = asyncio.create_task(
            asyncio.to_thread(
                write_recording_status,
                self.claims,
                STATUS_PROCESSING
                if self.redaction_policy.recording_required
                else STATUS_NOT_REQUIRED,
                started_at=self.recording.started_at,
            )
        )
        return True

    def publish_consent_state(self) -> None:
        if self.consent is None:
            return
        for purpose in self.consent.purposes:
            self.events.consent_state(
                purpose,
                self.consent.decision(purpose),
                self.consent.method(purpose),
            )


class PipelineHandoverRunner:
    """Turn a confirmed handover frame into a scheduled engine switch."""

    def __init__(self, session: VoiceSession) -> None:
        self._session = session

    async def run(
        self,
        *,
        payload: dict,
        transcript: str,
    ):
        session = self._session
        handover = session.handover
        in_progress = getattr(session, "handover_in_progress", None)
        if (callable(in_progress) and in_progress()) or handover is None:
            yield VoiceTurnFrame(kind="delta", text=HANDOVER_FALLBACK_APOLOGY)
            return

        target = payload.get("to") if isinstance(payload.get("to"), dict) else {}
        target_id = str(target.get("id") or payload.get("targetId") or "")
        resolved = handover.resolve_target(target_id)
        if resolved is None:
            session.events.handover_failed(
                str(payload.get("requestId") or ""),
                handover.active_identity,
                target if target else {"id": target_id},
                code="manager_unavailable",
                message="The other agent could not be reached.",
            )
            yield VoiceTurnFrame(
                kind="error", text="The other agent could not be reached."
            )
            yield VoiceTurnFrame(kind="delta", text=HANDOVER_FALLBACK_APOLOGY)
            return

        flush = getattr(getattr(session, "realtime_transcript", None), "flush", None)
        if flush is not None:
            await flush()

        settings, _identity = resolved
        plan = await session.prepare_handover(
            settings,
            str(payload.get("reason") or ""),
            await load_call_history(session.claims),
            settings=settings,
            request_id=str(payload.get("requestId") or ""),
        )
        if plan is None:
            # IMPORTANT NOTE: prepare_handover already emitted handover.failed,
            # so this only speaks the fallback without a second event.
            yield VoiceTurnFrame(
                kind="error", text="The other agent could not be reached."
            )
            yield VoiceTurnFrame(kind="delta", text=HANDOVER_FALLBACK_APOLOGY)
            return

        # IMPORTANT NOTE: the pipeline stream ends before update_agent drains the
        # activity that is producing it, so the switch waits for the turn to end.
        session.schedule_switch(plan)


def _consent_gate_for(
    session: VoiceSession,
    consent: VoiceConsentService,
) -> ConsentGate:
    gate = ConsentGate(
        consent,
        introduction=introduction_for(session.agent_settings),
    )

    def on_resolved() -> None:
        session.resume_preemptive_generation()
        if session.consent_resolution_task is not None:
            return
        session.consent_resolution_task = asyncio.create_task(
            session.apply_consent_resolution()
        )
        session.consent_resolution_task.add_done_callback(
            session._log_background_failure
        )

    gate.on_resolved = on_resolved
    gate.on_introduction = session.persist_introduction
    gate.deliver_resolved_reply = session.speak_after_recording_starts
    return gate


def opening_expected(session: VoiceSession) -> bool:
    """Whether the agent speaks before the caller's first turn."""

    # IMPORTANT NOTE: keep this predicate in sync with the opening branches in
    # run_pipeline_session and run_realtime_session.
    return bool(
        (session.consent_gate is not None and session.consent_gate.awaiting)
        or introduction_for(session.agent_settings)
        or session.agent_settings.get("callRecording")
    )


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
    await lifecycle.record_end(reason="error")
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
        await lifecycle.record_end(reason="error")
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
        await lifecycle.record_end(reason="error")
        raise


async def _room_options(session: VoiceSession) -> RoomOptions:
    if standard_requested(session.claims, session.agent_settings):
        session.noise_cancellation = await start_noise_cancellation(session.claims)
    active = session.noise_cancellation
    return RoomOptions(
        participant_identity=session.caller_identity,
        audio_input=AudioInputOptions(
            noise_cancellation=active.audio_filter if active is not None else None
        ),
        audio_output=True,
    )


def _wire_agent_session(session: VoiceSession, agent_session: AgentSession) -> None:
    agent_session.call_controller = session.call_controller
    agent_session.on_caller_turn_completed = session._complete_caller_turn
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
    noise_cancellation = None
    if session.agent_settings.get("noiseCancellation") == STANDARD_MODE:
        noise_cancellation = (
            STANDARD_MODE if session.noise_cancellation is not None else "none"
        )
    session.events.connection_timing(timing, noise_cancellation=noise_cancellation)
    if session.noise_cancellation is not None:
        session.noise_cancellation.watch(
            session.events.noise_cancellation_state,
            conversation_id=session.claims.conversation_id,
        )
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
    mode = engine_mode(agent_settings)
    redaction_policy = RedactionPolicy.from_settings(agent_settings.get("redaction"))
    turn_timing = VoiceTurnTimingRecorder(claims)
    events = VoiceSessionEvents(
        claims.conversation_id,
        publish=RoomEventPublisher(ctx.room),
        persist_turn=turn_timing,
        engine=mode,
    )
    lifecycle = VoiceConversationLifecycle(claims)

    realtime_model = None
    if mode == "realtime":
        try:
            # IMPORTANT NOTE: a BYOK resolve reaches the vault over HTTP; keep it
            # off the event loop while the room joins.
            realtime_model = await asyncio.to_thread(
                build_realtime_model,
                agent_settings,
                build_user(claims),
            )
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
        engine=ENGINE_REALTIME if mode == "realtime" else ENGINE_PIPELINE,
        redaction_policy=redaction_policy,
        timing=VoiceConnectionTiming(
            started_at_ms=started_at_ms,
            connect_ms=connect_ms,
            settings_ms=settings_ms,
        ),
        analysis=CallAnalysis.from_settings(claims, agent_settings),
    )
    session.escalation = TransferCoordinator(session)

    def _on_participant_disconnected(participant: RemoteParticipant) -> None:
        if participant.identity == session.caller_identity:
            session.mark_closed("participant_disconnected")
            return
        if (
            participant.identity == HUMAN_IDENTITY
            or participant.identity.startswith(f"{HUMAN_IDENTITY}-")
        ) and session.escalation is not None and session.escalation.is_connected:
            # IMPORTANT NOTE: the human leg leaves through the gateway participant,
            # so its disconnect is the only signal that the caller is alone again.
            session.human_left_task = asyncio.create_task(
                session.human_left(reason="participant_disconnected")
            )
            session.human_left_task.add_done_callback(session._log_background_failure)

    async def _on_shutdown(_reason: str) -> None:
        session.mark_closed("job_shutdown")

    # IMPORTANT NOTE: the handler is registered before the join wait, so a caller
    # who connects and leaves while the agent is still starting cannot be missed.
    ctx.room.on("participant_disconnected", _on_participant_disconnected)
    ctx.add_shutdown_callback(_on_shutdown)

    # IMPORTANT NOTE: a shutdown callback, not part of `_finish`: code still running at hang-up takes longer than
    # the 15 seconds LiveKit gives the teardown, and must not cost the call its usage, recording or transcript.
    async def _release_code_sandbox(_reason: str) -> None:
        await _close_logged(session, "code sandbox", release_call_sandbox(claims.conversation_id))

    ctx.add_shutdown_callback(_release_code_sandbox)

    if not await _join(session, started_at):
        return

    logger.info(
        "[voice-agent] joined room=%s conversation=%s flow_version=%s agent=%s",
        ctx.room.name,
        claims.conversation_id,
        claims.flow_version_id,
        agent_settings.get("agentName"),
    )

    session.events.set_agent(agent_identity(agent_settings))
    session.events.agent_state("session_start")

    try:
        session.consent = VoiceConsentService(
            claims,
            agent_settings,
            user=build_user(claims),
        )
        await session.consent.begin()
        session.consent_gate = _consent_gate_for(session, session.consent)
        if redaction_policy.ai_active:
            session.redaction_batcher = VoiceRedactionBatcher(
                claims,
                agent_settings,
                redaction_policy,
                build_user(claims),
            )
            session.redaction_batcher.start()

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
        finish_completed = False
        fast_close = (session.close_reason or "") == "user_initiated"
        # IMPORTANT NOTE: LiveKit cancels this function 15 seconds after the room is gone,
        # even mid-teardown, so the analysis and a fast close's detached teardown run as
        # shutdown callbacks, which it waits for.
        async def _on_call_ended() -> None:
            teardown = getattr(session, "teardown_task", None)
            if teardown is not None and not teardown.done():
                await asyncio.gather(teardown, return_exceptions=True)
            if session.analysis is not None:
                await _analyze_call(session)

        if session.analysis is not None or fast_close:
            ctx.add_shutdown_callback(_on_call_ended)
        finish_task: asyncio.Task[None] | None = None
        if fast_close:
            finish_task = asyncio.create_task(_finish(session))
            session.teardown_task = finish_task
        try:
            if finish_task is None:
                await asyncio.wait_for(_finish(session), timeout=FINISH_TIMEOUT_SECONDS)
            else:
                await asyncio.wait_for(
                    asyncio.shield(finish_task), timeout=FINISH_TIMEOUT_SECONDS
                )
            finish_completed = True
        except TimeoutError:
            if finish_task is not None:
                finish_task.cancel()
                await asyncio.gather(finish_task, return_exceptions=True)
            logger.error(
                "[voice-agent] teardown timed out conversation=%s",
                claims.conversation_id,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "[voice-agent] teardown failed conversation=%s",
                claims.conversation_id,
            )
        finally:
            # IMPORTANT NOTE: a timed-out `_finish` may never reach its own webhook
            # trigger or room deletion, so run both best-effort here; the helper
            # records completion so a normal teardown never triggers twice.
            teardown_running = finish_task is not None and not finish_task.done()
            if not teardown_running:
                await _notify_transcript_webhook_ready(session)
            if (
                not finish_completed
                and not getattr(session, "room_deleted", False)
                and not teardown_running
            ):
                await _delete_room_once(
                    session, timeout=DELETE_ROOM_TIMEOUT_SECONDS
                )


async def run_pipeline_session(session: VoiceSession) -> None:
    """Run one call through Silero VAD, LiteLLM STT/TTS, and the chat engine."""

    claims = session.claims
    agent_settings = session.agent_settings
    request = build_stt_request(claims, agent_settings)
    llm_settings = agent_settings.get("llm") or {}
    tts_request = build_tts_request(claims, agent_settings)

    vad = session.ctx.proc.userdata.get("vad") or silero.VAD.load()
    session.vad = vad
    user = build_user(claims)
    escalation = session.escalation
    handover = (
        ManagerHandover(claims, agent_settings)
        if agent_settings.get("managerChain")
        else None
    )
    session.handover = handover
    bridge = VoiceChatBridge(
        claims=claims,
        agent_settings=agent_settings,
        handover_targets=handover.candidates() if handover is not None else None,
        suppress_reply=(
            (lambda: escalation.suppresses_reply) if escalation is not None else None
        ),
        release_suppression=(
            escalation.release_reply_suppression if escalation is not None else None
        ),
    )
    session.pipeline_bridge = bridge
    session.knowledge_prefetcher = bridge.knowledge_prefetcher
    if escalation is not None and escalation.active:
        # IMPORTANT NOTE: the engine binds tools by name from this process-wide
        # registry, and a process handles several jobs, so _finish removes it or a
        # later caller could invoke this call's coordinator.
        chat_service.tool_registry.register(pipeline_transfer_tool(escalation))

    def _on_bridge(new_bridge: VoiceChatBridge) -> None:
        session.pipeline_bridge = new_bridge
        session.knowledge_prefetcher = new_bridge.knowledge_prefetcher

    engine_llm = VoiceEngineLLM(
        bridge=bridge,
        model=llm_settings.get("model") or "",
        provider=llm_settings.get("provider") or "",
        events=session.events,
        gate=session.consent_gate,
        handover=handover,
        on_bridge=_on_bridge,
        wait_for_activation=session.wait_for_activation,
    )
    if handover is not None:
        engine_llm.set_handover_runner(PipelineHandoverRunner(session))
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
    streaming = is_streaming_adapter(pipeline_stt)
    if streaming:
        session.stt_usage = StreamingSTTUsageRecorder(claims, request)
    vad_silence, min_delay = turn_end_waits(streaming)
    # IMPORTANT NOTE: the prewarmed VAD belongs to this job process, which runs
    # one call at a time, so tuning it for this call's STT mode is safe.
    vad.update_options(min_silence_duration=vad_silence)

    # IMPORTANT NOTE: preemptive generation on a partial transcript could resolve
    # the recording decision before the caller finishes, then the final stream
    # would forward the already-answered utterance to the chat engine.
    preemptive = (
        bool(agent_settings.get("preemptiveGeneration"))
        and not session.consent_pending()
    )
    tts_provider = LiteLLMTTSProvider()
    session.tts_warm_up_task = asyncio.create_task(tts_provider.warm(tts_request, user))
    bridge.start_warm_up()
    stream_tts = (
        tts_provider.stream_synthesize
        if supports_streaming(tts_request.provider, tts_request.model)
        else None
    )
    session.agent_session = AgentSession(
        vad=vad,
        stt=pipeline_stt,
        llm=engine_llm,
        tts=LiteLLMTTS(
            request=tts_request,
            user=user,
            synthesize_speech=tts_provider.synthesize,
            stream_synthesize=stream_tts,
            events=session.events,
        ),
        turn_handling={
            "turn_detection": "vad",
            "endpointing": {"min_delay": min_delay, "max_delay": 3.0},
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
        session.opening_pending = opening_expected(session)
        room_options = await _room_options(session)
        if not await _start_agent_session(
            session,
            session.agent_session.start(
                agent=CallControlAgent(
                    instructions="",
                    on_turn_completed=session._complete_caller_turn,
                ),
                room=session.ctx.room,
                room_options=room_options,
                record=False,
            ),
        ):
            return
        session.timing.agent_started_at = time.perf_counter()
        _publish_connection_timing(session, "pipeline")
        if session.call_controller is not None:
            session.call_controller.start()
        waived_recording = session.waived_recording()
        if session.consent is not None and not session.consent.requires_disclosure:
            if not waived_recording:
                await session.apply_consent_resolution()
        if session.consent_gate is not None and session.consent_gate.awaiting:
            session.agent_session.say(
                session.consent_gate.disclosure,
                add_to_chat_ctx=False,
            )
            session.start_consent_timeout()
        else:
            spoke = False
            if waived_recording:
                session.record_after_notice(
                    session.agent_session.say(
                        recording_announcement(agent_settings),
                        add_to_chat_ctx=False,
                    )
                )
                spoke = True
            introduction = introduction_for(agent_settings)
            if introduction:
                # IMPORTANT NOTE: `say(add_to_chat_ctx=False)` never emits
                # `conversation_item_added`, so recording capture waits for the
                # speaking state to end instead of the assistant-item listener.
                session.pending_assistant_text = introduction
                session.persist_introduction()
                session.agent_session.say(introduction, add_to_chat_ctx=False)
                spoke = True
            if not spoke:
                session.opening_pending = False
                session.events.resume_listening()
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
    session._wire_realtime_items()
    session.agent_session.on("metrics_collected", session.on_metrics_collected)

    session.realtime_usage = RealtimeUsageRecorder(session.claims, agent_settings)
    session.realtime_transcript = VoiceRealtimeTranscriptWriter(
        session.claims, agent_settings
    )
    session.realtime_transcript.start()

    knowledge_prefetcher = KnowledgePrefetcher(session.claims, agent_settings)
    session.knowledge_prefetcher = knowledge_prefetcher
    handover = (
        ManagerHandover(session.claims, agent_settings)
        if agent_settings.get("managerChain")
        else None
    )
    session.handover = handover
    delegate_candidates = handover.candidates() if handover is not None else []

    tool_bridge = RealtimeToolBridge(
        session.claims,
        agent_settings,
        session.events,
        on_tool_call=session.realtime_transcript.add_tool_call,
        blocked=session.consent_turn_blocked,
        knowledge=knowledge_prefetcher,
        on_delegate=session.delegate if delegate_candidates else None,
        delegate_candidates=delegate_candidates,
    )
    # IMPORTANT NOTE: these three reads are independent network/database calls on
    # the caller's first-turn path; running them in sequence adds their latency.
    chat_ctx, tools, skill_prompt = await asyncio.gather(
        _realtime_chat_context(session),
        tool_bridge.build(),
        load_realtime_skill_prompt(session.claims, agent_settings),
    )
    instructions = voice_system_prompt(agent_settings) or ""
    pronunciation_prompt = pronunciation_instruction(
        agent_settings.get("pronunciations") or []
    )
    if pronunciation_prompt:
        instructions = f"{instructions}\n\n{pronunciation_prompt}".strip()
    if skill_prompt:
        instructions = f"{instructions}\n\n{skill_prompt}".strip()
    if tool_bridge.has_knowledge_search:
        instructions = (
            f"{instructions}\n\n{KNOWLEDGE_SYSTEM_INSTRUCTION}".strip()
        )
    if session.escalation is not None and session.escalation.settings.active:
        if getattr(session.escalation, "is_idle", True):
            tools = [*tools, realtime_transfer_tool(session.escalation)]

    try:
        session.opening_pending = opening_expected(session)
        room_options = await _room_options(session)
        if not await _start_agent_session(
            session,
            session.agent_session.start(
                agent=CallControlAgent(
                    instructions=instructions,
                    chat_ctx=chat_ctx,
                    tools=tools,
                    on_turn_completed=session._complete_caller_turn,
                ),
                room=session.ctx.room,
                room_options=room_options,
                record=False,
            ),
        ):
            return
        session.timing.agent_started_at = time.perf_counter()
        _publish_connection_timing(session, "realtime")
        if session.call_controller is not None:
            session.call_controller.start()
        waived_recording = session.waived_recording()
        if session.consent is not None and not session.consent.requires_disclosure:
            if not waived_recording:
                await session.apply_consent_resolution()
        consent_opening = (
            session.consent_gate is not None and session.consent_gate.awaiting
        )
        introduction = introduction_for(agent_settings)
        has_pronunciations = bool(pronunciation_prompt)
        if consent_opening:
            opening = session.consent_gate.disclosure
            session._suppress_realtime_scripted_text(opening)
            session.consent_speaking = True
            session.start_consent_timeout()
            handle = session.agent_session.generate_reply(
                instructions=introduction_instruction(
                    opening,
                    has_pronunciations=has_pronunciations,
                )
            )
            if handle is not None:
                handle.add_done_callback(session.consent_speech_done)
        elif waived_recording:
            notice = recording_announcement(agent_settings)
            session._suppress_realtime_scripted_text(notice)
            notice_handle = session.agent_session.generate_reply(
                instructions=introduction_instruction(
                    notice,
                    has_pronunciations=has_pronunciations,
                )
            )

            def speak_introduction() -> None:
                if not introduction:
                    return
                session.persist_introduction()
                session.agent_session.generate_reply(
                    instructions=introduction_instruction(
                        introduction,
                        has_pronunciations=has_pronunciations,
                    )
                )

            session.record_after_notice(notice_handle, then=speak_introduction)
        elif introduction:
            session.persist_introduction()
            session.agent_session.generate_reply(
                instructions=introduction_instruction(
                    introduction,
                    has_pronunciations=has_pronunciations,
                )
            )
        else:
            session.opening_pending = False
            session.events.resume_listening()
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
            # IMPORTANT NOTE: a mid-call manager switch replaces the active
            # recorder, so read the current one on every flush.
            for recorder in (
                session.realtime_usage,
                session.stt_usage,
                getattr(session, "human_leg_stt_usage", None),
            ):
                if recorder is not None:
                    await recorder.flush()
            await session.lifecycle.touch()


async def _close_logged(session: VoiceSession, name: str, close: Awaitable[object]) -> None:
    try:
        await close
    except TimeoutError:
        logger.error(
            "[voice-agent] %s close timed out conversation=%s",
            name,
            session.claims.conversation_id,
        )
    except Exception:
        logger.exception(
            "[voice-agent] %s close failed conversation=%s",
            name,
            session.claims.conversation_id,
        )


async def _record_call_end(session: VoiceSession) -> None:
    await session.lifecycle.record_end(reason=session.close_reason or "job_shutdown")
    analysis = getattr(session, "analysis", None)
    if analysis is not None:
        await analysis.mark_pending()


async def _analyze_call(session: VoiceSession) -> None:
    if not session.is_transcript_written:
        await session.analysis.fail()
        return
    if session.transcript_redaction_close is not None:
        await asyncio.gather(session.transcript_redaction_close, return_exceptions=True)
    await session.analysis.run()


async def _publish_session_closed(
    session: VoiceSession, *, wait_for_turns: bool = True
) -> None:
    try:
        session.events.close(
            session.close_reason or "job_shutdown",
            error=session.close_failed,
            code=session.close_code,
        )
    except Exception:
        logger.exception(
            "[voice-agent] session close event failed conversation=%s",
            session.claims.conversation_id,
        )
    aclose = getattr(session.events, "aclose", None)
    if not callable(aclose):
        return
    try:
        if not wait_for_turns and isinstance(session.events, VoiceSessionEvents):
            await aclose(wait_for_turns=False)
        else:
            await aclose()
    except Exception:
        logger.exception(
            "[voice-agent] session close publish failed conversation=%s",
            session.claims.conversation_id,
        )


async def _write_recording_status_safe(
    session: VoiceSession,
    status: str,
    *,
    reason: str | None = None,
    started_at: datetime | None = None,
) -> None:
    try:
        await asyncio.to_thread(
            write_recording_status,
            session.claims,
            status,
            reason=reason,
            started_at=started_at,
        )
    except Exception:
        logger.exception(
            "[voice-agent] recording status write failed conversation=%s",
            session.claims.conversation_id,
        )


async def _delete_room_once(
    session: VoiceSession, *, timeout: float | None = None
) -> None:
    if getattr(session, "room_deleted", False):
        return
    try:
        deletion = session.ctx.delete_room()
        if timeout is not None:
            await asyncio.wait_for(deletion, timeout=timeout)
        else:
            await deletion
        session.room_deleted = True
    except TimeoutError:
        logger.error(
            "[voice-agent] room deletion timed out conversation=%s",
            session.claims.conversation_id,
        )
    except Exception:
        logger.exception(
            "[voice-agent] room deletion failed conversation=%s",
            session.claims.conversation_id,
        )


async def _finish(session: VoiceSession) -> None:
    session.human_leg_closed = True
    controller = getattr(session, "call_controller", None)
    if controller is not None:
        controller.cancel()
    # IMPORTANT NOTE: the caller's one-second end requirement cannot wait behind
    # the terminal status write, recording, redaction, or usage flushes, so its
    # close event and room deletion run first while the rest continued
    # best-effort.
    fast_close = (session.close_reason or "") == "user_initiated"
    if fast_close:
        await _publish_session_closed(session, wait_for_turns=False)
        await _delete_room_once(
            session, timeout=min(DELETE_ROOM_TIMEOUT_SECONDS, 1.0)
        )
    # IMPORTANT NOTE: persist the terminal status before the slow closes, so a
    # hung provider or room close still frees the per-user session cap.
    try:
        await session.lifecycle.finish(failed=session.failed or session.close_failed)
    except Exception:
        logger.exception(
            "[voice-agent] terminal status write failed conversation=%s",
            session.claims.conversation_id,
        )
    end_record = asyncio.create_task(_record_call_end(session))
    escalation = getattr(session, "escalation", None)
    if escalation is not None:
        try:
            await asyncio.wait_for(escalation.aclose(), timeout=5.0)
        except TimeoutError:
            logger.warning(
                "[voice-agent] escalation teardown timed out conversation=%s",
                session.claims.conversation_id,
            )
        except Exception:
            logger.exception(
                "[voice-agent] escalation teardown failed conversation=%s",
                session.claims.conversation_id,
            )
        try:
            if chat_service.tool_registry.exists(TRANSFER_TOOL_NAME):
                chat_service.tool_registry.remove(TRANSFER_TOOL_NAME)
        except Exception:
            logger.exception("[voice-agent] transfer tool cleanup failed")
    introduction_task = getattr(session, "introduction_task", None)
    if introduction_task is not None:
        await asyncio.gather(introduction_task, return_exceptions=True)
    consent_turn = getattr(session, "consent_turn", None)
    if consent_turn is not None and not consent_turn.done():
        # IMPORTANT NOTE: a consent turn still classifying would speak into a closed
        # session and could persist a decision after teardown already expired it.
        consent_turn.cancel()
        await asyncio.gather(consent_turn, return_exceptions=True)
    consent_interim = getattr(session, "consent_interim_task", None)
    if consent_interim is not None and not consent_interim.done():
        # IMPORTANT NOTE: the interim path can create consent side effects after
        # the task above.
        consent_interim.cancel()
        await asyncio.gather(consent_interim, return_exceptions=True)
    end_call_task = getattr(session, "end_call_task", None)
    if end_call_task is not None:
        end_call_task.cancel()
    tts_warm_up = getattr(session, "tts_warm_up_task", None)
    if tts_warm_up is not None and not tts_warm_up.done():
        tts_warm_up.cancel()
        await asyncio.gather(tts_warm_up, return_exceptions=True)
    handover_task = getattr(session, "handover_task", None)
    if handover_task is not None and not handover_task.done():
        # IMPORTANT NOTE: a switch mid-update owns the agent session and closes the
        # old engine resources, so it has to finish before teardown closes them too.
        handover_task.cancel()
        await asyncio.gather(handover_task, return_exceptions=True)
    handover_interim = getattr(session, "handover_interim_task", None)
    if handover_interim is not None and not handover_interim.done():
        # IMPORTANT NOTE: a decline still in its quiet window would resume the
        # session state after the close already published a terminal event.
        handover_interim.cancel()
        await asyncio.gather(handover_interim, return_exceptions=True)
    human_handoff = getattr(session, "human_handoff_task", None)
    if human_handoff is not None and not human_handoff.done():
        human_handoff.cancel()
        await asyncio.gather(human_handoff, return_exceptions=True)
    human_left = getattr(session, "human_left_task", None)
    if human_left is not None and not human_left.done():
        await asyncio.gather(human_left, return_exceptions=True)
    stop_human_leg = getattr(session, "stop_human_leg_transcript", None)
    if callable(stop_human_leg):
        try:
            await stop_human_leg(flush_writer=False)
        except Exception:
            logger.exception(
                "[voice-agent] human leg transcriber close failed conversation=%s",
                session.claims.conversation_id,
            )
    consent_timeout = getattr(session, "consent_timeout", None)
    if consent_timeout is not None and not consent_timeout.done():
        consent_timeout.cancel()
        await asyncio.gather(consent_timeout, return_exceptions=True)
    consent = getattr(session, "consent", None)
    if consent is not None:
        try:
            expired = await asyncio.wait_for(consent.expire_pending(), timeout=5.0)
            if expired:
                session.publish_consent_state()
        except Exception:
            logger.exception(
                "[voice-agent] consent close failed conversation=%s",
                session.claims.conversation_id,
            )
    consent_resolution = getattr(session, "consent_resolution_task", None)
    if consent_resolution is not None:
        if not consent_resolution.done():
            try:
                await asyncio.wait_for(
                    asyncio.shield(consent_resolution),
                    timeout=CONSENT_RESOLUTION_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                logger.warning(
                    "[voice-agent] consent side effects still running conversation=%s",
                    session.claims.conversation_id,
                )
                consent_resolution.cancel()
            except Exception:
                logger.exception(
                    "[voice-agent] consent side effects failed conversation=%s",
                    session.claims.conversation_id,
                )
        await asyncio.gather(consent_resolution, return_exceptions=True)
    # IMPORTANT NOTE: the provider session bills until it closes, so it closes and
    # its usage posts before the slow recording upload and redaction work.
    if session.agent_session is not None:
        await _close_logged(
            session,
            "agent session",
            asyncio.wait_for(
                session.agent_session.aclose(),
                timeout=AGENT_SESSION_CLOSE_TIMEOUT_SECONDS,
            ),
        )
    noise_cancellation = getattr(session, "noise_cancellation", None)
    if noise_cancellation is not None:
        try:
            noise_cancellation.release()
        except Exception:
            logger.exception("[voice-agent] noise cancellation release failed")
    if session.pipeline_bridge is not None:
        await _close_logged(
            session,
            "pipeline bridge",
            asyncio.wait_for(
                session.pipeline_bridge.aclose(),
                timeout=AGENT_SESSION_CLOSE_TIMEOUT_SECONDS,
            ),
        )
    elif session.knowledge_prefetcher is not None:
        await _close_logged(
            session,
            "knowledge prefetcher",
            asyncio.wait_for(
                session.knowledge_prefetcher.aclose(),
                timeout=AGENT_SESSION_CLOSE_TIMEOUT_SECONDS,
            ),
        )
    if session.realtime_usage is not None:
        try:
            await session.realtime_usage.flush()
        except Exception:
            logger.exception(
                "[voice-agent] realtime usage flush failed conversation=%s",
                session.claims.conversation_id,
            )
    await asyncio.gather(end_record, return_exceptions=True)
    try:
        await session.lifecycle.record_end(usage=session.realtime_tokens.as_usage())
    except Exception:
        logger.exception(
            "[voice-agent] call end usage persistence failed conversation=%s",
            session.claims.conversation_id,
        )
    if session.stt_usage is not None:
        try:
            await session.stt_usage.flush()
        except Exception:
            logger.exception(
                "[voice-agent] stt usage flush failed conversation=%s",
                session.claims.conversation_id,
            )
    human_leg_usage = getattr(session, "human_leg_stt_usage", None)
    if human_leg_usage is not None:
        try:
            await human_leg_usage.flush()
        except Exception:
            logger.exception(
                "[voice-agent] human leg stt usage flush failed conversation=%s",
                session.claims.conversation_id,
            )
    try:
        await drain_usage_posts(STT_USAGE_DRAIN_TIMEOUT_SECONDS)
    except Exception:
        logger.exception("[voice-agent] usage drain failed")
    recording_stop_error: str | None = None
    if session.recording is not None:
        try:
            await asyncio.wait_for(
                session.recording.stop(), timeout=RECORDING_STOP_TIMEOUT_SECONDS
            )
        except TimeoutError:
            logger.error(
                "[voice-agent] call recording stop timed out conversation=%s",
                session.claims.conversation_id,
            )
            recording_stop_error = "recording_stop_timeout"
        except Exception:
            logger.exception(
                "[voice-agent] call recording stop failed conversation=%s",
                session.claims.conversation_id,
            )
            recording_stop_error = "recording_stop_error"
    if getattr(session, "recording_withdrawn", False):
        withdrawal = getattr(session, "withdrawal_task", None)
        if withdrawal is not None and not withdrawal.done():
            try:
                await asyncio.wait_for(asyncio.shield(withdrawal), timeout=10.0)
            except TimeoutError:
                logger.warning(
                    "[voice-agent] withdrawal cleanup still running conversation=%s",
                    session.claims.conversation_id,
                )
            except Exception:
                logger.exception(
                    "[voice-agent] withdrawal cleanup failed conversation=%s",
                    session.claims.conversation_id,
                )
        # IMPORTANT NOTE: the withdrawal deleted the partial audio; finalizing it
        # would rebuild the file the caller asked to remove.
        session.recording = None
        session.recording_uncertain = False
    recording_status_task = getattr(session, "recording_status_task", None)
    if recording_status_task is not None:
        # IMPORTANT NOTE: the finalize write must land after the start write, or a
        # late "processing" would overwrite a terminal status and block the file.
        await asyncio.gather(recording_status_task, return_exceptions=True)
    if session.realtime_transcript is not None:
        # IMPORTANT NOTE: the transcript redaction flush must start only after
        # the writer has drained and closed its queue.
        await _close_logged(
            session, "realtime transcript", session.realtime_transcript.aclose()
        )
    handoff_writer = getattr(session, "handoff_transcript_writer", None)
    if handoff_writer is not None:
        await _close_logged(
            session, "handoff transcript", handoff_writer.aclose()
        )
    redaction_batcher = getattr(session, "redaction_batcher", None)
    transcript_redaction_close = (
        asyncio.create_task(
            _flush_transcript_redaction(
                redaction_batcher, session.claims.conversation_id
            )
        )
        if redaction_batcher is not None
        else None
    )
    session.transcript_redaction_close = transcript_redaction_close
    session.is_transcript_written = True
    recording_segments: list[RecordingSegment] = []
    recording_batcher = getattr(session, "recording_redaction_batcher", None)
    if recording_batcher is not None:
        try:
            recording_segments = await asyncio.wait_for(
                recording_batcher.aclose(flush=True),
                timeout=settings.VOICE_PII_FLUSH_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            logger.warning(
                "[voice-agent] recording AI redaction flush timed out conversation=%s",
                session.claims.conversation_id,
            )
            try:
                recording_segments = await recording_batcher.aclose(flush=False)
            except Exception:
                logger.exception(
                    "[voice-agent] recording AI redaction close failed conversation=%s",
                    session.claims.conversation_id,
                )
        except Exception:
            logger.exception(
                "[voice-agent] recording AI redaction flush failed conversation=%s",
                session.claims.conversation_id,
            )
            try:
                recording_segments = await recording_batcher.aclose(flush=False)
            except Exception:
                logger.exception(
                    "[voice-agent] recording AI redaction close failed conversation=%s",
                    session.claims.conversation_id,
                )
    recording_started_at = getattr(session.recording, "started_at", None)
    had_recording = session.recording is not None or session.recording_uncertain
    upload_failed = False
    if not getattr(session, "recording_withdrawn", False) and (
        session.recording is not None or recording_stop_error is not None
    ):
        uploaded = False
        upload_reason = recording_stop_error or "upload_failed"
        if recording_stop_error is None:
            path = session.recording.path
            if not recording_file_ready(path):
                upload_reason = "recording_missing"
            else:
                try:
                    uploaded = await asyncio.wait_for(
                        upload_raw_recording(session.claims, path),
                        timeout=RECORDING_UPLOAD_TIMEOUT_SECONDS,
                    )
                except TimeoutError:
                    logger.error(
                        "[voice-agent] call recording upload timed out conversation=%s",
                        session.claims.conversation_id,
                    )
                except Exception:
                    logger.exception(
                        "[voice-agent] call recording upload failed conversation=%s",
                        session.claims.conversation_id,
                    )
                if not uploaded:
                    upload_reason = "upload_failed"
        if not uploaded:
            upload_failed = True
            await _write_recording_status_safe(
                session,
                STATUS_FAILED,
                reason=upload_reason,
                started_at=recording_started_at,
            )
            session.recording = None
    if had_recording:
        if (
            not upload_failed
            and session.recording_uncertain
            and session.redaction_policy.recording_required
        ):
            await _write_recording_status_safe(
                session,
                STATUS_FAILED,
                reason="recording_uncertain",
                started_at=recording_started_at,
            )
        elif not upload_failed:
            try:
                await asyncio.wait_for(
                    finalize_recording(
                        session.claims,
                        session.agent_settings,
                        recording_segments,
                        had_recording=session.recording is not None,
                        started_at=recording_started_at,
                        local_path=session.recording.path
                        if session.recording is not None
                        else None,
                    ),
                    timeout=RECORDING_FINALIZE_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                logger.error(
                    "[voice-agent] call recording redaction timed out conversation=%s",
                    session.claims.conversation_id,
                )
                await _write_recording_status_safe(
                    session,
                    STATUS_FAILED,
                    reason="redaction_timeout",
                    started_at=recording_started_at,
                )
            except Exception:
                logger.exception(
                    "[voice-agent] call recording redaction failed conversation=%s",
                    session.claims.conversation_id,
                )
                await _write_recording_status_safe(
                    session,
                    STATUS_FAILED,
                    reason="redaction_error",
                    started_at=recording_started_at,
                )
    elif not getattr(session, "recording_withdrawn", False) and not upload_failed:
        await _write_recording_status_safe(
            session,
            STATUS_NOT_REQUIRED,
            reason="not_recorded",
        )
    try:
        if transcript_redaction_close is not None:
            # IMPORTANT NOTE: LiveKit may cancel this wait; the redaction must still finish,
            # because the analysis reads only redacted rows.
            await asyncio.shield(transcript_redaction_close)
    except Exception:
        logger.exception(
            "[voice-agent] transcript redaction close failed conversation=%s",
            session.claims.conversation_id,
        )
    finally:
        # IMPORTANT NOTE: webhook delivery is best-effort and must survive a failed
        # or timed-out redaction flush, while still running before room teardown.
        await _notify_transcript_webhook_ready(session)
    if fast_close:
        await _drain_turn_timing(session)
    else:
        await _publish_session_closed(session)
    await _delete_room_once(session)
    logger.info(
        "[voice-agent] ended conversation=%s",
        session.claims.conversation_id,
    )


async def _drain_turn_timing(session: VoiceSession) -> None:
    drain = getattr(session.events, "drain_turn_tasks", None)
    if not callable(drain):
        return
    try:
        await asyncio.wait_for(drain(), timeout=TURN_TIMING_DRAIN_TIMEOUT_SECONDS)
    except TimeoutError:
        logger.warning(
            "[voice-agent] turn timing drain timed out conversation=%s",
            session.claims.conversation_id,
        )
    except Exception:
        logger.exception(
            "[voice-agent] turn timing drain failed conversation=%s",
            session.claims.conversation_id,
        )


async def _notify_transcript_webhook_ready(session: VoiceSession) -> None:
    if getattr(session, "transcript_webhook_notified", False):
        return
    # IMPORTANT NOTE: mark the attempt before awaiting so a cancellation during
    # the trigger cannot replay it from the outer teardown finally.
    session.transcript_webhook_notified = True
    try:
        await asyncio.wait_for(
            notify_transcript_webhook_ready(session.claims),
            timeout=5.0,
        )
    except Exception as error:
        logger.warning(
            "[voice-agent] transcript webhook trigger skipped conversation=%s error=%s",
            session.claims.conversation_id,
            type(error).__name__,
        )


async def _flush_transcript_redaction(
    batcher: VoiceRedactionBatcher,
    conversation_id: str,
) -> None:
    """Flush the transcript batcher, marking pending rows failed when that is impossible."""

    try:
        await asyncio.wait_for(
            batcher.aclose(flush=True),
            timeout=settings.VOICE_PII_FLUSH_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        logger.warning(
            "[voice-agent] transcript redaction flush timed out conversation=%s",
            conversation_id,
        )
        await batcher.aclose(flush=False)
        await batcher.mark_failed()
    except Exception:
        logger.exception(
            "[voice-agent] transcript redaction flush failed conversation=%s",
            conversation_id,
        )
        await batcher.aclose(flush=False)
        await batcher.mark_failed()
