"""Configure a local EffiHavex instance from Home Assistant's UI."""

from __future__ import annotations

from typing import Any

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .const import (
    CONFIG_MINOR_VERSION,
    CONFIG_VERSION,
    CONF_OPERATING_MODE,
    CONF_RESOURCE_PROFILE,
    CONF_SIMULATION_STEP,
    CONF_SOURCES,
    DOMAIN,
    MAX_MONITOR_SOURCES,
    NAME,
    OPERATING_MODES,
    RESOURCE_PROFILES,
    SIMULATION_STEP_MAX,
    SIMULATION_STEP_MIN,
)
from .runtime import EntrySettings
from .ehx_core.compute_capability import detect_compute_capabilities
from .resource import suggest_profile
from .sources import discover_sources


def _schema(settings: EntrySettings, sources: list[SelectOptionDict] | None = None) -> probatio.Schema:
    fields = {
        probatio.Required(CONF_OPERATING_MODE, default=settings.mode.value): SelectSelector(
            SelectSelectorConfig(
                options=[mode.value for mode in OPERATING_MODES], translation_key=CONF_OPERATING_MODE,
            ),
        ),
        probatio.Required(CONF_RESOURCE_PROFILE, default=settings.profile.value): SelectSelector(
            SelectSelectorConfig(
                options=[profile.value for profile in RESOURCE_PROFILES], translation_key=CONF_RESOURCE_PROFILE,
            ),
        ),
        probatio.Required(CONF_SIMULATION_STEP, default=settings.step_minutes): NumberSelector(
            NumberSelectorConfig(min=SIMULATION_STEP_MIN, max=SIMULATION_STEP_MAX, step=1, mode="box"),
        ),
    }
    if sources:
        fields[probatio.Optional(CONF_SOURCES, default=[key for key, _ in settings.sources])] = SelectSelector(
            SelectSelectorConfig(options=sources, multiple=True),
        )
    return probatio.Schema(fields)


def _user_settings(user_input: dict[str, Any]) -> EntrySettings:
    step = user_input[CONF_SIMULATION_STEP]
    if type(step) not in (int, float) or not step == int(step):
        raise ValueError("a simulation step is entered in whole minutes")
    return EntrySettings.from_mapping({
        CONF_OPERATING_MODE: user_input[CONF_OPERATING_MODE],
        CONF_RESOURCE_PROFILE: user_input[CONF_RESOURCE_PROFILE],
        CONF_SIMULATION_STEP: int(step),
    })


class EffiHavexConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up one instance per Home Assistant installation."""

    VERSION = CONFIG_VERSION
    MINOR_VERSION = CONFIG_MINOR_VERSION

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose an operating mode and local resource profile."""
        self._async_abort_entries_match()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                settings = _user_settings(user_input)
            except (ValueError, OverflowError):
                errors["base"] = "invalid_settings"
            else:
                return self.async_create_entry(title=NAME, data=settings.as_dict())
        capabilities = await self.hass.async_add_executor_job(
            detect_compute_capabilities, self.hass.config.config_dir,
        )
        return self.async_show_form(
            step_id="user", data_schema=_schema(EntrySettings(profile=suggest_profile(capabilities))),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> EffiHavexOptionsFlow:
        """Create the options flow when Home Assistant opens Configure."""
        return EffiHavexOptionsFlow()


class EffiHavexOptionsFlow(OptionsFlowWithReload):
    """Update persisted settings and reload after confirmation."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Edit an existing entry's options."""
        try:
            current = EntrySettings.from_entry(self.config_entry)
        except ValueError:
            current = EntrySettings()
        current_sources = dict(current.sources)
        suggested = dict(discover_sources(self.hass))
        source_choices: list[SelectOptionDict] = [
            {
                "value": key,
                "label": (f"{item.entity.entity_id} "
                          f"({item.capability.value}, {item.unit.value}, {item.confidence:.0%})"),
            }
            for key, item in suggested.items()
        ]
        source_choices += [{"value": key, "label": key} for key in current_sources.keys() - suggested.keys()]
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                settings = _user_settings(user_input)
            except (ValueError, OverflowError):
                errors["base"] = "invalid_settings"
            else:
                selected = user_input.get(CONF_SOURCES, [])
                if len(selected) > MAX_MONITOR_SOURCES:
                    errors[CONF_SOURCES] = "too_many_sources"
                elif any(key not in current_sources and key not in suggested for key in selected):
                    errors[CONF_SOURCES] = "source_changed"
                else:
                    approved = {
                        key: current_sources[key] if key in current_sources else suggested[key].unit.value
                        for key in selected
                    }
                    return self.async_create_entry(title="", data={
                        **self.config_entry.options, **settings.as_dict(), CONF_SOURCES: approved,
                    })

        return self.async_show_form(step_id="init", data_schema=_schema(current, source_choices), errors=errors)
