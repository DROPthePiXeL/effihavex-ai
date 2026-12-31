"""EffiHavex AI Home Assistant entry lifecycle."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .runtime import EffiHavexConfigEntry


async def async_setup_entry(hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
    """Set up the local runtime and native entity platforms."""
    from homeassistant.exceptions import ConfigEntryError
    from homeassistant.helpers import device_registry as dr
    from homeassistant.loader import async_get_integration

    from .block_studio import async_register_block_commands
    from .building_runtime import BuildingController
    from .building_ws import async_register_building_commands
    from .intelligence_runtime import IntelligenceController
    from .intelligence_ws import async_register_intelligence_commands
    from .observer import Observer, async_register_observer
    from .glb_store import async_register_glb
    from .ehx_core import OperatingMode
    from .signatures import SignatureController, async_register_signature_commands
    from .learning import async_register_learning_commands
    from .what_if import async_register_what_if_commands
    from .advisory_panel import async_setup_advisory_panel
    from .advisory_runtime import AdvisoryController
    from .advisory_ws import async_register_advisory_commands
    from .const import (
        CONF_WORKER_TLS_CA, CONF_WORKER_TLS_CERT, CONF_WORKER_TLS_KEY,
        CONF_WORKER_TRIAL, CONF_WORKER_TRIAL_SETTINGS,
        CONF_WORKER_TOKEN, CONF_WORKER_URL, DOMAIN, NAME, PLATFORMS,
    )
    from .worker_bridge import WorkerBridge
    from .worker_client import RemoteWorkerTLS, WorkerClient
    from .worker_settings import trial_client
    from .worker_trial import async_register_worker_trial
    from .development import async_setup_development
    from .ehx_core.compute_capability import detect_compute_capabilities
    from .forecast_runtime import ForecastController
    from .forecast_ws import async_register_forecast_commands
    from .import_forecast_runtime import ImportForecastController
    from .import_forecast_ws import async_register_import_forecast_commands
    from .proposals_runtime import ProposalsController
    from .proposals_ws import async_register_proposal_commands
    from .runtime import EntrySettings, Runtime
    from .shadow_runtime import ShadowController
    from .shadow_ws import async_register_shadow_commands
    from .sources import Acquisition
    from .tariff_runtime import TariffController
    from .tariff_ws import async_register_tariff_commands
    from .timeline_runtime import TimelineController
    from .timeline_ws import async_register_timeline_commands

    try:
        settings = EntrySettings.from_entry(entry)
    except ValueError as error:
        raise ConfigEntryError("Invalid EffiHavex settings") from error

    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        entry_type=dr.DeviceEntryType.SERVICE,
        name=NAME,
    )
    capabilities = await hass.async_add_executor_job(detect_compute_capabilities, hass.config.config_dir)
    runtime = entry.runtime_data = Runtime(settings, hub_device_id=device.id, capabilities=capabilities)
    entry.async_on_unload(runtime.close)
    monitor = settings.mode is OperatingMode.MONITOR
    runtime.platforms = ("binary_sensor",) if monitor else PLATFORMS
    runtime.observer = Observer(hass, entry)
    runtime.acquisition = Acquisition(hass, entry)
    runtime.acquisition.start()
    integration = await async_get_integration(hass, DOMAIN)
    await async_setup_development(hass, str(integration.version))
    runtime.advisory = AdvisoryController(hass, entry, integration_version=str(integration.version))
    runtime.advisory.start()
    runtime.forecasts = ForecastController(hass, entry)
    if not monitor:
        runtime.forecasts.start()
    runtime.tariffs = TariffController(hass, entry)
    await runtime.tariffs.async_load()
    runtime.timeline = TimelineController(hass, entry)
    runtime.import_forecasts = ImportForecastController(hass, entry)
    runtime.proposals = ProposalsController(hass, entry)
    runtime.shadow = ShadowController(hass, entry)
    runtime.signatures = SignatureController(hass, entry)
    worker_url = str(entry.options.get(CONF_WORKER_URL, "")).strip()
    worker_token = str(entry.options.get(CONF_WORKER_TOKEN, "")).strip()
    worker_client = None
    if not monitor and worker_url and worker_token:
        ca = str(entry.options.get(CONF_WORKER_TLS_CA, "")).strip()
        cert = str(entry.options.get(CONF_WORKER_TLS_CERT, "")).strip()
        key = str(entry.options.get(CONF_WORKER_TLS_KEY, "")).strip()
        try:
            remote_tls = RemoteWorkerTLS(ca, cert, key) if (ca and cert and key) else None
            worker_client = WorkerClient(worker_url, worker_token, remote_tls=remote_tls)
        except ValueError:
            worker_client = None
    runtime.worker_bridge = WorkerBridge(worker_client)
    if monitor and entry.options.get(CONF_WORKER_TRIAL) is True:
        try:
            runtime.trial_client, runtime.trial_remote = trial_client(entry.options.get(CONF_WORKER_TRIAL_SETTINGS))
        except ValueError:
            # A malformed optional connection must not break local observation.
            runtime.trial_client = None
    runtime.intelligence = IntelligenceController(hass, entry)
    runtime.building = BuildingController(hass, entry)
    await runtime.building.async_start()
    async_register_observer(hass)
    async_register_import_forecast_commands(hass)
    async_register_proposal_commands(hass)
    async_register_worker_trial(hass)
    async_register_glb(hass)
    async_register_block_commands(hass)
    async_register_building_commands(hass)
    async_register_intelligence_commands(hass)
    async_register_signature_commands(hass)
    async_register_learning_commands(hass)
    async_register_what_if_commands(hass)
    async_register_shadow_commands(hass)
    async_register_advisory_commands(hass)
    async_register_forecast_commands(hass)
    async_register_tariff_commands(hass)
    async_register_timeline_commands(hass)
    await hass.config_entries.async_forward_entry_setups(entry, runtime.platforms)
    await async_setup_advisory_panel(hass, entry)


async def async_unload_entry(hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
    """Unload the native entity platforms before releasing entry resources."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, entry.runtime_data.platforms)


async def async_remove_entry(hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
    """Remove only files scoped exclusively to the removed config entry."""
    from pathlib import Path
    from .const import DOMAIN
    from .glb_store import async_remove_glb

    def _delete_entry_files() -> None:
        base = Path(hass.config.path(".storage"))
        for name in (
            f"{DOMAIN}-{entry.entry_id}.sqlite3",
            f"{DOMAIN}-{entry.entry_id}.sqlite3-wal",
            f"{DOMAIN}-{entry.entry_id}.sqlite3-shm",
            f"{DOMAIN}-shadow-{entry.entry_id}.sqlite3",
            f"{DOMAIN}-shadow-{entry.entry_id}.sqlite3-wal",
            f"{DOMAIN}-shadow-{entry.entry_id}.sqlite3-shm",
        ):
            target = base / name
            if target.is_file() and target.resolve().parent == base.resolve():
                target.unlink(missing_ok=True)

    await hass.async_add_executor_job(_delete_entry_files)
    await async_remove_glb(hass, entry.entry_id)


async def async_migrate_entry(hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
    """Persist defaults for entries created before adjustable simulation steps."""
    from homeassistant.exceptions import ConfigEntryError

    from .const import (
        CONFIG_MINOR_VERSION,
        CONFIG_VERSION,
        CONF_SIMULATION_STEP,
        SIMULATION_STEP_DEFAULT,
    )

    if entry.version != CONFIG_VERSION:
        raise ConfigEntryError("Unsupported EffiHavex config entry version")
    if entry.minor_version == 1:
        data = dict(entry.data)
        data.setdefault(CONF_SIMULATION_STEP, SIMULATION_STEP_DEFAULT)
        hass.config_entries.async_update_entry(entry, data=data, minor_version=CONFIG_MINOR_VERSION)
