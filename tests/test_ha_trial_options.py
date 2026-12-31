"""Native options flow. No network connection or certificate access during enrollment."""

from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.effihavex_ai.const import (
    CONFIG_MINOR_VERSION, CONF_OPERATING_MODE, CONF_RESOURCE_PROFILE, CONF_SIMULATION_STEP,
    CONF_WORKER_TLS_CA, CONF_WORKER_TLS_CERT, CONF_WORKER_TLS_KEY, CONF_WORKER_TOKEN,
    CONF_WORKER_TRIAL, CONF_WORKER_TRIAL_SETTINGS, CONF_WORKER_URL, DOMAIN,
)
from custom_components.effihavex_ai.worker_client import RemoteWorkerTLS, WorkerClient

pytestmark = pytest.mark.asyncio

_SETTINGS = {CONF_OPERATING_MODE: "monitor", CONF_RESOURCE_PROFILE: "balanced", CONF_SIMULATION_STEP: 15}
_LEGACY = {CONF_WORKER_URL: "http://127.0.0.1:8898", CONF_WORKER_TOKEN: "legacy" * 7}
_TOKEN = "AB12" * 8
_LOCAL = {CONF_WORKER_URL: "http://127.0.0.1:8899", CONF_WORKER_TOKEN: _TOKEN}
_REMOTE = {
    CONF_WORKER_URL: "https://192.168.11.20:8765", CONF_WORKER_TOKEN: _TOKEN,
    CONF_WORKER_TLS_CA: "/config/trial/ca.pem", CONF_WORKER_TLS_CERT: "/config/trial/client.pem",
    CONF_WORKER_TLS_KEY: "/config/trial/client.key",
}


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


@pytest.fixture(autouse=True)
def no_probe():
    """Observe the transport as well as file loading, even if a failure is swallowed."""
    with (
        patch.object(WorkerClient, "health", autospec=True) as health,
        patch.object(WorkerClient, "_call", autospec=True) as request,
        patch.object(RemoteWorkerTLS, "context", autospec=True) as load_pem,
    ):
        yield
        health.assert_not_called()
        request.assert_not_called()
        load_pem.assert_not_called()


async def _entry(hass, **options):
    entry = MockConfigEntry(
        domain=DOMAIN, minor_version=CONFIG_MINOR_VERSION, data=_SETTINGS,
        options={"unrelated": {"retained": True}, **_LEGACY, **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert not entry.runtime_data.worker_bridge.configured
    return entry


def _check_password(form):
    assert form["type"] is FlowResultType.FORM and form["step_id"] == CONF_WORKER_TRIAL
    fields = form["data_schema"].schema
    key = next(marker for marker in fields if marker == CONF_WORKER_TOKEN)
    assert fields[key].config["type"] == "password"
    assert not callable(key.default), "No token should be sent to a browser as a default"
    assert _TOKEN not in str(form) and _LEGACY[CONF_WORKER_TOKEN] not in str(form)


async def _form(hass, entry, *, active=False):
    first = await hass.config_entries.options.async_init(entry.entry_id)
    assert first["type"] is FlowResultType.FORM and first["step_id"] == "init"
    defaults = first["data_schema"]({})
    assert defaults[CONF_WORKER_TRIAL] is active
    assert CONF_WORKER_TOKEN not in defaults and CONF_WORKER_URL not in defaults
    form = await hass.config_entries.options.async_configure(
        first["flow_id"], {**_SETTINGS, CONF_WORKER_TRIAL: True},
    )
    _check_password(form)
    return form


async def _save(hass, form, data):
    response = await hass.config_entries.options.async_configure(form["flow_id"], data)
    assert response["type"] is FlowResultType.CREATE_ENTRY, response.get("errors")
    await hass.async_block_till_done()


@pytest.mark.parametrize("settings,remote", [(_LOCAL, False), (_REMOTE, True)], ids=["loopback", "mtls"])
async def test_trial_opt_in_reload_disable_and_no_inherited_permission(hass, settings, remote):
    entry = await _entry(hass)
    original = entry.runtime_data
    assert original.trial_client is None and not original.trial_remote
    first = await _form(hass, entry)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "other_change": "retained"})
    await _save(hass, first, settings)
    assert entry.options["other_change"] == "retained"
    assert original.closed and entry.options[CONF_WORKER_TRIAL] is True
    assert dict(entry.options[CONF_WORKER_TRIAL_SETTINGS]).items() >= settings.items()
    for _ in range(2):
        runtime = entry.runtime_data
        assert isinstance(runtime.trial_client, WorkerClient) and runtime.trial_remote is remote
        assert runtime.observer.enabled and not runtime.worker_bridge.configured
        assert runtime.building.observer_status()["effective_autonomy"] == "l0"
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert runtime.closed
    form = await _form(hass, entry, active=True)
    await _save(hass, form, {k: v for k, v in settings.items() if k != CONF_WORKER_TOKEN})
    assert entry.options[CONF_WORKER_TRIAL_SETTINGS][CONF_WORKER_TOKEN] == _TOKEN
    disable = await hass.config_entries.options.async_init(entry.entry_id)
    await _save(hass, disable, {**_SETTINGS, CONF_WORKER_TRIAL: False})
    assert CONF_WORKER_TRIAL not in entry.options and CONF_WORKER_TRIAL_SETTINGS not in entry.options
    assert entry.options["unrelated"] == {"retained": True}
    assert entry.runtime_data.trial_client is None and not entry.runtime_data.worker_bridge.configured
    assert not entry.runtime_data.trial_remote


async def test_trial_rejects_bad_options_without_changing_or_echoing_settings(hass):
    entry = await _entry(hass)
    runtime = entry.runtime_data
    previous = dict(entry.options)
    form = await _form(hass, entry)
    for invalid in (
        {**_LOCAL, CONF_WORKER_URL: ""},
        {**_LOCAL, CONF_WORKER_TOKEN: ""},
        {**_LOCAL, CONF_WORKER_TOKEN: "X" * 31},
        {**_LOCAL, CONF_WORKER_TOKEN: "ABC " * 11},
        {**_LOCAL, CONF_WORKER_URL: "http://192.168.11.20:8765"},
        {**_REMOTE, CONF_WORKER_URL: "https://203.0.113.7:8765"},
        {**_REMOTE, CONF_WORKER_TLS_CA: "ca.pem"},
        {**_REMOTE, CONF_WORKER_TLS_CERT: ""},
        {**_REMOTE, CONF_WORKER_TLS_KEY: _REMOTE[CONF_WORKER_TLS_CERT]},
    ):
        form = await hass.config_entries.options.async_configure(form["flow_id"], invalid)
        _check_password(form)
        assert form["errors"] and dict(entry.options) == previous
        assert entry.runtime_data is runtime and runtime.trial_client is None
    # Correct all fields displayed after the final mTLS error. Omitted
    # optional TLS fields keep their previous values in a native HA form.
    await _save(hass, form, _REMOTE)
    assert entry.runtime_data.trial_client is not None and entry.runtime_data.trial_remote


async def test_trial_cannot_silently_reuse_token_at_different_endpoint(hass):
    entry = await _entry(hass)
    await _save(hass, await _form(hass, entry), _LOCAL)
    form = await _form(hass, entry, active=True)
    changed = {CONF_WORKER_URL: "http://127.0.0.1:8897"}
    refused = await hass.config_entries.options.async_configure(form["flow_id"], changed)
    _check_password(refused)
    assert refused["errors"]
    assert entry.options[CONF_WORKER_TRIAL_SETTINGS][CONF_WORKER_URL] == _LOCAL[CONF_WORKER_URL]
    await _save(hass, refused, {**changed, CONF_WORKER_TOKEN: "replacement" * 4})
    assert entry.options[CONF_WORKER_TRIAL_SETTINGS][CONF_WORKER_TOKEN] == "replacement" * 4
    assert entry.options[CONF_WORKER_TRIAL_SETTINGS][CONF_WORKER_URL] == changed[CONF_WORKER_URL]


async def test_malformed_persisted_worker_does_not_replace_local_observation(hass):
    entry = await _entry(hass, **{
        CONF_WORKER_TRIAL: True, CONF_WORKER_TRIAL_SETTINGS: {CONF_WORKER_URL: 42, CONF_WORKER_TOKEN: _TOKEN},
    })
    assert entry.runtime_data.observer.enabled
    assert entry.runtime_data.trial_client is None and not entry.runtime_data.trial_remote
