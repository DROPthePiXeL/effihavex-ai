# Research and technical references

Reviewed 2026-12-12. The master specification’s §21 lists the wider research backlog. EffiHavex’s benchmark definitions and acceptance criteria come from that specification. Benchmarks use code and synthetic inputs authored in this workspace. The platform references document APIs and declared dependencies. [Master specification](../spec/MASTER_DEVELOPMENT_PROMPT.md)

## Platform and packaging

| Reference and version | Application and limits | License and incorporation |
| --- | --- | --- |
| Home Assistant contributors’ integration documentation and Core tag `2026.12.2` | The documented config flow, options, entry runtime data and platform lifecycle inform Tier A. The tagged Core metadata requires Python 3.14.2 or newer. The test report records actual environment coverage. | Core is Apache-2.0. EffiHavex uses supported APIs and upstream test dependencies. [Config entries](https://contributors.home-assistant.io/core/integrations/config-entries/) · [Config flow](https://contributors.home-assistant.io/core/integrations/config-flow/) · [Test a custom integration](https://contributors.home-assistant.io/marketplace/guides/testing/) · [Tagged Core metadata](https://github.com/home-assistant/core/blob/2026.12.2/pyproject.toml) · [Core license](https://github.com/home-assistant/core/blob/2026.12.2/LICENSE.md) |
| Home Assistant installation types and app configuration, living documentation | HA OS app configuration governs internal networking and host exposure. Home Assistant Container uses a separately managed worker container. Runtime and installation evidence is tracked in the test report. | Documentation reference for the local app and standalone container packaging. [Installation types](https://contributors.home-assistant.io/os/installation-types/) · [App configuration](https://contributors.home-assistant.io/apps/reference/configuration/) |
| HACS integration publishing requirements, living documentation | The publication rules list the standard integration folder, manifest metadata and Home Assistant Brands assets. | HACS code is MIT. The publishing rules are a distribution reference. [HACS integration requirements](https://hacs.dev/docs/publish/integration/) · [HACS license](https://github.com/hacs/integration/blob/main/LICENSE) |
| Codex project instructions, living documentation | The default combined instructions limit is 32 KiB through `project_doc_max_bytes`. EffiHavex keeps detailed material in the specification pack and targets a concise root `AGENTS.md`. | Documentation reference. [Codex project instructions](https://learn.chatgpt.com/docs/agent-configuration/agents-md) |
| CPython 3.12 `zoneinfo`, PEP 615 | IANA zones and the `fold` attribute identify ambiguous local times. Core calculations use UTC, and local-midnight settlement windows use explicit zones. The DST tests need operating-system timezone data or the first-party `tzdata` package. | Python standard-library API and development timezone data. [Python `zoneinfo`](https://docs.python.org/3.12/library/zoneinfo.html) · [CPython license](https://docs.python.org/3.12/license.html) |

## Simulation and calibration

| Reference and version | Technical finding and intended application | Limits and incorporation |
| --- | --- | --- |
| Bacher and Madsen, *Energy and Buildings* 43 (2011), pp. 1511–1522, DOI `10.1016/j.enbuild.2011.02.005` | Grey-box RC networks combine physical heat balances with data-based parameter identification. The authors compare model structures using statistical fit and physical interpretation. This supports beginning with one thermal zone and comparing more complex models against it when data warrant. | Publisher copyright. Paper and case data serve as research references. EffiHavex derives its deterministic 1R1C transition from the project heat-balance equation and calibrates fixed-cadence transitions by least squares. The paper’s stochastic likelihood method and measurements are outside this implementation. [Author-hosted paper](https://henrikmadsen.org/wp-content/uploads/2014/05/Journal_article_-_2011_-_Identifying_suitable_models_for_the_heat_dynamics_of_buildings.pdf) |
| DiOrio et al., *Technoeconomic Modeling of Battery Energy Storage in SAM*, NREL/TP-6A20-64641 (2015) | SAM describes storage behind the meter in a combined PV, load and tariff model. Its separation of dispatch, battery performance and tariff effects provides background for S1 energy accounting and later degradation studies. | Public report. EffiHavex uses the specification’s stored-energy balance, configured efficiencies and synthetic test inputs. SAM electrochemical and lifetime models remain external. [Laboratory publication record](https://research-hub.nlr.gov/en/publications/technoeconomic-modeling-of-battery-energy-storage-in-sam/) |
| Blum et al., *Journal of Building Performance Simulation* 14(5), 586–610 (2021), DOI `10.1080/19401493.2021.1986574`, and BOPTEST emulator catalog v0.9.0 | BOPTEST uses repeatable dynamic emulators and performance metrics to compare building control strategies. BESTEST Hydronic Heat Pump is a candidate external reference for S2, and Two Zone Apartment Hydronic is a candidate for S3 thermal behavior. | BOPTEST publishes a modified three-clause BSD license and separate terms for some components. The project currently uses synthetic fixtures. Future external case reuse needs a case-specific license and boundary review. [Publication record](https://research-hub.nlr.gov/en/publications/building-optimization-testing-framework-boptest-for-simulation-ba-2/) · [Test case catalog](https://ibpsa.github.io/project1-boptest/testcases/) · [BOPTEST license](https://github.com/ibpsa/project1-boptest/blob/master/license.md) |

The 1R1C implementation uses the exact response to outdoor temperature and fixed heat inputs over one interval. It checks physical parameter bounds and independent excitation, then measures one-step error on chronologically later observations. Reported standard errors use training residual variance and first-order propagation. They depend on the residual model and on the measurements’ quality. The existing synthetic tests exercise heat conservation and recovery of known parameters. [Thermal model](../../ehx_worker/thermal.py) · [Thermal tests](../../tests/test_thermal.py)

## Reference benchmark scope

| Scenario | Required benchmark | Evidence and open work |
| --- | --- | --- |
| S1 | Grid, PV and battery over 48 hours at 15-minute resolution, or 192 intervals. | The single-bus electrical twin and isolated solver are tested on synthetic data. Reference-hardware qualification remains pending. |
| S2 | S1 with a heat pump, domestic hot water storage and minimum operating-time constraints. | The synthetic 48-hour simulation and MILP exercise compressor transitions, heating, DHW, energy conservation and a declared device outage. Default gap and hardware qualification remain open. [S2 benchmark](../../tools/benchmark_s2.py) |
| S3 | S2 with an EV, two thermal zones and a peak demand tariff. | Synthetic settlement tests exercise a demand charge. The combined EV, thermal zones and settlement scenario remains pending. |

The synthetic electrical, thermal and tariff tests provide component evidence. Scenario qualification also requires baseline strategy comparisons and repeated measurements of solve time, memory, CPU and queue behavior. Contact with production equipment is outside the scope of these benchmarks. [Electrical twin tests](../../tests/test_digital_twin.py) · [Thermal tests](../../tests/test_thermal.py) · [Settlement tests](../../tests/test_tariffs.py)

## Optional numerical solver

The S1 and S2 prototypes use SciPy's sparse LP and MILP adapters for HiGHS.
SciPy remains an optional Tier B development dependency. The independent
validator checks the returned schedule against the engineering constraints.
[SciPy linprog](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.linprog.html)
[SciPy milp](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html)

The S1 replay uses the receding-horizon pattern of applying the first
control from each optimization and recomputing from updated state.
The project-specific availability and billing rules are in ADR-004.
[MPC textbook](https://sites.engineering.ucsb.edu/~jbraw/mpc/) · [ADR-004](../adr/004-s2-and-causal-replay.md)

