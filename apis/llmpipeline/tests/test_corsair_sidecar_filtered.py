"""Filtered Corsair catalog fetch: only configured plugins are requested.

The pipeline used to fetch the full 40k-tool registry on every turn and timed
out after 60s, so configured tools never bound. ``fetch_corsair_schemas``
now requests only the configured plugins via ``GET /api/corsair/tools`` and
fails closed with a plugin-named log (timeout versus error status).

Run from ``apis/llmpipeline``:

    ./venv/bin/python -m pytest tests/test_corsair_sidecar_filtered.py -q
"""

import asyncio
import logging

import httpx
import pytest

from app.features.llm_providers.services import corsair_sidecar_service as service
from app.features.llm_providers.llm_providers_schemas import (
    ToolAction,
    ToolConfig,
)


def _config(tool, *actions):
    return ToolConfig(
        tool=tool,
        actions=[ToolAction(action=action, approval="auto") for action in actions],
    )


def _sidecar_tool(plugin, action):
    path = f"{plugin}.{action}"
    return {
        "path": path,
        "plugin": plugin,
        "description": f"{path} desc",
        "input": {"type": "object", "properties": {}},
    }


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=httpx.Request("GET", "http://sidecar"),
                response=httpx.Response(self.status_code, request=httpx.Request("GET", "http://sidecar")),
            )

    def json(self):
        return self._payload


class _FakeClient:
    """Fake ``httpx.AsyncClient`` recording GET calls and replaying a script."""

    calls: list = []
    behavior = None

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, url, params=None, headers=None):
        _FakeClient.calls.append({"url": url, "params": params})
        behavior = _FakeClient.behavior
        if isinstance(behavior, BaseException):
            raise behavior
        return _FakeResponse(behavior)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    service._corsair_tools_cache.clear()
    _FakeClient.calls = []
    _FakeClient.behavior = {"tools": []}
    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    yield
    service._corsair_tools_cache.clear()


def test_fetch_requests_only_configured_plugins():
    _FakeClient.behavior = {"tools": [_sidecar_tool("github", "api.issues.list")]}

    result = asyncio.run(
        service.fetch_corsair_schemas([_config("github", "api.issues.list")])
    )

    assert _FakeClient.calls[0]["params"] == {"plugins": "github"}
    assert _FakeClient.calls[0]["url"].endswith("/api/corsair/tools")
    assert [tool["name"] for tool in result] == ["github.api.issues.list"]


def test_fetch_dedupes_and_sorts_plugins_and_caches_per_set():
    _FakeClient.behavior = {
        "tools": [
            _sidecar_tool("github", "api.issues.list"),
            _sidecar_tool("gmail", "api.messages.list"),
        ]
    }

    configs = [
        _config("Gmail", "api.messages.list"),
        _config("github", "api.issues.list"),
        _config("github", "api.issues.get"),
    ]
    first = asyncio.run(service.fetch_corsair_schemas(configs))
    second = asyncio.run(service.fetch_corsair_schemas(configs))

    assert _FakeClient.calls[0]["params"] == {"plugins": "github,gmail"}
    assert len(_FakeClient.calls) == 1
    assert [tool["name"] for tool in first] == [
        "gmail.api.messages.list",
        "github.api.issues.list",
    ]
    assert second == first


def test_extra_plugin_tools_do_not_widen_candidates():
    _FakeClient.behavior = {
        "tools": [
            _sidecar_tool("github", "api.issues.list"),
            _sidecar_tool("gmail", "api.messages.list"),
        ]
    }

    result = asyncio.run(
        service.fetch_corsair_schemas([_config("github", "api.issues.list")])
    )

    assert _FakeClient.calls[0]["params"] == {"plugins": "github"}
    assert [tool["name"] for tool in result] == ["github.api.issues.list"]


def test_timeout_fails_closed_and_names_plugin(caplog):
    _FakeClient.behavior = httpx.TimeoutException("timed out")

    with caplog.at_level(logging.WARNING):
        result = asyncio.run(
            service.fetch_corsair_schemas([_config("github", "api.issues.list")])
        )

    assert result == []
    assert any(
        "timeout" in record.message.lower() and "github" in record.message
        for record in caplog.records
    )


def test_http_error_fails_closed_and_names_status(monkeypatch, caplog):
    _FakeClient.behavior = {"tools": []}

    async def failing_get(self, url, params=None, headers=None):
        _FakeClient.calls.append({"url": url, "params": params})
        raise httpx.HTTPStatusError(
            "boom",
            request=httpx.Request("GET", url),
            response=httpx.Response(500, request=httpx.Request("GET", url)),
        )

    monkeypatch.setattr(_FakeClient, "get", failing_get)

    with caplog.at_level(logging.WARNING):
        result = asyncio.run(
            service.fetch_corsair_schemas([_config("github", "api.issues.list")])
        )

    assert result == []
    assert any(
        "HTTP 500" in record.message and "github" in record.message
        for record in caplog.records
    )


def test_connection_error_fails_closed_and_names_kind(caplog):
    _FakeClient.behavior = httpx.ConnectError("connection refused")

    with caplog.at_level(logging.WARNING):
        result = asyncio.run(
            service.fetch_corsair_schemas([_config("github", "api.issues.list")])
        )

    assert result == []
    assert any(
        "connection error" in record.message.lower() and "github" in record.message
        for record in caplog.records
    )


def test_empty_configs_make_no_http_call():
    result = asyncio.run(service.fetch_corsair_schemas([]))

    assert result == []
    assert _FakeClient.calls == []


def test_cache_evicts_oldest_plugin_set(monkeypatch):
    monkeypatch.setattr(service, "_CORSAIR_TOOLS_CACHE_MAX_SETS", 2)
    _FakeClient.behavior = {"tools": []}

    async def fetch(*plugins):
        return await service.fetch_corsair_schemas(
            [_config(plugin, "api.x.y") for plugin in plugins]
        )

    asyncio.run(fetch("github"))
    asyncio.run(fetch("gmail"))
    asyncio.run(fetch("slack"))
    asyncio.run(fetch("github"))

    assert len(_FakeClient.calls) == 4
    assert [call["params"] for call in _FakeClient.calls] == [
        {"plugins": "github"},
        {"plugins": "gmail"},
        {"plugins": "slack"},
        {"plugins": "github"},
    ]
