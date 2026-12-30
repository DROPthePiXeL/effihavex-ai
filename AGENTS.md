# AGENTS.md — EffiHavex AI Engineering Rules

Permanent rules for Codex and all coding agents working in this repository.

## 1. Context & Token Efficiency
- Always read `CONTEXT.md` and `MODULE_STATUS.json` first.
- Load only the specific `docs/*.md` or JSON files relevant to your active work package (`P00`–`P10`).
- Inspect existing code before creating replacements; preserve valid E-series functionality and reuse shared components.
- Do not repeatedly load or inspect mockup images.
- Update `MODULE_STATUS.json` and `REQUIREMENTS_TRACEABILITY.json` after each completed package with actual test evidence.

## 2. Global Engineering Invariants
- **No hardcoded reference home:** Never hardcode PV, battery, heat pump, EV, gas boiler, inverter model, or Polish tariff/settlement defaults.
- **No silent demo fallback:** Live mode must never silently display fabricated/demonstration sensor readings.
- **Epistemic separation:** Always keep `provenance` (`measured`, `configured`, `calculated`, `inferred`, `estimated`, `predicted`), `state` (`fresh`, `stale`, `unavailable`, `invalid`), `capability` (`read`, `write`, `supported_commands`, `hardware_qualified`), and `autonomy` (`L0`–`L4`) separate.
- **Physics & accounting:** Enforce resource conservation across electrical, thermal, hydraulic, fuel, and water flows; treat batteries/buffers as storage, never primary sources; never double-count savings; separate electrical input from thermal output (`Q = m_dot * c_p * dT`).
- **Safety & autonomy:** Every actuator command (manual, automation, AI) must pass through the centralized **Safety & Control Gateway**. Newly discovered devices default to `L0`. Simulation, backtesting, and shadow modes must never dispatch live commands.
- **No false claims:** Never claim DB encryption, hardware watchdogs, leak-free gas safety, or hardware qualification unless actually implemented and verified.
