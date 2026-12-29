"""Starts many people's sandboxes, runs code in all of them at once and reports waits, refusals and memory.

Run it on the Docker host of the sandboxes, with the platform running (deploy/docker/HOSTING.md, "Size the server"):

    SANDBOX_TEST_URL=http://<sandbox-api>:4007 SANDBOX_TEST_TOKEN=<token> python3 tests/sandbox/load_check.py

With the dedicated Docker service, set DOCKER_HOST to its socket. It uses real capacity, so people on the server may
have to wait while it runs.
"""

import argparse
import hashlib
import os
import subprocess
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

WORKLOAD = """
import time
open('/workspace/scratch.bin', 'wb').write(bytes(64 * 1024 * 1024))
held = bytearray(256 * 1024 * 1024)
end = time.time() + {seconds}
while time.time() < end:
    pass
open('/workspace/outputs/done.txt', 'w').write('done')
"""
UNITS = {"B": 1 / 1024**2, "KiB": 1 / 1024, "MiB": 1, "GiB": 1024}


def command(*args: str) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=30, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def sandbox_memory_mb() -> list[float]:
    ids = command("docker", "ps", "-q", "--filter", "label=avintra.sandbox=1").split()
    if not ids:
        return []
    used = command("docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", *ids).splitlines()
    sizes = [line.split("/")[0].strip() for line in used]
    return [float(size.rstrip("BKMGi")) * UNITS[size.lstrip("0123456789.")] for size in sizes]


def slice_memory_mb() -> float:
    value = command("systemctl", "show", "avintra-sandbox.slice", "-p", "MemoryCurrent", "--value")
    return int(value) / 1024**2 if value.isdigit() else 0


def meminfo_mb(name: str) -> float:
    try:
        with open("/proc/meminfo", encoding="ascii") as handle:
            return next(int(line.split()[1]) / 1024 for line in handle if line.startswith(f"{name}:"))
    except (OSError, StopIteration):
        return 0


class Sampler(threading.Thread):
    def __init__(self, probe: str | None) -> None:
        super().__init__(daemon=True)
        self.probe = probe
        self.stop = threading.Event()
        self.peak_sandbox = self.peak_slice = self.slowest_probe_s = 0.0
        self.lowest_available = meminfo_mb("MemAvailable")
        self.failed_probes = 0

    def run(self) -> None:
        while not self.stop.is_set():
            self.peak_sandbox = max([self.peak_sandbox, *sandbox_memory_mb()])
            self.peak_slice = max(self.peak_slice, slice_memory_mb())
            self.lowest_available = min(self.lowest_available, meminfo_mb("MemAvailable"))
            if self.probe:
                started = time.monotonic()
                try:
                    httpx.get(self.probe, timeout=30).raise_for_status()
                except httpx.HTTPError:
                    self.failed_probes += 1
                self.slowest_probe_s = max(self.slowest_probe_s, time.monotonic() - started)
            self.stop.wait(1)


class Person:
    def __init__(self, client: httpx.Client, number: int, workspace: int) -> None:
        run_id = uuid.uuid4().hex[:8]
        self.client = client
        self.key = hashlib.sha256(f"load-check|{number}|{run_id}".encode()).hexdigest()
        self.context = {
            "tenant_id": f"load-check-{workspace}",
            "user_id": f"person-{number}-{run_id}",
            "conversation_id": run_id,
        }
        self.first_wait_s = 0.0
        self.workspace_id = None

    def create(self) -> str:
        started = time.monotonic()
        response = self.client.put(f"/v1/sessions/{self.key}", json={"context": self.context})
        self.first_wait_s = time.monotonic() - started
        if response.status_code == 200:
            self.workspace_id = response.json()["workspace_id"]
            return "started"
        return response.json().get("code", str(response.status_code))

    def run(self, seconds: int, again: bool = True) -> tuple[str, float]:
        if not self.workspace_id:
            created = self.create()
            if created != "started":
                return created, 0
        body = {"code": WORKLOAD.format(seconds=seconds), "workspace_id": self.workspace_id, "timeout_s": 120}
        started = time.monotonic()
        response = self.client.post(f"/v1/sessions/{self.key}/exec", json=body)
        if response.status_code == 404 and again:
            self.workspace_id = None
            return self.run(seconds, again=False)
        elapsed = time.monotonic() - started
        if response.status_code != 200:
            return response.json().get("code", str(response.status_code)), 0
        report = response.json()
        outcome = "ran" if report["exit_code"] == 0 else "failed_in_sandbox"
        return outcome, max(0.0, elapsed - report["duration_ms"] / 1000)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--people", type=int, default=12)
    parser.add_argument("--workspaces", type=int, default=1)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--run-seconds", type=int, default=4)
    parser.add_argument("--probe", help="a platform URL to time while the load runs, such as https://<host>/llmpipeline/api/health-check")
    args = parser.parse_args()
    token = os.environ["SANDBOX_TEST_TOKEN"]
    with httpx.Client(
        base_url=os.environ["SANDBOX_TEST_URL"],
        headers={"Authorization": f"Bearer {token}"},
        timeout=200,
        limits=httpx.Limits(max_connections=args.people + 4),
    ) as client:
        people = [Person(client, number, number % args.workspaces) for number in range(args.people)]
        swap_before = meminfo_mb("SwapFree")
        try:
            with ThreadPoolExecutor(args.people) as pool:
                created = Counter(pool.map(Person.create, people))
                time.sleep(5)
                idle = sandbox_memory_mb()
                idle_slice = slice_memory_mb()
                sampler = Sampler(args.probe)
                sampler.start()
                outcomes, waits = Counter(), []
                for _ in range(args.rounds):
                    for outcome, waited in pool.map(lambda person: person.run(args.run_seconds), people):
                        outcomes[outcome] += 1
                        waits.append(waited)
                sampler.stop.set()
                sampler.join()
            metrics = client.get("/metrics").text
            healthy = client.get("/healthz").status_code == 200
        finally:
            for person in people:
                client.delete(f"/v1/sessions/{person.key}")

    print(f"sandboxes: {dict(created)}; longest wait for one {max(p.first_wait_s for p in people):.1f} s")
    print(f"runs: {dict(outcomes)}; longest queue wait {max(waits):.1f} s")
    if idle:
        print(f"memory per sandbox: idle {sum(idle) / len(idle):.0f} MB, peak {sampler.peak_sandbox:.0f} MB")
        print(f"sandbox slice: idle {idle_slice:.0f} MB, peak {sampler.peak_slice:.0f} MB")
    else:
        print("memory per sandbox: not measured (no docker access from here)")
    print(f"host: lowest MemAvailable {sampler.lowest_available:.0f} MB, swap used {max(0, swap_before - meminfo_mb('SwapFree')):.0f} MB more")
    if args.probe:
        print(f"platform probe: slowest {sampler.slowest_probe_s:.2f} s, {sampler.failed_probes} failed")
    print("\n".join(line for line in metrics.splitlines() if "refused_total{" in line or "evictions_total " in line))
    expected = {"ran", "limit_reached", "workspace_runs"}
    return 0 if healthy and set(outcomes) <= expected and outcomes["ran"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
