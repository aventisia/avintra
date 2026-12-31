import json
from typing import Any, AsyncIterator, Iterator

from fastapi import HTTPException
from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessageChunk, BaseMessage, BaseMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_openrouter import ChatOpenRouter as ChatOpenRouterBase
from langchain_openrouter.chat_models import (
    _convert_chunk_to_message_chunk,
    _create_stream_generation_info,
    _create_usage_metadata,
    _strip_internal_kwargs,
)
from openrouter.utils.eventstreaming import stream_events, stream_events_async

from app.core.config import settings
from app.core.credit_manager import CreditManagerService
from app.core.logger import logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.langgraph.providers.anthropic_provider import HOME_CHAT_ACTION
from app.features.langgraph.providers.model_families import openrouter_supports_effort
from app.features.litellm.core.credentials import is_byok, resolve_platform_api_credentials
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.llm_providers.openrouter.sdk import _model_name

_HOME_CHAT_EFFORTS = ("low", "medium", "high")


def normalize_openrouter_model_id(model: str) -> str:
    """Return the bare OpenRouter model ID for a catalog or API model ID."""

    return _model_name(model)


def _is_server_tool(tool: Any) -> bool:
    return isinstance(tool, dict) and str(tool.get("type", "")).startswith("openrouter:")


def _decode_raw_chunk(raw: str) -> dict[str, Any]:
    payload = json.loads(raw)
    data = payload.get("data") if isinstance(payload, dict) else None
    return data if isinstance(data, dict) else {}


class OpenRouterChatModel(ChatOpenRouterBase):
    """ChatOpenRouter that keeps server tools and streamed web-search annotations."""

    def bind_tools(
        self,
        tools,
        *,
        tool_choice: dict | str | bool | None = None,
        strict: bool | None = None,
        parallel_tool_calls: bool | None = None,
        **kwargs: Any,
    ):
        if parallel_tool_calls is not None:
            kwargs["parallel_tool_calls"] = parallel_tool_calls
        formatted_tools = [
            tool if _is_server_tool(tool) else convert_to_openai_tool(tool, strict=strict)
            for tool in tools
        ]
        function_tools = [
            formatted
            for tool, formatted in zip(tools, formatted_tools)
            if not _is_server_tool(tool)
        ]
        if tool_choice is not None and tool_choice:
            if tool_choice == "any":
                tool_choice = "required"
            if isinstance(tool_choice, str) and tool_choice not in (
                "auto",
                "none",
                "required",
            ):
                tool_choice = {"type": "function", "function": {"name": tool_choice}}
            if isinstance(tool_choice, bool):
                if len(function_tools) > 1:
                    raise ValueError(
                        "tool_choice can only be True when there is one function tool. Received "
                        f"{len(function_tools)} function tools."
                    )
                if not function_tools:
                    raise ValueError(
                        "tool_choice can only be True when a function tool is provided."
                    )
                tool_name = function_tools[0]["function"]["name"]
                tool_choice = {"type": "function", "function": {"name": tool_name}}
            kwargs["tool_choice"] = tool_choice
        return super().bind(tools=formatted_tools, **kwargs)

    def _chunk_generations(
        self,
        chunk_dict: dict[str, Any],
        state: dict[str, Any],
    ) -> list[tuple[ChatGenerationChunk, Any]]:
        if not chunk_dict.get("choices"):
            if error := chunk_dict.get("error"):
                msg = (
                    "OpenRouter API returned an error during streaming: "
                    f"{error.get('message', str(error))} "
                    f"(code: {error.get('code', 'unknown')})"
                )
                raise ValueError(msg)
            if usage := chunk_dict.get("usage"):
                usage_metadata = _create_usage_metadata(usage)
                response_metadata: dict[str, Any] = {}
                if "cost" in usage:
                    response_metadata["cost"] = usage["cost"]
                if "cost_details" in usage:
                    response_metadata["cost_details"] = usage["cost_details"]
                usage_chunk = AIMessageChunk(
                    content="",
                    usage_metadata=usage_metadata,
                    response_metadata=response_metadata,
                )
                return [(ChatGenerationChunk(message=usage_chunk), None)]
            return []

        choice = chunk_dict["choices"][0]
        default_chunk_class: type[BaseMessageChunk] = state["default_chunk_class"]
        terminal_generation_info: dict[str, Any] = state["terminal_generation_info"]
        message_chunk = _convert_chunk_to_message_chunk(chunk_dict, default_chunk_class)
        generation_info: dict[str, Any] = {}
        if choice.get("finish_reason"):
            candidate_generation_info = _create_stream_generation_info(
                chunk_dict, choice, self.model_name
            )
            generation_info.update(
                {
                    key: value
                    for key, value in candidate_generation_info.items()
                    if key not in terminal_generation_info
                }
            )
            terminal_generation_info.update(generation_info)
        logprobs = choice.get("logprobs")
        if logprobs:
            generation_info["logprobs"] = logprobs
        if generation_info:
            generation_info["model_provider"] = "openrouter"
            message_chunk = message_chunk.model_copy(
                update={
                    "response_metadata": {
                        **message_chunk.response_metadata,
                        **generation_info,
                    }
                }
            )

        state["default_chunk_class"] = message_chunk.__class__
        chunks = [
            (
                ChatGenerationChunk(
                    message=message_chunk, generation_info=generation_info or None
                ),
                logprobs,
            )
        ]
        # IMPORTANT NOTE: the OpenRouter SDK drops delta.annotations, so the raw stream
        # adds them as a text block the SourceCollector reads.
        annotations = (choice.get("delta") or {}).get("annotations")
        if isinstance(annotations, list) and annotations:
            annotation_chunk = AIMessageChunk(
                content=[{"type": "text", "text": "", "annotations": annotations}]
            )
            chunks.append((ChatGenerationChunk(message=annotation_chunk), None))
        return chunks

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        message_dicts, params = self._create_message_dicts(messages, stop)
        params = {**params, **kwargs, "stream": True}
        if self.stream_usage:
            params["stream_options"] = {"include_usage": True}
        _strip_internal_kwargs(params)

        event_stream = self.client.chat.send(messages=message_dicts, **params)
        state: dict[str, Any] = {
            "default_chunk_class": AIMessageChunk,
            "terminal_generation_info": {},
        }
        try:
            for chunk_dict in stream_events(
                event_stream.response, _decode_raw_chunk, sentinel="[DONE]"
            ):
                if not chunk_dict:
                    continue
                for generation_chunk, logprobs in self._chunk_generations(chunk_dict, state):
                    if run_manager:
                        run_manager.on_llm_new_token(
                            token=generation_chunk.text,
                            chunk=generation_chunk,
                            logprobs=logprobs,
                        )
                    yield generation_chunk
        finally:
            event_stream.close()

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        message_dicts, params = self._create_message_dicts(messages, stop)
        params = {**params, **kwargs, "stream": True}
        if self.stream_usage:
            params["stream_options"] = {"include_usage": True}
        _strip_internal_kwargs(params)

        event_stream = await self.client.chat.send_async(messages=message_dicts, **params)
        state: dict[str, Any] = {
            "default_chunk_class": AIMessageChunk,
            "terminal_generation_info": {},
        }
        try:
            async for chunk_dict in stream_events_async(
                event_stream.response, _decode_raw_chunk, sentinel="[DONE]"
            ):
                if not chunk_dict:
                    continue
                for generation_chunk, logprobs in self._chunk_generations(chunk_dict, state):
                    if run_manager:
                        await run_manager.on_llm_new_token(
                            token=generation_chunk.text,
                            chunk=generation_chunk,
                            logprobs=logprobs,
                        )
                    yield generation_chunk
        finally:
            await event_stream.close()


def _home_chat_effort(
    llm_request: LLMRequest, *, apply_reasoning_effort: bool = False
) -> str | None:
    if llm_request.is_voice_agent or apply_reasoning_effort:
        return llm_request.reasoning_effort
    if (
        getattr(llm_request, "action", None) != HOME_CHAT_ACTION
        or not openrouter_supports_effort(llm_request.model)
    ):
        return None
    effort = (llm_request.reasoning_effort or "").strip().lower()
    return effort if effort in _HOME_CHAT_EFFORTS else None


def create_openrouter_model(
    llm_request: LLMRequest,
    user: User,
    *,
    apply_reasoning_effort: bool = False,
) -> OpenRouterChatModel:
    """
    Create OpenRouter chat model using BYOK or platform credentials.
    """

    # Resolved credentials used to initialize the model
    resolved_api_key: str | None = None
    resolved_base_url: str | None = None

    # Use user-provided credentials when BYOK is enabled
    if is_byok(llm_request.credential_name):

        # Initialize vault credential client
        vault_credential_manager = VaultCredentialManager()

        logger.debug(
            "Fetching OpenRouter BYOK credentials. credential_name=%s",
            llm_request.credential_name,
        )

        # Retrieve credentials from the vault credential
        credential = vault_credential_manager.get_vault_credential_secret_by_name(
            credential=llm_request.credential_name,
            jwt=user.access_token,
            env_type=user.env_type,
            tenant_id=str(user.tenant_id) if user.tenant_id else None,
            space_id=user.space_id,
            model_call=True,
            provider="openrouter",
            model=llm_request.model,
            capability="text",
        )

        # Validate credential exists
        if not credential:
            logger.error(
                "OpenRouter BYOK credentials not found. credential_name=%s",
                llm_request.credential_name,
            )

            raise HTTPException(
                status_code=400,
                detail="Unable to retrieve OpenRouter credentials.",
            )

        # Extract credential values
        credential_data = credential.get("data", {})

        # Resolve user API credentials
        resolved_api_key = credential_data.get("ApiKey")
        resolved_base_url = (
            credential_data.get("Url")
            or settings.OPENROUTER_API_URL
        )

        # Validate API key exists
        if not resolved_api_key:
            logger.error(
                "OpenRouter API key missing in BYOK credentials."
            )

            raise HTTPException(
                status_code=400,
                detail="OpenRouter API key is missing.",
            )

        logger.debug(
            "OpenRouter BYOK credentials loaded successfully."
        )

    else:

        # Initialize credit manager
        credit_manager = CreditManagerService()

        # Validate user credits before using platform resources
        has_credit = credit_manager.has_sufficient_credits(
            task="openrouter",
            jwt=user.access_token,
        )

        # Stop request when credits are insufficient
        if not has_credit:
            logger.warning(
                "Insufficient OpenRouter credits. user=%s",
                user.username,
            )

            raise HTTPException(
                status_code=400,
                detail="Insufficient credits to continue.",
            )

        # Load platform credentials
        resolved_api_key, resolved_base_url = resolve_platform_api_credentials("openrouter", user)

        # Validate platform configuration
        if not resolved_api_key or not resolved_base_url:
            logger.error(
                "OpenRouter platform configuration is missing."
            )

            raise HTTPException(
                status_code=400,
                detail="OpenRouter configuration is incomplete.",
            )

    # Create OpenRouter model client
    # Tool binding and structured output are applied later inside LangGraph nodes.
    effort = _home_chat_effort(
        llm_request, apply_reasoning_effort=apply_reasoning_effort
    )
    return OpenRouterChatModel(
        model=normalize_openrouter_model_id(llm_request.model),
        max_tokens=llm_request.max_output_tokens,
        stream_usage=True,
        api_key=resolved_api_key,
        base_url=resolved_base_url,
        reasoning={"effort": effort} if effort else None,
    )
