"""Run billing posts off the audio path and let a voice call drain them at hangup."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

# IMPORTANT NOTE: usage posts run in the background so a transcript or a spoken
# sentence returns without waiting on billing; a voice call's teardown drains
# them before its job process can exit.
_USAGE_POSTS: set[asyncio.Task] = set()


def post_in_background(post: Callable[..., Any], *args: Any) -> asyncio.Task:
    """Run the blocking ``post`` in a thread without awaiting it."""

    task = asyncio.create_task(asyncio.to_thread(post, *args))
    _USAGE_POSTS.add(task)
    task.add_done_callback(_USAGE_POSTS.discard)
    return task


async def drain_usage_posts(timeout: float) -> None:
    """Wait up to ``timeout`` seconds for the background usage posts."""

    if _USAGE_POSTS:
        await asyncio.wait(set(_USAGE_POSTS), timeout=timeout)
