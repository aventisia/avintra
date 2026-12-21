"""LiveKit ``llm.LLM`` adapter that delegates each turn to the chat bridge.

LiveKit sees a normal text stream, but the adapter forwards only the newest
caller utterance to the engine and ignores LiveKit's own chat history and
tools. The engine is the single owner of history and tool execution.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing, asynccontextmanager
from typing import Any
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
from .handover import HANDOVER_FALLBACK_APOLOGY, ManagerHandover

INTERRUPTED_TURN_COMMIT_TIMEOUT_SECONDS = 5.0


@asynccontextmanager
async def _bridge_turn_guard(bridge: Any):
    guard = getattr(bridge, "turn_guard", None)
    if guard is None:
        yield
        return
    async with guard():
        yield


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
        handover_runner: Any | None = None,
        on_bridge: Callable[[VoiceChatBridge], Awaitable[None] | None] | None = None,
        wait_for_activation: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        super().__init__()
        self._bridge = bridge
        self._model = model
        self._provider = provider
        self._session_events = events
        self._gate = gate
        self._handover = handover
        self._handover_runner = handover_runner
        self._on_bridge = on_bridge
        self._wait_for_activation = wait_for_activation
        self._skip_user_persist = False
        self._kickoff_instruction: str | None = None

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

    def set_handover_runner(self, runner: Any) -> None:
        """Let the session own the manager turn and engine switch."""

        self._handover_runner = runner

    def skip_next_user_persist(self) -> None:
        """Skip the user row on the next turn, whose caller message is stored."""

        self._skip_user_persist = True

    def set_kickoff_instruction(self, instruction: str) -> None:
        """Give the next synthetic turn its instruction instead of a caller message."""

        self._kickoff_instruction = instruction

    def clear_kickoff(self) -> None:
        """Drop a synthetic turn that no stream consumed."""

        self._skip_user_persist = False
        self._kickoff_instruction = None

    async def set_bridge(
        self,
        bridge: VoiceChatBridge,
        *,
        model: str | None = None,
        provider: str | None = None,
    ) -> None:
        """Continue the call with another agent's bridge."""

        previous, self._bridge = self._bridge, bridge
        if model is not None:
            self._model = model
        if provider is not None:
            self._provider = provider
        await previous.aclose()
        if self._on_bridge is not None:
            result = self._on_bridge(bridge)
            if asyncio.iscoroutine(result):
                await result

    def _take_persist_override(self) -> bool | None:
        if not self._skip_user_persist:
            return None
        self._skip_user_persist = False
        return False

    def _take_kickoff_instruction(self) -> str | None:
        instruction, self._kickoff_instruction = self._kickoff_instruction, None
        return instruction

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
            persist_user_message=self._take_persist_override(),
            kickoff_instruction=self._take_kickoff_instruction(),
            wait_for_activation=self._wait_for_activation,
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
        persist_user_message: bool | None = None,
        kickoff_instruction: str | None = None,
        wait_for_activation: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._engine = llm_
        self._bridge = bridge
        self._session_events = events
        self._gate = gate
        self._persist_user_message = persist_user_message
        self._kickoff_instruction = kickoff_instruction
        self._wait_for_activation = wait_for_activation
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

        # IMPORTANT NOTE: the destination's greeting owns the first post-switch
        # turn; a caller utterance that arrives before it ends waits here rather
        # than racing the greeting or holding the shared turn guard.
        if (
            self._kickoff_instruction is None
            and self._wait_for_activation is not None
        ):
            await self._wait_for_activation()

        sent_text = False
        persisted = False
        cancelled = False

        async with _bridge_turn_guard(self._bridge):
            turn_id = self._session_events.begin_turn() if self._session_events is not None else None
            marks = begin_turn_trace()
            try:
                async with aclosing(self._turn_frames(transcript, turn_id)) as frames:
                    async for frame in frames:
                        if frame.kind == "delta" and frame.text:
                            if not sent_text and self._session_events is not None and turn_id is not None:
                                self._session_events.record_llm_marks(turn_id, marks)
                            sent_text = True
                            if self._session_events is not None and turn_id is not None:
                                self._session_events.assistant_delta(turn_id, frame.text)
                            self._send(frame.text)
                        elif frame.kind == "tool_call" and self._session_events is not None:
                            self._session_events.tool_call(frame.payload, turn_id=turn_id)
                        elif frame.kind == "handover_expired" and self._session_events is not None:
                            payload = frame.payload or {}
                            self._session_events.handover_expired(
                                str(payload.get("requestId") or ""),
                                payload.get("from") or {},
                                payload.get("to") or {},
                            )
                        elif frame.kind == "handover_reask" and self._session_events is not None:
                            payload = frame.payload or {}
                            self._session_events.handover_reask(
                                str(payload.get("requestId") or ""),
                                payload.get("from") or {},
                                payload.get("to") or {},
                                attempt=int(payload.get("attempt") or 0),
                                question=str(payload.get("question") or ""),
                            )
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
                await self._interrupt_turn(transcript, heard, turn_id=turn_id)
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

    async def _interrupt_turn(
        self,
        transcript: str,
        heard: str,
        *,
        turn_id: int | None = None,
    ) -> None:
        """Tell the bridge a voice turn was cut off, with the part the caller heard."""

        interrupt = getattr(self._bridge, "interrupt_turn", None)
        if interrupt is None:
            return

        options: dict[str, Any] = {}
        if turn_id is not None:
            options["turn_id"] = turn_id
        task = asyncio.create_task(interrupt(transcript, heard, **options))

        def _log_failure(done: asyncio.Task[None]) -> None:
            if done.cancelled():
                return
            if (error := done.exception()) is not None:
                logger.error(
                    "[voice-agent] interrupted turn persistence failed error=%s",
                    type(error).__name__,
                )

        task.add_done_callback(_log_failure)
        deadline = (
            asyncio.get_running_loop().time()
            + INTERRUPTED_TURN_COMMIT_TIMEOUT_SECONDS
        )
        cancelled = False
        # IMPORTANT NOTE: the turn guard stays held until the interrupted rows
        # are committed, but a stuck write must not swallow a cancellation
        # forever, so repeated cancellations wait only until the deadline.
        while not task.done():
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                break
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=remaining)
            except asyncio.CancelledError:
                cancelled = True
                continue
            except Exception:
                break  # logged by the done callback
        if cancelled and not task.done():
            raise asyncio.CancelledError

    async def _turn_frames(
        self,
        transcript: str,
        turn_id: int | None = None,
    ) -> AsyncIterator[VoiceTurnFrame]:
        """Stream the current agent's turn, then the manager that takes over."""

        handover = self._engine.handover
        runner = self._engine._handover_runner
        bridge = self._bridge
        handover_payload: dict | None = None

        options: dict[str, Any] = {}
        if self._persist_user_message is not None:
            options["persist_user_message"] = self._persist_user_message
        if self._kickoff_instruction is not None:
            options["turn_instruction"] = self._kickoff_instruction
        if turn_id is not None:
            options["turn_id"] = turn_id
        frames = bridge.stream_turn(transcript, **options)
        async with aclosing(frames):
            async for frame in frames:
                if frame.kind == "handover":
                    handover_payload = frame.payload or {}
                    continue
                if handover_payload is not None:
                    # IMPORTANT NOTE: the primary must stay silent after delegating;
                    # only its terminal done still marks the turn as persisted.
                    if frame.kind == "done":
                        yield frame
                    continue
                yield frame

        if handover_payload is None:
            return

        if handover is None or runner is None:
            yield VoiceTurnFrame(kind="delta", text=HANDOVER_FALLBACK_APOLOGY)
            return

        async with aclosing(
            runner.run(
                payload=handover_payload,
                transcript=transcript,
            )
        ) as handover_frames:
            async for frame in handover_frames:
                yield frame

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
