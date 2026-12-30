"""L0 opt-in worker contract with Recorder, real WorkerClient and a captured transport."""

from datetime import timedelta
import json
from unittest.mock import patch
from uuid import uuid4

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_recorder_block_till_done

from custom_components.effihavex_ai.const import CONF_OPERATING_MODE, DOMAIN
from custom_components.effihavex_ai.ehx_core.compute import DatasetSnapshot
from custom_components.effihavex_ai.worker_client import RemoteWorkerTLS, WorkerClient
from custom_components.effihavex_ai.worker_trial import _import_value

pytestmark = pytest.mark.asyncio


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


async def _call(client, endpoint, **fields):
    await client.send_json_auto_id({"type": f"{DOMAIN}/{endpoint}", **fields})
    return await client.receive_json()


class _Capture:
    """Transport spy. Never opens a socket or loads any TLS keys."""

    def __init__(self, remote):
        self.base = {"api_version": 1, "schema_version": 1, "worker_instance": str(uuid4())}
        self.calls = []
        self.remote = remote
        self.job = None
        self.result = {"count": 1, "minimum": 9, "maximum": 9, "mean": 9}

    async def __call__(self, method, path, body=None, **options):
        self.calls.append((method, path, body))
        if path in ("/v1/negotiate", "/v1/heartbeat"):
            return {**self.base, "status": "ready", "engine_version": "0.4.6",
                    "capabilities": ["dataset_summary" if self.remote else "series_summary"],
                    "worker_time": dt_util.utcnow().isoformat().replace("+00:00", "Z"),
                    **({"scope": "minimized_dataset"} if self.remote else {})}
        if path == "/v1/jobs":
            self.job = {**self.base, **{k: body[k] for k in ("config_revision", "request_id", "expires_at")},
                        "dataset_snapshot_id": body["payload"].get("snapshot_id")}
            return {**self.job, "state": "queued"}
        if method == "DELETE":
            assert path == f"/v1/jobs/{self.job['request_id']}"
            return {**self.job, "state": "cancelled"}
        assert method == "GET"
        return {**self.job, "state": "succeeded", "result": self.result}


@pytest.mark.parametrize("remote", [False, True])
async def test_trial_explicit_admin_only_minimal_verified_summary(
    recorder_mock, hass, hass_ws_client, hass_read_only_access_token, remote,
):
    await hass.config.async_set_time_zone("UTC")
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_OPERATING_MODE: "monitor"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    runtime = entry.runtime_data
    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    status = (await _call(admin, "worker_trial/status"))["result"]
    assert not status["configured"] and not status["ready"]
    denied = await _call(admin, "worker_trial/run", confirm=True, revision=status["revision"])
    assert denied["error"]["code"] == "trial_unavailable"
    assert not runtime.worker_bridge.configured
    spy = _Capture(remote)
    runtime.trial_remote = remote
    runtime.trial_client = WorkerClient(
        "https://192.168.10.1" if remote else "http://127.0.0.1:8765", "private_canary" * 3,
        remote_tls=RemoteWorkerTLS("ca", "cert", "key") if remote else None,
    )
    runtime.trial_client._call = spy
    status = (await _call(admin, "worker_trial/status"))["result"]
    assert status["can_probe"] and not status["ready"] and status["reason"] == "meter_required"
    denied = await _call(admin, "worker_trial/run", confirm=True, revision=status["revision"])
    assert not denied["success"] and not spy.calls

    entity = er.async_get(hass).async_get_or_create("sensor", "test_platform", "private_canary")
    end = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    for hours, value in ((24, 1000), (12, 1004.25), (0, 1009)):
        hass.states.async_set(
            entity.entity_id, str(value),
            {"device_class": "energy", "state_class": "total_increasing", "unit_of_measurement": "kWh"},
            timestamp=(end - timedelta(hours=hours)).timestamp(),
        )
    await async_recorder_block_till_done(hass)
    state = (await _call(admin, "observer/dashboard"))["result"]
    saved = await _call(admin, "observer/save", revision=state["revision"], entity_id=entity.entity_id,
                        metric="import", unit="kWh")
    assert saved["success"]
    status = (await _call(admin, "worker_trial/status"))["result"]
    assert status["ready"] and status["remote"] == remote and "private_canary" not in json.dumps(status)
    args = {"confirm": True, "revision": status["revision"]}
    for command in ("status", "probe", "run"):
        denial = await _call(viewer, f"worker_trial/{command}", **({} if command == "status" else args))
        assert denial["error"]["code"] == "unauthorized"
    for extra in ({"confirm": False}, {"revision": "stale"}, {"values": [42]}, {"command": "turn_on"}):
        assert not (await _call(admin, "worker_trial/run", **(args | extra)))["success"]
    assert not spy.calls
    with patch.object(type(hass.services), "async_call", autospec=True) as calls:
        probe = await _call(admin, "worker_trial/probe", **args)
        assert probe["result"]["state"] == "ready" and len(spy.calls) == 1
        report = await _call(admin, "worker_trial/run", **args)
        assert report["success"], report
        assert report["result"]["state"] == "succeeded" and report["result"]["mean"] == 9
        assert report["result"]["count"] == 1 and report["result"]["unit"] == "kWh"
        body, = [payload for method, path, payload in spy.calls if path == "/v1/jobs"]
        if remote:
            dataset = DatasetSnapshot.from_wire(body["payload"])
            assert dataset.rows == ((9.0,),) and dataset.features == ("daily_import_kwh",)
        else:
            assert body["payload"] == {"values": [9.0]}
        for secret in ("private_canary", entity.entity_id, runtime.observer.binding["source_id"], args["revision"]):
            assert secret not in json.dumps(body)
        spy.result = {"count": 1, "mean": 99, "minimum": 99, "maximum": 99}
        assert (await _call(admin, "worker_trial/run", **args))["error"]["code"] == "worker_failed"
        spy.result.update(command="turn_on")
        assert (await _call(admin, "worker_trial/run", **args))["error"]["code"] == "worker_failed"
        assert spy.calls[-1][0] == "DELETE"
        calls.assert_not_called()
    size = len(spy.calls)
    assert (await _call(admin, "observer/pause", paused=True))["success"]
    assert not (await _call(admin, "worker_trial/run", **args))["success"]
    assert len(spy.calls) == size


async def test_incomplete_or_estimated_inputs_are_never_sent():
    day = {"value": 0, "unit": "kWh", "source_type": "history", "coverage": 1.0,
           "raw_coverage": 1.0, "provenance": "calculated",
           "estimation_method": "counter_delta", "reason": None, "quality_flags": []}
    report = {"metric": "import", "status": "checked", "source_id": "id", "days": [day],
              "input_provenance": "measured"}
    assert _import_value(report, "id") == 0
    for extra in ({"value": None}, {"value": True}, {"coverage": 0.9}, {"source_type": "statistics"},
                  {"estimation_method": "left_hold_900s"}, {"quality_flags": ["ambiguous_reset"]},
                  {"raw_coverage": None}, {"provenance": "simulated"}):
        with pytest.raises(ValueError):
            _import_value({**report, "days": [day | extra]}, "id")
