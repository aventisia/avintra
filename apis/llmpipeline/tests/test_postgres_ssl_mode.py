"""POSTGRESQL_SSL_MODE decides whether database connections are encrypted and the certificate checked."""

import ssl

import pytest
from pydantic import ValidationError

from app.core import database
from app.core.config import Settings


def _connect_args(monkeypatch, mode: str) -> dict:
    monkeypatch.setenv("POSTGRESQL_SSL_MODE", mode)
    monkeypatch.setattr(database.settings, "POSTGRESQL_SSL_MODE", Settings().POSTGRESQL_SSL_MODE)
    return database._ssl_connect_args()


def test_blank_keeps_the_driver_default(monkeypatch):
    assert _connect_args(monkeypatch, "") == {}


def test_require_encrypts(monkeypatch):
    assert _connect_args(monkeypatch, " Require ") == {"ssl": "require"}


def test_verify_full_checks_the_certificate_and_host(monkeypatch):
    context = _connect_args(monkeypatch, "verify-full")["ssl"]

    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


def test_unknown_mode_is_rejected(monkeypatch):
    with pytest.raises(ValidationError):
        _connect_args(monkeypatch, "verify-ca")
