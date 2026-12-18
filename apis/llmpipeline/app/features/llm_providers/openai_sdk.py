# OpenAI adapter: the one place that builds the official OpenAI client for text, embeddings, speech and images.
from __future__ import annotations

from openai import AsyncOpenAI

from app.core.config import settings
from app.features.llm_providers.llm_providers_utils import extract_error_message

GENERATION_TIMEOUT_SECONDS = 600.0
EMBEDDING_TIMEOUT_SECONDS = 300.0


def build_client(api_key: str | None, base_url: str | None, timeout: float) -> AsyncOpenAI:
    # IMPORTANT NOTE: retries stay off; the hand-written calls had none and a retry would repeat a billed request.
    client = AsyncOpenAI(
        api_key=api_key or "",
        base_url=(base_url or settings.OPENAI_API_URL).rstrip("/"),
        timeout=timeout,
        max_retries=0,
    )
    # IMPORTANT NOTE: the library reads OPENAI_ORG_ID and OPENAI_PROJECT_ID from the environment; never send the platform's to a customer URL.
    client.organization = None
    client.project = None
    return client


def readable_error(error: Exception, api_key: str | None) -> str:
    message = extract_error_message(error)
    if api_key and api_key in message:
        message = message.replace(api_key, "[hidden]")
    return message


class OpenAICallError(Exception):
    """A failed OpenAI call whose message is safe to show and whose status the callers read."""

    def __init__(self, message: str, status_code: int | None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def call_error(error: Exception, api_key: str | None) -> OpenAICallError:
    return OpenAICallError(readable_error(error, api_key), getattr(error, "status_code", None))


def finish_reason_of(response_data: dict) -> str:
    status = response_data.get("status")
    if status == "incomplete":
        reason = (response_data.get("incomplete_details") or {}).get("reason")
        return "content_filter" if reason == "content_filter" else "length"
    return "stop"
