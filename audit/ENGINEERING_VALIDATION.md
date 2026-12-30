# Engineering Validation — Independent Mathematical & Model Audit

**Audit Date:** 2026-12-24  
**Verification Host:** Windows 11, Intel Core i9-13980HX (24C/32T, 34 GB RAM), Python `3.12.14` (`.venv`). *(NOT Intel N100.)*

All equations and numerical results below were independently computed and cross-checked against the actual repository code.

---

## 1. Electrical Energy Balance & Reference Installations

### Governing AC-Coupled Bus Equations (per interval $\Delta t$ in hours)
$$P_{\text{pv}} + P_{\text{imp}} + P_{\text{dis}} = P_{\text{load}} + P_{\text{exp}} + P_{\text{chg}} + P_{\text{curt}} - P_{\text{unserved}}$$
$$E_{\text{stored}}(t+1) = E_{\text{stored}}(t) + \eta_{\text{chg}} E_{\text{chg}} - \frac{E_{\text{dis}}}{\eta_{\text{dis}}}$$
$$E_{\text{loss}} = (1 - \eta_{\text{chg}}) E_{\text{chg}} + \left(\frac{1}{\eta_{\text{dis}}} - 1\right) E_{\text{dis}}$$

All flows are nonnegative (`kW`, `kWh`). Residual check: `residual = E_in - E_out`.

### Reference Installation B (10.8 kWp PV, Deye 8 kW, Felicity 16 kWh / 8 kW, 16 kW import / 8 kW export)
Assumed $\eta_{\text{chg}} = \eta_{\text{dis}} = 0.95$, $E_{\min} = 0.20 \times 16 = 3.2\text{ kWh}$, $E_0 = 8.0\text{ kWh}$, $\Delta t = 1\text{ h}$.

| Slot | PV (kW) | Load (kW) | Req Chg/Dis (kW) | Actual Chg/Dis (kWh) | Grid Imp (kWh) | Grid Exp (kWh) | Curtail (kWh) | End SOC (kWh) | Loss (kWh) | Hand Check vs Code | Bus Residual |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| 0 | 10.0 | 2.0 | Chg 8.0 | `8.000000` | `0.000000` | `0.000000` | `0.000000` | `15.600000` (`8 + 8×0.95`) | `0.400000` | Exact match | `0.0` |
| 1 | 10.8 | 1.0 | Chg 8.0 | `0.421053` (`0.4/0.95`) | `0.000000` | `8.000000` | `1.378947` | `16.000000` | `0.021053` | Exact match | `0.0` |
| 2 | 0.0 | 12.0 | Dis 8.0 | `8.000000` | `4.000000` | `0.000000` | `0.000000` | `7.578947` (`16 - 8/0.95`) | `0.421053` | Exact match | `0.0` |
| 3 | 0.0 | 18.0 | Dis 8.0 | `4.160000` (`4.378947×0.95`) | `13.840000` | `0.000000` | `0.000000` | `3.200000` | `0.218947` | Exact match | `0.0` |

### Reference Installation A (6.05 kWp PV, 6 kW inverter, future 45 kWh battery)
Assumed $\eta_{\text{chg}} = \eta_{\text{dis}} = 0.94$, $E_{\min} = 9.0\text{ kWh}$, $E_0 = 22.5\text{ kWh}$, $\Delta t = 1\text{ h}$.
- Slot 0 (PV 6, Load 1, Chg 5): `soc = 22.5 + 5×0.94 = 27.200000 kWh`, `loss = 0.300000 kWh`, `residual = 0.0`.
- Slot 1 (PV 0, Load 4, Dis 4): `soc = 27.2 - 4/0.94 = 22.944681 kWh`, `loss = 0.255319 kWh`, `residual = 0.0`.

**Assessment:** `ehx_worker/digital_twin.py` and `ehx_core/electrical.py` conserve energy to IEEE-754 machine precision (`0.0`–`8.19e-16 kWh`). **Limitation:** No 3-phase per-line (L1/L2/L3) power/curtailment modeling or inverter DC-to-AC clipping curve separation (e.g., 10.8 kWp DC on 8 kW AC Deye).

---

## 2. Building Thermal Model (1R1C vs 2R2C) & Heat Pump COP

### Governing 1R1C Analytical ODE (`ehx_worker/thermal.py`)
$$C \frac{dT}{dt} = Q_{\text{hp}} + Q_{\text{sol}} + Q_{\text{int}} - \frac{T - T_{\text{out}}}{R}$$
Exact solution over step $\Delta t$ with constant forcing $Q = Q_{\text{hp}} + Q_{\text{sol}} + Q_{\text{int}}$:
$$T_{\text{eq}} = T_{\text{out}} + R \cdot Q, \quad T(\Delta t) = T_{\text{eq}} + (T_0 - T_{\text{eq}}) e^{-\Delta t / (RC)}$$

### Building Reference (139 m², $R=2.5\text{ K/kW}$, $C=14.0\text{ kWh/K}$, $\tau = RC = 35\text{ h}$)
Parameters: $T_{\text{out}} = -5^\circ\text{C}$, $T_0 = 21^\circ\text{C}$, $Q_{\text{int}} = 0.4\text{ kW}$, $Q_{\text{sol}} = 0\text{ kW}$, $\Delta t = 1\text{ h}$.
- **With $Q_{\text{hp}} = 8.0\text{ kW}$:**
  - $T_{\text{eq}} = -5 + 2.5 \times 8.4 = 16.0^\circ\text{C}$
  - Analytic $T(1) = 16.0 + (21 - 16) e^{-1/35} = \mathbf{20.859164^\circ\text{C}}$
  - `ThermalModel.advance`: **`20.859164 °C`**, envelope loss **`-10.371699 kWh`**, residual **`1.11e-16 kWh`**.
- **With $Q_{\text{hp}} = 0.0\text{ kW}$:**
  - $T_{\text{eq}} = -5 + 2.5 \times 0.4 = -4.0^\circ\text{C}$
  - Analytic $T(1) = -4.0 + (21 + 4) e^{-1/35} = \mathbf{20.295822^\circ\text{C}}$
  - `ThermalModel.advance`: **`20.295822 °C`**.

### Critical Physical Modeling Defects (`EHX-AUD-005`)
1. **Constant COP Error (`ehx_worker/scenario_s2.py:32-48`):** A real air-to-water heat pump supplying underfloor heating (~35 °C flow) achieves $\text{COP} \approx 4.2$ at $+7^\circ\text{C}$ outdoor air vs $\text{COP} \approx 2.3$ at $-7^\circ\text{C}$ (and lower still for 50–55 °C DHW). Assuming fixed `space_cop=3.6` ignores a ~1.8× electrical cost swing between daytime and freezing nights, causing MILP to shift heating into cold, low-COP hours if prices are flat or slightly lower at night.
2. **No Inverter Modulation:** Binary ON/OFF at `1.25 kW` ignores variable-speed compressor part-load operation (`P_min..P_max`).
3. **1R1C vs 2R2C Underfloor Heating Lag:** High-inertia concrete screed stores substantial heat at slab temperature $T_{\text{slab}}$ separate from air temperature $T_{\text{air}}$, causing multi-hour phase lag. A 2R2C model ($C_{\text{air}}, C_{\text{slab}}, R_{\text{slab-air}}, R_{\text{air-out}}$) is still tiny (2×2 matrix exponential) and vastly more accurate for underfloor pre-heating MPC.

---

## 3. Battery Model & Advisory Defects (`EHX-AUD-003`, `EHX-AUD-021`)

### Verified Defects in `ehx_core/advisory.py:251-271`
1. **Direction-Change Deadlock:** Line 268 returns `STANDBY (battery_direction_change)` whenever `signed_target * battery_kw < 0 and abs(battery_kw) > 0.001` (1 W).
   - Verified: `grid=+7.5 kW, bat=-3.0 kW, soc=60%` → **`standby / battery_direction_change`**.
   - Verified: `grid=+4.0 kW, bat=-0.005 kW` (5 W noise!) → **`standby / battery_direction_change`**.
2. **Missing Charge Efficiency $\eta_{\text{chg}}$:** Line 253 computes `available_energy = capacity * (max_soc - soc) / 100` (unity $\eta_{\text{chg}}$), inconsistent with `ehx_core/electrical.py`:
   - At `soc=99%, cap=16 kWh, η=0.92, Δt=0.25 h`: `evaluate_battery` proposes `0.64 kW` (storing `15.9872 kWh` after loss) vs `electrical.advance_battery` `0.695652 kW` AC (reaching `16.0000 kWh`).
3. **No Degradation Economics in HA:** `evaluate_battery` ignores cycle wear cost ($c_{\text{deg}}$, typically `0.15–0.35 PLN/kWh`), temperature derating, and price spread break-even ($p_{\text{imp}} \cdot \eta_{\text{rt}} - p_{\text{exp}} > c_{\text{deg}}$).

---

## 4. Forecasting Engine Assessment (`EHX-AUD-004`, `EHX-AUD-007`)

### Benchmark Results (`tools.benchmark_forecast`, 7 origins, 1,344 predictions)
| Model | MAE (kW) | WAPE (%) | P10–P90 Coverage | Assessment |
|---|---:|---:|---:|---|
| Persistence | `0.1780` | `23.42%` | N/A | Naive baseline |
| Seasonal (`SEASONAL`) | `0.0876` | `11.52%` | **`0.0%`** | Uncalibrated empirical quantiles miss drifting series |
| Seasonal EWMA (`SEASONAL_EWMA`) | `0.0272` | `3.58%` | `72.10%` | Good on load drift, **physically broken on PV night hours** |

### Reproduced Nighttime PV Bias Bug (`forecast_baseline.py:211-225, 274-277`)
On a 10-day bell-curve PV trace (`0.00 kW` from 20:00–04:00 UTC) followed by a sunny day-10 afternoon (`+2.5 kW` residual):
- `SEASONAL` forecast for `22:00–03:00 UTC`: `["0.00", "0.00", "0.00", "0.00", "0.00", "0.00"] kW`.
- **`SEASONAL_EWMA` forecast for `22:00–03:00 UTC`: `["2.0551", "2.0551", "2.0551", "2.0551", "2.0551", "2.0551"] kW`.**
- Root cause: single scalar additive residual applied uniformly without daylight mask; also computed against `daily` median even when `issue_forecast` uses `weekly_profile`.

### Reproduced `ehx_core/learning.py` PV Challenge Defect
On a noiseless 10-day PV bell curve (`0.00 kW` at midnight):
| Model | MAE (kW) | RMSE (kW) | Bias (kW) | Midnight `preview_kw` |
|---|---:|---:|---:|---:|
| `profile` | `0.0000` | `0.0000` | `0.0000` | `0.0000` |
| `persistence` | `1.0000` | `1.6443` | `-1.0000` | `0.0000` |
| `ewma` | `1.0268` | `1.4713` | `-0.6790` | **`0.3210`** |
| `linear` (OLS) | `1.1427` | `1.3053` | `0.0154` | **`1.0127`** |

**Rollback refusal:** `promote(..., rollback=True)` raises `ValueError: the candidate must beat the current model on the same validation window` in **both** `auto` mode and immediate post-promotion `challenger` mode.

---

## 5. Optimization Methods Comparison

| Approach | Used in EHX? | Strengths | Weaknesses | Verdict |
|---|---|---|---|---|
| **Rule-based** | Yes (`advisory.py`) | Instant, deterministic, zero deps | Deadlock bug, no look-ahead, ignores prices/wear | Keep only as safe fallback when Tier B is offline |
| **LP** | Yes (`solve_s1(LP)`) | Fast (~`980 ms` 192 steps i9), convex global bound | Can permit simultaneous charge + discharge under negative prices | Good diagnostic lower bound |
| **MILP (HiGHS)** | Yes (`solve_s1`, `solve_s2`) | Global optimality, exact binary mutual exclusion & dwell, handles prices/peaks | S2 dwell formulation stalls at `5.39%` gap @ `11.03 s` (i9) | **Best fit for Tier B S1/S2/S3** once reformulated |
| **MPC (Rolling Horizon)** | Offline only (`backtest.py`) | Handles forecast error via feedback (`0.27 PLN` vs `0.51` self-cons vs `0.67` idle) | Needs reliable Tier A ↔ Tier B loop | **Recommended live architecture** (24h horizon, 15m/30m) |
| **Heuristic / DFS** | Yes (`load_schedule.py`) | Stdlib-only, runs inside Tier A | Hits `_MAX_NODES=30,000` (`optimal=False`) at **3 loads** | Replace with branch-and-bound or Tier B MILP |
| **Hybrid (MPC + local rules)** | Not wired yet | Safe offline fallback + optimal online dispatch | Requires clean handoff & lease validity | **Target architecture for EffiHavex AI** |

---

## 6. Market & Tariff Math Verification (`EHX-AUD-010`)

- **Verified Strong:** `tariffs.py` settles in exact `Decimal`, handles `PLN/MWh` ↔ `PLN/kWh`, negative prices, `HALF_UP` vs `HALF_EVEN`, and `tariff_calendar.py` correctly resolves 23h spring-gap and 25h autumn-fold days in `Europe/Warsaw` and half-hour DST jumps (`Australia/Lord_Howe`).
- **Missing Polish Net-Billing Formulas (Dz.U. 2024 poz. 1847):**
  - Export credit: $D_{\text{add}} = 1.23 \sum_t E_{\text{exp},t} \cdot \max(0, \text{RCE}_t)$ *(negative RCE floored to 0 for residential prosumers)*.
  - Deposit offset applies **only** to active energy commodity cost $C_{\text{energy}}$, **never** to distribution, capacity fee (*opłata mocowa*), fixed fees, or subscription charges.
  - Unused deposit expires after 12 months FIFO; refundable cap is **20%** (`RCEm`) or **30%** (`RCE`) of the corresponding month's exported energy value.

---

## 7. Shadow Mode & What-If Mathematical Defects (`EHX-AUD-006`, `EHX-AUD-008`)

### Shadow Mode Exact-Equality Proof (`shadow_metrics.py:96`)
- Proposed: `2.0 kW × 1 h = 2.000 kWh`.
- Observed `2.000 kWh` → `status="evaluated"`, `benefit="1.6" PLN`.
- Observed `1.998 kWh` (0.1% meter deviation) → **`status="unequal_energy"`, `benefit=None`**.

### What-If Verified Math Proofs (`ehx_core/what_if.py`)
1. **Zero Grid Arbitrage:** G12 tariff (`0.40 PLN` 22:00–06:00, `1.20 PLN` 06:00–22:00), `0 PV`, `1 kW` flat load, `16 kWh / 8 kW` battery → `baseline = 22.4 PLN`, `scenario = 22.4 PLN`, **`savings = 0 PLN`** (battery only charges from surplus PV).
2. **One-Way-Squared Efficiency:** `efficiency_pct = 90`, `10 kWh` PV surplus h=0 → `10 kWh` load h=1 → `scenario_import = 1.90 kWh`, `loss = 1.90 kWh` (**81% round-trip**). Clearly labeled "One-way efficiency" in UI, but homeowners commonly expect round-trip efficiency (~88–92%).
3. **Circular UTC Wrap-Around:** `10 kWh` load at `21:00 UTC` (`1.20 PLN/kWh`) with `shift_hours = +4` wraps **backwards** to `01:00 UTC` of the *same* day (`0.40 PLN/kWh`), yielding artificial **`8.0 PLN`** savings (`12 → 4 PLN`).

---

## 8. NILM Sampling-Frequency Feasibility Analysis (`EHX-AUD-011`)

| Meter Sampling Interval | Detectable Loads | Unreliable / Impossible |
|---|---|---|
| **15 min – 1 hour** (standard utility billing) | Macro daily/seasonal baseload shape only | Cannot disaggregate washers, kettles, ovens, fridges, or inverter heat pumps |
| **10 s – 60 s** (HA / DTSU666 / smart plug polling) | Repeated large step loads (`>= 0.5–1.5 kW`, e.g., immersion heater, EV, kettle, fixed-speed pump) | Overlapping appliances, variable-speed inverter HPs, short spikes, low-power electronics (<150 W) |
| **1 Hz+** (dedicated P1/CT meter) | Most on/off step edges & duty cycles | Harmonic/reactive signatures (still needs kHz waveform sampling) |

**Code defect:** `SignatureController` (`signatures.py:57-76`) calls `self.samples.clear()` on any single `unavailable`, `unknown`, non-finite, negative flicker, or equal timestamp — wiping all 1,800 RAM samples on routine transient noise.
