# EffiHavex AI

EffiHavex AI is a local Home Assistant integration for building energy
monitoring and recommendations. The EffiHavex panel helps administrators
map live sensors, preview settings and track recommendations. Simulation
remains available as a separate operating mode.

## Try the integration

Use an isolated Home Assistant OS or Container instance running the
2026.12 release series. Home Assistant 2026.12.2 is the current test
baseline. See the [installation types guide](https://contributors.home-assistant.io/os/installation-types/).

1. Extract the generated integration ZIP at your test instance's configuration root, so `custom_components/effihavex_ai/manifest.json` is under that root. From a source checkout, copy the `custom_components/effihavex_ai` folder instead.
2. Restart the test instance. Open **Settings → Devices & services → Add integration** and choose **EffiHavex AI**.
3. Keep **Monitor** at initial setup and open **EffiHavex AI** in the sidebar with an administrator account. In Settings, choose a signed grid power sensor or separate power sensors for import and export. Verify the direction and configure a flexible load or battery.
4. Enable advisory, review the data readiness and change preview, and apply. The recommendations view shows the latest calculation and its expiry. The activity log records proposals, reasons for abstaining and actions the administrator reports having performed manually.
5. To unload, disable or remove the config entry from **Devices & services**. The integration owns `.storage/effihavex_ai-<entry_id>.sqlite3` in the test instance's configuration directory. Keep it to retain captured readings and the audit.

The Polish and English panel runs locally and can issue recommendations
without the optional compute worker. Physical control requires a separate
qualification. The Monitor view can count available hourly Recorder
statistics for the saved sensors. [First setup](docs/user_manual/FIRST_SETUP.md)
explains mapping, Recorder coverage and sidebar troubleshooting.
The [Tariffs view](docs/user_manual/TARIFF_PROFILES.md) lets an
administrator configure manual and entity-sourced electricity prices.
In [Monitor → Forecasts](docs/user_manual/FORECASTS_PL.md), select a PV
or base-load power sensor with Recorder statistics to generate a 24-hour
forecast and check earlier forecasts against completed measurements.
With both sensors and a saved tariff, [Strategy Studio](docs/user_manual/STRATEGY_STUDIO_PL.md)
compares the estimated cost of running a flexible load at different hours.
The [development loop](docs/user_manual/DEV_LOOP_PL.md) explains local
builds, redacted issue reports and rollback. See [compact project context](docs/CONTEXT.md)
and [the task queue](docs/NEXT_TASKS.md) to resume implementation.

## Develop and verify

Python 3.12 provides the domain and worker development baseline. The
pinned Home Assistant harness runs separately on Linux and Python 3.14.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python tools/package_dev.py
python -m tools.check_packages
python -m tools.benchmark_simulation --days 2
python -m tools.benchmark_forecast
```

```sh
python -m pip install -r requirements-ha.txt
python -m pytest -q -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function tests/test_ha_integration.py
python -m tools.check_packages --home-assistant
```

The archive builder writes the native integration and HA OS local app
archives to `dist/`. The separate worker has no runtime package
dependencies and starts with `python -m ehx_worker`. Supply a dedicated
token through `EHX_WORKER_TOKEN_FILE` or `EHX_WORKER_TOKEN` before launch.
The default listener uses IPv4 loopback on port 8765. The scheduled
capabilities are `series_summary` and `baseline_forecast` on local
topologies. An explicitly configured remote worker accepts minimized
dataset summaries over mutual TLS.

The offline optimizers use an optional SciPy backend. Install
`requirements-optimizer.txt` to run the synthetic comparisons.

```sh
python -m tools.benchmark_optimization
python -m tools.benchmark_s2 --repeats 1 --accepted-gap 0.10
python -m tools.backtest_demo
python -m tools.benchmark_hardware --scenario s1 --workers 1 4 --repeats 8
```

The S2 command exercises 48 hours of PV, battery, space heating and DHW.
Its explicit 10% setting permits development incumbents that pass replay
validation. The 1% target at the default 10-second limit remains open.
The replay compares idle, PV self-consumption and rolling S1 planning
and reports the ending battery energy for each strategy.

The [development compute guide](docs/DEPLOYMENT.md) covers container and
local app packaging. [Hardware classes and profiles](docs/COMPUTE.md)
explain scaling and accelerator limits. [Project status](docs/PROJECT_STATUS.md),
[test evidence](docs/TEST_REPORT.md), and the [handover](docs/HANDOVER.md)
record the current release and the next validation steps.
