"""Stage marks a chat turn leaves for the voice agent's latency report."""

from __future__ import annotations

import asyncio

from app.core.turn_trace import begin_turn_trace, mark_turn_stage


def test_marking_without_a_trace_does_nothing():
    mark_turn_stage("graph_ready")


def test_a_stage_keeps_the_first_time_it_was_reached():
    async def scenario():
        marks = begin_turn_trace()
        mark_turn_stage("graph_ready")
        first = marks["graph_ready"]
        await asyncio.sleep(0.01)
        mark_turn_stage("graph_ready")
        return marks, first

    marks, first = asyncio.run(scenario())

    assert marks["graph_ready"] == first


def test_each_turn_task_collects_its_own_marks():
    async def turn(name: str, other: str):
        marks = begin_turn_trace()
        await asyncio.sleep(0)
        mark_turn_stage(name)
        await asyncio.sleep(0)
        return marks, other

    async def scenario():
        return await asyncio.gather(
            asyncio.create_task(turn("a_stage", "b_stage")),
            asyncio.create_task(turn("b_stage", "a_stage")),
        )

    (first, _), (second, _) = asyncio.run(scenario())

    assert set(first) == {"a_stage"}
    assert set(second) == {"b_stage"}
