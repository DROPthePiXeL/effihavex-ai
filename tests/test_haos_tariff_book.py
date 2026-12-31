"""HAOS price entities, alternative plans and read-only weather using synthetic HA replies."""
from datetime import datetime, UTC, timedelta
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON), str(ADDON / "vendor")]

import run  # noqa: E402
from app.comparison import compare_month, month_slots  # noqa: E402
from app.config import AddonConfig  # noqa: E402
from app.mvp_pipeline import run_mvp_cycle  # noqa: E402
from app.preferences import resolve_tariff  # noqa: E402
from app.observations import price_reading  # noqa: E402
from app.store import MvpStore  # noqa: E402
from app.supervisor_client import SupervisorHaClient, ReadOnlyViolationError  # noqa: E402

H = timedelta(hours=1)
NOW = datetime(2026, 11, 30, 22, tzinfo=UTC)
GRID = "sensor.grid"
PRICE = "sensor.price"
FEE = "input_number.fee"
G11 = dict(tariff_plan="G11", tariff_currency="PLN", flat_import_rate={"entity_id": PRICE},
           flat_export_rate=None, off_peak_import_rate=None, monthly_fixed_charge={"entity_id": FEE})
G12 = {**G11, "tariff_plan": "G12", "flat_import_rate": "1", "off_peak_import_rate": "0.5",
       "monthly_fixed_charge": "10", "make_active": False}


class LocalSource:
    is_demo = False
    price = "1000"
    gap = False

    def get_config(self):
        return {"currency": "PLN", "time_zone": "Europe/Warsaw"}

    def get_energy_prefs(self):
        return {"energy_sources": [{"type": "grid", "stat_energy_from": GRID}]}

    def get_entity_registry(self):
        return []

    def get_label_registry(self):
        return []

    def get_context_states(self):
        return [{"entity_id": PRICE, "state": self.price, "last_updated": NOW.isoformat(),
                 "attributes": {"unit_of_measurement": "PLN/MWh", "friendly_name": "Stawka za energię"}},
                {"entity_id": FEE, "state": "10", "attributes": {"unit_of_measurement": "PLN"}},
                {"entity_id": "weather.local", "state": "cloudy", "last_updated": NOW.isoformat(),
                 "attributes": {"temperature_unit": "°C", "temperature": 5, "supported_features": 1}},
                {"entity_id": "person.someone", "state": "not_home", "attributes": {"private": "other"}}]

    def get_weather_forecast(self, entity_id, forecast_type):
        assert (entity_id, forecast_type) == ("weather.local", "daily")
        return [{"datetime": "2026-12-01T10:00:00+00:00", "temperature": 7, "condition": "sunny"}]

    def get_statistics_metadata(self, ids):
        return {eid: {"unit_of_measurement": "kWh", "has_sum": True} for eid in ids}

    def get_hourly_statistics(self, ids, start, end):
        assert ids == [GRID]
        slots = [start + n * H for n in range((end - start) // H)]
        return {GRID: [{"start": t.timestamp(), "sum": t.timestamp() // 3600} for t in slots
                       if not (self.gap and t == NOW.replace(month=10, day=2))]}


def session(tmp_path, source):
    return run.AddonState(mode="supervisor", config=AddonConfig(), source=source,
                          store=MvpStore(tmp_path / "rates.db"))


def refresh(state):
    state.latest = run_mvp_cycle(state._explicit_source, state.config, state.store, now=NOW, mode=state.mode)
    return state.latest


def test_book_archive_manual_entity_switch_restart_and_stale_price(tmp_path):
    source = LocalSource()
    state = session(tmp_path, source)
    initial = refresh(state)
    assert len(initial["price_entities"]) == 2 and "person.someone" not in str(initial)
    state.update_settings({"tariff": G11, "revision": 0})
    first = refresh(state)
    assert first["monthly_bill"]["import_rate"] == 1
    assert first["energy"]["periods"]["hour"]["cost"] == 1
    assert first["tariff_comparison"]["best"] is None
    state.update_settings({"tariff": G12, "revision": 1})
    state = session(tmp_path, source)
    assert state.get_settings_payload()["tariff"]["tariff_plan"] == "G11"
    comparison = refresh(state)["tariff_comparison"]
    assert comparison["month"] == "2026-10" and comparison["covered_hours"] == 745
    assert comparison["best"] == "G12" and comparison["saving"] == 155.5
    assert [r["total"] for r in comparison["rows"]] == [599.5, 755]
    state.update_settings({"tariff": {**G12, "tariff_plan": "G12w", "make_active": True}, "revision": 2})
    report = refresh(state)["tariff_comparison"]
    assert report["best"] == report["active"] == "G12w" and report["saving"] == 0
    with pytest.raises(ValueError):
        state.update_settings({"tariff": {"remove": "G12w"}, "revision": 3})

    source.gap = True
    assert refresh(state)["tariff_comparison"]["best"] is None
    source.gap = False
    state.update_settings({"tariff": G11, "revision": 3})
    source.price = "unavailable"
    offline = refresh(state)
    assert offline["tariff_comparison"]["best"] is None
    assert offline["monthly_bill"]["status"] == "tariff_unconfirmed"
    assert offline["energy"]["periods"]["hour"]["cost"] is None
    assert offline["tomorrow_forecast"]["total_p50_kwh"] is not None
    archive = state.store.tariff_history(state.mode, "2026-11")
    assert len(archive) == 1 and archive[0]["best"] == "G12"
    assert not state.store.tariff_history("demo", "2026-11")
    assert not state.store.tariff_history(state.mode, "2026-10")


def test_only_compatible_prices_and_weather_can_be_selected(tmp_path):
    state = session(tmp_path, LocalSource())
    refresh(state)
    for wrong in ({"tariff": {**G11, "tariff_currency": "EUR"}},
                  {"tariff": {**G11, "flat_import_rate": {"entity_id": FEE}}},
                  {"tariff": {**G11, "monthly_fixed_charge": {"entity_id": PRICE}}},
                  {"weather_entity": "weather.unknown"}, {"weather_entity": PRICE}):
        with pytest.raises(ValueError):
            state.update_settings({"revision": 0, **wrong})
    state.update_settings({"revision": 0, "weather_entity": "weather.local"})
    assert refresh(state)["outlook"]["weather"]["tomorrow"]["kind"] == "daily"
    assert len(month_slots(NOW.replace(month=4, day=2), ZoneInfo("Europe/Warsaw"))) == 743
    sample = LocalSource().get_context_states()[0]
    assert price_reading(sample, NOW + 24 * H)["state"] == "stale"
    assert price_reading({**sample, "state": "0"}, NOW)["value"] == 0
    assert price_reading({**sample, "state": "-3"}, NOW)["state"] == "invalid"
    assert price_reading({**sample, "attributes": {"unit_of_measurement": "kWh"}}, NOW) is None


def test_export_charge_credit_and_tie_on_identical_import_prices():
    zone = ZoneInfo("Europe/Warsaw")
    slots = month_slots(NOW, zone)
    plan = {**G11, "flat_import_rate": "1", "flat_export_rate": "0.5", "monthly_fixed_charge": "10"}
    plans = {"G11": plan, "flat": {**plan, "tariff_plan": "flat"}}
    inputs = dict(slots=slots, zone=zone, active="G11", tariffs=plans,
                  resolved={k: resolve_tariff(AddonConfig(), v, True, {}) for k, v in plans.items()},
                  primary={"import": "a", "export": "b"}, states={"import": "fresh", "export": "fresh"},
                  deltas={"a": {int(s.timestamp()): 2 for s in slots},
                          "b": {int(s.timestamp()): 1 for s in slots}})
    tie = compare_month(**inputs, selection_issues={})
    assert tie["tied"] and tie["saving"] == 0 and tie["best"] is None
    assert tie["rows"][0]["total"] == 745 * 1.5 + 10
    missing = compare_month(**inputs, selection_issues={"export": "selection_missing"})
    assert missing["saving"] is None and all(row["total"] is None for row in missing["rows"])


def test_weather_socket_consumes_one_forecast_and_rejects_bad_requests():
    sent = []
    replies = iter([{"type": "auth_required"}, {"type": "auth_ok"},
                    {"id": 1, "type": "result", "success": True},
                    {"id": 1, "type": "event", "event": {"type": "daily", "forecast": [{"temperature": 1}]}}])

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            sent.append("closed")

        def send_json(self, msg):
            sent.append(msg["type"])

        def recv_json(self):
            return next(replies)

    client = SupervisorHaClient(token="test", ws_factory=lambda _: Socket())
    for bad in (("switch.x", "daily"), ("weather.local", "control")):
        with pytest.raises(ReadOnlyViolationError):
            client.get_weather_forecast(*bad)
    assert not sent
    assert client.get_weather_forecast("weather.local", "daily") == [{"temperature": 1}]
    assert sent == ["auth", "weather/subscribe_forecast", "closed"]
