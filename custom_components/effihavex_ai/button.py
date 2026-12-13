"""Single-step the deterministic simulation clock."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import EffiHavexEntity
from .runtime import EffiHavexConfigEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: EffiHavexConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the button that advances virtual time."""
    async_add_entities((AdvanceSimulation(entry),))


class AdvanceSimulation(EffiHavexEntity, ButtonEntity):
    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, "advance_simulation", virtual=True)

    async def async_press(self) -> None:
        self.ensure_available()
        self.runtime.advance()
