# LiteLLM-backed Speech-to-Text provider.
#
# STT supports both BYOK (a caller-supplied credential id) and the platform's
# environment credentials. The provider/model are validated with the same
# helpers used by Text Generation and Embeddings. Platform credits apply only
# for non-BYOK requests; BYOK requests are billed against the caller's own
# provider account.
from __future__ import annotations

import asyncio
import base64
import io
import time
import wave

from fastapi import HTTPException
from pydub import AudioSegment

from app.core.logger import log_exception, logger
from app.features.auth.authenticated_user import User
from app.utils.errors import short_provider_reason
from app.utils.file_converter_utils import file_to_base64

from ..core.background_usage import post_in_background
from ..core.credit_utils import (
    build_byok_entry,
    check_sufficient_credits,
    post_byok_usage,
    post_credit_usage,
    should_record_byok,
)
from ..core.credentials import is_byok, resolve_credential_name
from ..core.litellm_service import litellm_service
from ..core.provider_registry import (
    get_credit_service_type,
    normalize_provider,
    should_post_usage,
    validate_model,
    validate_provider,
)
from ..core.schemas import STTRequest, STTResponse
from .stt_base import BaseSpeechToTextProvider


def _audio_bytes_from_data_uri(data_uri: str) -> bytes:
    """Decode a `data:<mime>;base64,<content>` URI into raw audio bytes."""
    try:
        header, b64 = data_uri.split(",", 1)
    except ValueError:
        raise HTTPException(status_code=400, detail="Audio input is not a valid data URI.")
    if ";base64" not in header:
        raise HTTPException(status_code=400, detail="Audio input is not base64-encoded.")
    return base64.b64decode(b64)


_AUDIO_UPLOAD_TYPES = {
    "audio/webm": ("webm", "audio/webm"),
    "video/webm": ("webm", "audio/webm"),
    "audio/ogg": ("ogg", "audio/ogg"),
    "audio/mp4": ("mp4", "audio/mp4"),
    "video/mp4": ("mp4", "audio/mp4"),
    "audio/wav": ("wav", "audio/wav"),
    "audio/mpeg": ("mp3", "audio/mpeg"),
    "audio/flac": ("flac", "audio/flac"),
    "audio/aac": ("aac", "audio/aac"),
}


def _upload_name_and_type(data_uri: str) -> tuple[str, str]:
    mime = data_uri.split(",", 1)[0].removeprefix("data:").split(";", 1)[0].strip().lower()
    extension, content_type = _AUDIO_UPLOAD_TYPES.get(mime, ("wav", "audio/wav"))
    return f"audio.{extension}", content_type


def _audio_duration_seconds(data_uri: str) -> float:
    """Return audio duration in seconds; WAV is read directly, anything else via pydub."""
    try:
        _, b64 = data_uri.split(",", 1)
        raw = base64.b64decode(b64)
        try:
            with wave.open(io.BytesIO(raw)) as wav:
                return wav.getnframes() / wav.getframerate()
        except Exception:
            audio = AudioSegment.from_file(io.BytesIO(raw))
            return len(audio) / 1000.0
    except Exception as e:
        raise ValueError(f"Failed to process audio: {e}")


class LiteLLMSTTProvider(BaseSpeechToTextProvider):
    """STT provider that delegates to LiteLLM's `atranscription`."""

    def __init__(self) -> None:
        # IMPORTANT NOTE: a voice call reuses one provider instance, so the credit
        # preflight runs once per call; usage still posts for every utterance.
        self._credit_checked: set[str] = set()

    async def transcribe(self, stt_request: STTRequest, user: User) -> STTResponse:
        """Transcribe audio using BYOK or the platform's environment credentials.

        A real credential name means those credentials are fetched from the
        vault and used exclusively. Otherwise the request runs on the platform's
        environment credentials and platform credits apply.
        """
        start_time = time.perf_counter()

        # IMPORTANT NOTE: Studio voice settings store the provider as
        # "googlegemini"; LiteLLM only accepts "gemini".
        stt_request.provider = normalize_provider(stt_request.provider)
        # Validate the provider/model with the request's credential mode.
        validate_provider(stt_request.provider, stt_request.credential_name)
        validate_model(stt_request.provider, stt_request.model, stt_request.credential_name)

        if not is_byok(stt_request.credential_name):
            await asyncio.to_thread(self._check_platform_credits, stt_request, user)

        try:
            # Normalize URL / local path / data URI into a base64 data URI, then
            # decode to raw bytes for the LiteLLM multipart audio upload.
            data_uri = file_to_base64(stt_request.input)
            audio_bytes = _audio_bytes_from_data_uri(data_uri)
            filename, content_type = _upload_name_and_type(data_uri)

            # Delegate the actual transcription to the LiteLLM transport.
            transcription_result = await litellm_service.transcribe(
                stt_request.provider,
                stt_request.model,
                file=audio_bytes,
                filename=filename,
                content_type=content_type,
                language=stt_request.language,
                credential_name=stt_request.credential_name,
                user=user,
            )
        except HTTPException:
            # Pass through provider-requested errors (e.g. 400 validation).
            raise
        except Exception as exc:
            # Normalize unexpected provider failures into a friendly 502.
            log_exception(logger, exc, "[LLM-STT] transcription error")
            raise HTTPException(
                status_code=502,
                detail=f"The speech provider rejected the recording: {short_provider_reason(exc)}",
            )

        # Extract the transcript text and build the response.
        transcript_text = getattr(transcription_result, "text", None) or ""
        response = self._final_response(stt_request, start_time, transcript_text, data_uri)
        if response.duration_seconds is not None:
            post_in_background(self._post_usage, stt_request, response.duration_seconds, user)
        return response

    def _check_platform_credits(self, stt_request: STTRequest, user: User) -> None:
        """Verify the request is eligible for platform-credit billing.

        Only platform-keyed requests are billed against the platform, so the
        platform account must have sufficient credits to proceed.
        """
        key = f"{stt_request.provider}|{stt_request.credential_name or ''}"
        if key in self._credit_checked:
            return
        check_sufficient_credits(stt_request.credential_name, stt_request.provider, user.access_token)
        self._credit_checked.add(key)

    def _final_response(
        self,
        stt_request: STTRequest,
        start_time: float,
        transcript_text: str,
        data_uri: str,
    ) -> STTResponse:
        """Build the completed STT response.

        The audio duration is used both for the response metadata and as the
        billable unit count sent to the credit service.
        """
        response = STTResponse(
            provider=stt_request.provider,
            model=stt_request.model,
            output=transcript_text,
            status="completed",
            stream=False,
            credential_name=stt_request.credential_name,
            time_taken=round(time.perf_counter() - start_time, 2),
            ref_id=stt_request.ref_id,
            ref_type=stt_request.ref_type,
            ref_name=stt_request.ref_name,
            action=stt_request.action,
        )
        # IMPORTANT NOTE: the transcript is already paid for at the provider, so a recording whose
        # length cannot be measured (no ffmpeg) is returned without usage instead of failing. The
        # length comes from the audio already uploaded, never from fetching the input again.
        try:
            audio_duration_seconds = _audio_duration_seconds(data_uri)
        except ValueError as exc:
            logger.warning(f"STT audio duration unavailable, usage not recorded | error={exc}")
            return response
        response.duration_seconds = audio_duration_seconds
        response.token_count = audio_duration_seconds
        return response

    def _post_usage(self, stt_request: STTRequest, audio_duration_seconds: float, user: User) -> None:
        access_token = user.access_token
        space_id = user.space_id
        # Post credit usage only for platform-keyed requests.
        if should_post_usage(stt_request.credential_name):
            try:
                post_credit_usage(stt_request, stt_request.provider, "service", audio_duration_seconds, access_token, space_id)
            except Exception as exc:
                # Billing is best-effort: the transcription already succeeded, so a
                # failed posting must not turn it into an error response.
                logger.warning(f"Failed to post STT credit usage | error={exc}")
        # Post BYOK usage for caller's own key requests.
        if should_record_byok(stt_request.credential_name):
            try:
                # Resolve the vault credential name for attribution.
                resolved_name = resolve_credential_name(
                    stt_request.credential_name,
                    user,
                    provider=stt_request.provider,
                    model=stt_request.model,
                    capability="stt",
                )
                service = get_credit_service_type(stt_request.provider, stt_request.model, "service")
                if service:
                    entry = build_byok_entry(
                        service,
                        stt_request.provider,
                        stt_request.model,
                        audio_duration_seconds,
                        "Seconds",
                        stt_request.credential_name,
                        stt_request.ref_type,
                        stt_request.ref_id,
                        stt_request.ref_name,
                        stt_request.action,
                        triggered_by_agent=stt_request.ref_name,
                        space_id=space_id,
                        display_name=resolved_name,
                    )
                    post_byok_usage(stt_request.provider, [entry], access_token)
            except Exception as exc:
                logger.error(f"Failed to post STT BYOK usage | error={exc}")
