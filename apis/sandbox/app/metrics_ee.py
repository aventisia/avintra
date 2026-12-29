"""The Prometheus text page, written by hand. It carries counts and timings only, never a person or workspace."""

from bisect import bisect_left
from collections.abc import Mapping

PREFIX = "avintra_sandbox_"
WAIT_BUCKETS_S = (0.1, 0.5, 1, 2, 5, 10, 15, 30)


class Histogram:
    def __init__(self, buckets: tuple[float, ...] = WAIT_BUCKETS_S) -> None:
        self._buckets = buckets
        self._counts = [0] * (len(buckets) + 1)
        self._sum = 0.0

    def observe(self, value: float) -> None:
        self._counts[bisect_left(self._buckets, value)] += 1
        self._sum += value

    def lines(self, name: str) -> list[str]:
        lines, total = [f"# TYPE {name} histogram"], 0
        for edge, count in zip((*self._buckets, "+Inf"), self._counts):
            total += count
            lines.append(f'{name}_bucket{{le="{edge}"}} {total}')
        return [*lines, f"{name}_sum {self._sum:.3f}", f"{name}_count {total}"]


def render(
    gauges: Mapping[str, int],
    counters: Mapping[str, int],
    refusals: Mapping[str, int],
    histograms: Mapping[str, Histogram],
) -> str:
    lines: list[str] = []
    for name, value in gauges.items():
        lines += [f"# TYPE {PREFIX}{name} gauge", f"{PREFIX}{name} {value}"]
    for name, value in counters.items():
        lines += [f"# TYPE {PREFIX}{name}_total counter", f"{PREFIX}{name}_total {value}"]
    lines.append(f"# TYPE {PREFIX}refused_total counter")
    lines += [f'{PREFIX}refused_total{{limit="{limit}"}} {value}' for limit, value in refusals.items()]
    for name, histogram in histograms.items():
        lines += histogram.lines(f"{PREFIX}{name}")
    return "\n".join(lines) + "\n"
