"""Message building and reading for the Text AI tool loop."""

from __future__ import annotations

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
)

from app.features.langgraph.tools.tool_config_utils import field
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.utils.file_converter_utils import (
    data_uri_mime,
    file_input_filename,
    file_to_base64,
)


def _file_block(file_input: str) -> dict | None:
    data_uri = file_to_base64(file_input)
    if not data_uri or "," not in data_uri:
        return None
    mime_type = data_uri_mime(data_uri)
    encoded = data_uri.split(",", 1)[1]
    if mime_type.startswith("image/"):
        return {"type": "image", "base64": encoded, "mime_type": mime_type}
    return {
        "type": "file",
        "base64": encoded,
        "mime_type": mime_type,
        "filename": file_input_filename(file_input, default="file"),
    }


def build_text_ai_messages(request: LLMRequest) -> list[BaseMessage]:
    messages: list[BaseMessage] = []
    if isinstance(request.input, str):
        messages.append(HumanMessage(content=request.input))
    else:
        for message in request.input:
            role = field(message, "role", "user")
            content = field(message, "content", "")
            if role in ("system", "developer"):
                messages.append(SystemMessage(content=content))
            elif role in ("assistant", "model"):
                messages.append(AIMessage(content=content))
            else:
                messages.append(HumanMessage(content=content))

    if request.files:
        blocks = [
            block
            for file_input in request.files
            if (block := _file_block(file_input)) is not None
        ]
        if blocks:
            last_human = next(
                (message for message in reversed(messages) if isinstance(message, HumanMessage)),
                None,
            )
            if last_human is None:
                messages.append(HumanMessage(content=blocks))
            elif isinstance(last_human.content, str):
                last_human.content = [{"type": "text", "text": last_human.content}, *blocks]
            elif isinstance(last_human.content, list):
                last_human.content = [*last_human.content, *blocks]
            else:
                last_human.content = [*blocks]
    return messages


def message_text(message: BaseMessage) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                if part.get("type") in ("text", "output_text", "input_text") or "text" in part:
                    parts.append(str(part.get("text", "")))
            elif isinstance(part, str):
                parts.append(part)
        return "".join(parts)
    return str(content or "")
