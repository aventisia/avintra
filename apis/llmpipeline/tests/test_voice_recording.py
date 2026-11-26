"""Consent-gated call recording contracts and egress request shape."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import UUID

import pytest
from livekit.api import EncodedFileType

from app.core.config import settings
from voice_agent import recording
from voice_agent.metadata import VoiceJobClaims

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"


def _claims(recording_consent: bool = False) -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id=CONVERSATION_ID,
        mode="live",
        space_id="",
        env_type="dev",
        worker_token="token",
        recording_consent=recording_consent,
    )


def test_recording_requires_both_the_setting_and_consent():
    assert recording.should_record({"callRecording": True}, _claims(True)) is True
    assert recording.should_record({"callRecording": True}, _claims(False)) is False
    assert recording.should_record({"callRecording": False}, _claims(True)) is False
    assert recording.should_record({}, _claims(True)) is False


def test_recording_blob_matches_the_workspace_path():
    assert (
        recording.recording_blob_name(_claims())
        == "11111111-1111-1111-1111-111111111111/55555555-5555-5555-5555-555555555555.ogg"
    )


def test_azure_destination_reads_a_connection_string(monkeypatch):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "DefaultEndpointsProtocol=https;AccountName=voice;AccountKey=secret;EndpointSuffix=core.windows.net",
    )

    upload = recording.azure_upload()

    assert upload is not None
    assert upload.account_name == "voice"
    assert upload.account_key == "secret"
    assert upload.container_name == "voice-recordings"


def test_azure_upload_rejects_custom_endpoint(monkeypatch):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret;EndpointSuffix=core.chinacloudapi.cn",
    )
    assert recording.azure_upload() is None

    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1",
    )
    assert recording.azure_upload() is None

    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret",
    )
    assert recording.azure_upload() is not None


def test_missing_storage_keeps_calls_usable(monkeypatch):
    monkeypatch.setattr(settings, "AZURE_BLOB_STORAGE_CONNECTION_STRING", "")

    assert recording.build_egress_request("voice-room", _claims()) is None


def test_egress_request_records_audio_only_at_the_conversation_path(monkeypatch):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret",
    )

    request = recording.build_egress_request("voice-room", _claims())

    assert request is not None
    assert request.room_name == "voice-room"
    assert request.audio_only is True
    assert request.file.file_type == EncodedFileType.OGG
    assert request.file.filepath == recording.recording_blob_name(_claims())
    assert request.file.azure.container_name == "voice-recordings"


def test_start_recording_skips_without_consent(monkeypatch):
    monkeypatch.setattr(
        recording,
        "build_egress_request",
        lambda *_args: pytest.fail("egress must not start without consent"),
    )

    assert (
        asyncio.run(
            recording.start_recording(
                "voice-room",
                _claims(recording_consent=False),
                {"callRecording": True},
            )
        )
        is None
    )


def test_start_recording_stops_without_consent(monkeypatch):
    monkeypatch.setattr(
        recording,
        "build_egress_request",
        lambda *_args: pytest.fail("egress must not start when the setting is off"),
    )

    assert (
        asyncio.run(
            recording.start_recording(
                "voice-room",
                _claims(recording_consent=True),
                {"callRecording": False},
            )
        )
        is None
    )


class _FakeEgressService:
    def __init__(self) -> None:
        self.started = []

    async def start_room_composite_egress(self, request):
        self.started.append(request)
        return SimpleNamespace(egress_id="egress-1")

    async def stop_egress(self, request):
        self.stopped = request
        return SimpleNamespace()


class _FakeLiveKitAPI:
    last_instance: "_FakeLiveKitAPI | None" = None

    def __init__(self, **_kwargs) -> None:
        self.egress = _FakeEgressService()
        _FakeLiveKitAPI.last_instance = self

    async def __aenter__(self) -> "_FakeLiveKitAPI":
        return self

    async def __aexit__(self, *_exc) -> bool:
        return False


def test_start_recording_uses_egress_after_consent(monkeypatch):
    monkeypatch.setattr(recording, "LiveKitAPI", _FakeLiveKitAPI)
    monkeypatch.setattr(recording, "build_egress_request", lambda *_args: "egress-request")
    monkeypatch.setattr(settings, "LIVEKIT_HTTP_URL", "http://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "secret")

    active = asyncio.run(
        recording.start_recording(
            "voice-room",
            _claims(recording_consent=True),
            {"callRecording": True},
        )
    )

    assert active is not None
    assert active.egress_id == "egress-1"
    assert _FakeLiveKitAPI.last_instance is not None
    assert _FakeLiveKitAPI.last_instance.egress.started == ["egress-request"]
