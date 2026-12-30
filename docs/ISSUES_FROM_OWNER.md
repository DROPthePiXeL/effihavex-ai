# Owner issues

| Priority | Observed issue | Root cause & status |
|---|---|---|
| P1 | Sidebar missing after the initial installation | Resolved in 0.4.1 late-frontend listener. Confirmed by owner. [Tests](TEST_REPORT.md) |
| P1 | New cards initially absent after replacing files and restarting HA | Confirmed resolved in 0.8.2 (versioned custom-element tag). [Tests](TEST_REPORT.md) |
| P1 | **WP10-A**: Setup wizard & lazy intelligence views failed to load in real HA | **Root cause found**: `advisory_panel.py` hardcoded only 8 static files in `_ASSET_FILES` (omitting `wizard.js`, `charts.js`, `battery-health.js`, `meter-intelligence.js`, `thermal-intelligence.js`, `device-compatibility.js`, causing HTTP 404). **Fixed**: dynamic `_discover_asset_files()` registers and hashes every `.js`/`.css` file in `panel/`. |
| P1 | **WP10-A**: Sidebar navigation & development banner overlapped menu items | **Root cause found**: `.rail > div` used `position: sticky; inset-block-start: 20px;` while `.nav-views` had `max-block-size`, causing scrolled nav items to collide with `.development-banner`. **Fixed**: `.rail` is a full-height flex column with internally scrolling `.rail > div` and pinned `.development-banner` (hidden inside mobile bottom rail). |
| P1 | **WP10-A**: Automatic sensor discovery returned no recognized candidates in real HA | **Root cause found**: narrow keyword filter in `advisory_discovery.py` rejected common meter/inverter names (`dtsu666`, `shelly`, `dom`, `zuzycie`, `deye`, `felicity`) and `device_class="battery"` without literal `"soc"`. **Fixed** + added full multi-domain registry discovery (`building_discovery.py`) using entity/device/area/floor registries. |
| P1 | **WP10-A**: Product narrowed to electrical energy / Flexible Load treated as global strategy | **Fixed architecturally in WP10** (`ADR-006`): Universal Building Model (`building_model.py`), multi-utility intelligence (`multi_utility.py`), `flexible_load` as device capability, multi-objective presets, and low-level parameters moved under `<details id="advanced-settings">`. |
| P2 | Enter prices manually and read prices from a HA entity | Implemented in 0.6.0. [Tariff profiles](user_manual/TARIFF_PROFILES.md) |

Note: Real-world Home Assistant verification of WP10 fixes requires deploying `dist/staging/0.11.0-alpha.3/` or running the Linux `pytest-homeassistant` harness (blocked on Windows by missing POSIX `fcntl`).
