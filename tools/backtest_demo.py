"""Compare offline strategies on one reproducible battery replay."""

from collections import Counter
from datetime import UTC, datetime, timedelta
import json

from custom_components.effihavex_ai.ehx_core import Quantity, TimeInterval, Unit
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastPoint, ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.tariffs import PriceWindow, SettlementRule, TariffSchedule
from ehx_worker.backtest import ForecastVintage, ReplaySettings, Strategy, TariffVintage, backtest_s1
from ehx_worker.digital_twin import BatteryModel, ElectricalInput


def main() -> None:
    start = datetime(2026, 12, 12, tzinfo=UTC)
    span = timedelta(minutes=15)
    slots = tuple(TimeInterval(start + index * span, start + (index + 1) * span) for index in range(8))
    period = TimeInterval(start, slots[-1].end)
    windows = tuple(PriceWindow(slot, "0.12" if index < 4 else "0.65", "0.04")
                    for index, slot in enumerate(slots))
    tariff = TariffVintage(
        TariffSchedule("demo", "market-1", start, "PLN", windows, "synthetic"),
        SettlementRule("billing", "1", period, "PLN", fixed_charge="0.1"), start,
    )
    actual_pv = (0, 0, 0.6, 1.4, 0.8, 0.1, 0, 0)
    actual_load = (0.7, 0.8, 0.9, 0.8, 1.1, 1.1, 1.0, 0.9)
    realized = tuple(ElectricalInput(slot, pv, load, 4, 1)
                     for slot, pv, load in zip(slots, actual_pv, actual_load, strict=True))
    forecasts = tuple(
        ForecastVintage(ForecastSnapshot(
            f"{signal}-initial", signal, start, "demo", "synthetic",
            tuple(ForecastPoint(slot, Quantity(value, Unit.KW))
                  for slot, value in zip(slots, values, strict=True)),
        ), start)
        for signal, values in (("pv", (0, 0, 0.65, 1.3, 0.75, 0.1, 0, 0)),
                               ("load", (0.8, 0.8, 0.8, 0.8, 1, 1, 1, 1)))
    )
    results = {}
    settings = ReplaySettings("demo", "pv", "load", "PLN", 4, 1, horizon_slots=8,
                              throughput_cost_per_kwh="0.02")
    for strategy in Strategy:
        result = backtest_s1(
            BatteryModel(3, 2, 2, 0.95, 0.95, 0.5), 1.0, realized, forecasts,
            (tariff,), tariff, settings, strategy=strategy,
        )
        results[strategy] = {
            "bill_pln": result.bill.amount_due,
            "throughput_cost_pln": result.battery_throughput_cost,
            "terminal_kwh": result.terminal_kwh, "terminal_shortfall_kwh": result.terminal_shortfall_kwh,
            "unserved_kwh": result.unserved_kwh,
            "decisions": Counter(step.decision.reason for step in result.steps),
        }
    print(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()
