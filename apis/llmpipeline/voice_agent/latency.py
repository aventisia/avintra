"""Turn-timing benchmark: p50/p95 per stage for each engine configuration.

Run from ``apis/llmpipeline`` after at least one call per configuration, using
the conversation ids from ``run_Conversations`` (live calls persist timing):

    ./venv/Scripts/python.exe -m voice_agent.latency \
        batch=<conversationId,...> streaming=<conversationId,...> realtime=<conversationId,...>

Paste the printed table into ``app/features/voice_sessions/README.md`` and record
the run conditions there beside it (date, host, network, STT/LLM/TTS provider and
model, realtime provider and model, turn-detection profile, preemptive
generation). Realtime measures from the provider's speech-stop signal, which
excludes the provider's own turn-detection silence; a turn without that signal
is recorded under ``transcript_to_speaking_ms`` and is not counted here. The
AI-first introduction is reported as
``turn_kind=intro`` and never counted as a caller turn; the second table splits
the first caller turn from the warm turns. A configuration with fewer than ten
measured end-to-end caller turns exits non-zero, so an incomplete sample is never
quoted. ``--gate`` also exits ``2`` when any configuration's p95 end-to-end is
over its target, so a stored run can fail a regression check.
"""

from __future__ import annotations

import argparse
import asyncio
import math
from collections.abc import Iterable, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_db_session_context
from app.features.langgraph.checkpoint.models import ConversationMessage

MIN_REPORTED_TURNS = 10
GATE_FAILED_EXIT_CODE = 2
REALTIME_P95_TARGET_MS = 950
PIPELINE_P95_TARGET_MS = 1100
INTRO_TURN_KIND = "intro"
FIRST_TURN_INDEX = 1

STAGES: tuple[tuple[str, str], ...] = (
    ("STT", "stt"),
    ("Endpointing", "endpointing"),
    ("First token", "first_token"),
    ("First audio", "first_audio"),
    ("End-to-end", "end_to_end"),
)


def _number(timing: dict[str, Any], key: str) -> float | None:
    value = timing.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if value >= 0 else None


def stage_values(timing: dict[str, Any]) -> dict[str, float | None]:
    """Map one persisted ``voice_turn_timing`` payload onto the reported stages."""

    first_token = _number(timing, "llm_first_token_ms")
    ttft = _number(timing, "ttft_ms")
    end_to_end = (
        _number(timing, "caller_to_speaking_ms")
        if timing.get("reference") == "speech_end"
        else None
    )

    return {
        "stt": _number(timing, "stt_ms"),
        "endpointing": _number(timing, "endpointing_ms"),
        "first_token": first_token if first_token is not None else ttft,
        "first_audio": _number(timing, "tts_first_audio_ms"),
        "end_to_end": end_to_end,
    }


def percentile(values: Sequence[float], percent: int) -> int:
    """Nearest-rank percentile, so a small sample never interpolates."""

    ordered = sorted(values)
    rank = max(1, math.ceil(percent / 100 * len(ordered)))
    return round(ordered[rank - 1])


def summarize(config_timings: dict[str, Sequence[dict[str, Any]]]) -> str:
    """Render the Markdown benchmark table for one run per configuration."""

    header = (
        "| Configuration | Turns | Measured | "
        + " | ".join(f"{label} p50 / p95 (ms)" for label, _ in STAGES)
        + " |"
    )
    separator = "| --- | --- | --- |" + " --- |" * len(STAGES)
    lines = [header, separator]

    for name, timings in config_timings.items():
        caller_timings = caller_turns(timings)
        stages = [stage_values(timing) for timing in caller_timings]
        measured = sum(1 for stage in stages if stage["end_to_end"] is not None)
        cells = [name, str(len(stages)), str(measured)]

        for _, key in STAGES:
            values = [stage[key] for stage in stages if stage[key] is not None]
            cells.append(
                f"{percentile(values, 50)} / {percentile(values, 95)}" if values else "-"
            )

        lines.append("| " + " | ".join(cells) + " |")

    return "\n".join(lines)


def caller_turns(timings: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Only caller turns: the AI-first introduction never counts as caller latency."""

    return [
        timing
        for timing in timings
        if str(timing.get("turn_kind") or "caller") != INTRO_TURN_KIND
    ]


def summarize_turn_split(
    config_timings: dict[str, Sequence[dict[str, Any]]],
) -> str:
    """Render first-caller-turn vs warm-turn end-to-end percentiles."""

    lines = [
        "| Configuration | Turn 1 p50 / p95 (ms) | Turn 2+ p50 / p95 (ms) |",
        "| --- | --- | --- |",
    ]
    for name, timings in config_timings.items():
        caller_timings = caller_turns(timings)
        first = _end_to_end_of(
            [
                timing
                for timing in caller_timings
                if _number(timing, "turn_index") == FIRST_TURN_INDEX
            ]
        )
        warm = _end_to_end_of(
            [
                timing
                for timing in caller_timings
                if (_number(timing, "turn_index") or FIRST_TURN_INDEX + 1)
                > FIRST_TURN_INDEX
            ]
        )
        lines.append(
            f"| {name} | {_percentile_cell(first)} | {_percentile_cell(warm)} |"
        )
    return "\n".join(lines)


def _end_to_end_of(timings: Sequence[dict[str, Any]]) -> list[float]:
    values: list[float] = []
    for timing in timings:
        value = stage_values(timing)["end_to_end"]
        if value is not None:
            values.append(value)
    return values


def _percentile_cell(values: Sequence[float]) -> str:
    return f"{percentile(values, 50)} / {percentile(values, 95)}" if values else "-"


def end_to_end_values(timings: Sequence[dict[str, Any]]) -> list[float]:
    """Measured end-to-end values; turns without a reference are not counted."""

    return _end_to_end_of(caller_turns(timings))


def target_for(name: str) -> int:
    """The p95 first-audio gate for one benchmark configuration."""

    return (
        REALTIME_P95_TARGET_MS
        if name.strip().lower().startswith("realtime")
        else PIPELINE_P95_TARGET_MS
    )


def verdicts(config_timings: dict[str, Sequence[dict[str, Any]]]) -> list[str]:
    """Report whether each configuration meets its p95 first-audio gate."""

    lines: list[str] = []
    for name, timings in config_timings.items():
        values = end_to_end_values(timings)
        target = target_for(name)
        if len(values) < MIN_REPORTED_TURNS:
            turns = "turn" if len(values) == 1 else "turns"
            lines.append(
                f"{name}: {len(values)} {turns} with an end-to-end measurement;"
                f" record at least {MIN_REPORTED_TURNS} before quoting."
            )
            continue
        p95 = percentile(values, 95)
        outcome = "meets" if p95 <= target else "exceeds"
        lines.append(
            f"{name}: p95 end-to-end {p95} ms {outcome} the {target} ms target."
        )
    return lines


def over_target(config_timings: dict[str, Sequence[dict[str, Any]]]) -> list[str]:
    """Names of the configurations whose p95 end-to-end is over their target."""

    return [
        name
        for name, timings in config_timings.items()
        if (values := end_to_end_values(timings))
        and percentile(values, 95) > target_for(name)
    ]


def has_full_sample(config_timings: dict[str, Sequence[dict[str, Any]]]) -> bool:
    """Whether every configuration has enough measured turns to be quoted."""

    return all(
        len(end_to_end_values(timings)) >= MIN_REPORTED_TURNS
        for timings in config_timings.values()
    )


def _parse_conversation_ids(conversation_ids: Sequence[str]) -> list[UUID]:
    parsed: list[UUID] = []
    for conversation_id in conversation_ids:
        try:
            parsed.append(UUID(conversation_id))
        except ValueError as exc:
            raise SystemExit(
                f"Expected a conversation UUID, got '{conversation_id}'."
            ) from exc
    return parsed


async def load_timings(conversation_ids: Sequence[str]) -> list[dict[str, Any]]:
    """Read the persisted turn timing of the given conversations."""

    wanted = _parse_conversation_ids(conversation_ids)
    async with get_db_session_context(settings.POSTGRESQL_WORKSPACE_DB_NAME) as session:
        result = await session.execute(
            select(ConversationMessage.message_metadata).where(
                ConversationMessage.conversation_id.in_(wanted),
                ConversationMessage.message_metadata.is_not(None),
            )
        )
        metadata_rows = list(result.scalars())

    timings: list[dict[str, Any]] = []
    for metadata in metadata_rows:
        timing = (metadata or {}).get("voice_turn_timing")
        if isinstance(timing, dict):
            timings.append(timing)
    return timings


def parse_configs(pairs: Iterable[str]) -> dict[str, list[str]]:
    configs: dict[str, list[str]] = {}
    for pair in pairs:
        name, _, ids = pair.partition("=")
        conversation_ids = [value.strip() for value in ids.split(",") if value.strip()]
        if not name.strip() or not conversation_ids:
            raise SystemExit(f"Expected <name>=<conversationId,...>, got '{pair}'.")
        configs[name.strip()] = conversation_ids
    return configs


async def load_config_timings(
    configs: dict[str, list[str]],
) -> dict[str, list[dict[str, Any]]]:
    loaded = await asyncio.gather(
        *(load_timings(conversation_ids) for conversation_ids in configs.values())
    )
    return dict(zip(configs, loaded))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "configs",
        nargs="+",
        metavar="<name>=<conversationId,...>",
        help="One configuration per engine, for example batch=<id>,<id> realtime=<id>.",
    )
    parser.add_argument(
        "--gate",
        action="store_true",
        help="Exit 2 when any configuration's p95 end-to-end is over its target.",
    )
    args = parser.parse_args()
    timings = asyncio.run(load_config_timings(parse_configs(args.configs)))
    print(summarize(timings))
    print()
    print(summarize_turn_split(timings))
    print()
    for line in verdicts(timings):
        print(line)
    if not has_full_sample(timings):
        raise SystemExit(1)
    if args.gate and over_target(timings):
        raise SystemExit(GATE_FAILED_EXIT_CODE)


if __name__ == "__main__":
    main()
