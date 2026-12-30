"""Offline resident scenarios. Always use the code shipped in the add-on."""
from datetime import UTC, datetime, timedelta
import json
from io import BytesIO
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

ADDON = Path(__file__).resolve().parents[1] / "effihavex_ai"
sys.path[:0] = [str(ADDON / "vendor"), str(ADDON)]
import run
from app.config import AddonConfig
from app.store import MvpStore
from app.mvp_pipeline import run_mvp_cycle
from app.supervisor_client import ReadOnlyViolationError, SupervisorApiError
from app.tariff_engine import estimate_monthly_bill_tariffs

NOW = datetime(2026, 1, 30, 12, 31, 12, tzinfo=UTC)
H = timedelta(hours=1)
GRID = "sensor.grid"


class Meter:
    is_demo = False

    def __init__(self, case="normal"):
        self.case = case

    def get_config(self):
        if self.case == "failure":
            raise SupervisorApiError("private-error-canary")
        return {"time_zone": "UTC", "currency": "EUR"}

    def get_energy_prefs(self):
        ids = [GRID, "sensor.second"] if self.case == "two" else [GRID]
        grid = {"type": "grid", "flow_from": [{"stat_energy_from": eid} for eid in ids]}
        if self.case == "pv":
            grid["flow_to"] = [{"stat_energy_to": "sensor.out"}]
            return {"energy_sources": [grid, {"type": "solar", "stat_energy_from": "sensor.pv"}]}
        return {"energy_sources": [grid]}

    def get_label_registry(self):
        return []

    def get_entity_registry(self):
        return []

    def get_statistics_metadata(self, ids):
        return {eid: {"unit_of_measurement": {"unknown": "W", "wh": "Wh"}.get(self.case, "kWh"),
                      "has_sum": True} for eid in ids}

    def get_hourly_statistics(self, ids, start, end):
        data = {}
        for eid in ids:
            rate = {"sensor.out": .25, "sensor.pv": .75, "sensor.second": 2}.get(eid, 1)
            rate *= {"wh": 1000, "zero": 0}.get(self.case, 1)
            rows = []
            for i in range((end - start) // H):
                dt = start + i * H
                if self.case == "empty" or self.case == "stale" and dt >= end - 24 * H:
                    continue
                if self.case == "sparse" and dt not in (end - 360 * H, end - 361 * H):
                    continue
                if self.case == "gap" and dt == end - 75 * H:
                    continue
                rows.append(dict(start=dt.timestamp(), end=(dt + H).timestamp(), sum=i * rate, state=i * rate))
            data[eid] = rows[-360:-359] if self.case == "one" else rows
        return data


def priced(**options):
    return AddonConfig(tariff_confirmed=True, tariff_currency="EUR", flat_import_rate=1,
                       flat_export_rate=1, monthly_fixed_charge=0, **options)


def cycle(tmp_path, case="normal", cfg=None):
    return run_mvp_cycle(Meter(case), cfg or AddonConfig(), MvpStore(tmp_path / "test.db"), now=NOW)


def test_unconfirmed_has_energy_but_no_cost(tmp_path):
    s = cycle(tmp_path)
    assert s["monthly_bill"]["projected_month_bill"] is None
    assert s["monthly_bill"]["status"] == "tariff_unconfirmed"
    assert s["tomorrow_forecast"]["total_p50_kwh"] == 24
    assert s["tomorrow_forecast"].get("tomorrow_estimated_cost") is None
    assert s["issued_at"] == NOW.isoformat()
    assert s["observation_cutoff"] == NOW.replace(minute=0, second=0).isoformat()
    assert s["issued_accuracy"]["count"] == 0
    assert s["availability"]["latest_measurement"] == s["observation_cutoff"]


@pytest.mark.parametrize("case", ["empty", "sparse", "stale", "unknown", "two"])
def test_missing_input_cannot_bill(tmp_path, case):
    s = cycle(tmp_path, case, priced())
    assert s["monthly_bill"]["projected_month_bill"] is None
    assert s["tomorrow_forecast"]["total_p50_kwh"] is None
    assert not all(g["passed"] for g in s["autonomy"]["readiness_gates"])
    if case == "stale":
        assert s["availability"]["state"] == "stale"
        assert s["yesterday_observer_check"]["coverage"] == .5


@pytest.mark.parametrize("case,total", [("normal", 24), ("wh", 24), ("zero", 0), ("pv", 24)])
def test_normalized_closed_hours(tmp_path, case, total):
    s = cycle(tmp_path, case, priced())
    assert s["yesterday_observer_check"]["value_kwh"] == total
    assert s["tomorrow_forecast"]["total_p50_kwh"] == total
    b = s["monthly_bill"]
    assert b["month_to_date_kwh"] == 29.5 * total
    assert b["remaining_predicted_kwh"] == 1.5 * total
    assert b["projected_month_bill"] == 31 * total - (177 if case == "pv" else 0)
    assert b["tomorrow_all_rates_equal"] and not b["tomorrow_cheapest_hours"]
    assert not b["tomorrow_expensive_hours"]
    assert s["availability"]["state"] == "fresh"


def test_gaps_aren_t_free(tmp_path):
    b = cycle(tmp_path, "gap", priced())["monthly_bill"]
    assert b["past_gap_hours"] == 2
    assert b["month_to_date_kwh"] == 706
    assert b["projected_month_bill"] is None


def test_one_old_reading_is_dated_but_not_consumption(tmp_path):
    s = cycle(tmp_path, "one", priced())
    assert s["availability"]["state"] == "stale"
    assert s["availability"]["latest_measurement"] == (NOW.replace(minute=0, second=0) - 359 * H).isoformat()
    assert s["tomorrow_forecast"]["total_p50_kwh"] is None
    assert s["monthly_bill"]["projected_month_bill"] is None


def test_denial_is_visible_after_restart_even_if_refresh_failed(tmp_path, monkeypatch):
    db = tmp_path / "read.db"
    cycle_store = MvpStore(db)
    state = run.AddonState(mode="supervisor", config=priced(), store=cycle_store, source=Meter())
    state.refresh()
    monkeypatch.setenv("SUPERVISOR_TOKEN", "mock-only")
    client = run.build_data_source("supervisor", priced(), cycle_store)
    client._ws_factory = lambda *a: pytest.fail("unexpected transport")
    with pytest.raises(ReadOnlyViolationError):
        client.ws_call("energy/get_prefs", id=4)
    restarted = run.AddonState(mode="supervisor", config=priced(), store=MvpStore(db), source=Meter())
    assert restarted.snapshot()["autonomy"]["blocked_commands_count"] == 1
    assert restarted.refresh()["autonomy"]["blocked_commands_count"] == 1


def test_rounding_is_reconciled_without_double_credit():
    # One half-cent of measured credit rounds up, as does the net invoice.
    start = datetime(2026, 1, 1, tzinfo=UTC)
    imports = {int((start + i * H).timestamp()): 1 for i in range(705)}
    exports = dict.fromkeys(imports, .125)
    hours = [{"start": (start + (720 + i) * H).isoformat(), "local_hour": f"{i:02}:00",
              "p50_kwh": 1.0} for i in range(24)]
    b = estimate_monthly_bill_tariffs(now_utc=start + 705 * H, zone=ZoneInfo("UTC"), config=priced(),
                                      import_deltas=imports, export_deltas=exports,
                                      tomorrow_hourly=hours, tomorrow_kwh_p50=24)
    assert b["rounding_adjustment"] == .01
    assert b["gross_import_cost"] - b["export_credit"] + b["rounding_adjustment"] == pytest.approx(
        b["projected_month_bill"])


def test_export_credit_once():
    first = datetime(2026, 1, 1, tzinfo=UTC)
    imports = {int((first + i * H).timestamp()): 1.6 for i in range(708)}
    imports[int(first.timestamp())] += 30.99
    exports = dict.fromkeys(imports, 0)
    exports[int(first.timestamp())] = 1.68
    hours = [{"start": (first + (720 + i) * H).isoformat(), "local_hour": f"{i:02}:00",
              "p50_kwh": 1.0} for i in range(24)]
    b = estimate_monthly_bill_tariffs(now_utc=NOW, zone=ZoneInfo("UTC"), config=priced(),
                                      import_deltas=imports, export_deltas=exports,
                                      tomorrow_hourly=hours, tomorrow_kwh_p50=24)
    assert (b["zones"]["flat"]["cost"], b["export_credit"], b["projected_month_bill"]) == (
        1199.79, 1.68, 1198.11)


def test_stale_on_error_and_restart_and_separate_modes(tmp_path):
    db = tmp_path / "pilot.db"
    meter = Meter()
    def reopen(mode):
        return run.AddonState(mode=mode, store=MvpStore(db), config=priced(), source=meter)
    state = reopen("supervisor")
    fresh = state.refresh()
    meter.case = "failure"
    with pytest.raises(SupervisorApiError):
        state.refresh()
    for snap in (state.latest, reopen("supervisor").latest):
        assert snap["availability"]["state"] == "stale"
        assert snap["availability"]["last_success"] == fresh["issued_at"]
        assert snap["availability"]["latest_measurement"]
        assert snap["monthly_bill"]["projected_month_bill"] is None
        assert snap["yesterday_observer_check"]["value_kwh"] == 24
    assert reopen("demo").latest is None
    assert "private-error-canary" not in str(state.last_error)


def local_post(state, body):
    class Local(run.make_handler(state)):
        def __init__(self):
            self.path = "/api/settings"
            raw = json.dumps(body).encode()
            self.headers = {"Content-Length": str(len(raw))}
            self.rfile = BytesIO(raw)

        def _send_json(self, status, payload):
            self.answer = (status, payload)

    handler = Local()
    handler.do_POST()
    return handler.answer


TARIFF = dict(tariff_plan="flat", tariff_currency="EUR", flat_import_rate="1.50",
              flat_export_rate="0.5", monthly_fixed_charge="5", off_peak_import_rate=None)


def test_ingress_confirm_revisit_reset_without_losing_language(tmp_path):
    meter = Meter("two")
    def reopen():
        return run.AddonState(mode="supervisor", config=AddonConfig(), source=meter,
                              store=MvpStore(tmp_path / "edit.db"))
    state = reopen()
    assert state.refresh()["selection_issues"]["import"] == "selection_required"
    assert local_post(state, {"language": "en"})[0] == 200
    choice = {"import": "sensor.second", "export": None}
    meter.case = "failure"  # settings must never call HA
    status, saved = local_post(state, {"revision": 0, "meters": choice})
    assert status == 200 and saved["meters"] == choice
    assert state.latest is None and reopen().latest is None
    assert local_post(state, {"revision": 0, "meters": None})[0] != 200
    meter.case = "two"
    assert state.refresh()["tomorrow_forecast"]["total_p50_kwh"] == 48
    assert local_post(state, {"revision": 1, "tariff": TARIFF})[0] == 200
    assert state.latest is None and not state.history()
    state = reopen()
    assert state.get_settings_payload()["language"] == "en"
    assert state.refresh()["monthly_bill"]["projected_month_bill"] > 5
    assert state.latest["primary_sources"]["import"] == "sensor.second"
    meter.case = "normal"
    assert state.refresh()["selection_issues"]["import"] == "selection_missing"
    assert local_post(state, {"revision": 2, "meters": None})[0] == 200
    assert local_post(state, {"revision": 3, "tariff": None})[0] == 200
    assert reopen().refresh()["monthly_bill"]["status"] == "tariff_unconfirmed"
    assert reopen().get_settings_payload()["language"] == "en"


def test_corrections_validate_and_invalidate(tmp_path):
    state = run.AddonState(mode="supervisor", config=AddonConfig(), source=Meter("pv"),
                           store=MvpStore(tmp_path / "pv.db"))
    state.refresh()
    for edit in [{"tariff": {**TARIFF, "flat_import_rate": value}}
                 for value in ("", "NaN", "1e55", True, -2, "0.000000000001")] + [
        {"meters": {"import": GRID, "export": GRID}},
        {"meters": {"import": "sensor.pv", "export": None}},
        {"meters": {"import": "sensor.unknown", "export": None}},
        {"tariff": {**TARIFF, "control": True}},
        {"tariff": {**TARIFF, "tariff_plan": "G12"}},
        {"meters": None, "tariff": None},
    ]:
        assert local_post(state, {"revision": 0, **edit})[0] == 400
    assert state.latest and state.store.settings_revision() == 0
    for rev, export in enumerate(("sensor.out", None)):
        assert local_post(state, {"revision": rev, "meters": {"import": GRID, "export": export}})[0] == 200
        assert state.refresh()["primary_sources"].get("export") == export
    assert local_post(state, {"revision": 2, "tariff": {**TARIFF, "flat_export_rate": None}})[0] == 200
    assert state.refresh()["monthly_bill"]["status"] == "estimated"


def test_unavailable_views_use_local_forms():
    ui = ADDON / "ui"
    index = (ui / "index.html").read_text(encoding="utf-8")
    for key in ("meters-form", "tariff-form", "pilot-next", "issued-evidence", "meter-status"):
        assert f'id="{key}"' in index
    for lang in ("pl", "en"):
        labels = json.loads((ui / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
        for reason in ("past_gaps", "stale", "tariff_unconfirmed", "role_conflict", "selection_required",
                       "unknown_unit", "no_import_source", "insufficient_history"):
            assert labels[f"pilot.{reason}"]
