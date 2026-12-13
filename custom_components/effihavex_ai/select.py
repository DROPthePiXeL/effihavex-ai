"""Select among implemented safe modes and resource profiles."""

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_OPERATING_MODE, CONF_RESOURCE_PROFILE, DOMAIN, OPERATING_MODES, RESOURCE_PROFILES
from .ehx_core import OperatingMode
from .entity import EffiHavexEntity
from .resource import ResourceProfile
from .runtime import EffiHavexConfigEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: EffiHavexConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Create operating-mode and resource-profile selects."""
    async_add_entities((OperatingModeSelect(entry), ResourceProfileSelect(entry)))


class OperatingModeSelect(EffiHavexEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [mode.value for mode in OPERATING_MODES]

    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, CONF_OPERATING_MODE)

    @property
    def current_option(self) -> str:
        return self.runtime.modes.mode.value

    async def async_select_option(self, option: str) -> None:
        if option not in self.options:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_settings")
        self.configure(mode=OperatingMode(option))


class ResourceProfileSelect(EffiHavexEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = [profile.value for profile in RESOURCE_PROFILES]

    def __init__(self, entry: EffiHavexConfigEntry) -> None:
        super().__init__(entry, CONF_RESOURCE_PROFILE)

    @property
    def current_option(self) -> str:
        return self.runtime.settings.profile.value

    async def async_select_option(self, option: str) -> None:
        if option not in self.options:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_settings")
        self.configure(profile=ResourceProfile(option))
