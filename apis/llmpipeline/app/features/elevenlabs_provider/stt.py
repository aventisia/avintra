import asyncio
import base64
import contextlib
import io
import json
import time

from elevenlabs import AudioFormat, CommitStrategy, RealtimeEvents
from fastapi import HTTPException
from pydub import AudioSegment

from app.core.byok_usage_manager import ByokUsageManager
from app.core.config import settings
from app.core.credit_manager import CreditManagerService
from app.core.logger import logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.elevenlabs_provider import sdk as elevenlabs_sdk
from app.features.litellm.core.credentials import is_byok, resolve_credential_name
from app.features.stt_providers.stt_providers_base import BaseSpeechToTextProvider
from app.features.stt_providers.stt_providers_manager import active_stt_jobs
from app.features.stt_providers.stt_providers_schema import (
    STTProviderRequest,
    STTProviderResponse,
    STTProviderStreamChunk,
)
from app.utils.file_converter_utils import file_to_base64

STT_MODEL_MAP = {
    "scribe_v2": "ElevenLabsScribeV2",
    "scribe_v2_realtime": "ElevenLabsScribeV2Realtime",
    "scribe_v1": "ElevenLabsScribeV1",
}

_REALTIME_SAMPLE_RATE = 16000
_REALTIME_CHUNK_BYTES = 800_000
_REALTIME_CHUNK_DELAY_SECONDS = 0.05
_REALTIME_EVENT_QUEUE_SIZE = 256
_REALTIME_SETTLE_SECONDS = 5.0
_REALTIME_REPLY_TIMEOUT_SECONDS = 20.0


class ElevenLabsSTTProvider(BaseSpeechToTextProvider):
    async def transcribe(
        self,
        stt_request: STTProviderRequest,
        user: User,
    ) -> STTProviderResponse:
        logger.debug(f"[NO STREAMING] ElevenLabs STT | model={stt_request.model}")

        base_response = self._create_initial_response(stt_request)
        start_time = time.perf_counter()
        api_key = None
        try:
            api_base, api_key = self._credentials(stt_request, user)
            audio_file = self._audio_file(stt_request.input)
            result = await elevenlabs_sdk.transcribe(
                {"api_key": api_key, "api_base": api_base},
                stt_request.model,
                audio_file,
                stt_request.language,
            )
            transcript = getattr(result, "text", "") or ""
            return self._create_final_response(
                req=stt_request,
                base_response=base_response,
                start_time=start_time,
                transcript=transcript,
                jwt=user.access_token,
                space_id=user.space_id,
            )
        except Exception as error:
            message = elevenlabs_sdk.readable_error(error, api_key)
            logger.error(
                "ElevenLabs STT failed | model=%s | error=%s",
                stt_request.model,
                message,
            )
            base_response.status = "failed"
            base_response.error = message
            return base_response

    async def stream_transcription(
        self,
        stt_request: STTProviderRequest,
        job_id: str,
        user: User,
    ):
        logger.debug(f"[STREAMING] ElevenLabs STT | model={stt_request.model}")

        base_response = self._create_initial_response(stt_request)
        start_time = time.perf_counter()
        api_key = None
        try:
            api_base, api_key = self._credentials(stt_request, user)
            data_uri = file_to_base64(stt_request.input)
            _, base64_str = data_uri.split(",", 1)
            audio_bytes = base64.b64decode(base64_str)
            if not isinstance(audio_bytes, (bytes, bytearray)):
                raise ValueError("Audio must be bytes")

            full_text = ""
            async with contextlib.aclosing(
                self._realtime_events(stt_request, api_base, api_key, audio_bytes, job_id)
            ) as events:
                async for kind, text in events:
                    if not text:
                        continue
                    if kind == "partial":
                        yield STTProviderStreamChunk(
                            provider=stt_request.provider,
                            model=stt_request.model,
                            request_id=job_id,
                            output=text,
                            is_final=False,
                            ref_id=stt_request.ref_id,
                            ref_type=stt_request.ref_type,
                            action=stt_request.action,
                        ).model_dump_json() + "\n"
                    elif kind == "committed":
                        full_text += text + " "
                        yield STTProviderStreamChunk(
                            provider=stt_request.provider,
                            model=stt_request.model,
                            request_id=job_id,
                            output=text,
                            is_final=True,
                            ref_id=stt_request.ref_id,
                            ref_type=stt_request.ref_type,
                            action=stt_request.action,
                        ).model_dump_json() + "\n"

            final_response = self._create_final_response(
                req=stt_request,
                base_response=base_response,
                start_time=start_time,
                transcript=full_text,
                jwt=user.access_token,
                space_id=user.space_id,
            )
            yield final_response.model_dump_json() + "\n"
        except Exception as error:
            message = elevenlabs_sdk.readable_error(error, api_key)
            logger.error(
                "ElevenLabs STT stream failed | request_id=%s | model=%s | error=%s",
                job_id,
                stt_request.model,
                message,
            )
            yield json.dumps({"error": message, "request_id": job_id}) + "\n"

    async def _realtime_events(
        self,
        stt_request: STTProviderRequest,
        api_base: str,
        api_key: str,
        audio_bytes: bytes,
        job_id: str,
    ):
        client = elevenlabs_sdk.build_client(api_key, api_base)
        options = {
            "model_id": stt_request.model,
            "audio_format": AudioFormat.PCM_16000,
            "sample_rate": _REALTIME_SAMPLE_RATE,
            "commit_strategy": CommitStrategy.MANUAL,
        }
        if stt_request.language:
            options["language_code"] = stt_request.language
        connection = await client.speech_to_text.realtime.connect(options)

        loop = asyncio.get_running_loop()
        events: asyncio.Queue[tuple[str, object]] = asyncio.Queue()
        final_commit_at: float | None = None
        reply_seen = False

        def subscribe(kind: str):
            def handler(data=None):
                nonlocal reply_seen
                if kind == "partial" and events.qsize() >= _REALTIME_EVENT_QUEUE_SIZE:
                    return
                if kind == "committed" and final_commit_at is not None:
                    reply_seen = True
                events.put_nowait((kind, data))

            return handler

        async def send_audio():
            nonlocal final_commit_at
            for offset in range(0, len(audio_bytes), _REALTIME_CHUNK_BYTES):
                chunk = audio_bytes[offset : offset + _REALTIME_CHUNK_BYTES]
                await connection.send(
                    {"audio_base_64": base64.b64encode(chunk).decode()}
                )
                await asyncio.sleep(_REALTIME_CHUNK_DELAY_SECONDS)
            final_commit_at = loop.time()
            await connection.commit()

        send_task: asyncio.Task | None = None
        try:
            connection.on(RealtimeEvents.PARTIAL_TRANSCRIPT, subscribe("partial"))
            connection.on(RealtimeEvents.COMMITTED_TRANSCRIPT, subscribe("committed"))
            connection.on(RealtimeEvents.ERROR, subscribe("error"))
            connection.on(RealtimeEvents.CLOSE, subscribe("close"))

            send_task = asyncio.create_task(send_audio())
            # IMPORTANT NOTE: ElevenLabs also commits on its own about every 36 seconds of audio, and no commit
            # says which request it answers, so read every commit until the session goes quiet or closes.
            committed = False
            refused_commit: object = None
            last_event_at = loop.time()
            while True:
                if send_task.done() and not send_task.cancelled():
                    send_error = send_task.exception()
                    if send_error is not None:
                        raise send_error
                if job_id not in active_stt_jobs:
                    break
                try:
                    kind, data = await asyncio.wait_for(events.get(), timeout=0.25)
                except asyncio.TimeoutError:
                    if send_task.done():
                        quiet = loop.time() - max(last_event_at, final_commit_at or 0.0)
                        if quiet >= (_REALTIME_SETTLE_SECONDS if reply_seen else _REALTIME_REPLY_TIMEOUT_SECONDS):
                            break
                    continue
                last_event_at = loop.time()
                if kind == "partial":
                    yield "partial", _event_text(data)
                elif kind == "committed":
                    committed = True
                    yield "committed", _event_text(data)
                elif kind == "error":
                    # IMPORTANT NOTE: ElevenLabs refuses a final commit when an automatic one has just taken the audio.
                    if not (isinstance(data, dict) and data.get("message_type") == "commit_throttled"):
                        raise elevenlabs_sdk.ElevenLabsCallError(
                            elevenlabs_sdk.readable_error(data, api_key)
                        )
                    refused_commit = data
                    reply_seen = True
                elif kind == "close":
                    break
            if refused_commit is not None and not committed:
                raise elevenlabs_sdk.ElevenLabsCallError(
                    elevenlabs_sdk.readable_error(refused_commit, api_key)
                )
        finally:
            if send_task is not None:
                if not send_task.done():
                    send_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await send_task
            with contextlib.suppress(Exception):
                await connection.close()

    def _credentials(
        self,
        req: STTProviderRequest,
        user: User,
    ) -> tuple[str, str]:
        if is_byok(req.credential_name):
            vault_credential = VaultCredentialManager()
            credential = vault_credential.get_vault_credential_secret_by_name(
                credential=req.credential_name,
                jwt=user.access_token,
                env_type=user.env_type,
                tenant_id=str(user.tenant_id) if user.tenant_id else None,
                space_id=user.space_id,
                model_call=True,
                provider=req.provider,
                model=req.model,
                capability="stt",
            )
            if not credential:
                raise HTTPException(400, "Invalid credential name")
            credential_data = credential.get("data") or credential
            api_base = credential_data.get("Host") or credential_data.get("Url")
            api_key = credential_data.get("ApiKey")
            if not api_base or not api_key:
                raise HTTPException(400, "Invalid credential name")
            return str(api_base), str(api_key)

        credit_manager = CreditManagerService()
        if not credit_manager.has_sufficient_credits(
            task="elevenlabs",
            jwt=user.access_token,
        ):
            raise HTTPException(400, "Insufficient credits")
        return settings.ELEVENLABS_API_URL, settings.ELEVENLABS_API_KEY

    def _audio_file(self, input_value: str) -> tuple[str, bytes, str]:
        data_uri = file_to_base64(input_value)
        header, base64_str = data_uri.split(",", 1)
        mime_type = header.split(";")[0].replace("data:", "")
        return "audio", base64.b64decode(base64_str), mime_type

    def _create_initial_response(self, req: STTProviderRequest) -> STTProviderResponse:
        return STTProviderResponse(
            provider=req.provider,
            model=req.model,
            status="processing",
            output="",
            stream=req.stream,
            language=req.language,
            credential_name=req.credential_name,
            ref_id=req.ref_id,
            ref_type=req.ref_type,
            ref_name=req.ref_name,
            action=req.action,
            error=None,
        )

    def _create_final_response(
        self,
        req: STTProviderRequest,
        base_response: STTProviderResponse,
        start_time: float,
        transcript: str,
        raw_response: dict = None,
        jwt: str = None,
        space_id: str = None,
    ) -> STTProviderResponse:
        end_time = time.perf_counter()

        base_response.status = "completed"
        base_response.output = transcript
        base_response.time_taken = round(end_time - start_time, 2)
        base_response.token_count = self.get_audio_duration(req.input)

        if not is_byok(req.credential_name):
            try:
                credit_manager = CreditManagerService()
                service_type = STT_MODEL_MAP.get(req.model)
                if not service_type:
                    raise ValueError(f"Unsupported STT model: {req.model}")
                credit_usage = {
                    "ServiceType": service_type,
                    "ConsumedUnit": base_response.token_count,
                    "RefType": req.ref_type,
                    "RefId": req.ref_id,
                    "RefName": req.ref_name,
                    "Action": req.action,
                    "TriggeredByAgent": req.ref_name,
                    "SpaceId": space_id,
                }
                credit_manager.post_credit_usage(
                    task="elevenlabs",
                    request=[credit_usage],
                    jwt=jwt,
                )
                logger.debug(f"STT credit usage posted | ref_id={req.ref_id}")
            except Exception as error:
                logger.warning(
                    "Failed to post STT credit usage | error=%s",
                    type(error).__name__,
                )
        else:
            try:
                byok_manager = ByokUsageManager()
                service_type = STT_MODEL_MAP.get(req.model)
                if not service_type:
                    raise ValueError(f"Unsupported STT model: {req.model}")
                credential_name = resolve_credential_name(
                    req.credential_name,
                    jwt=jwt,
                    provider=req.provider,
                    model=req.model,
                    capability="stt",
                )
                byok_usage = {
                    "ServiceType": service_type,
                    "Provider": req.provider,
                    "Model": req.model,
                    "ConsumedUnit": base_response.token_count,
                    "UnitType": "Seconds",
                    "CredentialName": credential_name,
                    "RefType": req.ref_type,
                    "RefId": req.ref_id,
                    "RefName": req.ref_name,
                    "Action": req.action,
                    "TriggeredByAgent": req.ref_name,
                    "SpaceId": space_id,
                }
                byok_manager.post_byok_usage(
                    task="elevenlabs",
                    request=[byok_usage],
                    jwt=jwt,
                )
                logger.debug(f"STT BYOK usage posted | ref_id={req.ref_id}")
            except Exception as error:
                logger.error(
                    "Failed to post STT BYOK usage | error=%s",
                    type(error).__name__,
                )

        return base_response

    def get_audio_duration(self, base64_str: str) -> float:
        try:
            if "," in base64_str:
                base64_str = base64_str.split(",", 1)[1]
            audio_bytes = base64.b64decode(base64_str)
            audio = AudioSegment.from_file(io.BytesIO(audio_bytes))
            return len(audio) / 1000.0
        except Exception as error:
            raise ValueError(f"Failed to process audio: {error}")


def _event_text(data: object) -> str:
    if not isinstance(data, dict):
        return ""
    text = data.get("text", "")
    return text if isinstance(text, str) else ""
