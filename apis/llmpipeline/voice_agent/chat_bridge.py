"""In-process bridge from one LiveKit voice turn to the LangGraph chat engine.

The engine owns the conversation: it resolves the persona, knowledge base,
skills, tools, memory window, and persisted history for the conversation, and
it executes every tool call exactly once. The voice runtime only supplies the
latest caller transcript and consumes the normalized frames as speech.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from livekit.agents import llm
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.tools import BaseTool

from app.core.config import settings
from app.core.database import get_db_session_context
from app.core.logger import logger
from app.core.turn_trace import mark_turn_stage
from app.features.auth.authenticated_user import User
from app.features.langgraph.services.chat_service import ChatService, chat_service
from app.features.langgraph.services.conversation_service import (
    ConversationService,
    conversation_service,
)
from app.features.langgraph.skills.skill_loader import (
    build_skill_prompt,
    load_custom_skills,
    resolve_skill_configs,
)
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_config_utils import M365_TOOL_ROOTS
from app.features.llm_providers.llm_kb_retrieval import (
    KnowledgeBaseLookupError,
    inject_kb_context,
    kb_lookup_failed_context,
    retrieve_kb_context,
)
from app.features.llm_providers.llm_providers_schemas import (
    LLMRequest,
    ToolAction,
    ToolConfig,
)

from .escalation.last_fallback import last_fallback_prompt
from .escalation.models import TRANSFER_TOOL_NAME, parse_settings
from .handover import agent_identity
from .metadata import VoiceJobClaims
from .stt_adapter import build_user

WARM_UP_TRANSCRIPT = "warm-up"
VOICE_REASONING_EFFORT = "low"
VOICE_REASONING_EFFORTS = frozenset({"low", "medium", "high"})
VOICE_FALLBACK_APOLOGY = "Sorry, I could not finish that answer. Please try again."
VOICE_APPROVAL_APOLOGY = (
    "Sorry, I cannot run that action in this call. Please try a different request."
)

KB_PREFETCH_MIN_CHARS = 12
KB_PREFETCH_MAX_SUFFIX_CHARS = 16
KB_PREFETCH_GROWTH = 1.25
MAX_KB_SEARCHES_PER_TURN = 1

RetrieveKnowledgeBase = Callable[[LLMRequest, User], Awaitable[str]]


@dataclass(frozen=True)
class VoiceTurnFrame:
    """One mapped engine frame for the voice runtime."""

    kind: str
    text: str = ""
    payload: Any = field(default=None)


@asynccontextmanager
async def _no_voice_turn_guard():
    yield


def _voice_turn_guard(service: Any, conversation_id: str):
    guard = getattr(service, "voice_turn_guard", None)
    if guard is None:
        return _no_voice_turn_guard()
    return guard(conversation_id)


def build_voice_llm_request(
    claims: VoiceJobClaims,
    agent_settings: dict,
    transcript: str,
    *,
    context_block: str | None = None,
    persist_user_message: bool = True,
    turn_instruction: str | None = None,
    handover_targets: list[dict] | None = None,
    voice_turn_id: int | None = None,
) -> LLMRequest:
    """Build this turn's request from the resolved S2 settings."""

    llm = agent_settings.get("llm") or {}
    knowledge_base = agent_settings.get("knowledgeBase") or {}
    memory = agent_settings.get("memory") or {}
    agent_name = agent_settings.get("agentName") or ""
    system_prompt = voice_system_prompt(agent_settings)
    if context_block:
        system_prompt = f"{system_prompt}\n\n{context_block}".strip()
    kb_names = knowledge_base.get("names") or None
    manager_chain = agent_settings.get("managerChain") or None
    flow_id = agent_settings.get("flowId") or claims.flow_id
    reasoning_effort = str(llm.get("reasoningEffort") or "").strip().lower()
    if reasoning_effort not in VOICE_REASONING_EFFORTS:
        reasoning_effort = VOICE_REASONING_EFFORT
    flow_version_id = agent_settings.get("flowVersionId") or claims.flow_version_id
    agent = agent_identity(agent_settings)

    return LLMRequest(
        provider=llm.get("provider") or "",
        model=llm.get("model") or "",
        input=transcript,
        tool_config=_tool_config(
            _tools_for_source(agent_settings.get("tools") or [], claims.voice_source),
            escalation_active=parse_settings(agent_settings.get("escalation")).active,
        ),
        is_chat_agent=True,
        is_voice_agent=True,
        voice_source=claims.voice_source if claims.signed_in_browser_call else None,
        first_speaker=agent_settings.get("firstSpeaker") or "human",
        introduction_text=agent_settings.get("introduction"),
        voice_system_prompt=system_prompt,
        manager_chain=manager_chain,
        handover_targets=handover_targets,
        agent_metadata=agent,
        voice_turn_id=voice_turn_id,
        handover_row_metadata=agent_settings.get("handoverRowMetadata"),
        defer_handover=True,
        persist_user_message=persist_user_message,
        turn_instruction=turn_instruction,
        pronunciations=_pronunciations(agent_settings.get("pronunciations") or []),
        sfx=_sound_effects(agent_settings.get("soundEffects")),
        stream=True,
        conversation_id=claims.conversation_id,
        reasoning_effort=reasoning_effort,
        credential_name=llm.get("credentialName") or None,
        max_output_tokens=llm.get("maxOutputTokens"),
        kb_names=kb_names,
        top_k=knowledge_base.get("topK") if kb_names else None,
        source_threshold=knowledge_base.get("sourceThreshold") if kb_names else None,
        skill_names=agent_settings.get("skills") or None,
        max_short_term_turns=memory.get("maxShortTermTurns"),
        redaction=agent_settings.get("redaction"),
        flow_version_id=str(flow_version_id),
        channel="voice",
        ref_type="Agent",
        ref_id=str(flow_id),
        ref_name=agent_name,
        action="AgentExecution",
    )


def voice_system_prompt(agent_settings: dict) -> str | None:
    """Compose the persona with the S1 guidance even when the API omitted it."""

    persona = agent_settings.get("persona") or {}
    prompt = (persona.get("systemPrompt") or "").strip()
    guidance = (agent_settings.get("spokenStyleGuidance") or "").strip()
    if guidance and guidance not in prompt:
        prompt = f"{prompt}\n\n{guidance}".strip()
    fallback_guidance = last_fallback_prompt(agent_settings.get("escalation"))
    if fallback_guidance:
        prompt = f"{prompt}\n\n{fallback_guidance}".strip()
    return prompt or None


def pronunciation_instruction(entries: list[dict]) -> str | None:
    """Return the realtime instruction that maps terms to spoken pronunciations."""

    pairs = [
        (str(entry.get("term") or "").strip(), str(entry.get("pronunciation") or "").strip())
        for entry in entries
    ]
    pairs = [(term, pronunciation) for term, pronunciation in pairs if term and pronunciation]
    if not pairs:
        return None

    # IMPORTANT NOTE: a realtime model speaks directly, so unlike the pipeline
    # TTS path there is no synthesis text to rewrite; the aliases have to reach
    # the model as instructions.
    pairs.sort(key=lambda pair: len(pair[0]), reverse=True)
    lines = [f'- Say "{term}" as "{pronunciation}".' for term, pronunciation in pairs]
    return (
        "Pronunciation guide. Whenever you speak one of these terms, use the listed "
        "pronunciation. Matching is case-insensitive and the longest term wins:\n"
        + "\n".join(lines)
    )


async def load_realtime_chat_context(
    claims: VoiceJobClaims,
    agent_settings: dict,
    *,
    service: ConversationService | None = None,
) -> llm.ChatContext | None:
    """Seed a realtime session with the conversation's persisted turns."""

    memory = agent_settings.get("memory") or {}
    async with get_db_session_context(
        settings.POSTGRESQL_WORKSPACE_DB_NAME
    ) as session:
        history = await (service or conversation_service).load_history(
            session,
            claims.conversation_id,
        )

    items = realtime_chat_items(history, memory.get("maxShortTermTurns"))
    return llm.ChatContext(items=items) if items else None


async def load_realtime_skill_prompt(
    claims: VoiceJobClaims,
    agent_settings: dict,
) -> str | None:
    """Build the realtime instructions fragment for the configured skills."""

    skill_names = [
        str(skill or "").strip() for skill in agent_settings.get("skills") or []
    ]
    skill_names = [name for name in skill_names if name]
    if not skill_names:
        return None

    registry = SkillRegistry()
    user = build_user(claims)
    tenant_id = str(claims.tenant_id)
    try:
        async with get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME
        ) as session:
            await load_custom_skills(
                registry=registry,
                db_session=session,
                tenant_id=tenant_id,
                env_type=user.env_type,
                space_id=user.space_id,
                user_id=str(user.user_id),
            )
    except Exception:
        logger.exception(
            "[voice-agent] realtime skill load failed conversation=%s",
            claims.conversation_id,
        )

    return build_skill_prompt(
        resolve_skill_configs(
            registry, skill_names, tenant_id=tenant_id, tenant_only=True
        )
    )


def realtime_chat_items(
    history: list[BaseMessage],
    max_short_term_turns: int | None,
) -> list[llm.ChatMessage]:
    """Map replayed history to chat items and keep the configured turn window.

    A turn starts at a user message, matching the pipeline's short-term window.
    System prompts come from agent instructions and tool rows need the tools
    that produced them, so both are left out of the seed.
    """

    items: list[llm.ChatMessage] = []
    for message in history:
        if isinstance(message, HumanMessage):
            role = "user"
        elif isinstance(message, AIMessage):
            role = "assistant"
        else:
            continue

        text = message.content if isinstance(message.content, str) else ""
        if not text.strip():
            continue

        item = llm.ChatMessage(role=role, content=[text])
        if message.id:
            item.id = message.id
        items.append(item)

    if not max_short_term_turns or max_short_term_turns <= 0:
        return items

    user_indices = [
        index for index, item in enumerate(items) if item.role == "user"
    ]
    if len(user_indices) <= max_short_term_turns:
        return items
    return items[user_indices[-max_short_term_turns]:]


def _tools_for_source(tools: list[dict], voice_source: str) -> list[dict]:
    """Withhold the Microsoft 365 tools from website widget and phone callers."""

    if voice_source == "Studio":
        return tools
    return [
        tool
        for tool in tools
        if (tool.get("tool") or "").strip().lower() not in M365_TOOL_ROOTS
    ]


def _tool_config(
    tools: list[dict],
    *,
    escalation_active: bool = False,
) -> list[ToolConfig] | None:
    """Voice-only tool config: auto-approval actions plus the transfer tool.

    The voice channel has no approval UI, so human-approval actions are omitted
    here instead of pausing at runtime. The text path never calls this helper.
    """

    configs: list[ToolConfig] = []
    for tool in tools:
        name = (tool.get("tool") or "").strip()
        if not name:
            continue
        actions = [
            ToolAction(
                action=action.get("action") or "",
                approval="auto",
            )
            for action in tool.get("actions") or []
            if action.get("action")
            and str(action.get("approval") or "").strip().lower() == "auto"
        ]
        if not actions:
            continue
        configs.append(
            ToolConfig(
                tool=name,
                credential_name=tool.get("credentialName") or None,
                actions=actions,
                addresses=tool.get("addresses") or None,
            )
        )
    if escalation_active:
        configs.append(
            ToolConfig(
                tool=TRANSFER_TOOL_NAME,
                actions=[],
                source="custom",
            )
        )
    return configs or None


def _pronunciations(entries: list[dict]) -> list[dict] | None:
    pronunciations = [
        {"term": entry.get("term"), "pronunciation": entry.get("pronunciation")}
        for entry in entries
        if entry.get("term") and entry.get("pronunciation")
    ]
    return pronunciations or None


def _sound_effects(settings_: dict | None) -> dict | None:
    if not settings_:
        return None
    enabled = bool(settings_.get("enabled"))
    cue_url = settings_.get("toolCallCueUrl")
    ambience_url = settings_.get("ambienceUrl")
    if not enabled and not cue_url and not ambience_url:
        return None
    return {
        "enabled": enabled,
        "tool_call_cue_url": cue_url,
        "ambience_url": ambience_url,
    }


def _normalize_transcript(text: str) -> str:
    return " ".join((text or "").lower().split())


def _spoken_words(text: str) -> str:
    return " ".join(re.findall(r"\w+", (text or "").lower()))


def merge_unanswered(unanswered: str, transcript: str) -> str:
    """Join caller speech that never got a reply with the newest utterance.

    A cancelled reply on a partial transcript (preemptive generation) carries
    words the final transcript repeats, so those are not joined twice.
    """

    unanswered = unanswered.strip()
    transcript = transcript.strip()
    if not unanswered:
        return transcript
    if not transcript:
        return unanswered
    carried = _spoken_words(unanswered)
    latest = _spoken_words(transcript)
    if latest == carried or latest.startswith(f"{carried} "):
        return transcript
    return f"{unanswered} {transcript}"


def prefetch_matches(interim: str, final: str) -> bool:
    """Whether ``final`` is the prefetched interim plus a short suffix.

    A streaming provider rewrites its interim transcript as it listens, so a
    final that changed earlier words, or added more than a trailing clause, is
    a different question and must be retrieved again.
    """

    interim = _normalize_transcript(interim)
    final = _normalize_transcript(final)
    return (
        len(interim) >= KB_PREFETCH_MIN_CHARS
        and final.startswith(interim)
        and len(final) - len(interim) <= KB_PREFETCH_MAX_SUFFIX_CHARS
    )


def _cancel_prefetch(task: asyncio.Task[str]) -> None:
    task.cancel()
    task.add_done_callback(_retrieve_prefetch_error)


def _retrieve_prefetch_error(task: asyncio.Task[str]) -> None:
    if not task.cancelled():
        task.exception()


class KnowledgePrefetcher:
    """Warm knowledge-base retrieval from a streaming interim transcript."""

    def __init__(
        self,
        claims: VoiceJobClaims,
        agent_settings: dict,
        *,
        retrieve_kb: RetrieveKnowledgeBase | None = None,
    ) -> None:
        self._claims = claims
        self._agent_settings = agent_settings
        self._user = build_user(claims)
        self._retrieve_kb = retrieve_kb or retrieve_kb_context
        self._prefetch: tuple[str, asyncio.Task[str]] | None = None
        self._searches = 0

    @property
    def has_knowledge_base(self) -> bool:
        return bool((self._agent_settings.get("knowledgeBase") or {}).get("names"))

    def start_turn(self) -> None:
        """Reset the per-turn retrieval allowance at the caller's final transcript."""

        self._searches = 0

    def claim_search(self) -> bool:
        """Take the turn's live-search allowance, or ``False`` when it is spent."""

        if self._searches >= MAX_KB_SEARCHES_PER_TURN:
            return False
        self._searches += 1
        return True

    def prefetch(self, transcript: str) -> None:
        """Warm knowledge-base retrieval from a streaming interim transcript.

        The final transcript normally repeats the last interim with a short
        suffix, so the embedding call and the vector query finish before the
        turn starts. ``take`` only reuses the result for such a final; any other
        final is retrieved normally.
        """

        if not self.has_knowledge_base:
            return
        text = transcript.strip()
        normalized = _normalize_transcript(text)
        if len(normalized) < KB_PREFETCH_MIN_CHARS:
            return

        current = self._prefetch
        if current is not None:
            current_text = _normalize_transcript(current[0])
            if not current[1].done() and normalized.startswith(current_text):
                if len(normalized) < len(current_text) * KB_PREFETCH_GROWTH:
                    return
            _cancel_prefetch(current[1])
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._prefetch = (
            text,
            loop.create_task(self._prefetch_context(text)),
        )

    async def _prefetch_context(self, transcript: str) -> str:
        request = build_voice_llm_request(
            self._claims,
            self._agent_settings,
            transcript,
        )
        return await self._retrieve_kb(request, self._user)

    async def take(self, transcript: str) -> str | None:
        """Take the prefetch for this turn, or ``None`` when it does not match."""

        prefetch, self._prefetch = self._prefetch, None
        if prefetch is None:
            return None
        text, task = prefetch
        if task.get_loop() is not asyncio.get_running_loop():
            _cancel_prefetch(task)
            return None
        if not prefetch_matches(text, transcript):
            _cancel_prefetch(task)
            return None
        try:
            [context] = await asyncio.wait_for(
                asyncio.gather(task, return_exceptions=True), timeout=5.0
            )
        except (asyncio.TimeoutError, TimeoutError):
            _cancel_prefetch(task)
            return None
        if isinstance(context, asyncio.CancelledError):
            return None
        if isinstance(context, KnowledgeBaseLookupError):
            raise context
        if not isinstance(context, str):
            return None
        # IMPORTANT NOTE: a hit spends the turn's one search, so a repeat tool
        # call cannot trigger a second live query.
        self._searches = MAX_KB_SEARCHES_PER_TURN
        return context

    async def aclose(self) -> None:
        """Cancel a prefetch still running when the call ends."""

        prefetch, self._prefetch = self._prefetch, None
        if prefetch is not None:
            _cancel_prefetch(prefetch[1])
            await asyncio.gather(prefetch[1], return_exceptions=True)


class VoiceChatBridge:
    """Run one caller turn through the chat engine and map its frames."""

    def __init__(
        self,
        claims: VoiceJobClaims,
        agent_settings: dict,
        *,
        service: ChatService | None = None,
        retrieve_kb: RetrieveKnowledgeBase | None = None,
        context_block: str | None = None,
        persist_user_message: bool = True,
        handover_targets: list[dict] | None = None,
        suppress_reply: Callable[[], bool] | None = None,
        release_suppression: Callable[[], None] | None = None,
        extra_tools: Sequence[BaseTool] | None = None,
    ) -> None:
        self._claims = claims
        self._agent_settings = agent_settings
        self._handover_targets = list(handover_targets or [])
        self._user = build_user(claims)
        self._service = service or chat_service
        self._extra_tools = list(extra_tools or [])
        self._retrieve_kb = retrieve_kb or retrieve_kb_context
        self._context_block = context_block
        self._context_block_sent = False
        self._persist_user_message = persist_user_message
        self._suppress_reply = suppress_reply or (lambda: False)
        self._release_suppression = release_suppression or (lambda: None)
        self._knowledge = KnowledgePrefetcher(
            claims,
            agent_settings,
            retrieve_kb=self._retrieve_kb,
        )
        self._warm_up_task: asyncio.Task[None] | None = None
        self._unanswered = ""

    def start_warm_up(self) -> None:
        """Build the chat graph in the background so the first turn finds it cached."""

        if self._warm_up_task is None:
            self._warm_up_task = asyncio.create_task(self._warm_up())

    async def _warm_up(self) -> None:
        try:
            request = build_voice_llm_request(
                self._claims,
                self._agent_settings,
                WARM_UP_TRANSCRIPT,
            )
            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME,
            ) as session:
                await self._service.warm_graph(request, self._user, session)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "[voice-agent] chat graph warm-up failed conversation=%s error=%s",
                self._claims.conversation_id,
                type(error).__name__,
            )

    async def _wait_for_warm_up(self) -> None:
        # IMPORTANT NOTE: the warm-up builds the cached graph in a thread, so a
        # turn must not build the same graph at the same time; the shield keeps
        # an interrupted turn from cancelling the warm-up.
        if self._warm_up_task is not None and not self._warm_up_task.done():
            await asyncio.shield(self._warm_up_task)

    @property
    def claims(self) -> VoiceJobClaims:
        return self._claims

    @property
    def agent_settings(self) -> dict:
        return self._agent_settings

    @property
    def knowledge_prefetcher(self) -> KnowledgePrefetcher:
        return self._knowledge

    def prefetch_kb(self, transcript: str) -> None:
        """Warm knowledge-base retrieval from an interim transcript."""

        self._knowledge.prefetch(transcript)

    async def _prefetched_context(self, transcript: str) -> str | None:
        """Take the prefetch for this turn, or ``None`` when it does not match."""

        return await self._knowledge.take(transcript)

    async def aclose(self) -> None:
        """Cancel a warm-up or prefetch still running when the call ends."""

        if self._warm_up_task is not None and not self._warm_up_task.done():
            self._warm_up_task.cancel()
            await asyncio.gather(self._warm_up_task, return_exceptions=True)
        await self._knowledge.aclose()

    def turn_guard(self):
        """Hold the conversation's voice-turn guard across a whole caller turn."""

        return _voice_turn_guard(self._service, self._claims.conversation_id)

    async def stream_turn(
        self,
        transcript: str,
        *,
        persist_user_message: bool | None = None,
        turn_instruction: str | None = None,
        turn_id: int | None = None,
    ) -> AsyncIterator[VoiceTurnFrame]:
        """Stream one caller turn, always ending with exactly one ``done`` frame."""

        transcript = merge_unanswered(self._unanswered, transcript)
        if not transcript:
            yield VoiceTurnFrame(kind="delta", text=VOICE_FALLBACK_APOLOGY)
            yield VoiceTurnFrame(kind="done", payload=False)
            return

        async with _voice_turn_guard(
            self._service, self._claims.conversation_id
        ), aclosing(
            self._stream_turn_frames(
                transcript,
                persist_user_message=persist_user_message,
                turn_instruction=turn_instruction,
                turn_id=turn_id,
            )
        ) as frames:
            async for frame in frames:
                yield frame

    async def _stream_turn_frames(
        self,
        transcript: str,
        *,
        persist_user_message: bool | None = None,
        turn_instruction: str | None = None,
        turn_id: int | None = None,
    ) -> AsyncIterator[VoiceTurnFrame]:
        spoken = False
        persisted = False
        approval_pending = False

        try:
            await self._wait_for_warm_up()
            mark_turn_stage("warm_up_done")
            request = build_voice_llm_request(
                self._claims,
                self._agent_settings,
                transcript,
                context_block=(
                    self._context_block if not self._context_block_sent else None
                ),
                persist_user_message=(
                    self._persist_user_message
                    if persist_user_message is None
                    else persist_user_message
                ),
                turn_instruction=turn_instruction,
                handover_targets=self._handover_targets or None,
                voice_turn_id=turn_id,
            )
            # IMPORTANT NOTE: the divider belongs to the manager's first assistant
            # row only, so it is consumed by this turn's request.
            self._agent_settings.pop("handoverRowMetadata", None)
            self._context_block_sent = True
            if request.kb_names:
                try:
                    context = await self._prefetched_context(transcript)
                    if context is None:
                        context = await self._retrieve_kb(request, self._user)
                except KnowledgeBaseLookupError:
                    context = kb_lookup_failed_context()
                inject_kb_context(request, context)
            mark_turn_stage("request_built")

            async with get_db_session_context(
                settings.POSTGRESQL_WORKSPACE_DB_NAME,
            ) as session:
                mark_turn_stage("db_session_open")
                stream_kwargs: dict[str, Any] = {"db_session": session}
                if self._extra_tools:
                    stream_kwargs["extra_tools"] = self._extra_tools
                async with aclosing(
                    self._service.stream_normalized(
                        request,
                        self._user,
                        **stream_kwargs,
                    )
                ) as chunks:
                    async for chunk in chunks:
                        chunk_type = getattr(chunk, "type", None)
                        output = getattr(chunk, "output", None)

                        if chunk_type == "delta":
                            if isinstance(output, str) and output and not approval_pending:
                                if self._suppress_reply():
                                    continue
                                spoken = True
                                yield VoiceTurnFrame(kind="delta", text=output)
                        elif chunk_type == "tool_call":
                            yield VoiceTurnFrame(kind="tool_call", payload=output)
                        elif chunk_type == "handover":
                            yield VoiceTurnFrame(kind="handover", payload=output)
                        elif chunk_type == "handover_expired":
                            yield VoiceTurnFrame(kind="handover_expired", payload=output)
                        elif chunk_type == "handover_reask":
                            yield VoiceTurnFrame(kind="handover_reask", payload=output)
                        elif chunk_type == "followup":
                            yield VoiceTurnFrame(kind="followup", payload=output)
                        elif chunk_type == "error":
                            yield VoiceTurnFrame(kind="error", text=str(output or ""))
                        elif chunk_type == "approval_required":
                            # IMPORTANT NOTE: the voice channel has no approval UI,
                            # so a paused tool call must never leave the turn open.
                            # Speak a fallback and keep consuming the engine stream so
                            # its transcript/persistence boundary still completes.
                            approval_pending = True
                            spoken = True
                            logger.warning(
                                "[voice-agent] tool approval requires a UI conversation=%s",
                                self._claims.conversation_id,
                            )
                            yield VoiceTurnFrame(
                                kind="error",
                                text="Voice turns cannot approve tool calls.",
                            )
                            yield VoiceTurnFrame(
                                kind="delta",
                                text=VOICE_APPROVAL_APOLOGY,
                            )
                        elif chunk_type == "done":
                            persisted = True
                            if (
                                not approval_pending
                                and not spoken
                                and isinstance(output, str)
                                and output
                            ):
                                if not self._suppress_reply():
                                    spoken = True
                                    yield VoiceTurnFrame(kind="delta", text=output)

                if not request.is_temp_chat:
                    await session.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "[voice-agent] chat engine turn failed conversation=%s",
                self._claims.conversation_id,
            )
            if not spoken:
                if not self._suppress_reply():
                    spoken = True
                    yield VoiceTurnFrame(
                        kind="error",
                        text="The chat engine could not complete this turn.",
                    )
                    yield VoiceTurnFrame(kind="delta", text=VOICE_FALLBACK_APOLOGY)

        self._unanswered = ""
        if not spoken and not self._suppress_reply():
            yield VoiceTurnFrame(kind="delta", text=VOICE_FALLBACK_APOLOGY)
        yield VoiceTurnFrame(kind="done", payload=persisted)
        # IMPORTANT NOTE: the next caller turn speaks again unless a human is
        # connected; a connected transfer keeps suppressing through `_connected`.
        self._release_suppression()

    async def interrupt_turn(
        self,
        transcript: str,
        reply: str,
        *,
        turn_id: int | None = None,
    ) -> None:
        """Record a cut-off voice turn and make the next attempt reload history.

        The engine keeps a voice turn in one transaction, so a cancelled turn
        rolls back; this writes the part of the reply that reached the caller
        instead of leaving a caller message with no reply. The checkpoint is
        always dropped because it may still hold the discarded caller turn.
        A turn cut off before the caller heard anything has nothing to attach
        to, so its words wait and join the next turn instead of being lost.
        """

        transcript = merge_unanswered(self._unanswered, transcript)
        reply = reply.strip()
        if not transcript:
            return
        if not reply:
            self._unanswered = transcript
            return

        request = build_voice_llm_request(
            self._claims,
            self._agent_settings,
            transcript,
            voice_turn_id=turn_id,
        )
        async with _voice_turn_guard(
            self._service, self._claims.conversation_id
        ), get_db_session_context(
            settings.POSTGRESQL_WORKSPACE_DB_NAME,
        ) as session:
            # IMPORTANT NOTE: the pair commits atomically, so a second-row
            # failure never leaves a caller message with no reply behind.
            try:
                await self._service.conversation_service.save_message(
                    db_session=session,
                    request=request,
                    user=self._user,
                    conversation_id=self._claims.conversation_id,
                    message=HumanMessage(content=transcript),
                )
                await self._service.conversation_service.save_message(
                    db_session=session,
                    request=request,
                    user=self._user,
                    conversation_id=self._claims.conversation_id,
                    message=AIMessage(content=reply),
                    metadata={
                        "voice_history": {
                            "schemaVersion": 1,
                            "kind": "annotations",
                            "interrupted": True,
                        }
                    },
                )
                await session.commit()
                self._unanswered = ""
            except Exception:
                logger.exception(
                    "[voice-agent] interrupted turn persistence failed conversation=%s",
                    self._claims.conversation_id,
                )
                raise
