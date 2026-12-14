"""Reusable VoiceAgent settings fixtures for the manager-handover tests.

The same shapes travel from WorkspaceAPIs to the worker, so the tests build
them once: a primary with a two-level chain, a pipeline manager, a realtime
manager, a manager with its own voice, and a manager published before engine
keys existed.
"""

from __future__ import annotations

from uuid import UUID

from voice_agent.handover import AGENT_ROLE_MANAGER

FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
MANAGER_FLOW_VERSION_ID = UUID("55555555-5555-5555-5555-555555555555")
MANAGER_FLOW_ID = UUID("66666666-6666-6666-6666-666666666666")
SECOND_MANAGER_FLOW_VERSION_ID = UUID("77777777-7777-7777-7777-777777777777")
SECOND_MANAGER_FLOW_ID = UUID("88888888-8888-8888-8888-888888888888")
TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")


def primary_settings(chain: list[dict] | None = None) -> dict:
    """The resolved primary agent, running on the pipeline engine."""

    return {
        "flowId": str(FLOW_ID),
        "flowVersionId": str(FLOW_VERSION_ID),
        "agentName": "Support Agent",
        "engineMode": "pipeline",
        "llm": {"provider": "openai", "model": "gpt-4o-mini", "credentialName": "openai-key"},
        "stt": {"provider": "openai", "model": "whisper-1", "credentialName": "openai-key"},
        "tts": {"provider": "openai", "model": "tts-1", "credentialName": "openai-key"},
        "realtime": {"provider": "openai", "model": "gpt-4o-realtime", "credentialName": "openai-key"},
        "ttsVoice": {"language": "en", "voice": "alloy", "speed": 1},
        "persona": {"systemPrompt": "You are support."},
        "spokenStyleGuidance": "Be brief.",
        "tools": [],
        "knowledgeBase": {"names": ["support-kb"], "topK": 5},
        "skills": [],
        "memory": {"maxShortTermTurns": 4},
        "variables": {"plan": "free"},
        "pronunciations": [],
        "managerChain": chain or [],
    }


def pipeline_manager(
    *,
    name: str = "Billing Manager",
    flow_id: UUID = MANAGER_FLOW_ID,
    flow_version_id: UUID = MANAGER_FLOW_VERSION_ID,
    chain: list[dict] | None = None,
    voice: str = "onyx",
) -> dict:
    """A manager that keeps the pipeline engine with its own providers and voice."""

    return manager(
        name=name,
        flow_id=flow_id,
        flow_version_id=flow_version_id,
        chain=chain,
        engine_mode="pipeline",
        llm={"provider": "anthropic", "model": "claude-sonnet-4-5", "credentialName": "anthropic-key"},
        stt={"provider": "deepgram", "model": "nova-3", "credentialName": "deepgram-key"},
        tts={"provider": "elevenlabs", "model": "eleven_turbo_v2", "credentialName": "elevenlabs-key"},
        tts_voice={"language": "en", "voice": voice, "speed": 1.1},
    )


def realtime_manager(
    *,
    name: str = "Retention Manager",
    flow_id: UUID = SECOND_MANAGER_FLOW_ID,
    flow_version_id: UUID = SECOND_MANAGER_FLOW_VERSION_ID,
    chain: list[dict] | None = None,
) -> dict:
    """A manager that switches the call to the realtime engine."""

    return manager(
        name=name,
        flow_id=flow_id,
        flow_version_id=flow_version_id,
        chain=chain,
        engine_mode="realtime",
        realtime={
            "provider": "google",
            "model": "gemini-2.0-flash-live",
            "credentialName": "gemini-key",
        },
        tts_voice={"language": "en", "voice": "Puck", "speed": 1},
    )


def manager(
    *,
    name: str,
    flow_id: UUID,
    flow_version_id: UUID,
    chain: list[dict] | None = None,
    engine_mode: str | None = "pipeline",
    llm: dict | None = None,
    stt: dict | None = None,
    tts: dict | None = None,
    realtime: dict | None = None,
    tts_voice: dict | None = None,
) -> dict:
    """One published manager; engine keys stay optional for old payloads."""

    entry: dict = {
        "flowId": str(flow_id),
        "flowVersionId": str(flow_version_id),
        "agentName": name,
        "persona": {"systemPrompt": f"You are {name}."},
        "spokenStyleGuidance": "Be brief and precise.",
        "tools": [{"tool": "billing", "actions": [{"action": "refund"}]}],
        "knowledgeBase": {"names": ["billing-kb"], "topK": 3},
        "skills": ["billing-skill"],
        "memory": {"maxShortTermTurns": 6},
        "variables": {"plan": "pro"},
        "pronunciations": [],
        "managerChain": chain or [],
        "agentRole": AGENT_ROLE_MANAGER,
    }
    if engine_mode is not None:
        entry["engineMode"] = engine_mode
    if llm is not None:
        entry["llm"] = llm
    if stt is not None:
        entry["stt"] = stt
    if tts is not None:
        entry["tts"] = tts
    if realtime is not None:
        entry["realtime"] = realtime
    if tts_voice is not None:
        entry["ttsVoice"] = tts_voice
    return entry


def two_level_chain() -> list[dict]:
    """A pipeline manager that may delegate once more to a realtime manager."""

    second = realtime_manager()
    return [pipeline_manager(chain=[second]), second]


def missing_engine_manager() -> dict:
    """A manager published before engine fields existed."""

    return manager(
        name="Legacy Manager",
        flow_id=MANAGER_FLOW_ID,
        flow_version_id=MANAGER_FLOW_VERSION_ID,
        engine_mode=None,
    )
