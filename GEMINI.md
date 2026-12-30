# Gemini Instructions — EffiHavex AI

Canonical rules live in [AGENTS.md](AGENTS.md). Do not duplicate or override them here.

## Read Order at Session Start
1. [AGENTS.md](AGENTS.md) — architecture, safety, verification, and scope rules.
2. [AI_HANDOFF.md](AI_HANDOFF.md) — current stage, completed units, blockers, next task.
3. [docs/CONTEXT.md](docs/CONTEXT.md) and [docs/AUDIT_REMEDIATION_STATUS.json](docs/AUDIT_REMEDIATION_STATUS.json).
4. Only the source files and tests directly required for the active task.

## Non-Negotiable Reminders
- Keep `custom_components/effihavex_ai/ehx_core/*.py` Python stdlib-only (no HA/worker/network/accelerator imports).
- Keep `physical_control_supported = false`; never add live device actuation calls.
- Only `worker_client.py` may import network modules; frontend `panel/*.js` must stay zero-build native ESM with no direct network transports.
- Preserve uncommitted changes; do not overwrite verified `dist/0.11.0*` archives or modify `audit/*`.
- Never claim unavailable environments (Linux HA, Docker, OpenSSL mTLS, Intel N100, physical hardware) passed.
- On Windows, set `TEMP`/`TMP` to a writable scratch directory before running `pytest` or `tools/fast_gate.py`.
