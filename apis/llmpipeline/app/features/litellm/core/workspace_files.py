# Uploads finished video clips into the workspace tenant file storage.
from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.features.auth.authenticated_user import User


def _workspace_api_base() -> str:
    base = (settings.WorkspaceApiBaseUrl or "").rstrip("/")
    if base.endswith("/api"):
        return base
    return f"{base}/api"


async def save_video_to_workspace(raw: bytes, filename: str, user: User) -> str:
    base = _workspace_api_base()
    url = f"{base}/file/upload/single"
    headers = {"Authorization": f"Bearer {user.access_token}"} if user.access_token else {}
    files = {"file": (filename or "video-ai.mp4", raw, "video/mp4")}
    async with httpx.AsyncClient(timeout=300.0) as client:
        response = await client.post(url, files=files, headers=headers)
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="The finished clip could not be saved.")
    try:
        body = response.json()
    except Exception:
        raise HTTPException(status_code=502, detail="The finished clip could not be saved.")
    data = body.get("data") if isinstance(body, dict) else None
    path = data.get("path") if isinstance(data, dict) else None
    if not path:
        raise HTTPException(status_code=502, detail="The finished clip could not be saved.")
    return str(path)
