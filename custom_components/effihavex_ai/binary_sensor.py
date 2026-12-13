"""Report safety and simulation state through native diagnostic entities."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import EffiHavexEntity
from .runtime import EffiHavexConfigEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: EffiHavexConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Expose the runtime's safety and simulation status."""
    async_add_entities((PhysicalControlLock(entry), SimulationActive(entry)))


class PhysicalControlLock(EffiHavexEntity, BinarySensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_is_on = True

    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, "physical_control_locked")


class SimulationActive(EffiHavexEntity, BinarySensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, "simulation_active")

    @property
    def is_on(self) -> bool:
        return self.runtime.simulation_active
