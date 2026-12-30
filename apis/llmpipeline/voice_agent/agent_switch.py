"""Switch one live voice call to a manager agent's engine and answer surface.

The handover chain and identity merge live in :mod:`handover`; this module owns
only the live switch. Every row keeps the caller in the same room, conversation,
and recording session:

* pipeline to pipeline updates the bridge, STT/TTS, and endpointing in place;
* realtime to realtime with the same model and voice updates instructions and
  tools in place;
* every other row builds a new LiveKit agent and waits for the activity handoff
  before the caller starts the destination's activation greeting.

The caller schedules a cross-engine switch after the current turn ends:
``AgentSession.update_agent`` drains the running activity, so calling it from
inside a tool or model stream would deadlock.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import uuid4

from livekit.agents import Agent, AgentSession, llm
from livekit.agents.llm import AgentHandoff
from livekit.agents.utils import is_given

from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.litellm.tts.litellm_tts_provider import (
    LiteLLMTTSProvider,
    supports_streaming,
)

from .call_control import CallControlAgent
from .chat_bridge import (
    KnowledgePrefetcher,
    VoiceChatBridge,
    load_realtime_skill_prompt,
    pronunciation_instruction,
)
from .escalation.tool import realtime_transfer_tool
from .events import VoiceSessionEvents
from .handover import MAX_MANAGER_DEPTH, manager_instructions
from .handover import DelegateHandler
from .metadata import VoiceJobClaims
from .realtime_adapters import build_realtime_model
from .stt_adapter import build_stt, build_stt_request, uses_streaming_stt
from .tool_bridge import KNOWLEDGE_SYSTEM_INSTRUCTION, RealtimeToolBridge
from .tts_adapter import LiteLLMTTS, build_tts_request
from .usage import RealtimeUsageRecorder, StreamingSTTUsageRecorder

ENGINE_PIPELINE = "pipeline"
ENGINE_REALTIME = "realtime"
EngineName = Literal["pipeline", "realtime"]
HANDOFF_TIMEOUT_SECONDS = 15.0
TURN_END_TIMEOUT_SECONDS = 10.0
MAX_ENDPOINTING_DELAY_SECONDS = 3.0

# IMPORTANT NOTE: a turn ends after the VAD silence, then the endpointing delay
# counted from the backdated speech end, so the longer of the two decides.
# Phone audio has pauses between words of up to ~0.4 s, so the silence window
# must clear them or a streaming final splits one sentence into several turns.
TURN_END_WAIT_DEFAULTS = {"STREAMING": (0.55, 0.55), "BATCH": (0.4, 0.4)}


def engine_mode(agent_settings: dict) -> EngineName:
    """Return the engine a resolved agent settings block runs on."""

    mode = str(agent_settings.get("engineMode") or ENGINE_PIPELINE).strip().lower()
    return ENGINE_REALTIME if mode == ENGINE_REALTIME else ENGINE_PIPELINE


def _env_seconds(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        logger.warning(
            "[voice-agent] ignoring invalid %s=%r; using %g", name, raw, default
        )
        return default


def turn_end_waits(streaming: bool) -> tuple[float, float]:
    """Return the VAD silence and minimum endpointing delay for an STT mode."""

    mode = "STREAMING" if streaming else "BATCH"
    vad_silence, min_delay = TURN_END_WAIT_DEFAULTS[mode]
    return (
        _env_seconds(f"VOICE_VAD_MIN_SILENCE_SECONDS_{mode}", vad_silence),
        _env_seconds(f"VOICE_ENDPOINTING_MIN_DELAY_SECONDS_{mode}", min_delay),
    )


@dataclass(slots=True)
class PipelineRuntime:
    """The pipeline pieces a manager switch installs."""

    engine: Any
    bridge: VoiceChatBridge
    stt: Any
    tts: Any
    vad: Any
    stt_usage: StreamingSTTUsageRecorder | None = None
    tts_warm_up: asyncio.Task[None] | None = None
    vad_silence: float = TURN_END_WAIT_DEFAULTS["BATCH"][0]
    min_endpointing_delay: float = TURN_END_WAIT_DEFAULTS["BATCH"][1]
    llm_model: str = ""
    llm_provider: str = ""


@dataclass(slots=True)
class RealtimeRuntime:
    """The realtime pieces a manager switch installs."""

    model: llm.RealtimeModel
    instructions: str
    tools: list[llm.Tool] = field(default_factory=list)
    knowledge: KnowledgePrefetcher | None = None
    transcript: Any | None = None
    usage: RealtimeUsageRecorder | None = None


@dataclass(slots=True)
class SwitchResult:
    """What the switch did, so the caller can answer or defer the reply."""

    engine: EngineName
    in_place: bool
    answered_in_place: bool


def realtime_in_place(current: dict, target: dict) -> bool:
    """Whether a realtime handover can reuse the running model connection."""

    return realtime_model_key(current) == realtime_model_key(target)


def realtime_model_key(settings: dict) -> tuple[str, Any, Any, Any, Any, Any]:
    """The engine, provider, model, credential, and voice that force a new agent."""

    realtime = settings.get("realtime") or {}
    voice = settings.get("ttsVoice") or {}
    return (
        str(settings.get("engineMode") or ENGINE_PIPELINE).strip().lower(),
        realtime.get("provider"),
        realtime.get("model"),
        realtime.get("credentialName"),
        voice.get("voice"),
        voice.get("speed"),
    )


def build_pipeline_runtime(
    *,
    engine: Any,
    bridge: VoiceChatBridge,
    claims: VoiceJobClaims,
    agent_settings: dict,
    events: VoiceSessionEvents,
    user: User,
    vad: Any,
    warm_tts: bool = True,
) -> PipelineRuntime:
    """Build the manager's bridge, STT, TTS, and turn-end timing."""

    stt_request = build_stt_request(claims, agent_settings)
    stt = build_stt(request=stt_request, user=user, vad=vad, events=events)
    streaming = uses_streaming_stt(stt_request)
    usage = StreamingSTTUsageRecorder(claims, stt_request) if streaming else None
    vad_silence, min_delay = turn_end_waits(streaming)

    tts_request = build_tts_request(claims, agent_settings)
    tts_provider = LiteLLMTTSProvider()
    warm_up = None
    if warm_tts:
        warm_up = asyncio.get_running_loop().create_task(
            tts_provider.warm(tts_request, user)
        )
    tts = LiteLLMTTS(
        request=tts_request,
        user=user,
        synthesize_speech=tts_provider.synthesize,
        stream_synthesize=(
            tts_provider.stream_synthesize
            if supports_streaming(tts_request.provider, tts_request.model)
            else None
        ),
        events=events,
    )
    llm_settings = agent_settings.get("llm") or {}
    return PipelineRuntime(
        engine=engine,
        bridge=bridge,
        stt=stt,
        tts=tts,
        vad=vad,
        stt_usage=usage,
        tts_warm_up=warm_up,
        vad_silence=vad_silence,
        min_endpointing_delay=min_delay,
        llm_model=str(llm_settings.get("model") or ""),
        llm_provider=str(llm_settings.get("provider") or ""),
    )


async def build_realtime_runtime(
    *,
    claims: VoiceJobClaims,
    agent_settings: dict,
    events: VoiceSessionEvents,
    user: User,
    context: str,
    on_delegate: DelegateHandler | None,
    delegate_candidates: list[dict[str, Any]] | None = None,
    on_tool_call: Callable[[dict], None] | None = None,
    blocked: Callable[[], bool] | None = None,
    transcript: Any | None = None,
    usage: RealtimeUsageRecorder | None = None,
    escalation: Any | None = None,
) -> RealtimeRuntime:
    """Build the manager's realtime model, tools, and instructions."""

    knowledge = KnowledgePrefetcher(claims, agent_settings)
    tool_bridge = RealtimeToolBridge(
        claims,
        agent_settings,
        events,
        on_tool_call=on_tool_call,
        blocked=blocked,
        knowledge=knowledge,
        on_delegate=(
            on_delegate if on_delegate is not None and delegate_candidates else None
        ),
        delegate_candidates=delegate_candidates,
    )
    try:
        tools = await tool_bridge.build()
        if escalation is not None and getattr(
            getattr(escalation, "settings", None), "active", False
        ):
            # IMPORTANT NOTE: the transfer tool is voice-only state, so a switch
            # while a human leg is ringing keeps it off until the next idle turn.
            if getattr(escalation, "is_idle", True):
                tools = [*tools, realtime_transfer_tool(escalation)]
        instructions = manager_instructions(agent_settings, context)
        pronunciation_prompt = pronunciation_instruction(
            agent_settings.get("pronunciations") or []
        )
        if pronunciation_prompt:
            instructions = f"{instructions}\n\n{pronunciation_prompt}".strip()
        skill_prompt = await load_realtime_skill_prompt(claims, agent_settings)
        if skill_prompt:
            instructions = f"{instructions}\n\n{skill_prompt}".strip()
        if tool_bridge.has_knowledge_search:
            instructions = f"{instructions}\n\n{KNOWLEDGE_SYSTEM_INSTRUCTION}".strip()
        model = await asyncio.to_thread(build_realtime_model, agent_settings, user)
    except Exception:
        await knowledge.aclose()
        raise

    return RealtimeRuntime(
        model=model,
        instructions=instructions,
        tools=tools,
        knowledge=knowledge,
        transcript=transcript,
        usage=usage,
    )


async def close_pipeline_runtime(runtime: PipelineRuntime) -> None:
    """Release a pipeline runtime that never became current."""

    await _close_quietly("manager bridge", runtime.bridge.aclose())
    await _close_quietly("manager stt", runtime.stt.aclose())
    await _close_quietly("manager tts", runtime.tts.aclose())
    if runtime.stt_usage is not None:
        await runtime.stt_usage.flush()
    if runtime.tts_warm_up is not None and not runtime.tts_warm_up.done():
        runtime.tts_warm_up.cancel()
        await asyncio.gather(runtime.tts_warm_up, return_exceptions=True)


async def close_realtime_runtime(runtime: RealtimeRuntime) -> None:
    """Release a realtime runtime that never became current."""

    if runtime.transcript is not None:
        await runtime.transcript.aclose()
    if runtime.usage is not None:
        await runtime.usage.flush()
    if runtime.knowledge is not None:
        await runtime.knowledge.aclose()
    await _close_quietly("manager realtime model", runtime.model.aclose())


async def switch_agent(
    *,
    session: AgentSession,
    current_engine: EngineName,
    target_engine: EngineName,
    pipeline: PipelineRuntime | None = None,
    realtime: RealtimeRuntime | None = None,
    in_place: bool = False,
    commit: Callable[[], Awaitable[None] | None] | None = None,
    cleanup: Callable[[], Awaitable[None] | None] | None = None,
    timeout: float = HANDOFF_TIMEOUT_SECONDS,
) -> SwitchResult:
    """Install a manager's runtime on the session and commit its identity.

    ``commit`` runs only after the manager's runtime is live, so an emitted
    ``handover.completed`` always names the agent that owns the call. A failure
    before the manager is live closes its runtime; once it is live the call keeps
    running on it, so a late failure never closes the models under the caller.
    """

    live = False
    try:
        if target_engine == ENGINE_REALTIME:
            if realtime is None:
                raise ValueError("A realtime manager needs a realtime runtime.")

            if current_engine == ENGINE_REALTIME and in_place:
                agent = session.current_agent
                await agent.update_instructions(realtime.instructions)
                await agent.update_tools(realtime.tools)
                live = True
                await _commit(commit)
                # IMPORTANT NOTE: the in-place switch reuses the running model, so
                # the manager's model object never opened a connection.
                await _close_quietly("manager realtime model", realtime.model.aclose())
                return SwitchResult(
                    engine=ENGINE_REALTIME,
                    in_place=True,
                    answered_in_place=True,
                )

            new_agent = _new_realtime_agent(session, realtime)
            session.update_agent(new_agent)
            live = True
            await wait_for_handoff(session, new_agent, timeout)
            await _commit(commit)
            return SwitchResult(
                engine=ENGINE_REALTIME,
                in_place=False,
                answered_in_place=False,
            )

        if pipeline is None:
            raise ValueError("A pipeline manager needs a pipeline runtime.")

        if current_engine == ENGINE_PIPELINE:
            previous_stt = resolved_stt(session)
            previous_tts = resolved_tts(session)
            session.current_agent.update_options(
                stt=pipeline.stt,
                tts=pipeline.tts,
            )
            _update_endpointing(session, pipeline)
            await pipeline.engine.set_bridge(
                pipeline.bridge,
                model=pipeline.llm_model,
                provider=pipeline.llm_provider,
            )
            live = True
            await _commit(commit)
            await _close_replaced("previous stt", previous_stt, pipeline.stt)
            await _close_replaced("previous tts", previous_tts, pipeline.tts)
            return SwitchResult(
                engine=ENGINE_PIPELINE,
                in_place=True,
                answered_in_place=False,
            )

        new_agent = _new_pipeline_agent(session, pipeline)
        session.update_agent(new_agent)
        live = True
        await wait_for_handoff(session, new_agent, timeout)
        _update_endpointing(session, pipeline)
        await _commit(commit)
        return SwitchResult(
            engine=ENGINE_PIPELINE,
            in_place=False,
            answered_in_place=False,
        )
    except Exception:
        if not live:
            await _cleanup(cleanup)
        raise


async def wait_for_turn_end(
    session: AgentSession,
    timeout: float = TURN_END_TIMEOUT_SECONDS,
) -> None:
    """Wait until no speech is active, including the tool or stream that asked."""

    wait = getattr(session, "wait_for_idle", None)
    if wait is None:
        await asyncio.sleep(0)
        return
    await asyncio.wait_for(wait(), timeout)


async def wait_for_handoff(
    session: AgentSession,
    agent: Agent,
    timeout: float = HANDOFF_TIMEOUT_SECONDS,
) -> None:
    """Wait until the session's activity is the new agent.

    LiveKit emits ``AgentHandoff`` on ``conversation_item_added`` and runs the
    activity swap in ``_update_activity_atask``. The task is the reliable
    signal; the event is the fallback when a session was built without it.
    """

    update_task = getattr(session, "_update_activity_atask", None)
    if update_task is not None:
        await asyncio.wait_for(asyncio.shield(update_task), timeout)
        return
    if not getattr(session, "_started", False):
        return

    loop = asyncio.get_running_loop()
    handoff_seen: asyncio.Future[None] = loop.create_future()

    def _on_item(event: Any) -> None:
        item = getattr(event, "item", None)
        if (
            isinstance(item, AgentHandoff)
            and getattr(item, "new_agent_id", None) == agent.id
            and not handoff_seen.done()
        ):
            handoff_seen.set_result(None)

    session.on("conversation_item_added", _on_item)
    try:
        await asyncio.wait_for(handoff_seen, timeout)
    except TimeoutError:
        logger.warning(
            "[voice-agent] agent handoff timed out agent=%s",
            agent.id,
        )
        raise
    finally:
        session.off("conversation_item_added", _on_item)


def _history_for(session: AgentSession) -> Any:
    """Return the active agent's conversation, the history the next agent inherits."""

    agent = getattr(session, "current_agent", None)
    chat_ctx = getattr(agent, "chat_ctx", None) if agent is not None else None
    return chat_ctx.copy() if chat_ctx is not None else None


def _new_realtime_agent(session: AgentSession, runtime: RealtimeRuntime) -> Agent:
    """Build a realtime agent that shadows any pipeline models on the session."""

    options: dict[str, Any] = {
        "id": f"realtime-{uuid4().hex[:12]}",
        "instructions": runtime.instructions,
        "tools": runtime.tools,
        "llm": runtime.model,
        "stt": None,
        "tts": None,
        "vad": None,
        "turn_handling": {"turn_detection": "realtime_llm"},
    }
    chat_ctx = _history_for(session)
    if chat_ctx is not None:
        options["chat_ctx"] = chat_ctx
    return CallControlAgent(
        controller=getattr(session, "call_controller", None),
        on_turn_completed=getattr(session, "on_caller_turn_completed", None),
        **options,
    )


def _new_pipeline_agent(session: AgentSession, runtime: PipelineRuntime) -> Agent:
    """Build a pipeline agent that owns STT, TTS, VAD, and turn detection."""

    options: dict[str, Any] = {
        "id": f"pipeline-{uuid4().hex[:12]}",
        "instructions": "",
        "llm": runtime.engine,
        "stt": runtime.stt,
        "tts": runtime.tts,
        "vad": runtime.vad,
        "turn_handling": {
            "turn_detection": "vad",
            "endpointing": {
                "min_delay": runtime.min_endpointing_delay,
                "max_delay": MAX_ENDPOINTING_DELAY_SECONDS,
            },
        },
    }
    chat_ctx = _history_for(session)
    if chat_ctx is not None:
        options["chat_ctx"] = chat_ctx
    return CallControlAgent(
        controller=getattr(session, "call_controller", None),
        on_turn_completed=getattr(session, "on_caller_turn_completed", None),
        **options,
    )


def start_pipeline_kickoff(engine: Any, instruction: str) -> None:
    """Mark the next pipeline turn as a synthetic turn with no caller row."""

    skip = getattr(engine, "skip_next_user_persist", None)
    if skip is not None:
        skip()
    setter = getattr(engine, "set_kickoff_instruction", None)
    if setter is not None:
        setter(instruction)


def clear_pipeline_kickoff(engine: Any) -> None:
    """Drop a synthetic pipeline turn that was never consumed."""

    clear = getattr(engine, "clear_kickoff", None)
    if clear is not None:
        clear()


def _update_endpointing(session: AgentSession, pipeline: PipelineRuntime) -> None:
    vad = pipeline.vad or getattr(session, "vad", None)
    if vad is not None and hasattr(vad, "update_options"):
        vad.update_options(min_silence_duration=pipeline.vad_silence)
    session.update_options(
        endpointing_opts={
            "min_delay": pipeline.min_endpointing_delay,
            "max_delay": MAX_ENDPOINTING_DELAY_SECONDS,
        }
    )


def resolved_stt(session: AgentSession) -> Any:
    """Return the STT currently used by the active agent."""

    agent = session.current_agent
    value = getattr(agent, "stt", None)
    if is_given(value):
        return value
    return getattr(session, "stt", None)


def resolved_tts(session: AgentSession) -> Any:
    """Return the TTS currently used by the active agent."""

    agent = session.current_agent
    value = getattr(agent, "tts", None)
    if is_given(value):
        return value
    return getattr(session, "tts", None)


async def _commit(commit: Callable[[], Awaitable[None] | None] | None) -> None:
    if commit is None:
        return
    result = commit()
    if asyncio.iscoroutine(result):
        await result


async def _cleanup(cleanup: Callable[[], Awaitable[None] | None] | None) -> None:
    if cleanup is None:
        return
    try:
        result = cleanup()
        if asyncio.iscoroutine(result):
            await result
    except Exception:
        logger.exception("[voice-agent] handover cleanup failed")


async def _close_replaced(name: str, model: Any, replacement: Any) -> None:
    if model is None or not is_given(model) or model is replacement:
        return
    close = getattr(model, "aclose", None)
    if close is not None:
        await _close_quietly(name, close())


async def _close_quietly(name: str, close: Awaitable[Any]) -> None:
    try:
        await close
    except Exception:
        logger.warning("[voice-agent] %s close failed", name)


__all__ = [
    "ENGINE_PIPELINE",
    "ENGINE_REALTIME",
    "HANDOFF_TIMEOUT_SECONDS",
    "MAX_ENDPOINTING_DELAY_SECONDS",
    "MAX_MANAGER_DEPTH",
    "PipelineRuntime",
    "RealtimeRuntime",
    "SwitchResult",
    "TURN_END_TIMEOUT_SECONDS",
    "build_pipeline_runtime",
    "build_realtime_runtime",
    "clear_pipeline_kickoff",
    "close_pipeline_runtime",
    "close_realtime_runtime",
    "engine_mode",
    "realtime_in_place",
    "realtime_model_key",
    "resolved_tts",
    "start_pipeline_kickoff",
    "switch_agent",
    "turn_end_waits",
    "wait_for_handoff",
    "wait_for_turn_end",
]
