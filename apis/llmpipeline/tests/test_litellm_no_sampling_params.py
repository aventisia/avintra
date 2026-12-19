"""LiteLLM chat completion sends no sampling parameters (#718).

Prompt generation, PII redaction, and the voice consent check all build an
``LLMGenerationRequest`` and call ``LiteLLMService.chat_completion``; the
options handed to ``litellm.acompletion`` must carry neither sampling key,
even when a legacy payload still contains them. The transport and credential
resolver are stubbed: no network, no provider credentials, no vault call.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_litellm_no_sampling_params.py -q
"""
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

from app.features.auth.authenticated_user import User
from app.features.litellm.core import litellm_service as litellm_service_module
from app.features.litellm.core.litellm_service import LiteLLMService
from app.features.litellm.core.schemas import LLMGenerationRequest


def test_chat_completion_sends_no_sampling_params(monkeypatch):
    captured: dict = {}

    async def _acompletion(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(choices=[])

    monkeypatch.setattr(litellm_service_module.litellm, "acompletion", _acompletion)
    monkeypatch.setattr(
        litellm_service_module,
        "resolve_credentials",
        lambda *args, **kwargs: SimpleNamespace(credential_name=None, kwargs={}),
    )

    request = LLMGenerationRequest.model_validate(
        {
            "provider": "openai",
            "model": "gpt-5",
            "input": "hi",
            "temperature": 0.2,
            "top_p": 0.5,
        }
    )
    user = User(
        user_id=uuid.uuid4(),
        username="sampling-tester",
        roles=["User"],
        tenant_id=uuid.uuid4(),
    )

    asyncio.run(
        LiteLLMService().chat_completion(
            request,
            messages=[{"role": "user", "content": "hi"}],
            response_format=None,
            user=user,
        )
    )

    assert "temperature" not in captured
    assert "top_p" not in captured
