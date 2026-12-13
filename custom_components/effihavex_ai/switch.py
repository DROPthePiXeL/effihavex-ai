"""Route synthetic load toggles through the simulation gateway."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .entity import EffiHavexEntity
from .runtime import EffiHavexConfigEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: EffiHavexConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the virtual load control."""
    async_add_entities((VirtualLoadSwitch(entry),))


class VirtualLoadSwitch(EffiHavexEntity, SwitchEntity):
    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, "virtual_load_switch", virtual=True)

    @property
    def is_on(self) -> bool:
        return self.runtime.simulation.load_on

    def _set_load(self, enabled: bool) -> None:
        self.ensure_available()
        if not self.runtime.simulation.set_load(enabled).accepted:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="operation_unavailable")
        self.runtime.notify()

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._set_load(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._set_load(False)
