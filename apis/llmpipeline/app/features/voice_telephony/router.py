"""WebSocket entrypoint for Twilio Media Streams on one phone leg."""

from __future__ import annotations

import asyncio
import json

import jwt
from fastapi import APIRouter
from starlette.websockets import WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.core.logger import logger
from app.features.auth.audience import jwt_audience

from .bridge import CALLER_SIDE, HUMAN_SIDE, TelephonyBridge, TransferClaims

TRANSFER_TOKEN_SCOPE = "voice-telephony"
CLOSE_UNAUTHORIZED = 4401
CLOSE_BAD_REQUEST = 4400
START_TIMEOUT_SECONDS = 10.0

router = APIRouter()


@router.websocket("/v2/voice/telephony/stream")
async def telephony_stream(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        start = await _wait_for_start(websocket)
        if start is None:
            await websocket.close(code=CLOSE_BAD_REQUEST)
            return

        claims = _claims_from_start(websocket, start)
        if claims is None:
            await websocket.close(code=CLOSE_UNAUTHORIZED)
            return

        await TelephonyBridge(websocket, claims, start["streamSid"]).run()
    except WebSocketDisconnect:
        logger.warning("[voice-telephony] Twilio socket dropped mid-transfer")
    except Exception:
        logger.exception("[voice-telephony] bridge failed")
    finally:
        try:
            await websocket.close()
        except RuntimeError:
            return


async def _wait_for_start(websocket: WebSocket) -> dict | None:
    deadline = asyncio.get_running_loop().time() + START_TIMEOUT_SECONDS
    while True:
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            return None
        try:
            event = json.loads(
                await asyncio.wait_for(websocket.receive_text(), timeout=remaining)
            )
        except TimeoutError:
            return None
        except ValueError:
            logger.warning("[voice-telephony] ignored a malformed gateway frame")
            continue
        if not isinstance(event, dict):
            continue
        if event.get("event") == "start":
            start = event.get("start")
            return start if isinstance(start, dict) else None
        if event.get("event") == "stop":
            return None


def _claims_from_start(websocket: WebSocket, start: dict) -> TransferClaims | None:
    media_format = start.get("mediaFormat") or {}
    if (
        media_format.get("encoding") not in ("audio/x-mulaw", "mulaw")
        or int(media_format.get("sampleRate") or 0) != 8000
    ):
        logger.warning("[voice-telephony] unsupported media format")
        return None

    token = (start.get("customParameters") or {}).get("token")
    try:
        payload = verify_transfer_token(token or "")
    except jwt.InvalidTokenError:
        logger.warning("[voice-telephony] rejected transfer token")
        return None

    side = str(payload.get("side") or "")
    if side not in (HUMAN_SIDE, CALLER_SIDE):
        logger.warning("[voice-telephony] rejected unknown transfer side")
        return None

    room_name = str(payload.get("room_name") or "")
    caller_identity = str(payload.get("caller_identity") or "")
    if not room_name or not caller_identity:
        logger.warning("[voice-telephony] transfer token is missing its room binding")
        return None

    transfer_id = str(payload.get("transfer_id") or "")
    if side == HUMAN_SIDE and not transfer_id:
        logger.warning("[voice-telephony] human transfer token is missing its transfer id")
        return None

    return TransferClaims(
        tenant_id=str(payload.get("tntid") or ""),
        conversation_id=str(payload.get("conversation_id") or ""),
        room_name=room_name,
        transfer_id=transfer_id,
        caller_identity=caller_identity,
        side=side,
    )


def verify_transfer_token(token: str) -> dict:
    """Decodes a transfer credential minted by WorkspaceAPIs for one human leg."""

    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=["HS512"],
        audience=jwt_audience(),
        issuer=jwt_audience(),
    )
    if payload.get("scope") != TRANSFER_TOKEN_SCOPE:
        raise jwt.InvalidTokenError("Transfer credential scope is invalid.")
    return payload
