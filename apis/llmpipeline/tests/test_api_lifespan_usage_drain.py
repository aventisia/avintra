"""API shutdown waits for in-flight background usage posts.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_api_lifespan_usage_drain.py -q
"""

from __future__ import annotations

import asyncio
import time

import pytest

import voice_agent.agent as voice_agent_module
from app import main
from app.features.litellm.core import background_usage


async def _noop() -> None:
    return None


def _no_reconciler():
    return None


def test_shutdown_waits_for_an_in_flight_usage_post(monkeypatch):
    finished: list[str] = []

    def slow_post() -> None:
        time.sleep(0.2)
        finished.append("posted")

    async def start_worker():
        return None

    monkeypatch.setattr(voice_agent_module, "start_voice_worker", start_worker)
    monkeypatch.setattr(main, "start_reconciler", _no_reconciler)
    monkeypatch.setattr(main, "dispose_all_db_engines", _noop)

    async def run() -> list[str]:
        async with main.lifespan(main.app):
            background_usage.post_in_background(slow_post)
            assert finished == []
        return list(finished)

    assert asyncio.run(run()) == ["posted"]


@pytest.fixture(autouse=True)
def _clean_usage_posts():
    yield
    background_usage._USAGE_POSTS.clear()
