import base64
import contextlib
import time
from typing import AsyncGenerator

import httpx
from fastapi import HTTPException

from app.core.byok_usage_manager import ByokUsageManager
from app.core.config import settings
from app.core.credit_manager import CreditManagerService
from app.core.logger import logger
from app.core.vault_credential_manager import VaultCredentialManager
from app.features.auth.authenticated_user import User
from app.features.elevenlabs_provider import sdk as elevenlabs_sdk
from app.features.litellm.core.credentials import is_byok, resolve_credential_name
from app.features.tts_providers.tts_providers_base import BaseTextToSpeechProvider
from app.features.tts_providers.tts_providers_manager import list_active_tts_jobs
from app.features.tts_providers.tts_providers_schema import (
    TTSProviderRequest,
    TTSProviderResponse,
    TTSProviderStreamChunk,
)

TTS_MODEL_MAP = {
    "eleven_v3": "ElevenLabsV3",
    "eleven_multilingual_v2": "ElevenLabsMultilingualV2",
    "eleven_multilingual_v3": "ElevenLabsMultilingualV3",
    "eleven_turbo_v2": "ElevenLabsTurboV2",
    "eleven_flash_v2": "ElevenLabsFlashV2",
    "eleven_english_v2": "ElevenLabsEnglishV2",
}


class ElevenLabsTTSProvider(BaseTextToSpeechProvider):
    async def synthesize(
        self,
        tts_request: TTSProviderRequest,
        user: User,
    ) -> TTSProviderResponse:
        logger.debug(f"[NO STREAMING] ElevenLabs TTS | model={tts_request.model}")

        base_response = self._create_initial_response(tts_request)
        start_time = time.perf_counter()
        api_key = None
        try:
            api_base, api_key = self._credentials(tts_request, user)
            audio_bytes = await elevenlabs_sdk.synthesize(
                {"api_key": api_key, "api_base": api_base},
                tts_request.model,
                tts_request.input,
                tts_request.voice_id or "",
                tts_request.speed or 1.0,
            )
            audio_base64 = base64.b64encode(audio_bytes).decode("utf-8")
            return self._create_final_response(
                tts_request,
                base_response,
                start_time,
                audio_base64,
                user.access_token,
                space_id=user.space_id,
            )
        except Exception as error:
            message = elevenlabs_sdk.readable_error(error, api_key)
            logger.error(
                "ElevenLabs TTS failed | model=%s | error=%s",
                tts_request.model,
                message,
            )
            base_response.status = "failed"
            base_response.error = message
            return base_response

    async def stream_synthesis(
        self,
        tts_request: TTSProviderRequest,
        job_id: str,
        user: User,
    ) -> AsyncGenerator[str, None]:
        logger.debug(f"[STREAMING] ElevenLabs TTS | model={tts_request.model}")

        base_response = self._create_initial_response(tts_request)
        start_time = time.perf_counter()
        api_key = None
        try:
            api_base, api_key = self._credentials(tts_request, user)
            stream = elevenlabs_sdk.stream_speech(
                {"api_key": api_key, "api_base": api_base},
                tts_request.model,
                tts_request.input,
                tts_request.voice_id or "",
                tts_request.speed or 1.0,
                timeout=httpx.Timeout(None),
            )
            full_audio_bytes = bytearray()
            async with contextlib.aclosing(stream) as chunks:
                async for chunk in chunks:
                    if job_id not in list_active_tts_jobs():
                        logger.debug(f"TTS streaming cancelled | job={job_id}")
                        break
                    full_audio_bytes.extend(chunk)
                    chunk_base64 = base64.b64encode(chunk).decode("utf-8")
                    chunk_obj = TTSProviderStreamChunk(
                        provider=tts_request.provider,
                        model=tts_request.model,
                        request_id=job_id,
                        output=chunk_base64,
                        is_final=False,
                        ref_id=tts_request.ref_id,
                        ref_type=tts_request.ref_type,
                        action=tts_request.action,
                    )
                    yield chunk_obj.model_dump_json() + "\n"

            final_audio_base64 = base64.b64encode(full_audio_bytes).decode("utf-8")
            final_response = self._create_final_response(
                tts_request,
                base_response,
                start_time,
                final_audio_base64,
                user.access_token,
                space_id=user.space_id,
            )
            yield final_response.model_dump_json() + "\n"
        except Exception as error:
            message = elevenlabs_sdk.readable_error(error, api_key)
            logger.error(
                "ElevenLabs TTS stream failed | request_id=%s | model=%s | error=%s",
                job_id,
                tts_request.model,
                message,
            )
            yield base64.b64encode(message.encode()).decode() + "\n"

    def _credentials(
        self,
        req: TTSProviderRequest,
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
                capability="tts",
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
            task="elevenlabs_tts",
            jwt=user.access_token,
        ):
            raise HTTPException(400, "Insufficient credits")
        return settings.ELEVENLABS_API_URL, settings.ELEVENLABS_API_KEY

    def _create_initial_response(self, req: TTSProviderRequest) -> TTSProviderResponse:
        return TTSProviderResponse(
            provider=req.provider,
            model=req.model,
            status="processing",
            output="",
            stream=req.stream,
            credential_name=req.credential_name,
            ref_id=req.ref_id,
            ref_type=req.ref_type,
            ref_name=req.ref_name,
            action=req.action,
            error=None,
        )

    def _create_final_response(
        self,
        req: TTSProviderRequest,
        base_response: TTSProviderResponse,
        start_time: float,
        audio_base64: str,
        jwt: str,
        space_id: str = None,
    ) -> TTSProviderResponse:
        end_time = time.perf_counter()

        base_response.status = "completed"
        base_response.output = audio_base64
        base_response.time_taken = round(end_time - start_time, 2)
        base_response.token_count = len(req.input)

        if not is_byok(req.credential_name):
            try:
                credit_manager = CreditManagerService()
                service_type = TTS_MODEL_MAP.get(req.model)
                if not service_type:
                    raise ValueError(f"Unsupported TTS model: {req.model}")
                credit_usage = {
                    "ServiceType": service_type,
                    "ConsumedUnit": base_response.token_count,
                    "RefType": req.ref_type,
                    "RefId": req.ref_id,
                    "RefName": req.ref_name,
                    "Action": req.action,
                    "TriggeredByAgent": req.ref_name,
                }
                credit_manager.post_credit_usage(
                    task="elevenlabs_tts",
                    request=[credit_usage],
                    jwt=jwt,
                )
                logger.debug(f"TTS credit usage posted | ref_id={req.ref_id}")
            except Exception as error:
                logger.warning(
                    "Failed to post TTS credit usage | error=%s",
                    type(error).__name__,
                )
        else:
            try:
                byok_manager = ByokUsageManager()
                service_type = TTS_MODEL_MAP.get(req.model)
                if not service_type:
                    raise ValueError(f"Unsupported TTS model: {req.model}")
                credential_name = resolve_credential_name(
                    req.credential_name,
                    jwt=jwt,
                    provider=req.provider,
                    model=req.model,
                    capability="tts",
                )
                byok_usage = {
                    "ServiceType": service_type,
                    "Provider": req.provider,
                    "Model": req.model,
                    "ConsumedUnit": base_response.token_count,
                    "UnitType": "Characters",
                    "CredentialName": credential_name,
                    "RefType": req.ref_type,
                    "RefId": req.ref_id,
                    "RefName": req.ref_name,
                    "Action": req.action,
                    "TriggeredByAgent": req.ref_name,
                    "SpaceId": space_id,
                }
                byok_manager.post_byok_usage(
                    task="elevenlabs_tts",
                    request=[byok_usage],
                    jwt=jwt,
                )
                logger.debug(f"TTS BYOK usage posted | ref_id={req.ref_id}")
            except Exception as error:
                logger.error(
                    "Failed to post TTS BYOK usage | error=%s",
                    type(error).__name__,
                )

        return base_response
