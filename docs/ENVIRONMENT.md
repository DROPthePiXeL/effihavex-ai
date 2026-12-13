# Development environment

| Area | Observed on 12 December 2026 |
|---|---|
| Workspace baseline | Empty at the start of E00. No Git metadata, tests, source, database, integration, or previous instructions. The only supplied specification was EHX-MDP-003. |
| Windows host | Windows 11 build 26300, AMD64, PowerShell 5.1. Intel Core i9-13980HX, 24 physical cores, 32 logical processors, 34,004,979,712 bytes of host RAM. |
| Local development Python | CPython 3.12.14 from the available runtime, with SQLite 3.53.1. Installed pytest and tzdata in the ignored workspace venv. |
| HA test environment | Ubuntu WSL x86_64, CPython 3.14.4, Home Assistant 2026.12.2 and pytest-homeassistant 2026.12.2 in a temporary Linux venv. Windows CPython 3.14.11 was also provisioned and imported HA. The Windows pytest harness requires POSIX modules. |
| Package index | Direct PyPI failed under the default shell/network sandbox. Permitted external access installed the pinned development tools and Linux HA harness. |
| Dependency wheels | Windows SciPy 1.18.0 and NumPy 2.5.5 wheels installed in the optional worker development venv. HA and its dependencies installed in Linux. ARM64 runtime and optional dependency wheel validation remain pending. |
| Git | Available as `/usr/bin/git` inside WSL. `git status --short` confirmed this workspace was outside a repository. No existing history or user changes were available to preserve. |
| Containers | Docker 29.8.0 CLI found, daemon unavailable via both default and Desktop contexts. |
| Physical test capability | No dedicated Home Assistant OS test instance, connected devices, shared N100 or representative Frigate workload was available. |

Use the standard Windows development environment for fast offline tests
and Ubuntu for the HA lifecycle fixture. The real HA fixture runs a test
instance in process. Timing measurements describe the development host
only. Python package flag and wheel evidence is in [TEST_REPORT.md](TEST_REPORT.md).

## v1.4 hardware observations

On 13 December 2026 the Windows host reported 24 physical cores,
32 logical processors and a 24-thread compute budget. The CPU class
was HC2 and the inventory also received an HC3 label. The actual
acceleration probe selected `GPU.0`, reported by OpenVINO as Intel
Raptor Lake mobile graphics. Windows reported Intel UHD driver
`31.0.101.4502`. OpenVINO 2026.5.1 executed the synthetic scalar model.
The inventory also found an NVIDIA GeForce RTX 4060 Laptop GPU with
about 8 GiB VRAM and NVIDIA driver `616.64`. The CPU ONNX Runtime
environment did not have a CUDA execution provider. Power and idle
draw were unavailable as validated measurements.

The CPU dependency-free path is the development deployment baseline.
Portable optional packages were installed in ignored development
environments. No dedicated HA OS or Intel N100 hardware was available.
The CPU app manifest is audited for least privilege. Device passthrough
and collective GPU contention have no HA OS runtime evidence.
Frigate's HA OS app guidance reports NVIDIA runtime limitations.
[Home Assistant app configuration](https://contributors.home-assistant.io/apps/reference/configuration/) · [Frigate app installation](https://docs.frigate.video/frigate/installation/)
