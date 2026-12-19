import asyncio
from types import SimpleNamespace

import pytest

from app.features.llm_providers.llm_job_manager import (
    active_llm_jobs,
    cancel_llm_job,
    job_owners,
    start_llm_streaming_job,
)


class _User:
    user_id = "user-1"


class _BlockingProvider:
    def __init__(self):
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def stream_llm_response(self, request, job_id, user):
        yield "one\n"
        self.started.set()
        await self.release.wait()
        yield "two\n"


def test_cancel_real_streaming_job_stops_the_stream():
    async def run():
        provider = _BlockingProvider()
        job_id, factory = await start_llm_streaming_job(provider, SimpleNamespace(), _User())
        stream = factory()
        assert await stream.__anext__() == "one\n"

        pending = asyncio.create_task(stream.__anext__())
        await provider.started.wait()

        assert cancel_llm_job(job_id, "user-1") is True
        provider.release.set()

        with pytest.raises(StopAsyncIteration):
            await pending
        assert job_id not in active_llm_jobs
        assert job_id not in job_owners

    asyncio.run(run())
