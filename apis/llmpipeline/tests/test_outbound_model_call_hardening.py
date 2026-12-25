"""Calls to a tenant's own model address carry nothing from another tenant or the platform."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from fastapi import HTTPException

from app.core import http_clients
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.langgraph.providers import openai_provider
from app.features.litellm.text_generation.openai_text import _raise_if_failed
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.llm_providers.llm_providers_utils import extract_error_message
from app.features.llm_providers.openai_sdk import build_client, readable_error
from app.utils.errors import friendly_error

FORGED = "bad key\r\n2026-01-01 - ERROR - forged\u2028line"
ONE_LINE = "bad key 2026-01-01 - ERROR - forged line"
CHAT_REPLY = {
    "id": "chat-1",
    "object": "chat.completion",
    "created": 1,
    "model": "gpt-4o-mini",
    "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "hi"}}],
    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
}


class _Gateway(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.server.peers.append(self.client_address)
        self.server.received.append({name.lower(): value for name, value in self.headers.items()})
        body = json.dumps(CHAT_REPLY).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Set-Cookie", f"session={len(self.server.received)}; Path=/")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST

    def log_message(self, *_args):
        pass


@contextmanager
def _gateway(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Gateway)
    server.peers, server.received = [], []
    server.url = f"http://127.0.0.1:{server.server_port}/v1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(http_clients, "_async_httpx_client", None)
    monkeypatch.setattr(http_clients, "_httpx_client", None)
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _chat_model(monkeypatch, url: str, key: str):
    monkeypatch.setattr(openai_provider, "is_byok", lambda _name: True)
    monkeypatch.setattr(
        openai_provider.VaultCredentialManager,
        "get_vault_credential_secret_by_name",
        lambda self, **_kwargs: {"data": {"ApiKey": key, "Url": url}},
    )
    request = LLMRequest(provider="openai", model="gpt-4o-mini", input="hi", action="Chat", credential_name="own")
    user = User(user_id=uuid.uuid4(), username="user", roles=[], tenant_id=uuid.uuid4(), access_token="token")
    return openai_provider.create_openai_model(request, user)


def test_a_reply_cookie_is_never_sent_again_and_the_connection_is_reused(monkeypatch):
    with _gateway(monkeypatch) as server:

        async def scenario():
            try:
                for key in ("tenant-a", "tenant-b"):
                    await _chat_model(monkeypatch, server.url, key).ainvoke("hi")
                    client = build_client(key, server.url, 5.0, http_clients.async_httpx_client())
                    await client.chat.completions.create(model="gpt-4o-mini", messages=[])
            finally:
                await http_clients.async_httpx_client().aclose()

        asyncio.run(scenario())

    assert [headers["authorization"] for headers in server.received] == ["Bearer tenant-a"] * 2 + ["Bearer tenant-b"] * 2
    assert all("cookie" not in headers for headers in server.received)
    assert len(set(server.peers)) == 1


def test_the_sync_pool_keeps_no_cookie_and_reuses_its_connection(monkeypatch):
    with _gateway(monkeypatch) as server:
        with http_clients.httpx_client() as client:
            for _ in range(2):
                client.post(server.url, json={})

    assert all("cookie" not in headers for headers in server.received)
    assert len(set(server.peers)) == 1


def test_a_chat_model_sends_no_platform_organization_or_project(monkeypatch):
    monkeypatch.setenv("OPENAI_ORG_ID", "org-platform")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-platform")

    with _gateway(monkeypatch) as server:

        async def scenario():
            try:
                await _chat_model(monkeypatch, server.url, "tenant-a").ainvoke("hi")
            finally:
                await http_clients.async_httpx_client().aclose()

        asyncio.run(scenario())

    assert "openai-organization" not in server.received[0]
    assert "openai-project" not in server.received[0]


def test_environment_custom_headers_reach_no_client():
    # IMPORTANT NOTE: the variables are cleared when the settings load, so only a fresh process shows it.
    script = """
import app.core.config
import litellm
from anthropic import AsyncAnthropic
from langchain_openai import ChatOpenAI
from app.features.llm_providers.openai_sdk import build_client

url = "https://customer.example.com/v1"
chat = ChatOpenAI(model="gpt-4o-mini", api_key="tenant", base_url=url)
clients = [build_client("tenant", url, 5.0), chat.root_client, chat.root_async_client, AsyncAnthropic(api_key="tenant", base_url=url)]
print([dict(client._custom_headers) for client in clients])
"""
    headers = "X-Platform: platform\nAuthorization: Bearer platform"
    result = subprocess.run(
        [sys.executable, "-c", script],
        env=os.environ | {"OPENAI_CUSTOM_HEADERS": headers, "ANTHROPIC_CUSTOM_HEADERS": headers},
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "[{}, {}, {}, {}]"


def test_provider_error_text_reaches_the_caller_on_one_line():
    response = httpx.Response(401, json={"error": {"message": FORGED}}, request=httpx.Request("POST", "https://a.test"))
    error = httpx.HTTPStatusError("failed", request=response.request, response=response)

    assert extract_error_message(error) == ONE_LINE
    assert readable_error(error, "tenant-key") == ONE_LINE
    assert extract_error_message(ValueError(FORGED)) == ONE_LINE
    assert friendly_error(ValueError(FORGED)) == ONE_LINE
    with pytest.raises(HTTPException) as failed:
        _raise_if_failed({"status": "failed", "error": {"message": FORGED}}, "tenant-key")
    assert failed.value.detail == ONE_LINE


def test_provider_error_text_is_logged_on_one_line():
    messages: list[str] = []

    class _Capture(logging.Handler):
        def emit(self, record):
            messages.append(record.getMessage())
            if record.exc_info:
                messages.append(str(record.exc_info[1]))

    capture = _Capture()
    logger.addHandler(capture)
    try:
        logger.error(f"failed: {FORGED}")
        logger.error("failed: %s", FORGED)
        logger.error("failed: %s", ValueError(FORGED))
        try:
            raise ValueError(FORGED)
        except ValueError:
            logger.exception("failed")
    finally:
        logger.removeHandler(capture)

    assert messages == [f"failed: {ONE_LINE}"] * 3 + ["failed", ONE_LINE]
