"""Regression tests for the custom-tool Python runtime (PR #398).

Covers the runtime defects fixed alongside the review:

- ``_extract_body`` must understand both the raw OpenAPI shape
  (``content.<media>.schema.properties`` as a name map) and the flattened
  shape the .NET ``OpenApiSpecHelpers`` persists (``properties`` as an array
  of ``{name, ...}`` objects, directly on the body or nested under ``schema``).
- ``apply_credential_auth`` must read the backend ``CustomApiTool`` credential
  keys (``headerName``/``parameterName``/``apiKey``/``username``/``password``/
  ``token``) and reject unsupported or incomplete credentials.
- ``resolve_path_template`` / ``path_placeholder_names`` must substitute and
  report ``{placeholder}`` path segments, percent-encoding each value.
- ``validate_public_http_url`` / ``resolve_public_addresses`` must reject
  non-http schemes and hosts that resolve to any non-public address.
- ``execute_operation`` / ``send_capped_request`` must return the standard
  failure envelope for credential, transport, and oversize failures.
- ``load_custom_tools`` must gate operations on per-operation ``is_verified``.

Run from ``apis/llmpipeline``:

    ENV=local ./venv/bin/python -m pytest tests/test_custom_tool_executor.py -q
"""

import asyncio
import ipaddress
import json
import socket
import time
from types import SimpleNamespace
from uuid import uuid4

import httpcore
import httpx
import pytest

from app.features.custom_tools import custom_tool_executor, url_guard
from app.features.custom_tools.vault_credential_client import (
    UnsupportedCredentialTypeError,
    apply_credential_auth,
)
from app.features.custom_tools.custom_tool_executor import (
    MAX_RESPONSE_BYTES,
    ResponseTooLargeError,
    _extract_body,
    build_request_parts,
    execute_operation,
    path_placeholder_names,
    resolve_path_template,
    send_capped_request,
    send_following_redirects,
)
from app.features.custom_tools.custom_tool_executor import MAX_REDIRECTS, RedirectRefusedError
from app.features.custom_tools.custom_tool_loader import load_custom_tools
from app.features.custom_tools.schemas import ToolOperation
from app.features.custom_tools.service import _resolve_operation, execute_tool_test
from app.features.custom_tools.url_guard import (
    UnsafeUrlError,
    validate_public_http_url,
)

_EXECUTOR_MODULE = "app.features.custom_tools.custom_tool_executor"


def test_extract_body_flattened_properties_array():
    """Flattened OpenApiSpecHelpers shape: properties array nested under schema."""
    request_body = {
        "required": True,
        "contentType": "application/json",
        "schema": {
            "type": "object",
            "properties": [
                {"name": "name", "type": "string", "required": True},
                {"name": "age", "type": "integer", "required": False},
            ],
        },
    }
    parameters = {"name": "Ada", "age": 36, "ignored": "x"}

    assert _extract_body(parameters, request_body) == {"name": "Ada", "age": 36}


def test_extract_body_flattened_properties_on_body():
    """Flattened DTO shape: properties array directly on the request body."""
    request_body = {
        "properties": [{"name": "email"}, {"name": "subscribe"}],
        "contentType": "application/json",
    }

    assert _extract_body({"email": "a@b.com", "subscribe": True}, request_body) == {
        "email": "a@b.com",
        "subscribe": True,
    }


def test_extract_body_standard_openapi_object():
    """Raw OpenAPI shape: content -> media -> schema.properties as a name map."""
    request_body = {
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "properties": {"a": {"type": "string"}, "b": {"type": "integer"}},
                }
            }
        }
    }

    assert _extract_body({"a": "1", "b": 2, "c": "drop"}, request_body) == {"a": "1", "b": 2}


def test_extract_body_without_declared_schema_forwards_all():
    """No declared property schema: forward supplied parameters as-is."""
    assert _extract_body({"free": "form"}, {}) == {"free": "form"}


def test_build_request_parts_omits_body_without_declared_request_body():
    operation = ToolOperation(operation_id="op", method="POST", path="/things")

    parts = build_request_parts(operation, {"a": 1})

    assert parts.body is None
    assert parts.query_params == {}


def test_build_request_parts_extracts_declared_body_properties():
    operation = ToolOperation(
        operation_id="op",
        method="POST",
        path="/things",
        request_body={"properties": [{"name": "a"}]},
    )

    assert build_request_parts(operation, {"a": 1, "b": 2}).body == {"a": 1}


def test_build_request_parts_routes_declared_parameters():
    operation = ToolOperation(
        operation_id="op",
        method="GET",
        path="/things/{id}",
        parameters=[
            {"name": "id", "in": "path"},
            {"name": "q", "in": "query"},
            {"name": "X-Trace", "in": "header"},
        ],
    )

    parts = build_request_parts(operation, {"id": 7, "q": "x", "X-Trace": "v"})

    assert parts.path == "/things/7"
    assert parts.query_params == {"q": "x"}
    assert parts.headers == {"X-Trace": "v"}


def test_service_resolves_operation_via_openapi_parser():
    spec = json.dumps({"paths": {"/things/{id}": {"get": {"operationId": "getThing"}}}})

    operation = _resolve_operation(spec, "getThing")

    assert operation.method == "GET"
    assert operation.path == "/things/{id}"


def test_service_resolution_returns_none_for_missing_operation():
    assert _resolve_operation(None, "missing") is None


def test_service_test_returns_failure_envelope_for_unknown_operation():
    result = asyncio.run(
        execute_tool_test(
            base_url="http://api.example.test",
            operation_id="missing",
            open_api_spec=json.dumps({"paths": {"/things": {"get": {"operationId": "getThing"}}}}),
        )
    )

    assert result["success"] is False
    assert result["status_code"] == 400
    assert "missing" in result["body"]


def test_service_test_returns_failure_envelope_for_missing_path_parameter():
    result = asyncio.run(
        execute_tool_test(
            base_url="http://api.example.test",
            operation_id="getThing",
            open_api_spec=json.dumps(
                {"paths": {"/things/{id}": {"get": {"operationId": "getThing"}}}}
            ),
        )
    )

    assert result["success"] is False
    assert result["status_code"] == 400
    assert "id" in result["body"]


def test_apply_credential_auth_api_key_header_uses_backend_keys():
    headers: dict[str, str] = {}
    query: dict = {}
    credential = {"type": "CustomApiTool", "data": {"Type": "ApiKeyHeader", "Parameters": {"headerName": "X-Token", "apiKey": "secret"}}}

    apply_credential_auth(headers, query, credential)

    assert headers == {"X-Token": "secret"}
    assert query == {}


def test_apply_credential_auth_api_key_query_uses_backend_keys():
    headers: dict[str, str] = {}
    query: dict = {}
    credential = {"data": {"Type": "ApiKeyQuery", "Parameters": {"parameterName": "key", "apiKey": "secret"}}}

    apply_credential_auth(headers, query, credential)

    assert query == {"key": "secret"}
    assert headers == {}


def test_apply_credential_auth_basic_and_bearer():
    basic_headers: dict[str, str] = {}
    apply_credential_auth(
        basic_headers,
        {},
        {"data": {"Type": "Basic", "Parameters": {"username": "u", "password": "p"}}},
    )
    assert basic_headers["Authorization"].startswith("Basic ")

    bearer_headers: dict[str, str] = {}
    apply_credential_auth(
        bearer_headers,
        {},
        {"data": {"Type": "Bearer", "Parameters": {"token": "abc"}}},
    )
    assert bearer_headers["Authorization"] == "Bearer abc"


def test_apply_credential_auth_falls_back_to_tool_type():
    headers: dict[str, str] = {}
    apply_credential_auth(headers, {}, {"Parameters": {"token": "abc"}}, fallback_type="Bearer")
    assert headers["Authorization"] == "Bearer abc"


def test_apply_credential_auth_rejects_unknown_type():
    with pytest.raises(UnsupportedCredentialTypeError):
        apply_credential_auth({}, {}, {"data": {"Type": "OAuth2", "Parameters": {}}})


def test_apply_credential_auth_rejects_empty_bearer_token():
    headers: dict[str, str] = {}

    with pytest.raises(UnsupportedCredentialTypeError):
        apply_credential_auth(headers, {}, {"data": {"Type": "Bearer", "Parameters": {}}})

    assert "Authorization" not in headers


def test_apply_credential_auth_ignores_none_type():
    headers: dict[str, str] = {}
    apply_credential_auth(headers, {}, {"data": {"Type": "None", "Parameters": {}}})
    assert headers == {}


def test_path_placeholder_helpers():
    assert path_placeholder_names("/users/{id}/posts/{postId}") == {"id", "postId"}
    assert (
        resolve_path_template("/users/{id}/posts/{postId}", {"id": 7, "postId": "a b"})
        == "/users/7/posts/a%20b"
    )


def test_path_placeholder_encoding_blocks_traversal():
    assert (
        resolve_path_template("/files/{name}", {"name": "../secrets"})
        == "/files/..%2Fsecrets"
    )


def _addrinfo(*addresses: str) -> list[tuple]:
    return [
        (
            socket.AF_INET6 if ":" in address else socket.AF_INET,
            socket.SOCK_STREAM,
            6,
            "",
            (address, 0),
        )
        for address in addresses
    ]


def test_dns_mixed_public_and_private_records_rejected(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port: _addrinfo("93.184.216.34", "10.0.0.5")
    )

    with pytest.raises(UnsafeUrlError):
        validate_public_http_url("http://mixed.example.test/resource")


def test_dns_public_only_records_allowed(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port: _addrinfo("93.184.216.34", "1.1.1.1")
    )

    assert (
        validate_public_http_url("http://public.example.test/resource")
        == "http://public.example.test/resource"
    )


def test_dns_public_nat64_and_ipv4_records_allowed(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda host, port: _addrinfo(
            "64:ff9b::2208:b8bf", "34.8.184.191"
        ),
    )

    assert (
        validate_public_http_url("https://api.elevenlabs.io/v1/models")
        == "https://api.elevenlabs.io/v1/models"
    )


def test_dns_unresolvable_host_rejected(monkeypatch):
    def fail(host, port):
        raise socket.gaierror("name not resolved")

    monkeypatch.setattr(socket, "getaddrinfo", fail)

    with pytest.raises(UnsafeUrlError):
        validate_public_http_url("http://missing.example.test/resource")


def test_dns_resolution_timeout_rejected(monkeypatch):
    def slow(host, port):
        time.sleep(0.5)
        return _addrinfo("93.184.216.34")

    monkeypatch.setattr(socket, "getaddrinfo", slow)
    monkeypatch.setattr(url_guard, "_DNS_TIMEOUT_SECONDS", 0.05)

    with pytest.raises(UnsafeUrlError):
        validate_public_http_url("http://slow.example.test/resource")


def test_async_dns_resolution_timeout_rejected(monkeypatch):
    async def slow(host, port):
        await asyncio.sleep(0.5)
        return _addrinfo("93.184.216.34")

    async def resolve():
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", slow)
        return await url_guard.resolve_public_addresses_async("slow.example.test")

    monkeypatch.setattr(url_guard, "_DNS_TIMEOUT_SECONDS", 0.05)

    with pytest.raises(UnsafeUrlError):
        asyncio.run(resolve())


def test_async_dns_mixed_public_and_private_records_rejected(monkeypatch):
    async def mixed(host, port):
        return _addrinfo("93.184.216.34", "10.0.0.5")

    async def resolve():
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", mixed)
        return await url_guard.resolve_public_addresses_async("mixed.example.test")

    with pytest.raises(UnsafeUrlError):
        asyncio.run(resolve())


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/internal",
        "http://10.0.0.5/internal",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/internal",
        "http://192.168.1.10/admin",
        "http://[::ffff:127.0.0.1]/internal",
        "http://[64:ff9b::7f00:1]/internal",
        "http://[64:ff9b::a00:1]/internal",
        "http://[64:ff9b::a9fe:a9fe]/latest/meta-data",
        "http://100.64.0.1/cgnat",
        "http://224.0.0.1/multicast",
        "http://240.0.0.1/reserved",
    ],
)
def test_validate_public_http_url_blocks_non_public_hosts(url):
    with pytest.raises(UnsafeUrlError):
        validate_public_http_url(url)


@pytest.mark.parametrize("url", ["ftp://example.com/x", "file:///etc/passwd", "/relative"])
def test_validate_public_http_url_blocks_non_http_schemes(url):
    with pytest.raises(UnsafeUrlError):
        validate_public_http_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://93.184.216.34/api",
        "https://[64:ff9b::2208:b8bf]/api",
    ],
)
def test_validate_public_http_url_allows_public_hosts(url):
    assert validate_public_http_url(url) == url


def test_execute_operation_envelopes_credential_failure(monkeypatch):
    async def failing_credential(*args, **kwargs):
        raise ValueError("Credential endpoint returned empty data")

    monkeypatch.setattr(f"{_EXECUTOR_MODULE}.fetch_decrypted_vault_credential", failing_credential)
    operation = ToolOperation(operation_id="op", method="GET", path="/things")

    result = asyncio.run(
        execute_operation(
            base_url="http://api.example.test",
            operation=operation,
            parameters={},
            authentication_type="Bearer",
            credential_name="cred",
            workspace_api="http://workspace.example.test",
            access_token="token",
        )
    )

    assert result["success"] is False
    assert result["status_code"] == 400
    assert "empty data" in result["body"]
    assert "duration_ms" in result


def test_execute_operation_envelopes_unknown_credential_type(monkeypatch):
    async def unsupported_credential(*args, **kwargs):
        return {"data": {"Type": "OAuth2", "Parameters": {}}}

    monkeypatch.setattr(f"{_EXECUTOR_MODULE}.fetch_decrypted_vault_credential", unsupported_credential)
    operation = ToolOperation(operation_id="op", method="GET", path="/things")

    result = asyncio.run(
        execute_operation(
            base_url="http://api.example.test",
            operation=operation,
            parameters={},
            authentication_type="OAuth2",
            credential_name="cred",
            workspace_api="http://workspace.example.test",
            access_token="token",
        )
    )

    assert result["success"] is False
    assert "unsupported authentication type" in result["body"]


def test_execute_operation_envelopes_oversize_response(monkeypatch):
    async def oversize(*args, **kwargs):
        raise ResponseTooLargeError()

    monkeypatch.setattr(f"{_EXECUTOR_MODULE}.send_capped_request", oversize)
    operation = ToolOperation(operation_id="op", method="GET", path="/things")

    result = asyncio.run(
        execute_operation(
            base_url="http://api.example.test",
            operation=operation,
            parameters={},
            authentication_type=None,
            credential_name=None,
        )
    )

    assert result["success"] is False
    assert result["status_code"] == 502
    assert "5 MB" in result["body"]


def test_send_capped_request_rejects_oversize_response():
    body = b"x" * (MAX_RESPONSE_BYTES + 1)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))

    async def run():
        async with httpx.AsyncClient(transport=transport) as client:
            with pytest.raises(ResponseTooLargeError):
                await send_capped_request(
                    client,
                    method="GET",
                    url="http://api.example.test/things",
                    headers={},
                    params={},
                    json_body=None,
                )

    asyncio.run(run())


def test_send_capped_request_reads_within_cap():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=b'{"ok": true}')
    )

    async def run():
        async with httpx.AsyncClient(transport=transport) as client:
            return await send_capped_request(
                client,
                method="GET",
                url="http://api.example.test/things",
                headers={},
                params={},
                json_body=None,
            )

    status_code, content = asyncio.run(run())
    assert status_code == 200
    assert content == b'{"ok": true}'


def test_send_capped_request_does_not_follow_redirects():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            302, headers={"Location": "http://internal.example.test/"}
        )
    )

    async def run():
        async with httpx.AsyncClient(transport=transport, follow_redirects=False) as client:
            return await send_capped_request(
                client,
                method="GET",
                url="http://api.example.test/things",
                headers={},
                params={},
                json_body=None,
            )

    status_code, _ = asyncio.run(run())
    assert status_code == 302


# ---------------------------------------------------------------------------
# Following redirects
# ---------------------------------------------------------------------------

_SECRET_QUERY = "user_content_key=SECRET-ONE-TIME-KEY"


@pytest.fixture
def public_hosts(monkeypatch):
    async def resolve(host):
        if host.startswith("internal."):
            raise UnsafeUrlError("URL resolves to a non-public address.")
        return []

    monkeypatch.setattr(url_guard, "resolve_public_addresses_async", resolve)


def _follow(handler, *, method="GET", url="https://api.example.test/exec", headers=None, params=None, json_body=None):
    requests: list[httpx.Request] = []

    def recording_handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(recording_handler), follow_redirects=False
        ) as client:
            return await send_following_redirects(
                client,
                method=method,
                url=url,
                headers=headers or {},
                params=params or {},
                json_body=json_body,
            )

    return run, requests


def _redirect(status: int, location: str) -> httpx.Response:
    return httpx.Response(status, headers={"Location": location})


def test_follow_redirects_returns_final_response(public_hosts):
    def handler(request):
        if request.url.host == "api.example.test":
            return _redirect(302, f"https://content.example.test/echo?{_SECRET_QUERY}")
        return httpx.Response(200, content=b'{"ok": true}')

    run, requests = _follow(handler)
    status_code, content = asyncio.run(run())

    assert (status_code, content) == (200, b'{"ok": true}')
    assert [request.url.host for request in requests] == ["api.example.test", "content.example.test"]


def test_follow_redirects_keeps_the_query_string_of_the_redirect_target(public_hosts):
    def handler(request):
        if request.url.path == "/exec":
            return _redirect(302, "https://content.example.test/echo?user_content_key=abc&lib=xyz")
        if request.url.path == "/echo":
            return _redirect(302, "/next?a=1")
        return httpx.Response(200, content=b"ok")

    run, requests = _follow(handler, params={"q": "1"})
    asyncio.run(run())

    assert [str(request.url) for request in requests] == [
        "https://api.example.test/exec?q=1",
        "https://content.example.test/echo?user_content_key=abc&lib=xyz",
        "https://content.example.test/next?a=1",
    ]


def test_follow_redirects_resolves_relative_location(public_hosts):
    def handler(request):
        if request.url.path == "/exec":
            return _redirect(301, "/moved")
        return httpx.Response(200, content=b"ok")

    run, requests = _follow(handler)
    asyncio.run(run())

    assert str(requests[1].url) == "https://api.example.test/moved"


def test_follow_redirects_refuses_non_public_hop_without_calling_it(public_hosts):
    def handler(request):
        return _redirect(302, "https://internal.example.test/admin")

    run, requests = _follow(handler)
    with pytest.raises(RedirectRefusedError, match="non-public"):
        asyncio.run(run())

    assert [request.url.host for request in requests] == ["api.example.test"]


def test_follow_redirects_refuses_https_to_http_without_calling_it(public_hosts):
    def handler(request):
        return _redirect(302, "http://other.example.test/plain")

    run, requests = _follow(handler)
    with pytest.raises(RedirectRefusedError, match="https to http"):
        asyncio.run(run())

    assert len(requests) == 1


def test_follow_redirects_allows_http_to_https_upgrade(public_hosts):
    def handler(request):
        if request.url.scheme == "http":
            return _redirect(301, "https://api.example.test/exec")
        return httpx.Response(200, content=b"ok")

    run, _ = _follow(handler, url="http://api.example.test/exec")
    assert asyncio.run(run())[0] == 200


def test_follow_redirects_refuses_non_http_scheme(public_hosts):
    run, requests = _follow(lambda request: _redirect(302, "ftp://other.example.test/file"))
    with pytest.raises(RedirectRefusedError, match="non-http"):
        asyncio.run(run())

    assert len(requests) == 1


def test_follow_redirects_stops_after_five_redirects(public_hosts):
    def handler(request):
        return _redirect(302, f"https://api.example.test/hop{len(requests)}")

    run, requests = _follow(handler)
    with pytest.raises(RedirectRefusedError, match="more than 5 times"):
        asyncio.run(run())

    assert len(requests) == MAX_REDIRECTS + 1


def test_follow_redirects_allows_exactly_five_redirects(public_hosts):
    def handler(request):
        if len(requests) <= MAX_REDIRECTS:
            return _redirect(302, f"https://api.example.test/hop{len(requests)}")
        return httpx.Response(200, content=b"done")

    run, requests = _follow(handler)
    assert asyncio.run(run()) == (200, b"done")


def test_follow_redirects_strips_headers_and_credential_query_on_other_host(public_hosts):
    def handler(request):
        if request.url.host == "api.example.test":
            return _redirect(302, "https://content.example.test/echo")
        return httpx.Response(200, content=b"ok")

    run, requests = _follow(
        handler,
        headers={"Authorization": "Bearer vault-secret", "X-Custom": "custom"},
        params={"api_key": "query-secret"},
    )
    asyncio.run(run())

    first, second = requests
    assert first.headers["Authorization"] == "Bearer vault-secret"
    assert "api_key=query-secret" in str(first.url)
    assert "authorization" not in second.headers
    assert "x-custom" not in second.headers
    assert str(second.url) == "https://content.example.test/echo"


@pytest.mark.parametrize(
    ("start", "location", "headers_kept"),
    [
        ("https://api.example.test/exec", "https://api.example.test:443/x", True),
        ("https://api.example.test:443/exec", "https://api.example.test/x", True),
        ("http://api.example.test/exec", "https://api.example.test/x", False),
        ("http://api.example.test:443/exec", "https://api.example.test:443/x", False),
        ("http://[2001:db8::1]/exec", "http://[2001:db8::1]:80/x", True),
    ],
)
def test_follow_redirects_compares_origins_with_default_ports(public_hosts, start, location, headers_kept):
    def handler(request):
        if request.url.path == "/exec":
            return _redirect(302, location)
        return httpx.Response(200, content=b"ok")

    run, requests = _follow(handler, url=start, headers={"Authorization": "Bearer VAULT"})
    asyncio.run(run())

    assert ("authorization" in requests[1].headers) is headers_kept


def test_follow_redirects_strips_headers_when_only_the_port_changes(public_hosts):
    def handler(request):
        if request.url.path == "/exec":
            return _redirect(302, "https://api.example.test:8443/x")
        return httpx.Response(200, content=b"ok")

    run, requests = _follow(handler, url="https://api.example.test/exec", headers={"Authorization": "Bearer VAULT"})
    asyncio.run(run())

    assert "authorization" not in requests[1].headers


@pytest.mark.parametrize(
    "location", ["javascript:alert(1)", "http://0177.0.0.1/", "https://api.example.test:99999/"]
)
def test_follow_redirects_refuses_a_malformed_location_with_a_static_message(public_hosts, location):
    run, _ = _follow(lambda request: _redirect(302, location))

    with pytest.raises(RedirectRefusedError) as refused:
        asyncio.run(run())

    assert "0177" not in str(refused.value) and "99999" not in str(refused.value)


def test_follow_redirects_keeps_headers_on_same_host_without_credential_query(public_hosts):
    def handler(request):
        if request.url.path == "/exec":
            return _redirect(302, "/next")
        return httpx.Response(200, content=b"ok")

    run, requests = _follow(
        handler, headers={"X-Custom": "custom"}, params={"api_key": "query-secret"}
    )
    asyncio.run(run())

    assert requests[1].headers["x-custom"] == "custom"
    assert "query-secret" not in str(requests[1].url)


@pytest.mark.parametrize("status", [301, 302, 303])
def test_follow_redirects_turns_post_into_bodyless_get(public_hosts, status):
    def handler(request):
        if len(requests) == 1:
            return _redirect(status, "https://content.example.test/echo")
        return httpx.Response(200, content=b"ok")

    run, requests = _follow(handler, method="POST", json_body={"a": 1})
    asyncio.run(run())

    assert requests[0].method == "POST" and json.loads(requests[0].content) == {"a": 1}
    assert requests[1].method == "GET"
    assert requests[1].content == b""


@pytest.mark.parametrize("status", [307, 308])
def test_follow_redirects_keeps_post_and_body_on_307_and_308(public_hosts, status):
    def handler(request):
        if len(requests) == 1:
            return _redirect(status, "https://content.example.test/echo")
        return httpx.Response(200, content=b"ok")

    run, requests = _follow(handler, method="POST", json_body={"a": 1})
    asyncio.run(run())

    assert requests[1].method == "POST"
    assert json.loads(requests[1].content) == {"a": 1}


def test_follow_redirects_returns_redirect_without_location(public_hosts):
    run, _ = _follow(lambda request: httpx.Response(302))
    assert asyncio.run(run())[0] == 302


def test_follow_redirects_covers_the_whole_chain_with_one_timeout(public_hosts, monkeypatch):
    monkeypatch.setattr(f"{_EXECUTOR_MODULE}._REQUEST_TIMEOUT_SECONDS", 0.2)

    async def slow_redirect(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.07)
        return _redirect(302, "https://api.example.test/again")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(slow_redirect)) as client:
            await send_following_redirects(
                client, method="GET", url="https://api.example.test/", headers={}, params={}, json_body=None
            )

    with pytest.raises(httpx.TimeoutException):
        asyncio.run(run())


def test_execute_operation_refusal_message_hides_the_redirect_address(public_hosts, monkeypatch):
    transport = httpx.MockTransport(
        lambda request: _redirect(302, f"https://internal.example.test/echo?{_SECRET_QUERY}")
    )
    monkeypatch.setattr(
        f"{_EXECUTOR_MODULE}.create_client",
        lambda: httpx.AsyncClient(transport=transport, follow_redirects=False),
    )

    result = asyncio.run(
        execute_operation(
            base_url="https://api.example.test",
            operation=ToolOperation(operation_id="op", method="GET", path="/exec"),
            parameters={},
            authentication_type=None,
            credential_name=None,
            follow_redirects=True,
        )
    )

    assert result["success"] is False
    assert result["status_code"] == 502
    assert "non-public" in result["body"]
    assert "SECRET" not in result["body"] and "internal.example.test" not in result["body"]


def test_execute_operation_does_not_follow_redirects_by_default(monkeypatch):
    transport = httpx.MockTransport(lambda request: _redirect(302, "https://other.example.test/"))
    monkeypatch.setattr(
        f"{_EXECUTOR_MODULE}.create_client",
        lambda: httpx.AsyncClient(transport=transport, follow_redirects=False),
    )

    result = asyncio.run(
        execute_operation(
            base_url="https://api.example.test",
            operation=ToolOperation(operation_id="op", method="GET", path="/exec"),
            parameters={},
            authentication_type=None,
            credential_name=None,
        )
    )

    assert result["status_code"] == 302
    assert result["success"] is False


def test_service_test_follows_redirects_only_when_enabled(public_hosts, monkeypatch):
    def handler(request):
        if request.url.host == "api.example.test":
            return _redirect(302, "https://content.example.test/echo")
        return httpx.Response(200, content=b'{"ok": true}')

    monkeypatch.setattr(
        "app.features.custom_tools.service.create_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False),
    )
    spec = json.dumps({"paths": {"/exec": {"get": {"operationId": "run"}}}})

    followed = asyncio.run(
        execute_tool_test(
            base_url="https://api.example.test", operation_id="run", open_api_spec=spec, follow_redirects=True
        )
    )
    not_followed = asyncio.run(
        execute_tool_test(base_url="https://api.example.test", operation_id="run", open_api_spec=spec)
    )

    assert (followed["success"], followed["status_code"]) == (True, 200)
    assert (not_followed["success"], not_followed["status_code"]) == (False, 302)


def test_build_langchain_tool_passes_follow_redirects(monkeypatch):
    from app.features.custom_tools.custom_tool_loader import _build_langchain_tool

    captured = {}

    async def fake_execute(**kwargs):
        captured.update(kwargs)
        return {}

    monkeypatch.setattr(
        "app.features.custom_tools.custom_tool_loader.execute_operation", fake_execute
    )
    record = _custom_tool(True, [])
    record.follow_redirects = True
    langchain_tool = _build_langchain_tool(
        tool_record=record,
        operation=ToolOperation(operation_id="getWeather", method="GET", path="/weather"),
    )

    asyncio.run(langchain_tool.ainvoke({}))

    assert captured["follow_redirects"] is True


# ---------------------------------------------------------------------------
# Loader gating
# ---------------------------------------------------------------------------


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _FakeSession:
    def __init__(self, rows):
        self._rows = rows

    async def execute(self, statement):
        return _FakeResult(self._rows)


def _custom_tool(is_verified: bool, parsed_schema: list) -> SimpleNamespace:
    return SimpleNamespace(
        name="weather",
        parsed_schema=parsed_schema,
        is_verified=is_verified,
        base_url="http://api.example.test",
        authentication_type=None,
        credential_name=None,
    )


def _load_tools(tool: SimpleNamespace, monkeypatch) -> list:
    selected: list[str] = []

    def fake_build(*, tool_record, operation, **kwargs):
        selected.append(operation.operation_id)
        return operation.operation_id

    monkeypatch.setattr(
        "app.features.custom_tools.custom_tool_loader._build_langchain_tool",
        fake_build,
    )
    return asyncio.run(
        load_custom_tools(
            session=_FakeSession([tool]),
            tenant_id=uuid4(),
            tool_names=["weather"],
            env_type="dev",
        )
    )


def test_loader_uses_the_connector_credential_override(monkeypatch):
    captured = {}
    tool = _custom_tool(True, [{"operationId": "getWeather", "method": "GET", "path": "/weather", "isVerified": True}])

    def fake_build(*, tool_record, operation, credential_name=None, credential_id=None, **kwargs):
        captured["credential_name"] = credential_name
        captured["credential_id"] = credential_id
        return operation.operation_id

    monkeypatch.setattr(
        "app.features.custom_tools.custom_tool_loader._build_langchain_tool",
        fake_build,
    )
    asyncio.run(
        load_custom_tools(
            session=_FakeSession([tool]),
            tenant_id=uuid4(),
            tool_names=["weather"],
            env_type="dev",
            credential_overrides={"weather": ("personal-id", "personal-weather")},
        )
    )

    assert captured["credential_id"] == "personal-id"
    assert captured["credential_name"] == "personal-weather"


def test_execute_operation_prefers_the_credential_id(monkeypatch):
    called = {}

    async def fail_by_id(*args, **kwargs):
        called["by_id"] = args
        raise ValueError("credential id lookup failed")

    async def fail_by_name(*args, **kwargs):
        called["by_name"] = args
        raise ValueError("credential name lookup failed")

    monkeypatch.setattr(
        f"{_EXECUTOR_MODULE}.fetch_decrypted_vault_credential_by_id", fail_by_id
    )
    monkeypatch.setattr(
        f"{_EXECUTOR_MODULE}.fetch_decrypted_vault_credential", fail_by_name
    )

    result = asyncio.run(
        execute_operation(
            base_url="http://api.example.test",
            operation=ToolOperation(operation_id="op", method="GET", path="/things"),
            parameters={},
            authentication_type="Bearer",
            credential_name="shadow-name",
            credential_id="server-id",
            workspace_api="http://workspace.example.test",
            access_token="token",
        )
    )

    assert set(called) == {"by_id"}
    assert called["by_id"][1] == "server-id"
    assert result["success"] is False
    assert "credential id lookup failed" in result["body"]


def test_loader_blocks_unverified_operation(monkeypatch):
    operations = [
        {"operationId": "getWeather", "method": "GET", "path": "/weather", "isVerified": False}
    ]

    assert _load_tools(_custom_tool(False, operations), monkeypatch) == []


def test_loader_allows_verified_operation(monkeypatch):
    operations = [
        {"operationId": "getWeather", "method": "GET", "path": "/weather", "isVerified": True}
    ]

    assert _load_tools(_custom_tool(False, operations), monkeypatch) == ["getWeather"]


def test_loader_tool_level_flag_does_not_unlock_flagged_unverified_operation(monkeypatch):
    operations = [
        {"operationId": "getWeather", "method": "GET", "path": "/weather", "isVerified": True},
        {"operationId": "deleteWeather", "method": "DELETE", "path": "/weather"},
    ]

    assert _load_tools(_custom_tool(True, operations), monkeypatch) == ["getWeather"]


def test_loader_tool_level_flag_backfills_legacy_schema_without_flags(monkeypatch):
    operations = [{"operationId": "getWeather", "method": "GET", "path": "/weather"}]

    assert _load_tools(_custom_tool(True, operations), monkeypatch) == ["getWeather"]


def test_build_langchain_tool_returns_named_invocable_tool():
    from app.features.custom_tools.custom_tool_loader import _build_langchain_tool

    langchain_tool = _build_langchain_tool(
        tool_record=_custom_tool(True, []),
        operation=ToolOperation(
            operation_id="getWeather",
            method="GET",
            path="/weather",
            summary="Get weather",
        ),
    )

    assert langchain_tool.name == "weather_getWeather"
    assert langchain_tool.description == "Get weather"


@pytest.mark.parametrize("working", ["93.184.216.35", None])
def test_pinned_backend_tries_the_next_address_when_one_cannot_be_connected(monkeypatch, working):
    tried = []

    async def resolve(_host):
        return [ipaddress.ip_address("93.184.216.34"), ipaddress.ip_address("93.184.216.35")]

    async def connect(_self, host, _port, **_kwargs):
        tried.append(host)
        if host != working:
            raise httpcore.ConnectError("unreachable")
        return "stream"

    monkeypatch.setattr(custom_tool_executor, "resolve_public_addresses_async", resolve)
    monkeypatch.setattr(httpcore.AnyIOBackend, "connect_tcp", connect)
    backend = custom_tool_executor._PinnedNetworkBackend()

    if working:
        assert asyncio.run(backend.connect_tcp("gateway.example.com", 443)) == "stream"
    else:
        with pytest.raises(httpcore.ConnectError):
            asyncio.run(backend.connect_tcp("gateway.example.com", 443))
    assert tried == ["93.184.216.34", "93.184.216.35"]
