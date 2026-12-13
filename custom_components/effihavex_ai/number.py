"""Configure the duration of a manual simulation step."""

from math import isfinite

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_SIMULATION_STEP, DOMAIN, SIMULATION_STEP_MAX, SIMULATION_STEP_MIN
from .entity import EffiHavexEntity
from .runtime import EffiHavexConfigEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: EffiHavexConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the simulation step configuration entity."""
    async_add_entities((SimulationStep(entry),))


class SimulationStep(EffiHavexEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = SIMULATION_STEP_MIN
    _attr_native_max_value = SIMULATION_STEP_MAX
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES

    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, CONF_SIMULATION_STEP)

    @property
    def native_value(self) -> int:
        return self.runtime.settings.step_minutes

    async def async_set_native_value(self, value: float) -> None:
        if type(value) not in (int, float) or not isfinite(value) or value != int(value):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_settings")
        self.configure(step_minutes=int(value))
