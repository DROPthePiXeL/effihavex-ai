"""Register the bundled, administrator-only advisory panel."""

from __future__ import annotations

from asyncio import Lock
from dataclasses import dataclass, field
from hashlib import sha256
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_COMPONENT_LOADED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.setup import ATTR_COMPONENT, EventComponentLoaded
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, NAME

if TYPE_CHECKING:
    from .runtime import EffiHavexConfigEntry

PANEL_PATH = "effihavex-ai"
PANEL_ELEMENT = "effihavex-advisory-panel"
_ASSET_PREFIX = "/api/effihavex_ai/panel"
_ASSET_DIRECTORY = Path(__file__).parent / "panel"
_ALLOWED_ASSET_SUFFIXES = {".js", ".css"}
PANEL_ASSET_PATH = f"{_ASSET_PREFIX}/advisory-panel.js"
_LOGGER = logging.getLogger(__name__)


def _discover_asset_files() -> tuple[str, ...]:
    """Return every bundled JS/CSS panel asset deterministically (entry module first)."""
    discovered = sorted(
        path.name
        for path in _ASSET_DIRECTORY.iterdir()
        if path.is_file() and path.suffix in _ALLOWED_ASSET_SUFFIXES and not path.name.startswith(".")
    )
    if "advisory-panel.js" in discovered:
        discovered.remove("advisory-panel.js")
        discovered.insert(0, "advisory-panel.js")
    return tuple(discovered)


@dataclass(slots=True)
class _PanelState:
    lock: Lock = field(default_factory=Lock)
    asset_version: str | None = None
    registered: bool = False
    registration_failed: bool = False


_STATE = HassKey[_PanelState](f"{DOMAIN}.advisory_panel")


def _asset_version() -> str:
    digest = sha256()
    for filename in _discover_asset_files():
        content = (_ASSET_DIRECTORY / filename).read_bytes()
        digest.update(filename.encode("utf-8"))
        digest.update(sha256(content).digest())
    return digest.hexdigest()[:12]


async def async_setup_advisory_panel(hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
    """Keep the panel available if the optional frontend loads after this entry."""
    entry.async_on_unload(lambda: _async_unregister_advisory_panel(hass))
    if "frontend" in hass.config.components:
        await _async_register_advisory_panel(hass, entry)
        return

    @callback
    def is_frontend(data: EventComponentLoaded) -> bool:
        return data[ATTR_COMPONENT] == "frontend"

    @callback
    def frontend_loaded(event: Event[EventComponentLoaded]) -> None:
        entry.async_create_background_task(
            hass, _async_register_advisory_panel(hass, entry), "EffiHavex sidebar registration",
        )

    entry.async_on_unload(hass.bus.async_listen(EVENT_COMPONENT_LOADED, frontend_loaded, event_filter=is_frontend))


async def _async_register_advisory_panel(hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
    """Register local assets once and show the panel for this loaded entry."""
    state = hass.data.setdefault(_STATE, _PanelState())
    async with state.lock:
        if state.registered and frontend.async_panel_exists(hass, PANEL_PATH):
            return
        try:
            if state.asset_version is None:
                asset_files = await hass.async_add_executor_job(_discover_asset_files)
                digest = await hass.async_add_executor_job(_asset_version)
                await hass.http.async_register_static_paths([
                    StaticPathConfig(
                        f"{_ASSET_PREFIX}/{filename}", str(_ASSET_DIRECTORY / filename), cache_headers=False,
                    )
                    for filename in asset_files
                ])
                state.asset_version = digest
            if entry.state not in (ConfigEntryState.SETUP_IN_PROGRESS, ConfigEntryState.LOADED):
                return
            await panel_custom.async_register_panel(
                hass, PANEL_PATH, f"{PANEL_ELEMENT}-{state.asset_version}",
                sidebar_title=NAME, sidebar_icon="mdi:home-lightning-bolt-outline",
                module_url=f"{PANEL_ASSET_PATH}?v={state.asset_version}", require_admin=True, config_panel_domain=DOMAIN,
            )
        except OSError:
            state.registration_failed = True
            _LOGGER.warning("Bundled EffiHavex sidebar assets are missing or unreadable")
            return
        except (RuntimeError, ValueError) as error:
            state.registration_failed = True
            _LOGGER.warning("Could not register the EffiHavex sidebar: %s", error)
            return
        state.registered = True
        state.registration_failed = False


@callback
def async_advisory_panel_status(hass: HomeAssistant) -> dict[str, str]:
    """Report server-side availability independently of the user's sidebar settings."""
    state = hass.data.get(_STATE)
    if state is not None and state.registered and frontend.async_panel_exists(hass, PANEL_PATH):
        status = "registered"
    elif state is not None and state.registration_failed:
        status = "registration_failed"
    else:
        status = "waiting_for_frontend"
    return {"path": f"/{PANEL_PATH}", "status": status}


@callback
def _async_unregister_advisory_panel(hass: HomeAssistant) -> None:
    """Remove the sidebar entry while retaining the reusable HTTP asset route."""
    state = hass.data.get(_STATE)
    if state is not None and state.registered:
        frontend.async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)
        state.registered = False
