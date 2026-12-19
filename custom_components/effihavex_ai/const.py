"""Home Assistant configuration keys and defaults."""

from .ehx_core import OperatingMode
from .resource import ResourceProfile

DOMAIN = "effihavex_ai"
NAME = "EffiHavex AI"

CONFIG_VERSION = 1
CONFIG_MINOR_VERSION = 2
CONF_OPERATING_MODE = "operating_mode"
CONF_RESOURCE_PROFILE = "resource_profile"
CONF_SIMULATION_STEP = "simulation_step_minutes"
CONF_SOURCES = "monitor_sources"
CONF_ADVISORY = "advisory"
CONF_ADVISORY_STOPPED = "advisory_stopped"
CONF_FORECASTS = "forecast_sources"
CONF_TARIFFS = "tariff_profiles"
CONF_TARIFFS_SAVED_AT = "tariff_profiles_saved_at"
MAX_MONITOR_SOURCES = 16

OPERATING_MODES = (OperatingMode.MONITOR, OperatingMode.ADVISORY, OperatingMode.SIMULATION, OperatingMode.DISABLED)
RESOURCE_PROFILES = (
    ResourceProfile.ULTRA_LOW,
    ResourceProfile.LOW,
    ResourceProfile.BALANCED,
    ResourceProfile.PERFORMANCE,
    ResourceProfile.EXTENDED,
)
SIMULATION_STEP_MIN = 1
SIMULATION_STEP_MAX = 60
SIMULATION_STEP_DEFAULT = 15

PLATFORMS = ("sensor", "binary_sensor", "select", "number", "switch", "button")
