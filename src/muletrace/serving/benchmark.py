"""Read Lambda's own measurements for the deployed scoring benchmark.

Lambda writes one ``REPORT`` line per invocation with the duration, the billed duration, the
configured and the peak memory and, on a cold start, the initialisation time. These helpers turn
those lines and client-side timings into the figures ``scripts/benchmark_api.py`` records.
"""

from __future__ import annotations

import re
from typing import Final

import numpy as np

_REPORT_FIELDS: Final = {
    "duration_ms": r"\tDuration: ([\d.]+) ms",
    "billed_ms": r"Billed Duration: ([\d.]+) ms",
    "memory_mb": r"Memory Size: (\d+) MB",
    "max_memory_mb": r"Max Memory Used: (\d+) MB",
    "init_ms": r"Init Duration: ([\d.]+) ms",
}


def parse_report(message: str) -> dict[str, float] | None:
    """The numeric fields of a Lambda ``REPORT`` line, or ``None`` for any other line."""
    if not message.startswith("REPORT "):
        return None
    fields = {}
    for name, pattern in _REPORT_FIELDS.items():
        match = re.search(pattern, message)
        if match:
            fields[name] = float(match.group(1))
    return fields


def minute_window(start: float, end: float) -> tuple[int, int, int]:
    """Whole-minute bounds and period (seconds) covering ``start``..``end`` (epoch seconds).

    CloudWatch percentiles come per period, and periods must be multiples of 60 seconds that
    start on a minute boundary; this returns one period spanning the whole window.
    """
    first = int(start // 60) * 60
    last = int(-(-end // 60)) * 60
    return first, last, max(last - first, 60)


def summarise(samples: list[float]) -> dict[str, float | int]:
    """Count, median, tail percentiles and mean of ``samples``, rounded to 0.1."""
    if not samples:
        return {"count": 0}
    values = np.asarray(samples, dtype=np.float64)
    return {
        "count": len(samples),
        "p50": round(float(np.percentile(values, 50)), 1),
        "p95": round(float(np.percentile(values, 95)), 1),
        "p99": round(float(np.percentile(values, 99)), 1),
        "mean": round(float(values.mean()), 1),
        "max": round(float(values.max()), 1),
    }
