"""Keep-alive HTTP clients for calls to other services.

Each bare ``requests``/``httpx`` call opens a fresh TLS connection. Measured
against the local stack that handshake costs ~370 ms (491 ms p95) and, because
these calls are synchronous, it blocks the voice event loop for the whole time.
One pooled client per library keeps the connection alive (~2-3 ms per call).
Provider APIs pay the same handshake per request when a client is created
inside the call, so embeddings use the async pool too.

IMPORTANT NOTE: internal endpoints authenticate with a bearer header on every
call, so the clients are only connection pools; do not rely on cookies.
"""

from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx
import requests

from app.core.config import settings

_requests_session: requests.Session | None = None
_httpx_client: httpx.Client | None = None
_async_httpx_client: httpx.AsyncClient | None = None


def _no_cookies() -> CookieJar:
    # IMPORTANT NOTE: the pools are shared across tenants, so a cookie from one tenant's reply must never be stored.
    return CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))


def requests_session() -> requests.Session:
    """Return the process-wide requests pool, created on first use."""

    global _requests_session
    if _requests_session is None:
        _requests_session = requests.Session()
    # IMPORTANT NOTE: the pool is shared across tenants, so drop any cookie a
    # previous response set before the session is used again.
    _requests_session.cookies.clear()
    return _requests_session


def httpx_client() -> httpx.Client:
    """Return the process-wide sync httpx pool, created on first use."""

    global _httpx_client
    if _httpx_client is None or _httpx_client.is_closed:
        _httpx_client = httpx.Client(verify=settings.SSL_VERIFY, cookies=_no_cookies())
    return _httpx_client


def async_httpx_client() -> httpx.AsyncClient:
    """Return the process-wide async pool, created on first use.

    Lazily created so importing this module never binds a client to whichever
    event loop happens to import it first (tests run several).
    """

    global _async_httpx_client
    if _async_httpx_client is None or _async_httpx_client.is_closed:
        _async_httpx_client = httpx.AsyncClient(verify=settings.SSL_VERIFY, cookies=_no_cookies())
    return _async_httpx_client
