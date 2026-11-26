import json

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)
from langchain_core.messages.utils import message_chunk_to_message

from app.core.logger import logger
from app.features.langgraph.providers.web_search import without_search_blocks
from app.features.langgraph.schemas.graph_state import ChatState


def create_model_node(
    model: BaseChatModel,
    skill_prompt: str | None = None,
    max_short_term_turns: int | None = None,
    stream: bool = True,
):
    """
    Build an async model invocation node for a LangGraph chat workflow.

    The returned node reads ``state["messages"]``, calls the model, and
    appends the resulting ``AIMessage`` to the conversation. When tools
    are bound to ``model`` the response may contain ``tool_calls`` and
    the graph can route the result to a tool execution node.

    Args:
        model: The chat model to invoke.
        skill_prompt: Optional system prompt fragment describing selected
            skills. It is merged with the first system message or prepended
            so the model always sees it, including on checkpoint resumes.
        max_short_term_turns: Optional cap on the number of most recent
            conversation turns (user+assistant) sent to the model. All system
            messages are always retained. ``None`` or ``0`` means no limit.
        stream: Stream tokens through the model so callers can react before
            the full answer exists. Structured-output runnables return parsed
            objects instead of token chunks, so they keep the non-streaming path.
    """

    async def call_model(state: ChatState):
        messages = without_search_blocks(
            _apply_short_term_window(state["messages"], max_short_term_turns)
        )

        if skill_prompt:
            messages = _inject_skill_prompt(messages, skill_prompt)

        logger.debug(
            "Calling LLM. message_count=%d",
            len(messages),
        )

        if stream:
            response = await _streamed_response(model, messages)
        else:
            response = await model.ainvoke(messages)

        if isinstance(response, dict):
            # IMPORTANT NOTE: structured output returns a plain dict, which graph state cannot hold.
            response = AIMessage(content=json.dumps(response, ensure_ascii=False))

        if isinstance(response, AIMessage):
            response = _with_text_blocks(response)
            logger.debug(
                "LLM response generated. tool_calls=%s",
                bool(response.tool_calls),
            )

        return {
            "messages": [response],
        }

    return call_model


def _with_text_blocks(response: AIMessage) -> AIMessage:
    # IMPORTANT NOTE: a model that thinks while the request sets no thinking
    # option streams text as bare strings beside dict thinking blocks, so the
    # merged content reads ["", {thinking}, "text"]. Persistence drops bare
    # strings, and Anthropic rejects an empty or whitespace-only text block
    # with a 400 on the next turn.
    if not isinstance(response.content, list):
        return response
    blocks = [
        block
        for block in (
            {"type": "text", "text": part} if isinstance(part, str) else part
            for part in response.content
        )
        if not _is_blank_text_block(block)
    ]
    if blocks == response.content:
        return response
    return response.model_copy(update={"content": blocks})


def _is_blank_text_block(block) -> bool:
    return (
        isinstance(block, dict)
        and block.get("type") == "text"
        and not str(block.get("text") or "").strip()
    )


async def _streamed_response(model: BaseChatModel, messages: list) -> BaseMessage:
    """Aggregate streamed chunks into one message while forwarding token events."""

    aggregated: AIMessageChunk | None = None
    try:
        async for chunk in model.astream(messages):
            aggregated = chunk if aggregated is None else aggregated + chunk
    except Exception as error:
        # IMPORTANT NOTE: models without streaming support must still answer.
        logger.warning(
            "Streaming failed, falling back to ainvoke. error=%s detail=%s",
            type(error).__name__,
            error,
        )
        return await model.ainvoke(messages)

    if aggregated is None:
        return await model.ainvoke(messages)
    return message_chunk_to_message(aggregated)


def _inject_skill_prompt(messages, skill_prompt: str) -> list:
    """
    Return a new message list that includes the skill system prompt.

    The prompt is merged with an existing leading system message when one
    exists, or prepended as a new system message otherwise. The operation is
    idempotent so checkpointed conversations do not duplicate the prompt.
    """

    messages = list(messages)

    if not messages or not isinstance(messages[0], SystemMessage):
        messages.insert(0, SystemMessage(content=skill_prompt))
        return messages

    existing = messages[0].content or ""

    if isinstance(existing, str):
        existing_text = existing.strip()
        skill_text = skill_prompt.strip()

        if skill_text in existing_text:
            return messages

        merged = f"{existing_text}\n\n{skill_text}".strip()
        messages[0] = SystemMessage(content=merged)
        return messages

    # Non-string system content (e.g., structured blocks) - prepend a new
    # system message so the skill metadata is still visible to the model.
    messages.insert(0, SystemMessage(content=skill_prompt))
    return messages


def _apply_short_term_window(messages, max_short_term_turns: int | None) -> list:
    """
    Return a message list limited to the most recent ``max_short_term_turns`` turns.

    A turn starts at a user (``HumanMessage``) message. System messages are always
    kept, de-duplicated by content, and moved to the front, with or without a limit.
    Older turns are dropped without summarization. ``None`` or ``0`` means no limit.

    IMPORTANT NOTE: system messages can sit mid-conversation in the checkpoint (the
    request prompt replaces its earlier copy by id, but id-less ones still append);
    Anthropic rejects system messages that follow a user or assistant turn, so they
    are hoisted even when nothing is trimmed (#623).
    """

    messages = list(messages)

    # Keep each distinct system message once, in first-seen order.
    system_messages = []
    seen_system_contents = set()
    for message in messages:
        if not isinstance(message, SystemMessage):
            continue
        content_key = (
            message.content if isinstance(message.content, str) else str(message.content)
        )
        if content_key in seen_system_contents:
            continue
        seen_system_contents.add(content_key)
        system_messages.append(message)

    conversation = [m for m in messages if not isinstance(m, SystemMessage)]

    user_indices = [
        index for index, message in enumerate(conversation) if isinstance(message, HumanMessage)
    ]

    # Nothing to trim without a limit or when the conversation already fits within the window.
    if not max_short_term_turns or len(user_indices) <= max_short_term_turns:
        return system_messages + conversation

    start = user_indices[-max_short_term_turns]

    return system_messages + conversation[start:]
