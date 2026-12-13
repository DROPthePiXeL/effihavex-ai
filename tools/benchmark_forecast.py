"""Reproduce the offline forecast comparison with a synthetic daily load."""

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
import json
from statistics import median
from time import perf_counter

from custom_components.effihavex_ai.ehx_core import Quantity, TimeInterval, Unit
from ehx_worker.forecast import BaselineModel, ForecastRequest, ForecastTarget, HistoricalPoint, benchmark


START = datetime(2026, 1, 1, tzinfo=UTC)
STEP = timedelta(minutes=15)
SLOTS = 96


def main() -> None:
    observations = []
    for index in range(37 * SLOTS):
        day, slot = divmod(index, SLOTS)
        start = START + index * STEP
        interval = TimeInterval(start, start + STEP)
        peak = 550 if 28 <= slot < 36 else 710 if 68 <= slot < 84 else 0
        watts = 400 + peak + 40 * (start.weekday() >= 5) + 5 * day + ((slot * 11 + day * 17) % 19) * 3
        available = interval.end + (2 * STEP if index % 37 == 0 else timedelta())
        observations.append(
            HistoricalPoint(f"base-{index}", "base", interval, Quantity(watts, Unit.W), available, "synthetic")
        )
    origins = []
    for day in range(28, 35):
        as_of = START + timedelta(days=day)
        origins.append(ForecastRequest(
            "base", ForecastTarget.BASE_LOAD, as_of,
            tuple(item.interval for item in observations[day * SLOTS: (day + 2) * SLOTS]),
            "synthetic", "baseline-fixture", Quantity(600, Unit.W),
        ))
    timings = []
    reference = None
    for _ in range(7):
        start = perf_counter()
        scores = benchmark(origins, observations, observations, models=tuple(BaselineModel))
        timings.append(perf_counter() - start)
        if reference is not None and scores != reference:
            raise RuntimeError("seeded forecast comparison was not deterministic")
        reference = scores
    print(json.dumps({
        "runs": len(timings), "origins": len(origins), "wall_p50_seconds": median(timings),
        "wall_max_seconds": max(timings),
        "scores": {result.model: asdict(result.score) for result in scores},
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
