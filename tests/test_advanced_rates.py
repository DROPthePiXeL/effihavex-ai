"""Synthetic, fully closed month scenarios using the standalone add-on core."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON / "vendor"), str(ADDON)]

from app.advanced_rates import validate_advanced_rates
from app.comparison import compare_month, month_slots
from app.config import AddonConfig

ZONE = ZoneInfo("Europe/Warsaw")
OCTOBER = month_slots(datetime(2026, 11, 5, tzinfo=UTC), ZONE)
MARCH = month_slots(datetime(2026, 4, 5, tzinfo=UTC), ZONE)


def calendar():
    return {
        "plan": "G13", "currency": "EUR", "fixed_charge": "5", "export_mode": "none",
        "zones": [
            {"name": "Low", "rate": "1", "weekdays": "0-8", "weekends": "0-24"},
            {"name": "Mid", "rate": "2", "weekdays": "8-15,20-24", "weekends": ""},
            {"name": "High", "rate": "3", "weekdays": "15-20", "weekends": ""},
        ],
        "special_dates": ["2026-10-01"],
    }


def dynamic():
    return {
        "plan": "dynamic", "currency": "EUR", "fixed_charge": "3", "import_addon": "0.1",
        "import_prices": {"type": "ha", "entity_id": "sensor.import_price"},
        "export_mode": "rce", "export_prices": {"type": "ha", "entity_id": "sensor.spot"},
    }


class Prices:
    def __init__(self, rows=OCTOBER, unit="EUR/MWh"):
        self.slots = rows
        self.unit = unit
        self.calls = 0

    def get_statistics_metadata(self, ids):
        return {k: {"has_mean": True, "display_unit_of_measurement": self.unit} for k in ids}

    def get_hourly_prices(self, ids, start, end):
        self.calls += 1
        assert end - start == len(OCTOBER) * timedelta(hours=1)
        return {k: [{"start": t.timestamp(), "end": t.timestamp() + 3600, "mean": 500 if k == "sensor.spot" else 1000}
                    for t in self.slots] for k in ids}


def simulate(profile, slots=OCTOBER, source=None, export=False, missing=False, price_entities=()):
    profile = validate_advanced_rates(profile)
    assert validate_advanced_rates(profile) == profile
    active = AddonConfig(tariff_confirmed=True, tariff_currency="EUR", flat_import_rate=1,
                         monthly_fixed_charge=0, flat_export_rate=0)
    return compare_month(
        slots=slots, zone=ZONE, active="flat", tariffs={"flat": {"tariff_currency": "EUR"}},
        resolved={"flat": (active, None)}, states={"import": "fresh", "export": "fresh"},
        primary={"import": "a", **({"export": "b"} if export else {})}, selection_issues={},
        deltas={"a": {int(t.timestamp()): 1 for t in slots[int(missing):]},
                "b": {int(t.timestamp()): 0.5 for t in slots}},
        advanced_rates=profile, source=source, price_entities=price_entities,
    )


@pytest.mark.parametrize("slots", [OCTOBER, MARCH])
def test_g13_calendar_dst_repeats_wall_slot_without_duplicate_energy(slots):
    report = simulate(calendar(), slots)
    result = report["scenario"]
    assert report["best"] is None and len(report["rows"]) == 1
    expected = 0
    for t in slots:
        local = t.astimezone(ZONE)
        holiday = local.weekday() >= 5 or local.date().isoformat() == "2026-10-01"
        expected += 1 if holiday or local.hour < 8 else 3 if 15 <= local.hour < 20 else 2
    assert result["total"] == expected + 5
    assert sum(z["kwh"] for z in result["zones"]) == len(slots)
    assert result["difference_vs_active"] == result["total"] - len(slots)


@pytest.mark.parametrize("pattern", ["0-9", "1-8", "-1-8", "24-8", "0-8,7-8", "0-25", "0-8.5"])
def test_reject_overlap_invalid_and_incomplete_schedule(pattern):
    profile = calendar()
    profile["zones"][0]["weekdays"] = pattern
    with pytest.raises(ValueError):
        validate_advanced_rates(profile)


def test_custom_calendar_has_no_implicit_export_or_assumed_zero():
    profile = {**calendar(), "plan": "custom", "export_mode": "fixed", "export_rate": "0.5"}
    assert simulate(profile)["scenario"]["issue"] == "missing_export_meter"
    assert simulate(profile, export=True)["scenario"]["credit"] == 186.25
    assert simulate(calendar(), export=True)["scenario"]["issue"] == "missing_export_rate"
    assert simulate(calendar(), missing=True)["scenario"]["total"] is None


def test_current_zone_price_is_independent_and_requires_matching_fresh_entity():
    profile = calendar()
    quote = {"entity_id": "input_number.peak", "currency": "EUR", "kind": "rate",
             "state": "fresh", "value": 4.0, "unit": "EUR/kWh"}
    manual = simulate(profile)
    profile["zones"][2]["rate"] = {"entity_id": quote["entity_id"]}
    mixed = simulate(profile, price_entities=[quote])
    assert mixed["rows"] == manual["rows"]
    assert mixed["scenario"]["total"] == manual["scenario"]["total"] + manual["scenario"]["zones"][2]["kwh"]
    assert mixed["scenario"]["has_current_prices"] is True
    for bad in [None, {"state": "stale"}, {"kind": "fee"}, {"currency": "PLN"}, {"value": None},
                {"value": float("nan")}, {"unit": "EUR/MWh"}]:
        scenario = simulate(profile, price_entities=[] if bad is None else [{**quote, **bad}])["scenario"]
        assert scenario["issue"] == "entity_unavailable" and scenario["total"] is None
    profile["zones"][2]["rate"] = {"entity_id": "switch.wrong"}
    with pytest.raises(ValueError):
        validate_advanced_rates(profile)


def test_hourly_means_and_capped_deposit_do_not_double_credit():
    prices = Prices()
    profile = dynamic()
    direct = simulate(profile, source=prices, export=True)["scenario"]
    assert prices.calls == 1
    assert direct["total"] == 745 + 74.5 + 3 - 186.25
    profile["deposit"] = {"opening_credit": "700", "coefficient": "1.2"}
    result = simulate(profile, source=prices, export=True)["scenario"]
    assert result["credited_to_deposit"] == 223.50
    assert result["credit"] == 745
    assert result["closing_credit"] == 178.5
    assert result["total"] == 74.5 + 3


@pytest.mark.parametrize("prices", [
    Prices(OCTOBER[:-1]), Prices(OCTOBER + OCTOBER[:1]), Prices(unit="PLN/kWh"),
    Prices(unit="EUR"), None,
])
def test_hourly_gaps_duplicates_currency_and_unavailable_never_use_current_quote(prices):
    result = simulate(dynamic(), source=prices, export=True)["scenario"]
    assert result["issue"] and result["total"] is result["credit"] is None


def test_local_csv_iso_dst_negative_prices_and_validation():
    csv = "\n".join(f"{slot.astimezone(ZONE).isoformat()};-10,0" for slot in OCTOBER)
    profile = {**dynamic(), "import_prices": {"type": "csv", "unit": "MWh", "text": csv},
               "export_mode": "none", "export_prices": None}
    out = simulate(profile)["scenario"]
    assert out["total"] == 3 + 74.5 - 7.45
    assert simulate(profile, MARCH)["scenario"]["total"] is None
    for text in [csv + "\n" + csv.splitlines()[0], "2026-10-25T02:00:00;1", "2026-10-25T03:30Z;3",
                 "2026-10-25T00:00Z;NaN"]:
        with pytest.raises(ValueError):
            validate_advanced_rates({**profile, "import_prices": {"type": "csv", "unit": "kWh", "text": text}})


def test_scenario_reopens_without_changing_primary_tariff_and_can_be_cleared(tmp_path):
    from app.preferences import read_preference, save_edit
    from app.store import MvpStore

    path = tmp_path / "settings.db"
    store = MvpStore(path)
    store.set_setting("demo:tariff", '{"tariff_plan":"flat"}')
    save_edit(store, "demo", None, {"advanced_rates": calendar(), "revision": 0})
    reopened = MvpStore(path)
    assert read_preference(reopened, "demo", "advanced_rates") == calendar()
    assert read_preference(reopened, "supervisor", "advanced_rates") is None
    save_edit(reopened, "demo", None, {"advanced_rates": None, "revision": 1})
    assert read_preference(store, "demo", "advanced_rates") is None
    assert read_preference(store, "demo", "tariff") == {"tariff_plan": "flat"}


def test_rce_negative_hours_charge_directly_but_cannot_mint_deposit():
    hourly = "\n".join(f"{slot.isoformat()};-2" for slot in OCTOBER)
    plan = {**calendar(), "export_mode": "rce", "export_prices": {"type": "csv", "unit": "kWh", "text": hourly}}
    direct = simulate(plan, export=True)["scenario"]
    assert direct["credit"] == -745
    assert direct["total"] == direct["import_cost"] + 745 + direct["fixed"]
    plan["deposit"] = {"opening_credit": "0", "coefficient": "1"}
    pooled = simulate(plan, export=True)["scenario"]
    assert pooled["credit"] == pooled["closing_credit"] == pooled["credited_to_deposit"] == 0
    assert pooled["total"] == pooled["import_cost"] + pooled["fixed"]
