# Development test report

## Multi-stage batch after upload-5

- WP6 targeted tests passed on Windows. The 54-case planner, S1/S2, joint
  MILP and foundation selection passed, as did 11 replay cases and six Shadow metric and
  isolation cases. HA 2026.12.2 on Linux passed 11 selected timeline,
  Shadow, asset and authorization cases (24 deselected). Eight Node cases
  and desktop and 320 px Edge fixtures passed. These runs used seeded
  measurements. No deployment, physical actuation or field qualification.

## 0.11.0 flexible-load cost comparison, 2026-12-19

- Windows Python 3.12 ran `python -B -m pytest -q -rs -p no:cacheprovider --tb=short`.
  Results were 335 passed, 175 passing subtests, zero failures and ten
  skips. Three modules require Linux HA and seven cases require OpenSSL.
  The Linux checks below cover them. The 21-test subset in
  `test_flexible_plan.py`, `test_tariff_forecast.py` and
  `test_forecast_accuracy.py` passed separately.
- Nine planner cases include an independent full-horizon bill comparison,
  conservation, mixed imports and displaced exports, negative rates,
  intra-hour switches, the Warsaw autumn clock change, gaps, timing,
  precision and invalid inputs. An additional seeded rational-arithmetic
  cross-check matched 883 prices and 100 winning indices.
- Ubuntu WSL, Python 3.14.4 and HA 2026.12.2 passed all 36 tests in
  `test_ha_integration.py`, `test_forecast_history.py` and
  `test_advisory_history.py`, with 36 dependency warnings.
  `python -B -m tools.check_packages --home-assistant` passed all 30
  integration cases from the unpacked ZIP. The loopback worker suite
  passed all 10 cases under `python3 -B -m unittest -q tests.test_remote_worker`.
  These Linux runs had zero failures and zero skips.
- The comparison fixture seeded Recorder with hourly data and measured
  a 1 kW, two-hour shift at 1.06 versus 0.51 PLN. Tests verify unchanged
  entry options, zero HA service calls, privilege and mode checks, stale
  snapshot refusal and invalidation on expiry, stop or a tariff edit.
  These are controlled examples. No owner's data or devices were used.
- Source and release Fast Gate passed. The first release run hit the
  45-second timeout in the safety, isolation and worker group. Two runs
  with unchanged limits then passed 34 tests and 150 subtests with zero
  failures or skips and verified all four archives. Six Node cases passed.
  Linux Fast Gate passed YAML and 15 HA cases, with 15 deselected.
  TypeScript is inapplicable to this JavaScript panel.
  Standalone Edge desktop and 320 px fixtures passed with synthetic
  WebSocket replies. They include input validation, negative and zero
  costs, time-zone offsets, gaps, expiry, navigation and loss of access.

An isolated WSL CPU probe used two 336-hour series and temporary SQLite
storage, seeded with 721 hourly issues per role. After one warm-up and
30 more hourly issues, each signal retained 720 records. The database
was 6,438,912 bytes. Forecasting, scoring and publication took 17.40 ms
median and 24.81 ms p95. Reading the published pair and pricing 23 two-hour
starts on a fixed tariff took 0.78 ms median and 1.41 ms p95. This excludes
Recorder extraction, executor scheduling and frontend time. Shared N100,
installation, accuracy, endurance and production performance remain open.

The manual integration ZIP has 69 files, 199,864 bytes and SHA-256
`c4ae636c742ae6f1fd33c7f9fcb47c1f6084cab08e775a9cc1ac411eafbed093`.
Panel digest `c04cf15b7cbe`. Engine 0.4.6 retains API 1. See
`dist/manifests/0.11.0/BUILD_MANIFEST.json`.

## 0.10.0 native forecasts, 2026-12-17

- Windows Python 3.12.14 `python -B -m pytest -q -rs -p no:cacheprovider`
  passed 326 tests and 169 subtests, with zero failures and ten skips.
  The three HA modules and seven OpenSSL cases ran separately in Ubuntu.
  The HA pytest socket guard blocked the standalone worker suite on its
  first run. With its intended runner, `python3 -B -m unittest -q tests.test_remote_worker`,
  all ten loopback worker tests passed without skips.
- Python 3.14 and HA 2026.12.2 ran `tests/test_ha_integration.py`,
  `tests/test_advisory_history.py` and `tests/test_forecast_history.py`
  in WSL. All 33 passed. The extracted ZIP passed 27 HA integration
  tests via `python -B -m tools.check_packages --home-assistant`. Both
  runs had zero failures, zero skips and 33 dependency warnings.
  Cases include concurrent requests, stale revisions, a disabled Recorder,
  actual Recorder statistics with seeded readings, genuine zeros, sparse
  profiles, six-hour persistence and a 0.3 kW error after settlement.
- Windows source and release Fast Gate passed. The release ran 34 safety,
  isolation and API tests, 144 subtests and four Node tests without failures
  or skips. Linux Fast Gate passed YAML and 12 HA cases with 15 deselected.
  TypeScript is inapplicable. Edge desktop and 320 px fixtures used synthetic
  WebSocket replies, including the two occurrences of 02:00 in Warsaw.
- The seven-run synthetic worker comparison took 0.194 s median and
  0.248 s maximum. Native history is limited to 336 hours per role.
  CPU work, database access and time-zone lookup run off the HA event loop.
  End-to-end owner performance, accuracy, shared N100 and endurance remain open.

The manual archive has 66 files, 187,838 bytes and SHA-256
`e533945c9a789fe3ded685d422af68251670ef02c8dda3cddfae7219f6fa92fe`.
Panel digest `df10dd343fcd`. Engine 0.4.5 retains API 1. See
`dist/manifests/0.10.0/BUILD_MANIFEST.json`.

## 0.9.0 live monitoring, 2026-12-14

- Windows Python 3.12.14 `python -B -m pytest -q -p no:cacheprovider`
  completed with 322 passed, 9 skipped and 159 passing subtests.
- Ubuntu WSL with the pinned Home Assistant 2026.12.2 harness and Python
  3.14 ran `tests/test_ha_integration.py tests/test_advisory_history.py`
  with 27 passed and 30 dependency warnings. The isolated
  `tools.check_packages --home-assistant` run verified the extracted manual
  archive with 24 passed and 30 dependency warnings. Cases include disabled
  and stopped recommendations, normal and reversed polarity, zero,
  expiry, a missing or negative split measurement, SOC bounds, duplicate
  saved roles and a skewed split pair.
- Four Node unit tests and the local Edge desktop and 320 px browser
  fixtures passed. The browser test uses synthetic WebSocket replies. It
  exercises a same-document update, partial measurements and expiry
  without a new reply. No owner instance was used for these tests.
- Release Fast Gate passed on Windows with 34 tests and 134 subtests for
  safety and isolation. Supplemental Linux Fast Gate passed YAML and nine
  native cases. See `dist/manifests/0.9.0/BUILD_MANIFEST.json`.

A Windows microprobe serialized one fixed four-role snapshot to 783 bytes
of compact JSON. The snapshot function took 28.6 microseconds median and
63.5 microseconds p95 across 2,000 iterations after 100 warm-ups. This
measured only the snapshot construction with pre-normalized inputs.
Reference N100 performance, contention and a live owner smoke test remain open.

The manual HA archive contains 61 files and is 167,631 bytes. Its SHA-256
is `1ac50446b27342de6869f7dcf23607393f3975fb73d937d9746a0f46fa3faa7a`.
The bundled panel digest is `104aa4709923`. Engine artifacts remain 0.4.4.

## 0.8.2 advisory source discovery, 2026-12-14

- Windows Python 3.12 `python -B -m pytest -q -p no:cacheprovider` completed
  with 322 passed, 9 skipped and 157 passing subtests.
- Pinned Ubuntu WSL Home Assistant 2026.12.2 on Python 3.14 ran the
  complete `tests/test_ha_integration.py` suite with 23 passed and 29
  dependency warnings. The isolated `tools.check_packages --home-assistant`
  run against the extracted ZIP reproduced those counts. The new fixture covers
  candidate confidence, deterministic bounds, read-only access, distinct active
  sources and applying a manually selected source.
- Edge with the local browser fixture passed the same-document asset update and
  the desktop and 320 px workflows. The browser fixture uses synthetic
  WebSocket responses. Four Node unit tests passed.
- Release Fast Gate passed on Windows with 34 tests and 132 subtests in its
  safety and isolation checks. Supplemental Linux Fast Gate passed YAML and
  eight native cases. See `dist/manifests/0.8.2/BUILD_MANIFEST.json`.

The manual HA archive contains 60 files and is 162,813 bytes. Its SHA-256
is `19ef7a9174f549cf7349c1f4ec46febf37b35e0f453a0c55aef45ece2f6f1e15`.
The 0.4.4 Engine archives retain their payloads. Owner installation
and reference N100 qualification remain open.

## 0.8.1 accelerated development checkpoint

| Environment | Scope | Passed | Failed | Skipped |
|---|---|---:|---:|---:|
| Windows 11, Python 3.12.14 | Final Fast Gate safety, architecture, worker API, registry and packaging tests | 34 | 0 | 0 |
| Windows 11, Node 20.18.1 | Localization, palette, contrast and bundle tests | 4 | 0 | 0 |
| Windows 11, Python 3.12.14 | Future tariff, calendar, profile and settlement reference tests | 58 | 0 | 0 |
| Ubuntu WSL, Python 3.14.4 | Fast Gate with pinned HA 2026.12.2 and YAML | 7 | 0 | 0 |
| Ubuntu WSL, Python 3.14.4 | HA 2026.12.2 suite from the extracted final ZIP | 22 | 0 | 0 |
| Edge Chromium 159 | Local synthetic desktop and 320 px mobile panel workflows | 2 | 0 | 0 |

The Windows gate also recorded 130 passed subtests and the tariff suite
two. WSL Gate deselected 15 unrelated HA tests and emitted 14 upstream
warnings. The isolated archive run emitted 28 upstream warnings. Windows
left HA and YAML to WSL. TypeScript was marked `NOT RUN` because the shipped
panel uses native JavaScript and CSS. Full WP9 regression, actual HA OS
installation, standalone OCI image build and N100 performance remain
open. The targeted HA and frontend runs cover administrator visibility,
redacted diagnostics, legacy settings and actual future-price gaps.

```powershell
./.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q tests/test_tariff_forecast.py tests/test_tariff_calendar.py tests/test_tariff_profiles.py tests/test_tariffs.py
./.venv/Scripts/python.exe -B tools/fast_gate.py --source-only --report dist/effihavex-0.8.1-source-fast-gate.json
./.venv/Scripts/python.exe -B -m tools.build_checkpoint --embed-source-gate dist/effihavex-0.8.1-source-fast-gate.json
./.venv/Scripts/python.exe -B tools/package_dev.py
./.venv/Scripts/python.exe -B tools/fast_gate.py --report dist/effihavex-0.8.1-fast-gate.json
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B tools/fast_gate.py --ha-only --report dist/effihavex-0.8.1-ha-fast-gate.json
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m tools.check_packages --home-assistant
node --preserve-symlinks-main tests/frontend/advisory-panel.browser.mjs 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
```

Final local evidence is in `dist/manifests/0.8.1/BUILD_MANIFEST.json`.
The Windows gate and WSL archive check verified archive contents and SHA-256
checksums. The integration ZIP checksum starts with `9ba171a50f8f`. The
new version preserves the earlier verified archive identity. The
minimum Core in the distribution metadata is 2026.12.2, matching the
published security-patched compatibility target. [Home Assistant 2026.12.2](https://www.home-assistant.io/blog/2026/12/11/critical-security-update-in-home-assistant-2026-12-2/)

## 0.7.0 effective tariff calendars

| Environment | Scope | Passed | Failed | Skipped | Passed subtests |
|---|---|---:|---:|---:|---:|
| Windows 11 x64, CPython 3.12.14 | Full repository suite | 307 | 0 | 9 | 151 |
| Ubuntu WSL, CPython 3.14.4 | Domain, worker and packaging suite excluding native HA harness | 311 | 0 | 3 | 153 |
| Ubuntu WSL, pinned HA 2026.12.2 harness | Native integration and Recorder adapter from source | 23 | 0 | 0 | 0 |
| Ubuntu WSL, pinned HA 2026.12.2 harness | Native integration from the final 0.7.0 ZIP | 20 | 0 | 0 | 0 |
| Windows, Node 20.18.1 | Panel palette, contrast, language keys and asset budget | 4 | 0 | 0 | 0 |
| Edge Chromium 159.0.4402.55 | Desktop and 320 px mobile panel workflows | 2 | 0 | 0 | 0 |

```powershell
./.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q --tb=short
wsl -d Ubuntu --exec sh -c 'PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m pytest -p no:cacheprovider -q --tb=short --ignore=tests/test_ha_integration.py --ignore=tests/test_advisory_history.py'
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m pytest -p no:cacheprovider -p no:respx -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function -q --tb=short tests/test_ha_integration.py tests/test_advisory_history.py
./.venv/Scripts/python.exe -B tools/package_dev.py
./.venv/Scripts/python.exe -B -m tools.check_packages
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m tools.check_packages --home-assistant
node --preserve-symlinks-main --test tests/frontend/advisory-panel.test.mjs
node --preserve-symlinks-main tests/frontend/advisory-panel.browser.mjs 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
```

Tests cover dated and weekday windows, matching and conflicting ranges,
legacy revision compatibility, Warsaw's two annual DST transitions,
Lord Howe's half-hour change, the repeated window through the HA
WebSocket, whole-minute cost estimates and save/reload. Both HA runs
emitted 26 dependency or fixture warnings. All final archives matched
source and their SHA-256 metadata. The browser fixture used synthetic
HA WebSocket responses. The initial local frontend assets total 25,765
bytes gzipped. Production installation and N100 performance remain
unverified for 0.7.0.

## 0.6.0 live tariff profiles

| Environment | Scope | Passed | Failed | Skipped | Passed subtests |
|---|---|---:|---:|---:|---:|
| Windows 11 x64, CPython 3.12.14 | Full repository suite | 286 | 0 | 9 | 147 |
| Ubuntu WSL, CPython 3.14.4 | Domain, worker and packaging suite excluding native HA harness | 290 | 0 | 3 | 149 |
| Ubuntu WSL, pinned HA 2026.12.2 harness | Native integration and Recorder adapter from source | 22 | 0 | 0 | 0 |
| Ubuntu WSL, pinned HA 2026.12.2 harness | Native integration from the final 0.6.0 ZIP | 19 | 0 | 0 | 0 |
| Windows, Node 20.18.1 | Panel palette, contrast, language keys and asset budget | 4 | 0 | 0 | 0 |
| Edge Chromium 159.0.4402.55 | Desktop and 320 px mobile panel workflows | 2 | 0 | 0 | 0 |

```powershell
./.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q --tb=short
wsl -d Ubuntu --exec sh -c 'PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m pytest -p no:cacheprovider -q --tb=short --ignore=tests/test_ha_integration.py --ignore=tests/test_advisory_history.py'
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m pytest -p no:cacheprovider -p no:respx -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function -q --tb=short tests/test_ha_integration.py tests/test_advisory_history.py
./.venv/Scripts/python.exe -B tools/package_dev.py
./.venv/Scripts/python.exe -B -m tools.check_packages
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m tools.check_packages --home-assistant
node --preserve-symlinks-main --test tests/frontend/advisory-panel.test.mjs
node --preserve-symlinks-main tests/frontend/advisory-panel.browser.mjs 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
```

Tariff tests cover Decimal parity with one-window variable-energy
settlement, catalog bounds, signed prices and price-per-MWh conversion.
HA tests exercise an actual local state update, mixed price sources,
separate import and export magnitudes, stale and future prices, wrong
currency, expired or unavailable grid inputs, save/reload and revision
conflicts. Both HA runs emitted 25 dependency or fixture warnings. All
generated archives passed source and checksum verification. The local
browser fixture uses synthetic HA WebSocket responses. Its three asset
files total 22,683 bytes when gzipped individually. Verification on the
owner's Home Assistant and the reference N100 remains pending.

## 0.5.0 split meter and Recorder coverage

| Environment | Scope | Passed | Failed | Skipped | Passed subtests |
|---|---|---:|---:|---:|---:|
| Windows 11 x64, CPython 3.12.14 | Full repository suite | 263 | 0 | 9 | 141 |
| Ubuntu WSL, CPython 3.14.4 | Domain, worker and packaging suite excluding native HA harness | 267 | 0 | 3 | 143 |
| Ubuntu WSL, pinned HA 2026.12.2 harness | Native integration and Recorder adapter from source | 20 | 0 | 0 | 0 |
| Ubuntu WSL, pinned HA 2026.12.2 harness | Native integration after extraction of the final 0.5.0 ZIP | 17 | 0 | 0 | 0 |
| Windows, Node 20.18.1 | Panel palette, contrast, language keys and bundle budget | 4 | 0 | 0 | 0 |
| Edge Chromium 159.0.4402.55 | Desktop and 320 px mobile panel fixtures | 2 | 0 | 0 | 0 |

```powershell
./.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q --tb=short
wsl -d Ubuntu --exec sh -c 'PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m pytest -p no:cacheprovider -q --tb=short --ignore=tests/test_ha_integration.py --ignore=tests/test_advisory_history.py'
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m pytest -p no:cacheprovider -p no:respx -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function -q --tb=short tests/test_ha_integration.py tests/test_advisory_history.py
./.venv/Scripts/python.exe -B tools/package_dev.py
./.venv/Scripts/python.exe -B -m tools.check_packages
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m tools.check_packages --home-assistant
node --preserve-symlinks-main --test tests/frontend/advisory-panel.test.mjs
node --preserve-symlinks-main tests/frontend/advisory-panel.browser.mjs 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
```

HA tests cover upgrade from advisory schema 1, W and kW split readings,
source collisions, negative values, timestamp skew, role-scoped Recorder
aggregates from an in-memory database, cache invalidation and administrator
access. The browser fixture checks the Polish signed and split forms,
separate provenance labels, revision-specific coverage, Recorder failure
and supervisory stop. The three panel assets total 16,566 bytes gzipped.
Windows and WSL matched all archive members and SHA-256 checksums. Both
Engine 0.4.1 binaries invoked through the unpacked Python entry points
reported API 1 and wire schema 1. Both HA runs emitted 23 upstream
warnings. Production installation and N100 performance remain unverified
for this increment.

## 0.4.1 sidebar maintenance

| Environment | Scope | Passed | Failed | Skipped | Passed subtests |
|---|---|---:|---:|---:|---:|
| Windows 11 x64, CPython 3.12.14 | Full repository suite | 248 | 0 | 8 | 139 |
| Ubuntu WSL, CPython 3.14.4, pinned Home Assistant 2026.12.2 harness | Native suite from the extracted 0.4.1 integration ZIP | 14 | 0 | 0 | 0 |

```powershell
./.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q --tb=short
./.venv/Scripts/python.exe -B tools/package_dev.py
./.venv/Scripts/python.exe -B -m tools.check_packages
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m tools.check_packages --home-assistant
```

HA coverage includes a late frontend load after an entry becomes active,
cancellation on unload, an unavailable asset, and the actual
frontend WebSocket panel listing for administrator and read-only users.
The archive check validated packaged assets and checksums from source.
The HA harness emitted 20 upstream warnings. Installation on the
owner's HA OS remains unverified.

## 0.4.0 development, 2026-12-13

The working-tree baseline at the start of this increment produced 229
passes, 8 skips and 133 passed subtests on Windows. The following
commands exercised the new shared readiness, recommendations, journal,
worker compatibility and packaging tests.

| Environment | Scope | Passed | Failed | Skipped | Passed subtests |
|---|---|---:|---:|---:|---:|
| Windows 11 x64, CPython 3.12.14 | Full repository suite | 248 | 0 | 8 | 139 |
| Ubuntu WSL, CPython 3.14.4 | Domain, worker and packaging suite excluding native HA harness | 252 | 0 | 3 | 141 |
| Ubuntu WSL, CPython 3.14.4, pinned Home Assistant 2026.12.2 harness | Native setup, entities, live HA states, admin permissions, preview, log, battery, stop and local panel asset serving | 11 | 0 | 0 | 0 |
| Ubuntu WSL, pinned HA 2026.12.2, extracted integration archive | Repeated native HA suite from final package | 11 | 0 | 0 | 0 |
| Windows 11, Node 20.18.1 | Panel palette, contrast, language keys and bundle size | 4 | 0 | 0 | 0 |
| Edge Chromium 159.0.4402.55, local fixture | Browser flow across desktop and 320 px mobile | 2 | 0 | 0 | 0 |

```powershell
./.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q --tb=short
wsl -d Ubuntu --exec sh -c 'PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m pytest -p no:cacheprovider -q --tb=short --ignore=tests/test_ha_integration.py'
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m pytest -p no:cacheprovider -p no:respx -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function -q --tb=short tests/test_ha_integration.py
./.venv/Scripts/python.exe -B tools/package_dev.py
./.venv/Scripts/python.exe -B -m tools.check_packages
wsl -d Ubuntu --exec /var/tmp/effihavex-ha.lhsrs2Tn/venv/bin/python -B -m tools.check_packages --home-assistant
node --preserve-symlinks-main --test tests/frontend/advisory-panel.test.mjs
node --preserve-symlinks-main tests/frontend/advisory-panel.browser.mjs 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
```

HA tests use controlled sensor states through the official runtime, local
HTTP and WebSocket fixtures. The panel test exercises HA's registration
and filesystem routes with the frontend component marked present. Tests
verify that state changes invalidate proposals, stale previews cannot be
applied, non-admins cannot call any advisory command, acknowledgments
survive reload, and the supervisory stop persists. HA and its dependencies
emit deprecation and aiohttp application-key warnings. Skips in the
domain runs are environment-dependent optional or HA-specific cases.

All four final 0.4.0 archives matched source and generated SHA-256
metadata on Windows and Ubuntu WSL. Both unpacked Engine layouts reported
version 0.4.0, API 1 and wire schema 1. Archive staging uses inherited
workspace permissions after a Windows private-directory rule prevented
WSL from reading the first build. ZIP bytes were unchanged by the fix.
The local Edge fixture uses synthetic WebSocket responses. Panel assets
weigh 54,878 plain bytes and 14,834 bytes gzipped individually.

This evidence is development validation. Home Assistant OS installation,
physical device control, Docker image build, shared N100 resource tests
and measured savings remain pending.

## 0.3.0 hardware and topology verification

Session date was 13 December 2026.

| Final check | Command | Passed | Failed | Skipped | Passed subtests |
|---|---|---:|---:|---:|---:|
| Windows 3.12.14 source | `./.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q --tb=short` | 210 | 0 | 8 | 125 |
| Ubuntu WSL 3.14.4 source | `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -B -m pytest -p no:cacheprovider -q --tb=short --ignore=tests/test_ha_integration.py` | 214 | 0 | 3 | 127 |
| Home Assistant 2026.12.2 from the extracted archive | `python -B -m tools.check_packages --home-assistant` | 7 | 0 | 0 | 0 |

The Windows skips cover the official HA fixture and TLS fixtures that
need the OpenSSL command-line tool. Ubuntu ran those TLS fixtures with
fresh local certificates. The three Ubuntu skips are optional ONNX
tests, exercised on Windows with the pinned CPU runtime. The HA archive
suite reported five upstream dependency warnings. The CPU app manifest
audit and Python compilation passed.

The tests cover synthetic HC0–HC3 hardware classes, startup capacity
changes, user override, constrained local simulation, queue bounds,
driver/OOM/timeout and contention fallback, CPU tolerance checks,
mutual trust and certificate scope, and rejection of private wire data.

| Archive | Files | SHA-256 |
|---|---:|---|
| `effihavex-ai-0.3.0-ha-integration.zip` | 39 | `c440f84b60dd647b9a49a5d196304e47fa41b32d5d3a8841bb9bb417b7ba6951` |
| `effihavex-worker-0.3.0-haos-app.zip` | 36 | `52e22ebe0686e8f48553be7c27dea2bd1a1b77578acce3c0c83df96a25f90536` |

### Independent CPU solves by hardware class

These are Windows development measurements on an HC2-class i9-13980HX
CPU host with HC3 device inventory. SciPy 1.18.0 ran one numerical thread
in each isolated solve. S1 used eight measured 192-slot jobs per worker
count after warm-up. Wall time includes process startup and proposal
validation. Percentiles use nearest rank for p95.

| Workload | Concurrent jobs | Job p50 | Job p95 | Batch throughput | Result |
|---|---:|---:|---:|---:|---|
| S1 CPU | 1 | 0.744 s | 0.779 s | 1.343 jobs/s | All eight solver proposals reported optimal at a 0.63% gap. |
| S1 CPU | 4 | 0.922 s | 0.931 s | 4.288 jobs/s | Same reported objective and gap. |
| S2 CPU | 1 | 10.761 s | 10.761 s | 0.093 jobs/s | One measured feasible proposal at 5.39% under the explicit 10% development policy. |
| S3 | — | — | — | — | Composed S3 workload pending. |

Reproduce with `python -B -m tools.benchmark_hardware --scenario s1 --workers 1 4 --repeats 8`
and `python -B -m tools.benchmark_hardware --scenario s2 --workers 1 --repeats 1 --accepted-gap 0.10`.
The 3.19× batch throughput comparison uses independent jobs. The
reference HC1 Intel N100, HC0 physical hosts and other HC2/HC3
environments need their own measurements.

### Portable inference probes

The same Windows HC3 inventory ran a synthetic 2,048-row scalar model.
The portable ONNX result matched the independent JSON CPU reference at
absolute and relative tolerances of `1e-6` on all three runs for each
eligible backend. Measured wall latencies include child startup and
model loading. With three observations, nearest-rank p95 is the slowest
run.

| Backend | Environment | Wall p50 | Wall p95 | Outcome |
|---|---|---:|---:|---|
| CPU | ONNX Runtime 1.26.0 | 0.355 s | 0.362 s | Matches CPU reference |
| Intel iGPU | OpenVINO 2026.5.1, Raptor Lake mobile graphics, driver 31.0.101.4502 | 1.996 s | 3.406 s | Matches CPU reference. CPU remains faster for this workload. |
| CUDA | RTX 4060 Laptop GPU inventory, driver 616.64 | — | — | The installed CPU ONNX Runtime reported the provider unavailable. No GPU execution for CUDA. |

The OpenVINO ORT plugin first failed to load its auxiliary library.
The final Intel adapter uses the OpenVINO runtime directly. Reproduce
the probe with `python -B -m tools.benchmark_inference --backend cpu`
or with `--backend intel` in the OpenVINO environment.
Measured power, native process RSS, a contended Frigate workload and
production accelerator qualification remain open.

## 0.2.0 development verification

| Final check | Command | Passed | Failed | Skipped | Passed subtests |
|---|---|---:|---:|---:|---:|
| Windows 3.12.14 source | `./.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q --tb=short` | 164 | 0 | 1 | 81 |
| Ubuntu WSL 3.14.4 source | `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -B -m pytest -p no:cacheprovider -q --tb=short --ignore=tests/test_ha_integration.py` | 164 | 0 | 0 | 81 |
| Home Assistant 2026.12.2 installed from archive into the test harness | `python -B -m tools.check_packages --home-assistant` | 6 | 0 | 0 | 0 |

The Windows skip was the HA test module. The official archive run
reported five upstream deprecation warnings. Both environments used
SciPy 1.18.0 and NumPy 2.5.5 for the optional solver. The original
specification checksum remains unchanged. Two repeated local builds
were identical and verified against source bytes before isolated
extraction.

| Archive | Files | SHA-256 |
|---|---:|---|
| `effihavex-ai-0.2.0-ha-integration.zip` | 37 | `b61ec25f1c0784b929977df8dd4763b071dfd38cbf8cb12e4079f05db1fec2af` |
| `effihavex-worker-0.2.0-haos-app.zip` | 32 | `b0b2d00008bddeef69b34c2f1105d878a25a3f171f4b6ba874ffa422164c818c` |

The source suite includes actual S2 MILP against an eight-slot model with
irregular interval lengths, both thermal destinations, a draw, a forced
outage and elapsed minimum times. Separate tests independently replay
plans and detect impossible terminal conditions and invalid proposals.
Forecast worker tests run over local authenticated HTTP and cover
both revisions, resource bounds, result validation and late observations.
The rolling replay tests compare decisions before and after injecting
future forecasts, tariff changes and realized loads.

### S2 48-hour solver benchmark

The fixed scenario models 192 quarter-hour intervals on the Windows
development host. The default 10-second HiGHS limit and 1% gap target
produced `limit_reached` at 5.5045% and returned no schedule.
The benchmark command exited with code 1 as expected under that policy.

An explicit 10% development acceptance policy returned
`feasible_limit` on all three timed attempts after warm-up.
Independent simulation checked all 192 intervals in each attempt.
The objective was PLN 4.373212 and the gap was 5.5045% in every run.
Reported wall time included the subprocess and validation.

| Trials | Wall median | Wall p95, nearest rank | Space heating slots | DHW slots | Final indoor temperature | Final tank temperature |
|---:|---:|---:|---:|---:|---:|---:|
| 3 | 10.791 s | 10.793 s | 74 | 25 | 19.347 °C | 45.132 °C |

Reproduce with `python -B -m tools.benchmark_s2 --repeats 1` for the
default policy and `python -B -m tools.benchmark_s2 --repeats 3 --accepted-gap 0.10`
for the development comparison. The wider acceptance was confined to
that benchmark. S2 performance on the reference N100 remains open.

### S1 rolling replay demonstration

The deterministic demonstration uses eight 15-minute slots and
settles synthetic energy in PLN. It sets the MPC terminal target to
the initial 1.0 kWh. Replay verifies the same ending state for the
idle and planned comparison. The self-consumption baseline uses its
normal physical reserve and ends lower.

| Strategy | Final bill | Throughput cost | Terminal energy | Unserved energy |
|---|---:|---:|---:|---:|
| Idle | PLN 0.67 | PLN 0.0000 | 1.0 kWh | 0 kWh |
| PV self-consumption | PLN 0.51 | PLN 0.0143 | 0.5 kWh | 0 kWh |
| MPC | PLN 0.27 | PLN 0.0332 | 1.0 kWh | 0 kWh |

Reproduce with `./.venv/Scripts/python.exe -B -m tools.backtest_demo`.
The comparison tests the replay and its accounting on synthetic data.

## 0.1.0 development baseline

Session date was 12 December 2026.

## Reproducible checks

| Scope | Command | Environment and evidence |
|---|---|---|
| Offline unit, regression, simulation, and worker suite | `./.venv/Scripts/python.exe -B -m pytest -p no:cacheprovider -q` | Windows CPython 3.12.14 with SciPy 1.18.0 for optional optimization. See the final run below. |
| Linux domain and worker regression | `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -B -m pytest -p no:cacheprovider -q --tb=short --ignore=tests/test_ha_integration.py` | Ubuntu WSL, Python 3.14.4, SciPy 1.18.0 and NumPy 2.5.5. |
| Official integration suite from the archive | `python -B -m tools.check_packages --home-assistant` | Ubuntu WSL, Python 3.14.4, Home Assistant and pytest-homeassistant 2026.12.2. The checker extracts the archive into a temporary directory, copies the HA test file and runs the official pytest harness there. |
| Development archive generation and normal entry points | `./.venv/Scripts/python.exe tools/package_dev.py` and `./.venv/Scripts/python.exe -B -m tools.check_packages` | Repeated local builds. ZIP CRC, source-byte match, extraction and worker CLI startup. |
| Specification integrity | `Get-FileHash -LiteralPath docs/spec/MASTER_DEVELOPMENT_PROMPT.md` | Supplied bytes match the [manifest](spec/MANIFEST.md). |
| Synthetic electrical trace | `./.venv/Scripts/python.exe -m tools.benchmark_simulation --days 2` and `--days 7` | 20 runs of each fixed scenario on the Windows development host. |
| Offline forecast comparison | `./.venv/Scripts/python.exe -m tools.benchmark_forecast` | Seven repeatable runs, seven origins, 1,344 predictions per model, fixed synthetic observations. |
| Isolated S1 optimizer | `./.venv/Scripts/python.exe -B -m tools.benchmark_optimization` | SciPy 1.18.0 and NumPy 2.5.5. Twenty LP and twenty MILP trials on a 192-interval scenario. |

| Final check | Passed | Failed | Skipped | Passed subtests |
|---|---:|---:|---:|---:|
| Windows offline suite | 134 | 0 | 1 | 59 |
| Ubuntu WSL offline suite | 134 | 0 | 0 | 59 |
| Ubuntu WSL Home Assistant archive suite | 6 | 0 | 0 | 0 |

The Windows skip was the Home Assistant test module. The official suite
reported five upstream deprecation warnings. Both deterministic builds
produced the following archive hashes.

| Archive | Files | SHA-256 |
|---|---:|---|
| `effihavex-ai-0.1.0-ha-integration.zip` | 36 | `5e4b8455f576f71d08b808d9c38cebbd26271aaeb61fd042e6c7a24c2b43cb0e` |
| `effihavex-worker-0.1.0-haos-app.zip` | 28 | `751f947f9db29e2f904d3c9b1c9f776860b2f0cd9be7bfa13c40e268e678fe4a` |

The first Windows HA harness build imported Home Assistant but required
POSIX modules to start pytest. During Linux setup the default pytest
configuration left the upstream async fixture unhandled. The run with
explicit asyncio settings then surfaced translated error and acquisition
test failures while fixes were in progress. The final official suite
used Linux with those settings and current HA APIs. Worker integration
tests exercise real authenticated loopback TCP; a manual TLS check accepted
the configured private trust anchor and rejected it under default trust.

The 10,000 seeded safety cases vary command scope, revision, availability,
mode, validity window and value type. The virtual gateway accepted zero
violations in that modeled subset. This dataset contributes one test to
the totals above. The solver tests cover hand-settled costs,
negative-price complementarity, zero export, infeasibility and
solver and process time limits.

## Synthetic electrical performance

Windows 11 x64, Intel Core i9-13980HX, Python 3.12.14. Seed 4589. One
untimed warm-up, followed by 20 timed runs. Python heap allocation was
traced separately. Wall p95 uses the nearest-rank method.

| Trace | Intervals | Wall p50 | Wall p95 | Traced peak | Worst AC residual | Worst battery residual |
|---|---:|---:|---:|---:|---:|---:|
| 48-hour S1 electrical model | 192 | 0.609 ms | 0.700 ms | 52,256 B | 2.22e-16 kWh | 8.19e-16 kWh |
| Seven-day electrical fault trace | 672 | 2.664 ms | 4.397 ms | 188,968 B | 2.22e-16 kWh | 9.16e-16 kWh |

The short timings are below the median Windows CPU clock granularity.
Traced Python bytes exclude process RSS and native libraries. The
seven-day synthetic fault trace includes a grid outage and reports
4.836 kWh unserved energy. It checks deterministic output and
conservation. Long-running memory growth and process contention remain
unmeasured.

The S2 reference repeats a 48-hour, 192-interval simulation with a heat
pump, space heating and a mixed DHW tank. The AC bus, battery, zone,
tank and heat-pump balances close within `1e-12 kWh` per interval. Test
cases cover minimum compressor run and stop times, heat destination
changes, grid outage and insufficient island power. The thermal model
uses fixed COP and a single zone.

## Synthetic forecast comparison

Seven daily issue times, 192 subsequent 15-minute intervals per issue.
The fixture uses 37 days of load with fixed morning/evening peaks, drift
and delayed observations. All runs reproduced the same metrics and
vintages. The complete comparison ran in 0.207 s median and 0.247 s
maximum on the Windows development host.

| Model | MAE (kW) | RMSE (kW) | WAPE | Empirical P10–P90 coverage |
|---|---:|---:|---:|---:|
| Persistence | 0.178043 | 0.329405 | 23.42% | No quantiles |
| Seasonal | 0.087591 | 0.090068 | 11.52% | 0% |
| Seasonal with EWMA | 0.027234 | 0.033617 | 3.58% | 72.10% |

These intervals are empirical and uncalibrated. The fixture evaluates
leakage controls and scoring on selected synthetic behavior.

## S1 optimizer performance

The Windows 192-interval scenario used the optional SciPy HiGHS backend
with one numerical thread. One warm-up preceded 20 measured trials per
method. End-to-end wall time includes model construction, validation and
process startup. Each method reproduced its objective to within
`0.000001 PLN`.

| Method | Result | Wall p50 | Wall p95 | Objective or bound |
|---|---|---:|---:|---:|
| LP relaxation | Lower bound | 738 ms | 793 ms | 5.736122873 PLN |
| MILP | Solver reported optimal, zero MIP gap | 964 ms | 1,015 ms | 5.736122873 PLN |

These are synthetic objective values. Process RSS, contention, and
reference-host acceptance remain pending.

## Remaining qualification

The HA OS install, Supervisor app build, standalone container build,
real device behaviors, reference N100 and Frigate contention, S2/S3
solver tests, exhaustive faults, and real-time 168-hour endurance
remain pending.
