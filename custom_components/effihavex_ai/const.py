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
CONF_WORKER_URL = "worker_url"
CONF_WORKER_TRIAL = "worker_trial"
CONF_WORKER_TRIAL_SETTINGS = "worker_trial_settings"
CONF_WORKER_TOKEN = "worker_token"
CONF_WORKER_TLS_CA = "worker_tls_ca"
CONF_WORKER_TLS_CERT = "worker_tls_cert"
CONF_WORKER_TLS_KEY = "worker_tls_key"
CONF_TELEMETRY_MAP = "telemetry_map"
CONF_BUILDING_MODEL = "building_model"
MAX_MONITOR_SOURCES = 16

OPERATING_MODES = (OperatingMode.MONITOR, OperatingMode.ADVISORY, OperatingMode.SIMULATION, OperatingMode.DISABLED)
RESOURCE_PROFILES = (
    ResourceProfile.ULTRA_LOW,
    ResourceProfile.LOW,
    ResourceProfile.BALANCED,
    ResourceProfile.PERFORMANCE,
    ResourceProfile.EXTENDED,
    ResourceProfile.ADAPTIVE,
)
SIMULATION_STEP_MIN = 1
SIMULATION_STEP_MAX = 60
SIMULATION_STEP_DEFAULT = 15

PLATFORMS = ("sensor", "binary_sensor", "select", "number", "switch", "button")
