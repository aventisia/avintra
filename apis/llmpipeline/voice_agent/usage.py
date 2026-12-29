"""Meter one voice call's provider usage and its response latency.

Realtime providers report ``RealtimeModelMetrics`` per response: text and audio
tokens are accumulated for BYOK consumption and the last response's time-to-first-token
and duration are kept for the assistant message they belong to. A streaming
speech-to-text provider reports ``STTMetrics`` with the audio seconds it billed;
the batch STT posts its own usage inside the LiteLLM provider. Usage whose post
fails stays pending and is retried with the next flush.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from livekit.agents import metrics

from app.core.byok_usage_manager import ByokUsageManager
from app.core.logger import logger
from app.features.litellm.core.credit_utils import (
    build_byok_entry,
    post_byok_usage,
    post_credit_usage,
    should_record_byok,
)
from app.features.litellm.core.provider_registry import (
    get_credit_service_type,
    should_post_usage,
)
from app.features.litellm.core.schemas import STTRequest

from .events import milliseconds
from .metadata import VoiceJobClaims
from .realtime_adapters import normalize_realtime_provider


@dataclass
class _PendingUsage:
    tokens: int = 0
    session_seconds: float = 0.0

    def add(self, other: _PendingUsage) -> None:
        self.tokens += other.tokens
        self.session_seconds += other.session_seconds


@dataclass
class RealtimeCallTokens:
    """Token totals of one call's realtime replies, kept across agent handovers."""

    input_tokens: int = 0
    output_tokens: int = 0
    has_unreported_reply: bool = False
    models: list[str] = field(default_factory=list)

    def add(self, event: Any, model: str = "") -> None:
        collected = getattr(event, "metrics", event)
        if not isinstance(collected, metrics.RealtimeModelMetrics):
            return
        input_tokens = max(collected.input_tokens, 0)
        output_tokens = max(collected.output_tokens, 0)
        if not input_tokens and not output_tokens:
            self.has_unreported_reply = True
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        if model and model not in self.models:
            self.models.append(model)

    def as_usage(self) -> dict[str, Any] | None:
        if not self.input_tokens and not self.output_tokens:
            return None
        return {
            "inputTokens": self.input_tokens,
            "outputTokens": self.output_tokens,
            "isPartial": self.has_unreported_reply,
            "models": self.models,
        }


class RealtimeUsageRecorder:
    """Accumulate realtime provider usage and post it without breaking the call."""

    def __init__(self, claims: VoiceJobClaims, agent_settings: dict) -> None:
        realtime = agent_settings.get("realtime") or {}
        self._claims = claims
        self._agent_name = str(agent_settings.get("agentName") or "")
        self._flow_id = str(agent_settings.get("flowId") or claims.flow_id)
        self._provider = normalize_realtime_provider(realtime.get("provider"))
        self.model = str(realtime.get("model") or "")
        self._credential_name = realtime.get("credentialName") or None
        self._pending = _PendingUsage()
        self._response_timing: dict[str, int] | None = None

    def set_agent_settings(self, agent_settings: dict) -> None:
        """Attribute usage reported from now on to the agent that produced it."""

        self._agent_name = str(agent_settings.get("agentName") or "")
        self._flow_id = str(agent_settings.get("flowId") or self._claims.flow_id)

    def on_metrics_collected(self, event: Any) -> None:
        collected = getattr(event, "metrics", event)
        if not isinstance(collected, metrics.RealtimeModelMetrics):
            return

        input_details = collected.input_token_details
        output_details = collected.output_token_details
        for count in (
            input_details.text_tokens,
            input_details.audio_tokens,
            output_details.text_tokens,
            output_details.audio_tokens,
        ):
            self._pending.tokens += max(count, 0)
        # IMPORTANT NOTE: session_duration is reported per response for
        # session-billed providers, so it accumulates like the usage collector.
        self._pending.session_seconds += max(collected.session_duration, 0.0)

        if collected.duration > 0:
            self._response_timing = {"duration_ms": milliseconds(collected.duration)}
            # IMPORTANT NOTE: Gemini reports ttft as -1; it has no response-start event.
            if collected.ttft >= 0:
                self._response_timing["ttft_ms"] = milliseconds(collected.ttft)

    def take_response_timing(self) -> dict[str, int] | None:
        """Return the latency of the response that just finished, once."""

        timing = self._response_timing
        self._response_timing = None
        return timing

    def discard_response_timing(self) -> None:
        """Drop provider timing that arrived after its turn was persisted."""

        self._response_timing = None

    async def flush(self) -> None:
        """Post everything consumed since the last flush; never raise."""

        usage = self._pending
        self._pending = _PendingUsage()
        entries = self._entries(usage)
        if not entries:
            return

        try:
            posted = await asyncio.to_thread(
                ByokUsageManager().post_byok_usage,
                task=self._provider,
                request=entries,
                jwt=self._claims.worker_token,
            )
        except Exception:
            posted = False
            logger.exception(
                "[voice-agent] BYOK usage post failed conversation=%s",
                self._claims.conversation_id,
            )
        if posted is False:
            self._pending.add(usage)

    def _entries(self, usage: _PendingUsage) -> list[dict]:
        if not should_record_byok(self._credential_name):
            return []

        entries: list[dict] = []
        if usage.tokens:
            entries.append(self._entry(usage.tokens, "Tokens"))
        if usage.session_seconds:
            entries.append(self._entry(round(usage.session_seconds, 2), "Seconds"))
        return entries

    def _entry(self, consumed_units: float, unit_type: str) -> dict:
        # IMPORTANT NOTE: no realtime credit service exists yet, so BYOK rows use
        # AgentExecutionTime with the provider unit; add a realtime service type
        # when platform realtime rates are defined.
        return build_byok_entry(
            "AgentExecutionTime",
            self._provider,
            self.model,
            consumed_units,
            unit_type,
            self._credential_name,
            "Agent",
            self._flow_id,
            self._agent_name,
            "AgentExecution",
            self._agent_name or None,
            self._claims.space_id or None,
        )


class StreamingSTTUsageRecorder:
    """Post the audio seconds a streaming STT provider billed for one call.

    Only ``streamed`` metrics are counted: the batch path is metered by the
    LiteLLM STT provider that actually ran the transcription.
    """

    def __init__(self, claims: VoiceJobClaims, request: STTRequest) -> None:
        self._claims = claims
        self._request = request
        self._audio_seconds = 0.0

    def on_metrics_collected(self, event: Any) -> None:
        collected = getattr(event, "metrics", event)
        if not isinstance(collected, metrics.STTMetrics) or not collected.streamed:
            return
        self._audio_seconds += max(collected.audio_duration, 0.0)

    async def flush(self) -> None:
        """Post everything billed since the last flush; never raise."""

        pending = self._audio_seconds
        self._audio_seconds = 0.0
        seconds = round(pending, 2)
        if seconds <= 0:
            return

        try:
            posted = await asyncio.to_thread(self._post, seconds)
        except Exception:
            posted = False
            logger.exception(
                "[voice-agent] streaming speech-to-text usage post failed conversation=%s",
                self._claims.conversation_id,
            )
        if posted is False:
            self._audio_seconds += pending

    def _post(self, seconds: float) -> bool | None:
        request = self._request
        space_id = self._claims.space_id or None

        if should_post_usage(request.credential_name):
            return post_credit_usage(
                request,
                request.provider,
                "service",
                seconds,
                self._claims.worker_token,
                space_id,
            )

        if not should_record_byok(request.credential_name):
            return

        service = get_credit_service_type(request.provider, request.model, "service")
        # IMPORTANT NOTE: a model without a credit service type records nothing,
        # like the batch STT provider; raising here would retry the same seconds
        # on every flush.
        if not service:
            return None

        entry = build_byok_entry(
            service,
            request.provider,
            request.model,
            seconds,
            "Seconds",
            request.credential_name,
            request.ref_type,
            request.ref_id,
            request.ref_name,
            request.action,
            request.ref_name,
            space_id,
        )
        return post_byok_usage(request.provider, [entry], self._claims.worker_token)
