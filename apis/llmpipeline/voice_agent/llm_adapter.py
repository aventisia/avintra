"""LiveKit ``llm.LLM`` adapter that delegates each turn to the chat bridge.

LiveKit sees a normal text stream, but the adapter forwards only the newest
caller utterance to the engine and ignores LiveKit's own chat history and
tools. The engine is the single owner of history and tool execution.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from uuid import uuid4

from livekit.agents import llm
from livekit.agents.types import (
    DEFAULT_API_CONNECT_OPTIONS,
    NOT_GIVEN,
    APIConnectOptions,
    NotGivenOr,
)

from app.core.logger import logger
from app.core.turn_trace import begin_turn_trace

from .chat_bridge import VOICE_FALLBACK_APOLOGY, VoiceChatBridge, VoiceTurnFrame
from .consent import ConsentGate
from .events import VoiceSessionEvents, error_code_for_source
from .handover import (
    HANDOVER_FALLBACK_APOLOGY,
    ManagerHandover,
    build_handover_context,
    load_call_history,
)


def latest_user_text(chat_ctx: llm.ChatContext) -> str:
    """Return only the newest caller utterance from LiveKit's chat context."""

    for item in reversed(chat_ctx.items):
        if isinstance(item, llm.ChatMessage) and item.role == "user":
            return (item.text_content or "").strip()
    return ""


class VoiceEngineLLM(llm.LLM):
    """An ``LLM`` whose every turn is one call into ``VoiceChatBridge``."""

    def __init__(
        self,
        *,
        bridge: VoiceChatBridge,
        model: str,
        provider: str,
        events: VoiceSessionEvents | None = None,
        gate: ConsentGate | None = None,
        handover: ManagerHandover | None = None,
        on_bridge: Callable[[VoiceChatBridge], Awaitable[None] | None] | None = None,
    ) -> None:
        super().__init__()
        self._bridge = bridge
        self._model = model
        self._provider = provider
        self._session_events = events
        self._gate = gate
        self._handover = handover
        self._on_bridge = on_bridge

    @property
    def model(self) -> str:
        return self._model

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def bridge(self) -> VoiceChatBridge:
        return self._bridge

    @property
    def handover(self) -> ManagerHandover | None:
        return self._handover

    async def set_bridge(self, bridge: VoiceChatBridge) -> None:
        """Continue the call with another agent's bridge."""

        previous, self._bridge = self._bridge, bridge
        await previous.aclose()
        if self._on_bridge is not None:
            result = self._on_bridge(bridge)
            if asyncio.iscoroutine(result):
                await result

    def chat(
        self,
        *,
        chat_ctx: llm.ChatContext,
        tools: list[llm.Tool] | None = None,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
        parallel_tool_calls: NotGivenOr[bool] = NOT_GIVEN,
        tool_choice: NotGivenOr[llm.ToolChoice] = NOT_GIVEN,
        extra_kwargs: NotGivenOr[dict] = NOT_GIVEN,
    ) -> llm.LLMStream:
        return VoiceEngineLLMStream(
            self,
            chat_ctx=chat_ctx,
            tools=tools or [],
            conn_options=conn_options,
            bridge=self._bridge,
            events=self._session_events,
            gate=self._gate,
        )


class VoiceEngineLLMStream(llm.LLMStream):
    """Stream the bridge's spoken deltas as LiveKit chat chunks."""

    def __init__(
        self,
        llm_: VoiceEngineLLM,
        *,
        chat_ctx: llm.ChatContext,
        tools: list[llm.Tool],
        conn_options: APIConnectOptions,
        bridge: VoiceChatBridge,
        events: VoiceSessionEvents | None,
        gate: ConsentGate | None = None,
    ) -> None:
        self._engine = llm_
        self._bridge = bridge
        self._session_events = events
        self._gate = gate
        self._chunk_id = f"voice-{uuid4().hex}"
        self._sent_role = False
        super().__init__(
            llm_,
            chat_ctx=chat_ctx,
            tools=tools,
            conn_options=conn_options,
        )

    async def _run(self) -> None:
        transcript = latest_user_text(self._chat_ctx)

        # IMPORTANT NOTE: while the recording decision is pending the utterance
        # belongs to the consent gate alone. It starts no turn, reaches no chat
        # engine, and is never queued for a reply once recording starts.
        if self._gate is not None and self._gate.awaiting:
            reply = await self._gate.handle_turn(transcript)
            if reply:
                self._send(reply)
            return

        sent_text = False
        persisted = False
        cancelled = False
        turn_id = self._session_events.begin_turn() if self._session_events is not None else None
        marks = begin_turn_trace()

        try:
            async for frame in self._turn_frames(transcript):
                if frame.kind == "delta" and frame.text:
                    if not sent_text and self._session_events is not None and turn_id is not None:
                        self._session_events.record_llm_marks(turn_id, marks)
                    sent_text = True
                    if self._session_events is not None and turn_id is not None:
                        self._session_events.assistant_delta(turn_id, frame.text)
                    self._send(frame.text)
                elif frame.kind == "tool_call" and self._session_events is not None:
                    self._session_events.tool_call(frame.payload, turn_id=turn_id)
                elif frame.kind == "error" and frame.text and self._session_events is not None:
                    self._session_events.error(
                        error_code_for_source(frame.payload),
                        frame.text,
                        turn_id=turn_id,
                    )
                elif frame.kind == "done":
                    persisted = frame.payload is True
        except asyncio.CancelledError:
            cancelled = True
            heard = ""
            if self._session_events is not None and turn_id is not None:
                heard = self._session_events.cancel_turn(turn_id) or ""
            await self._interrupt_turn(transcript, heard)
            raise
        except Exception:
            logger.exception("[voice-agent] engine stream failed")
            if self._session_events is not None and turn_id is not None:
                self._session_events.error(
                    error_code_for_source(None),
                    "The chat engine could not complete this turn.",
                    turn_id=turn_id,
                )
            if not sent_text:
                self._send(VOICE_FALLBACK_APOLOGY)
        finally:
            if self._session_events is not None and turn_id is not None and not cancelled:
                self._session_events.finish_turn(turn_id, persist=persisted)

    async def _interrupt_turn(self, transcript: str, heard: str) -> None:
        """Tell the bridge a voice turn was cut off, with the part the caller heard."""

        interrupt = getattr(self._bridge, "interrupt_turn", None)
        if interrupt is None:
            return

        task = asyncio.create_task(interrupt(transcript, heard))

        def _log_failure(done: asyncio.Task[None]) -> None:
            if done.cancelled():
                return
            if (error := done.exception()) is not None:
                logger.error(
                    "[voice-agent] interrupted turn persistence failed error=%s",
                    type(error).__name__,
                )

        task.add_done_callback(_log_failure)
        try:
            # IMPORTANT NOTE: a second interruption must not roll the write
            # back, so the shielded task finishes in the background.
            await asyncio.shield(task)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass  # logged by the done callback

    async def _turn_frames(self, transcript: str) -> AsyncIterator[VoiceTurnFrame]:
        """Stream the current agent's turn, then each manager that takes over."""

        handover = self._engine.handover
        bridge = self._bridge
        persist_override: bool | None = None
        pending: dict | None = None

        while True:
            payload = pending
            pending = None

            if payload is None:
                frames = (
                    bridge.stream_turn(transcript)
                    if persist_override is None
                    else bridge.stream_turn(
                        transcript,
                        persist_user_message=persist_override,
                    )
                )
                async for frame in frames:
                    if frame.kind == "handover":
                        payload = frame.payload or {}
                        continue
                    yield frame

            if payload is None:
                return

            if handover is None or not handover.available:
                yield VoiceTurnFrame(kind="delta", text=HANDOVER_FALLBACK_APOLOGY)
                return

            manager = handover.next_settings
            if manager is None:
                yield VoiceTurnFrame(kind="delta", text=HANDOVER_FALLBACK_APOLOGY)
                return

            try:
                context = build_handover_context(
                    claims=bridge.claims,
                    from_agent=handover.active_name,
                    to_agent=str(manager.get("agentName") or ""),
                    reason=str(payload.get("reason") or ""),
                    variables=handover.active_settings.get("variables"),
                    history=await load_call_history(bridge.claims),
                )
                manager_bridge = VoiceChatBridge(
                    claims=bridge.claims,
                    agent_settings=handover.manager_settings(manager),
                    context_block=context,
                )
            except Exception:
                logger.exception("[voice-agent] manager bridge build failed")
                yield VoiceTurnFrame(
                    kind="error",
                    text="The manager agent could not be reached.",
                )
                yield VoiceTurnFrame(kind="delta", text=HANDOVER_FALLBACK_APOLOGY)
                return

            failed = False
            manager_spoke = False
            try:
                async for frame in manager_bridge.stream_turn(
                    transcript,
                    persist_user_message=False,
                ):
                    if frame.kind == "error":
                        failed = True
                    elif frame.kind == "delta" and frame.text:
                        manager_spoke = True
                    elif frame.kind == "handover":
                        pending = frame.payload or {}
                        continue
                    yield frame
            except Exception:
                failed = True
                logger.exception("[voice-agent] manager turn failed")

            if failed:
                await manager_bridge.aclose()
                if not manager_spoke:
                    yield VoiceTurnFrame(kind="delta", text=HANDOVER_FALLBACK_APOLOGY)
                return

            handover.advance()
            await self._engine.set_bridge(manager_bridge)
            bridge = manager_bridge
            persist_override = False

            if pending is None:
                return

    def _send(self, text: str) -> None:
        self._event_ch.send_nowait(
            llm.ChatChunk(
                id=self._chunk_id,
                delta=llm.ChoiceDelta(
                    role=None if self._sent_role else "assistant",
                    content=text,
                ),
            )
        )
        self._sent_role = True
