import pytest

from app.core.config import checked_sandbox_api_url


@pytest.mark.parametrize(
    "url",
    [
        "https://sandbox.example.com",
        "https://sandbox.example.com:8443/base",
        "http://sandbox-api:4007",
        "http://localhost:4007",
        "http://127.0.0.1:4007",
        "http://[::1]:4007",
        "",
    ],
)
def test_production_accepts_https_and_local_plaintext_addresses(url):
    assert checked_sandbox_api_url(url, "production") == url


@pytest.mark.parametrize(
    "url",
    [
        "http://sandbox.example.com:4007",
        "http://10.0.0.5:4007",
        "http://localhost@evil.example.com",
        "http://sandbox-api.evil.example.com",
        "ftp://sandbox.example.com",
        "sandbox.example.com:4007",
    ],
)
def test_production_refuses_plaintext_to_another_host(url):
    with pytest.raises(ValueError):
        checked_sandbox_api_url(url, "production")


def test_local_development_keeps_any_address():
    assert checked_sandbox_api_url("http://10.0.0.5:4007", "local") == "http://10.0.0.5:4007"


def _sandbox_url_errors(monkeypatch, environment, url):
    from pydantic import ValidationError

    from app.core import config

    monkeypatch.setattr(config, "env", environment)
    try:
        config.Settings(SANDBOX_API_URL=url)
    except ValidationError as error:
        return [item for item in error.errors() if item["loc"] == ("SANDBOX_API_URL",)]
    return []


def test_settings_refuse_plaintext_sandbox_url_in_production(monkeypatch):
    assert _sandbox_url_errors(monkeypatch, "production", "http://10.0.0.5:4007")


def test_settings_accept_https_sandbox_url_in_production(monkeypatch):
    assert not _sandbox_url_errors(monkeypatch, "production", "https://sandbox.example.com")


def test_settings_keep_plaintext_sandbox_url_in_local_development(monkeypatch):
    assert not _sandbox_url_errors(monkeypatch, "local", "http://10.0.0.5:4007")
