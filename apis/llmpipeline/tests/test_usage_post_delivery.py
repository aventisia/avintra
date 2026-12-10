import requests

from app.core.byok_usage_manager import ByokUsageManager
from app.core.credit_manager import CreditManagerService
from app.core.usage_post import usage_post_undelivered


def _http_error(status: int) -> requests.HTTPError:
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(response=response)


def test_a_connection_that_was_never_made_is_undelivered():
    assert usage_post_undelivered(requests.ConnectTimeout())
    assert usage_post_undelivered(
        requests.ConnectionError("[Errno 111] Connection refused")
    )


def test_a_gateway_that_never_forwarded_the_post_is_undelivered():
    assert usage_post_undelivered(_http_error(502))
    assert usage_post_undelivered(_http_error(503))


def test_failures_the_server_may_have_processed_are_not_repeated():
    assert not usage_post_undelivered(requests.ReadTimeout())
    assert not usage_post_undelivered(
        requests.ConnectionError("Connection aborted: remote end closed connection")
    )
    assert not usage_post_undelivered(_http_error(500))
    assert not usage_post_undelivered(_http_error(400))
    assert not usage_post_undelivered(RuntimeError("boom"))


class _Session:
    def __init__(self, error: Exception) -> None:
        self._error = error

    def post(self, *_args, **_kwargs):
        raise self._error


def _patch_session(monkeypatch, module, error: Exception) -> None:
    monkeypatch.setattr(module, "requests_session", lambda: _Session(error))


def test_credit_post_reports_undelivered_only_for_a_refused_connection(monkeypatch):
    from app.core import credit_manager

    manager = CreditManagerService(api_url="http://accounts")
    _patch_session(monkeypatch, credit_manager, requests.ConnectTimeout())
    assert manager.post_credit_usage("t", [], "jwt") is False

    _patch_session(monkeypatch, credit_manager, requests.ReadTimeout())
    assert manager.post_credit_usage("t", [], "jwt") is True


def test_byok_post_reports_undelivered_only_for_a_refused_connection(monkeypatch):
    from app.core import byok_usage_manager

    manager = ByokUsageManager(api_url="http://accounts")
    _patch_session(monkeypatch, byok_usage_manager, requests.ConnectTimeout())
    assert manager.post_byok_usage("t", [], "jwt") is False

    _patch_session(monkeypatch, byok_usage_manager, requests.ReadTimeout())
    assert manager.post_byok_usage("t", [], "jwt") is True
