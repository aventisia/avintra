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


NO_REPLY_TEXT = "The assistant did not produce an answer to that. Please try again."


def create_model_node(
    model: BaseChatModel,
    skill_prompt: str | None = None,
    max_short_term_turns: int | None = None,
    stream: bool = True,
    reply_fallback: bool = False,
):
    """
    Build an async model invocation node for a LangGraph chat workflow.

    The returned node reads ``state["messages"]`` and
    ``state["system_prompt"]``, calls the model, and appends the resulting
    ``AIMessage`` to the conversation. When tools are bound to ``model`` the
    response may contain ``tool_calls`` and the graph can route the result to a
    tool execution node.

    Args:
        model: The chat model to invoke.
        skill_prompt: Optional system prompt fragment describing selected
            skills. It is appended to the turn's ``system_prompt`` from graph
            state, and the model receives exactly one leading system message.
        max_short_term_turns: Optional cap on the number of most recent
            conversation turns (user+assistant) sent to the model. ``None`` or
            ``0`` means no limit.
        stream: Stream tokens through the model so callers can react before
            the full answer exists. Structured-output runnables return parsed
            objects instead of token chunks, so they keep the non-streaming path.
        reply_fallback: Give a turn that ends with no text a plain sentence, so
            the chat never shows a blank reply.
    """

    async def call_model(state: ChatState):
        messages = without_search_blocks(
            _apply_short_term_window(state["messages"], max_short_term_turns)
        )

        system_prompt = _merge_prompts(state.get("system_prompt"), skill_prompt)
        if system_prompt:
            messages = [SystemMessage(content=system_prompt), *messages]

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
            if reply_fallback:
                response = _with_reply_text(response, state["messages"])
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


def _with_reply_text(response: AIMessage, messages) -> AIMessage:
    # IMPORTANT NOTE: a model can end a turn with thinking blocks only, or with nothing, after a
    # tool error. The chat then shows a blank bubble and the checkpoint keeps the text-less turn
    # in every later request, so the turn gets a plain sentence instead.
    if response.tool_calls or response.text.strip() or _turn_has_text(messages):
        return response
    logger.warning(
        "Model returned no reply text. stop_reason=%s invalid_tool_calls=%d",
        response.response_metadata.get("stop_reason") or response.response_metadata.get("finish_reason"),
        len(response.invalid_tool_calls),
    )
    return response.model_copy(update={"content": NO_REPLY_TEXT})


def _turn_has_text(messages) -> bool:
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            return False
        if isinstance(message, AIMessage) and message.text.strip():
            return True
    return False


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


def _merge_prompts(*prompts: str | None) -> str | None:
    """Join the turn's instructions with the skill fragment into one prompt."""

    sections = [prompt.strip() for prompt in prompts if prompt and prompt.strip()]
    return "\n\n".join(sections) or None


def _apply_short_term_window(messages, max_short_term_turns: int | None) -> list:
    """
    Return a message list limited to the most recent ``max_short_term_turns`` turns.

    A turn starts at a user (``HumanMessage``) message. System messages are
    dropped: the model node supplies exactly one from ``system_prompt``. Older
    turns are dropped without summarization. ``None`` or ``0`` means no limit.
    """

    conversation = [m for m in messages if not isinstance(m, SystemMessage)]

    user_indices = [
        index for index, message in enumerate(conversation) if isinstance(message, HumanMessage)
    ]

    # Nothing to trim without a limit or when the conversation already fits within the window.
    if not max_short_term_turns or len(user_indices) <= max_short_term_turns:
        return conversation

    start = user_indices[-max_short_term_turns]

    return conversation[start:]
