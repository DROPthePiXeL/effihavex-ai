"""Common device identity and state subscriptions for native entities."""

from dataclasses import replace

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME
from .runtime import EffiHavexConfigEntry


class EffiHavexEntity(Entity):
    """Base entity tied to the lifetime of a single config-entry runtime."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: EffiHavexConfigEntry, key: str, *, virtual: bool = False) -> None:
        self.entry = entry
        self.runtime = entry.runtime_data
        self._virtual = virtual
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}:{key}"
        if virtual:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry.entry_id}:virtual_load")},
                entry_type=DeviceEntryType.SERVICE,
                translation_key="virtual_load",
                via_device_id=self.runtime.hub_device_id,
            )
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, entry.entry_id)}, entry_type=DeviceEntryType.SERVICE, name=NAME,
            )

    async def async_added_to_hass(self) -> None:
        """Subscribe to source events only while the entity is loaded."""
        await super().async_added_to_hass()
        self.async_on_remove(self.runtime.subscribe(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        """Expose virtual entities only while Simulation mode is active."""
        return not self.runtime.closed and (not self._virtual or self.runtime.simulation_active)

    @callback
    def ensure_available(self) -> None:
        """Reject stale handlers and unavailable simulator operations."""
        if getattr(self.entry, "runtime_data", None) is not self.runtime or not self.available:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="operation_unavailable")

    @callback
    def configure(self, **changes: object) -> None:
        """Persist a native configuration entity change with no intervening await."""
        self.ensure_available()
        try:
            settings = replace(self.runtime.settings, **changes)
            self.runtime.configure(settings)
        except ValueError as error:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_settings") from error

        self.hass.config_entries.async_update_entry(self.entry, options={**self.entry.options, **settings.as_dict()})
        self.runtime.notify()
