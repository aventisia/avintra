"""#975: streamed OpenAI speech over the shared pool, against a local server."""

from __future__ import annotations

import asyncio
import datetime
import ipaddress
import ssl
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fastapi import HTTPException

from app.core import http_clients
from app.core.config import settings
from app.features.auth.authenticated_user import User
from app.features.litellm.core.credentials import CredentialResolution
from app.features.litellm.core.schemas import TTSRequest
from app.features.litellm.tts import litellm_tts_provider as tts_provider
from app.features.litellm.tts.litellm_tts_provider import LiteLLMTTSProvider

AUDIO = b"\x00\x01\x02\x03"


class _Speech(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        self.server.peers.append(self.client_address)
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Length", str(len(AUDIO)))
        self.end_headers()
        self.wfile.write(AUDIO)

    def log_message(self, *_args):
        pass


def _self_signed_context(folder) -> ssl.SSLContext:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
        .sign(key, hashes.SHA256())
    )
    pem = folder / "server.pem"
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + certificate.public_bytes(serialization.Encoding.PEM)
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem)
    return context


@contextmanager
def _speech_server(monkeypatch, tls: ssl.SSLContext | None = None):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Speech)
    server.peers = []
    if tls:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
    server.handle_error = lambda *_args: None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"{'https' if tls else 'http'}://127.0.0.1:{server.server_port}/v1"
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(http_clients, "_async_httpx_client", None)
    monkeypatch.setattr(tts_provider, "validate_model", lambda *args: None)
    monkeypatch.setattr(LiteLLMTTSProvider, "_post_usage", lambda *args: None)
    monkeypatch.setattr(
        tts_provider,
        "resolve_credentials",
        lambda *args, **kwargs: CredentialResolution(kwargs={"api_key": "oa-key", "api_base": url}),
    )
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _speak(*providers: LiteLLMTTSProvider) -> list[bytes]:
    user = User(
        user_id=uuid.uuid4(),
        username="tts-975",
        email="tts-975@example.com",
        roles=["User"],
        tenant_id=uuid.uuid4(),
    )
    request = TTSRequest(
        provider="openai",
        model="tts-1",
        input="Hello there.",
        voice_id="alloy",
        credential_name="my-openai",
    )

    async def scenario():
        try:
            return [
                b"".join([chunk async for chunk in provider.stream_synthesize(request, user)])
                for provider in providers
            ]
        finally:
            await http_clients.async_httpx_client().aclose()

    return asyncio.run(scenario())


def test_openai_sentences_share_one_connection_also_after_a_handover(monkeypatch):
    first_agent, next_agent = LiteLLMTTSProvider(), LiteLLMTTSProvider()

    with _speech_server(monkeypatch) as server:
        spoken = _speak(first_agent, first_agent, next_agent)

    assert spoken == [AUDIO] * 3
    assert len(server.peers) == 3
    assert len(set(server.peers)) == 1


def test_openai_stream_reaches_a_self_signed_address_when_verification_is_off(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "SSL_VERIFY", False)

    with _speech_server(monkeypatch, _self_signed_context(tmp_path)):
        assert _speak(LiteLLMTTSProvider()) == [AUDIO]


def test_openai_stream_rejects_a_self_signed_address_when_verification_is_on(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "SSL_VERIFY", True)

    with _speech_server(monkeypatch, _self_signed_context(tmp_path)) as server:
        with pytest.raises(HTTPException):
            _speak(LiteLLMTTSProvider())

    assert server.peers == []
