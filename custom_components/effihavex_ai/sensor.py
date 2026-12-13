"""Synthetic measurements that belong to the virtual load only."""

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import EffiHavexEntity
from .runtime import EffiHavexConfigEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: EffiHavexConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Publish the simulated clock, power, and energy on the virtual device."""
    async_add_entities((VirtualTime(entry), VirtualPower(entry), VirtualEnergy(entry)))


class VirtualTime(EffiHavexEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, "simulation_time", virtual=True)

    @property
    def native_value(self) -> datetime:
        return self.runtime.clock.now()


class VirtualPower(EffiHavexEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT

    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, "simulated_power", virtual=True)

    @property
    def native_value(self) -> float:
        return self.runtime.simulation.power_kw


class VirtualEnergy(EffiHavexEntity, SensorEntity):
    # Omit state_class so a virtual run is never a long-term energy statistic.
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR

    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, "simulated_energy", virtual=True)

    @property
    def native_value(self) -> float:
        return self.runtime.simulation.energy_kwh
