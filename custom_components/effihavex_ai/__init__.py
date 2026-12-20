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

    from .advisory_panel import async_setup_advisory_panel
    from .advisory_runtime import AdvisoryController
    from .advisory_ws import async_register_advisory_commands
    from .const import DOMAIN, NAME, PLATFORMS
    from .development import async_setup_development
    from .ehx_core.compute_capability import detect_compute_capabilities
    from .forecast_runtime import ForecastController
    from .forecast_ws import async_register_forecast_commands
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
    runtime.acquisition = Acquisition(hass, entry)
    runtime.acquisition.start()
    integration = await async_get_integration(hass, DOMAIN)
    await async_setup_development(hass, str(integration.version))
    runtime.advisory = AdvisoryController(hass, entry, integration_version=str(integration.version))
    runtime.advisory.start()
    runtime.forecasts = ForecastController(hass, entry)
    runtime.tariffs = TariffController(hass, entry)
    await runtime.tariffs.async_load()
    runtime.timeline = TimelineController(hass, entry)
    runtime.shadow = ShadowController(hass, entry)
    async_register_shadow_commands(hass)
    async_register_advisory_commands(hass)
    async_register_forecast_commands(hass)
    async_register_tariff_commands(hass)
    async_register_timeline_commands(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_setup_advisory_panel(hass, entry)


async def async_unload_entry(hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
    """Unload the native entity platforms before releasing entry resources."""
    from .const import PLATFORMS

    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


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
