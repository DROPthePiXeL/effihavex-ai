"""Native WS, entity registry, Recorder and lifecycle. No external devices."""
import asyncio
from datetime import timedelta
import json
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_recorder_block_till_done

from custom_components.effihavex_ai import advisory_history
from custom_components.effihavex_ai.const import DOMAIN

pytestmark = pytest.mark.asyncio
ATTRS = {"device_class": "energy", "state_class": "total_increasing", "unit_of_measurement": "kWh",
         "friendly_name": "CANARY private room /home/key?token=CANARY"}


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


async def setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={"operating_mode": "monitor"}, minor_version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    return entry


@pytest.mark.parametrize("old_mode", ["assisted_control", "autonomous_control"])
async def test_historical_mode_capped_without_overwriting(hass, old_mode):
    entry = MockConfigEntry(domain=DOMAIN, data={"operating_mode": old_mode}, minor_version=1)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.runtime_data.observer.enabled and entry.runtime_data.platforms == ("binary_sensor",)
    assert entry.data["operating_mode"] == old_mode
    assert "operating_mode" not in entry.options
    assert not entry.runtime_data.worker_bridge.configured


async def call(client, cmd="dashboard", error=None, **args):
    await client.send_json_auto_id({"type": f"{DOMAIN}/observer/{cmd}", **args})
    msg = await client.receive_json()
    if error:
        assert not msg["success"] and msg["error"]["code"] == error, msg
        return None
    assert msg["success"], msg
    return msg["result"]


def source(hass, unique="private_serial_CANARY"):
    return er.async_get(hass).async_get_or_create("sensor", "fixture", unique, suggested_object_id="canary")


async def bind(client, entity, **fields):
    d = await call(client)
    return await call(client, "save", entity_id=entity, revision=d["revision"],
                      **({"unit": "kWh", "metric": "import"} | fields))


async def test_real_daily_evidence_and_reload(recorder_mock, hass, hass_ws_client, hass_read_only_access_token):
    await hass.config.async_set_time_zone("UTC")
    entry = await setup(hass)
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    assert (await call(admin))["binding"] is None
    meter = source(hass)
    end = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    for h, val in [(-24, "1000"), (-12, "1004.25"), (0, "1009")]:
        hass.states.async_set(meter.entity_id, val, ATTRS, timestamp=(end + timedelta(hours=h)).timestamp())
    await async_recorder_block_till_done(hass)
    d = await bind(admin, meter.entity_id)
    assert d["binding"]["value"] == 1009 and d["enabled"] and d["last_input"]
    for cmd, args in [("dashboard", {}), ("history", {"days": 1}), ("export", {}),
                      ("pause", {"paused": True}), ("save", {"entity_id": meter.entity_id, "unit": "kWh",
                                                              "metric": "import", "revision": d["revision"]})]:
        await call(viewer, cmd, error="unauthorized", **args)
    await bind(admin, meter.entity_id, metric="export", error="invalid_configuration")
    counts = []
    for _ in range(4):
        rt = entry.runtime_data
        report = await call(admin, "history", days=1)
        assert report["days"][0]["value"] == 9
        assert report["source_id"] == d["binding"]["source_id"]
        assert (await call(admin, "history", days=1)) == report
        export = await call(admin, "export")
        assert export["history"]["days"][0]["value"] == 9
        assert export["timings"]["cache_hits"] == export["timings"]["queries"] == 1
        assert export["safety"]["physical_dispatches"] == 0
        for canary in ("CANARY", "private", "sensor.", meter.id, "token=", "/home/", "points", "source_id"):
            assert canary not in json.dumps(export)
        counts.append((len(rt._listeners), export["timings"]["listeners"], export["pending"]))
        if len(counts) < 4:
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
            assert rt.closed and rt.observer._unsubscribe is None and rt.observer._job is None
    assert len(set(counts)) == 1 and counts[0][1:] == (1, 0)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await call(admin, error="unavailable")


async def test_unknown_observer_schema_is_never_rewritten(hass, hass_ws_client):
    stored = {"schema_version": 2, "binding": {"future_data": "private_CANARY"}}
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"observer": stored}, minor_version=2)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    admin = await hass_ws_client()
    d = await call(admin)
    assert d["paused"] and d["last_error"] == "unconfirmed"
    await call(admin, "pause", paused=False, error="invalid_configuration")
    assert entry.options["observer"] == stored
    assert "CANARY" not in json.dumps(await call(admin, "export"))


async def test_temperature_only_live_history_and_export(recorder_mock, hass, hass_ws_client):
    await hass.config.async_set_time_zone("UTC")
    await setup(hass)
    admin = await hass_ws_client()
    thermo = source(hass)
    midnight = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    for hours in range(24):
        hass.states.async_set(thermo.entity_id, str(20 + hours % 2), {
            "device_class": "temperature", "state_class": "measurement", "unit_of_measurement": "°C"},
            timestamp=(midnight - timedelta(hours=24-hours)).timestamp())
    await async_recorder_block_till_done(hass)
    d = await bind(admin, thermo.entity_id, metric="temperature", unit="°C")
    assert d["binding"]["value"] == 21 and "energy-flow" not in d["modules"]
    report = await call(admin, "history", days=1)
    assert report["days"][0]["value"] == 20.5 and report["days"][0]["coverage"] == 1
    assert (await call(admin, "export"))["history"]["days"][0]["value"] == 20.5


async def test_rename_replacement_missing_no_recorder_temperature(hass, hass_ws_client):
    entry = await setup(hass)
    admin = await hass_ws_client()
    meter = source(hass)
    hass.states.async_set(meter.entity_id, "0", ATTRS)
    d = await bind(admin, meter.entity_id)
    assert d["binding"]["value"] == 0
    report = await call(admin, "history", days=1)
    assert report["reason"] == "recorder_unavailable" and report["days"][0]["value"] is None
    registry = er.async_get(hass)
    meter = registry.async_update_entity(meter.entity_id, new_entity_id="sensor.renamed")
    hass.states.async_set(meter.entity_id, "unavailable", ATTRS)
    await hass.async_block_till_done()
    assert (await call(admin))["binding"]["issue"] == "unavailable"
    hass.states.async_set(meter.entity_id, "1001", ATTRS)
    preview = (await call(admin))["binding"]
    assert preview["source_id"] == d["binding"]["source_id"] and preview["value"] == 1001
    hass.states.async_set(meter.entity_id, "1", dict(ATTRS, unit_of_measurement="Wh"))
    assert (await call(admin))["binding"]["issue"] == "unit_changed"
    registry.async_remove(meter.entity_id)
    replacement = registry.async_get_or_create("sensor", "fixture", "second", suggested_object_id="renamed")
    hass.states.async_set(replacement.entity_id, "11", {"device_class": "temperature", "unit_of_measurement": "°C"})
    await hass.async_block_till_done()
    assert (await call(admin))["binding"]["issue"] == "missing"
    await call(admin, "history", days=1, error="invalid_configuration")
    d = await bind(admin, replacement.entity_id, metric="temperature", unit="°C", replace=True)
    assert "energy-flow" not in d["modules"] and d["binding"]["value"] == 11
    await call(admin, "pause", paused=True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert (await call(admin))["paused"]
    await call(admin, "history", days=30, error="invalid_configuration")
    assert (await call(admin, "pause", paused=False))["binding"]["value"] == 11
    await hass.config_entries.async_remove(entry.entry_id)
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_coalesced_reads_user_isolation_and_cancel(hass, hass_ws_client):
    entry = await setup(hass)
    admin = await hass_ws_client()
    meter = source(hass)
    hass.states.async_set(meter.entity_id, "10", ATTRS)
    await bind(admin, meter.entity_id)
    controller = entry.runtime_data.observer
    started, release = asyncio.Event(), asyncio.Event()
    real = advisory_history.async_read_observer_history

    async def delayed(*args, **kwargs):
        started.set()
        await release.wait()
        return await real(*args, **kwargs)

    with patch.object(advisory_history, "async_read_observer_history", side_effect=delayed) as read:
        tasks = [asyncio.create_task(controller.history("one", 1)) for _ in range(2)]
        await asyncio.wait_for(started.wait(), 2)
        assert read.call_count == 1
        with pytest.raises(RuntimeError):
            await controller.history("two", 1)
        release.set()
        left, right = await asyncio.gather(*tasks)
        assert left == right and controller.dashboard("two")["history"] is None
        started.clear()
        release.clear()
        pending = asyncio.create_task(controller.history("two", 1))
        await asyncio.wait_for(started.wait(), 2)
        await call(admin, "pause", paused=True)
        with pytest.raises(RuntimeError):
            await pending
        assert controller._job is None and controller.dashboard("one")["history"] is None


async def test_ac_bus_uses_one_day_per_meter_and_redacts(recorder_mock, hass, hass_ws_client,
                                                        hass_read_only_access_token):
    await hass.config.async_set_time_zone("UTC")
    entry = await setup(hass)
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    end = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    names = {}
    # 12 + 6 + 2 = 14 + 4 + 1 + 1, all cumulative deltas across identical day boundaries.
    for role, kwh in dict(imported=12, generation=6, discharge=2, load=14, export=4, charge=1, losses=1).items():
        meter = er.async_get(hass).async_get_or_create("sensor", "fixture", role, suggested_object_id=role)
        names[role] = meter.entity_id
        for day, val in ((1, 100), (0, 100 + kwh)):
            hass.states.async_set(meter.entity_id, str(val), ATTRS, timestamp=(end - timedelta(days=day)).timestamp())
    await async_recorder_block_till_done(hass)
    imported = names.pop("imported")
    d = await bind(admin, imported)
    args = {"revision": d["revision"], "confirmed": True, "sources": names}
    await call(viewer, "balance", error="unauthorized", **args)
    for invalid in ({"confirmed": False}, {"sources": dict(names, load=imported)},
                    {"sources": dict(names, load=names["generation"])}, {"sources": dict(names, load="absent")}):
        await call(admin, "balance", error="invalid_configuration", **(args | invalid))
    assert entry.runtime_data.observer.queries == 0
    data = await call(admin, "balance", **args)
    assert data["pending"] == 0 and data["balance"]["status"] == "complete"
    assert data["balance"]["residual"] == 0 and data["history"]["days"][0]["value"] == 12
    export = await call(admin, "export")
    assert export["balance"] == data["balance"] and "sensor." not in json.dumps(export)
    assert await hass.config_entries.async_reload(entry.entry_id)
    d = await call(admin)
    assert d["balance_sources"] == names and d["balance"] is None
    for loss, status, residual in [("", "incomplete", None), ("absent", "inconsistent", 1)]:
        d = await call(admin, "balance", confirmed=True, revision=d["revision"], sources=dict(names, losses=loss))
        assert d["balance"]["status"] == status and d["balance"]["residual"] == residual
