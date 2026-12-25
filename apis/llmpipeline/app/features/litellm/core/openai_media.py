# OpenAI speech and image calls for the LiteLLM feature, served by the official OpenAI library.
from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Mapping

import httpx
from openai import BadRequestError, OpenAIError

from app.features.llm_providers.openai_sdk import GENERATION_TIMEOUT_SECONDS, OpenAICallError, build_client, call_error
from app.features.litellm.text_generation.openai_text import output_text, responses_input

IMAGE_REQUEST_TIMEOUT_SECONDS = 300.0
_IMAGE_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


def _client(credentials: Mapping, timeout: float):
    api_key = credentials.get("api_key")
    return build_client(api_key, credentials.get("api_base"), timeout), api_key


async def transcribe(credentials: Mapping, model: str, file: tuple[str, bytes, str], language: str | None):
    client, api_key = _client(credentials, GENERATION_TIMEOUT_SECONDS)
    kwargs = {"model": model, "file": file}
    if language:
        kwargs["language"] = language
    try:
        async with client:
            return await client.audio.transcriptions.create(**kwargs)
    except OpenAIError as error:
        raise call_error(error, api_key) from error


async def synthesize(credentials: Mapping, model: str, input: str, voice: str, speed: float) -> bytes:
    client, api_key = _client(credentials, GENERATION_TIMEOUT_SECONDS)
    try:
        async with client:
            response = await client.audio.speech.create(model=model, input=input, voice=voice, speed=speed)
            return response.content
    except OpenAIError as error:
        raise call_error(error, api_key) from error


async def stream_speech(
    credentials: Mapping,
    model: str,
    input: str,
    voice: str,
    speed: float,
    http_client: httpx.AsyncClient,
    timeout: httpx.Timeout,
) -> AsyncGenerator[bytes, None]:
    """Yield raw 24 kHz mono s16le PCM as it arrives, over the caller's shared pool."""

    api_key = credentials.get("api_key")
    # IMPORTANT NOTE: the client is deliberately left open; closing it would close the shared pool.
    client = build_client(api_key, credentials.get("api_base"), timeout, http_client)
    try:
        async with client.audio.speech.with_streaming_response.create(
            model=model, input=input, voice=voice, speed=speed, response_format="pcm"
        ) as response:
            async for chunk in response.iter_bytes():
                yield chunk
    # IMPORTANT NOTE: a reply cut mid-stream raises httpx's own error, whose text can repeat bytes the address sent.
    except (OpenAIError, httpx.HTTPError) as error:
        failure = call_error(error, api_key)
        # IMPORTANT NOTE: OpenAI echoes a masked key, which makes redaction hide the whole message; the status still says what failed.
        if failure.message == "[hidden]" and failure.status_code:
            failure = OpenAICallError(f"Error code: {failure.status_code}", failure.status_code)
        # IMPORTANT NOTE: the raw error repeats the reply, so it must not travel as the cause into server tracebacks.
        raise failure from None


def _rejects_options(error: BadRequestError, options: dict) -> bool:
    if not options:
        return False
    text = f"{error.param or ''} {error.message}".lower()
    return any(name in text for name in options)


async def image(
    credentials: Mapping,
    model: str,
    prompt: str,
    size: str | None,
    quality: str | None,
    references: list[tuple[str, bytes]] | None,
):
    client, api_key = _client(credentials, IMAGE_REQUEST_TIMEOUT_SECONDS)
    options = {key: value for key, value in (("size", size), ("quality", quality)) if value}

    async def call(extra: dict):
        if references:
            files = [(f"reference-{index}.{_IMAGE_EXTENSIONS.get(mime, 'png')}", raw, mime) for index, (mime, raw) in enumerate(references, 1)]
            return await client.images.edit(model=model, prompt=prompt, n=1, image=files if len(files) > 1 else files[0], **extra)
        return await client.images.generate(model=model, prompt=prompt, n=1, **extra)

    try:
        async with client:
            try:
                return await call(options)
            except BadRequestError as error:
                # IMPORTANT NOTE: size and quality support varies by image model; a request that works without them must not fail because of them.
                if not _rejects_options(error, options):
                    raise
                return await call({})
    except OpenAIError as error:
        raise call_error(error, api_key) from error


async def text_answer(credentials: Mapping, model: str, content: list[dict]) -> tuple[str, int, int]:
    client, api_key = _client(credentials, IMAGE_REQUEST_TIMEOUT_SECONDS)
    try:
        async with client:
            response = await client.responses.create(model=model, input=responses_input([{"role": "user", "content": content}]), store=False)
    except OpenAIError as error:
        raise call_error(error, api_key) from error
    data = response.model_dump(mode="json")
    usage = data.get("usage") or {}
    return output_text(data), usage.get("input_tokens", 0) or 0, usage.get("output_tokens", 0) or 0
