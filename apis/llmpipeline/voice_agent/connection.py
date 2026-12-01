"""Connection-time benchmark and release check for one voice call.

Run from ``apis/llmpipeline`` against a local stack (LiveKit, WorkspaceAPIs, and
llmpipeline with its voice worker running) after logging in with a real account
that can open the given VoiceAgent flow version:

    ./venv/Scripts/python.exe -m voice_agent.connection \
        --flow-version-id <uuid> --sessions 5

The script logs in, then creates, joins, and waits for the agent to report its
connection timing for each measured session. It prints the per-stage table and
exits non-zero when fewer than five sessions measured or the p95 total exceeds
``TARGET_CONNECTION_MS``.

Each call consumes one warm job process, and a replacement takes tens of seconds
to import and prewarm, so ``--interval`` defaults to a pace the default pool can
sustain. Measured calls must not outrun the pool: a starved dispatch is a
capacity failure, not a connection regression.

``MY_EMAIL`` and ``MY_PWD`` supply the login unless ``--email``/``--password``
are given. The default URLs and LiveKit dev credentials match the local stack.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass

from livekit import rtc

from .events import VOICE_EVENT_TOPIC
from .stress import Client, percentile

TARGET_CONNECTION_MS = 5000
MIN_CONNECTION_SAMPLES = 5

STAGES: tuple[tuple[str, str], ...] = (
    ("Session creation", "create_ms"),
    ("Worker dispatch", "dispatch_wait_ms"),
    ("Worker room join", "worker_connect_ms"),
    ("Caller join wait", "caller_join_ms"),
    ("Agent startup", "agent_start_ms"),
    ("Total", "total_ms"),
)


@dataclass
class ConnectionSample:
    create_ms: int
    dispatch_wait_ms: int | None = None
    worker_connect_ms: int | None = None
    caller_join_ms: int | None = None
    agent_start_ms: int | None = None
    total_ms: int | None = None
    error: str = ""


def _number(timing: dict, key: str) -> int | None:
    value = timing.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return max(0, round(value))


def summarize(samples: Sequence[ConnectionSample]) -> str:
    """Render the Markdown table for one benchmark run."""

    header = "| Runs | " + " | ".join(
        f"{label} p50 / p95 (ms)" for label, _ in STAGES
    ) + " |"
    separator = "| --- |" + " --- |" * len(STAGES)
    lines = [header, separator]
    cells = [str(len(samples))]

    for _, key in STAGES:
        values = [
            value
            for sample in samples
            if (value := getattr(sample, key)) is not None
        ]
        cells.append(
            f"{percentile(values, 50)} / {percentile(values, 95)}"
            if values
            else "-"
        )

    lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def measured_totals(samples: Sequence[ConnectionSample]) -> list[int]:
    return [sample.total_ms for sample in samples if sample.total_ms is not None]


def has_full_sample(samples: Sequence[ConnectionSample]) -> bool:
    return len(measured_totals(samples)) >= MIN_CONNECTION_SAMPLES


def verdicts(
    samples: Sequence[ConnectionSample], target_ms: int = TARGET_CONNECTION_MS
) -> list[str]:
    """Report whether the run has enough samples and meets the target."""

    totals = measured_totals(samples)
    if len(totals) < MIN_CONNECTION_SAMPLES:
        return [
            f"{len(totals)} sessions measured; record at least "
            f"{MIN_CONNECTION_SAMPLES} before quoting."
        ]

    p95 = percentile(totals, 95)
    max_ms = max(totals)
    outcome = "meets" if p95 <= target_ms else "exceeds"
    return [
        f"p95 total {p95} ms {outcome} the {target_ms} ms target "
        f"(max {max_ms} ms)."
    ]


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flow-version-id", required=True)
    parser.add_argument("--sessions", type=int, default=MIN_CONNECTION_SAMPLES)
    parser.add_argument(
        "--interval",
        type=float,
        default=25.0,
        help=(
            "Seconds between measured sessions. A released job process needs "
            "tens of seconds to be replaced, so a faster cadence starves the pool."
        ),
    )
    parser.add_argument(
        "--settle",
        type=float,
        default=0.0,
        help="Seconds to wait before the first call, e.g. for a restarting worker.",
    )
    parser.add_argument("--sample-timeout", type=float, default=30.0)
    parser.add_argument(
        "--target-ms",
        type=int,
        default=TARGET_CONNECTION_MS,
        help="Release target for the p95 total; defaults to 5000 ms.",
    )
    parser.add_argument("--mode", choices=("test", "live"), default="test")
    parser.add_argument("--email", default=os.getenv("MY_EMAIL", ""))
    parser.add_argument("--password", default=os.getenv("MY_PWD", ""))
    parser.add_argument("--accounts-url", default="https://localhost:4000/api")
    parser.add_argument("--workspace-url", default="https://localhost:4001/api")
    parser.add_argument("--livekit-url", default="http://localhost:7880")
    parser.add_argument("--livekit-key", default="devkey")
    parser.add_argument("--livekit-secret", default="secret")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify TLS certificates; the local stack uses a self-signed certificate.",
    )
    args = parser.parse_args()
    if not args.email or not args.password:
        parser.error("--email/--password or MY_EMAIL/MY_PWD are required")
    if args.sessions < 1:
        parser.error("--sessions must be at least 1")
    return args


async def _measure_session(
    client: Client, timeout: float
) -> ConnectionSample:
    started_at = time.perf_counter()
    try:
        session = await client.create_session()
    except Exception as error:
        return ConnectionSample(
            create_ms=round((time.perf_counter() - started_at) * 1000),
            error=f"{type(error).__name__}: {error}",
        )
    sample = ConnectionSample(create_ms=session.create_ms)
    if session.error:
        sample.error = session.error
        return sample

    room = rtc.Room()
    ready = asyncio.Event()
    timing: dict = {}
    failure: list[str] = []

    def on_data(packet) -> None:
        if packet.topic != VOICE_EVENT_TOPIC:
            return
        try:
            payload = json.loads(packet.data)
        except (TypeError, ValueError):
            return
        event_type = payload.get("type")
        if event_type == "timing" and payload.get("stage") == "connection":
            timing.update(payload.get("voice_connection_timing") or {})
            ready.set()
        elif event_type == "error":
            failure.append(str(payload.get("message") or "voice agent error"))
            ready.set()
        elif event_type == "session.closed":
            failure.append(f"session closed ({payload.get('reason')})")
            ready.set()

    def on_disconnected() -> None:
        if not ready.is_set():
            failure.append("room disconnected before the agent was ready")
            ready.set()

    room.on("data_received", on_data)
    room.on("disconnected", on_disconnected)

    try:
        await room.connect(session.server_url, session.client_token)
        await asyncio.wait_for(ready.wait(), timeout=timeout)
        if timing:
            sample.total_ms = round((time.perf_counter() - started_at) * 1000)
            sample.dispatch_wait_ms = _number(timing, "dispatch_wait_ms")
            sample.worker_connect_ms = _number(timing, "connect_ms")
            sample.caller_join_ms = _number(timing, "caller_join_ms")
            sample.agent_start_ms = _number(timing, "agent_start_ms")
        else:
            sample.error = failure[0] if failure else "no connection timing"
    except Exception as error:
        sample.error = f"{type(error).__name__}: {error}"
    finally:
        try:
            await room.disconnect()
        except Exception:
            pass

    return sample


async def run(args: argparse.Namespace) -> int:
    client = Client(args)
    await asyncio.to_thread(client.login)

    if args.settle > 0:
        print(f"settling {args.settle:g}s before the first measured call")
        await asyncio.sleep(args.settle)

    samples: list[ConnectionSample] = []
    for index in range(args.sessions):
        if index:
            await asyncio.sleep(args.interval)
        sample = await _measure_session(client, args.sample_timeout)
        samples.append(sample)
        if sample.error:
            print(f"session {index + 1} failed: {sample.error}")

    print()
    print(summarize(samples))
    print()
    for line in verdicts(samples, args.target_ms):
        print(line)

    totals = measured_totals(samples)
    return (
        0
        if has_full_sample(samples)
        and percentile(totals, 95) <= args.target_ms
        else 1
    )


def main() -> None:
    raise SystemExit(asyncio.run(run(_parse_args())))


if __name__ == "__main__":
    main()
