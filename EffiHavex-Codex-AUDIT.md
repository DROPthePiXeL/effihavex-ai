# EffiHavex AI | Codex audit v2 · 30 Dec 2026

Audit the open project now. Return one Polish report. This file is self-contained. Skip previous handovers, image packs and the old priorities document.

Which user tasks and visual patterns were lost during the HAOS migration, which capabilities really work, and what should we restore first? Judge usability by a completed household task. The goal is a lightweight, configurable local home energy manager, useful across different installations. Identify which job each screen adds beyond HA.

## A. Independent findings

Read applicable repository instructions. Record branch, SHA, dirty scope, package and runtime versions. Check `feat/haos-addon-mvp` against the actual tree. Use `archive/alpha10-custom-component` or `v0.11.0-alpha.10-pre-addon` only for comparison via `git show`. Distinguish local edits, GitHub and the unverified installed build.

Keep Git and the project unchanged. No fixes, checkout, deployment, installs, credentials, HA access, service calls, cloud or device commands. Run only reviewed offline checks on disposable copies with synthetic data. Stay L0. Local application preferences can be editable without controlling HA.

Use targeted searches in `effihavex_ai/ui`, `run.py`, `app` and related tests. Follow only relevant core symbols, check the packaged import. Avoid full file dumps, whole-suite runs, duplicate vendor scans and repeated logs. Sample legacy routes by name. Record your three leading findings before checking B. If B was already visible, disclose it and reproduce independently.

Trace two journeys on desktop and phone using local fixtures if available. Otherwise mark interactions unverified.

1. New household → discover via Energy and labels → inspect candidates, units, boundary, duplicates and gaps → correct mapping → confirm tariff → save locally → restart. Test one import meter without PV, then PV with export. Check how water or gas would fit.
2. Returning user → understand tomorrow and monthly cost → select a period or flow → explain source, price, uncertainty and next useful check → inspect accuracy. Check stale, missing and demo states. Distinguish grid import from whole-house load. Check how a later comfort–economy preference stays separate from control permission.

## B. Compare with the owner's evidence

**Old application, 24–25 Dec.** Grouped navigation for monitoring, optimization, intelligence, laboratory and system. Screens showed a six-step setup, room and device graph, compatibility, directional kW flows, editable tariffs, strategy comparison and thermal analysis. The owner reported unfinished tabs and setup failures. Check whether each workflow ever worked.

**Design references, separate from working features.** `Przegląd@2x.png` and `Modele i zasoby@2x.png` showed Warm Sand & Indigo, status strip, compact cards, annotated flow beside explanations, shared timeline, model comparison and resource profiles. Assess light/dark, hierarchy, whitespace, mobile, Basic/Expert, measured/estimated/forecast/simulated distinctions. Preserve useful relationships. Avoid copying sample devices, adding empty tabs, reviving 3D or duplicating HA dashboards.

**Six screenshots, 30 Dec.** Overview, costs, accuracy, sources, autonomy and settings exist. Validate these concerns against the current code and `docs/pilot/ALPHA10_TO_ADDON_MIGRATION_MAP.md`.

- Did the migration unnecessarily postpone onboarding and local device mapping to L1+? Separate app configuration, L0 explanations, future advice and actual control. Navigate from a result to its inputs. Settings visibly edit language and redirect tariff changes to HA.
- Check static status boxes versus quantified directional flows, gaps in the card grid, technical jargon, diagnostic tables and misleading cheapest/most expensive hours at a flat price. Reconcile displayed PLN 1199.79 minus 1.68 export credit with 1198.11. Is credit counted once?
- Trace 990 hours → 247 blocks → 41 days, 18 fallback hours, daily WAPE 16.67%, bias −1.43%. These are screen readings. Verify timestamps, shared masks, issue-time cutoff, DST, readiness flags, duplicate protection and actual L0 denial before transport.
- Reproduce two isolated checks. Start 56 local days on 2026-01-01 in Europe/Warsaw, 1 kWh hourly, 14 days warm-up. Remove 02:00 from each evaluation day. Expect 966 hours, 210 complete aligned four-hour blocks and zero complete days. Test P10 ≤ P50 ≤ P90 with only 1 and 9 kWh at the target hour one and two days earlier, weight 0.625.

## C. Deliver once

Write `EffiHavex-AUDIT-<sha>.md` outside Git or return it inline. Aim for 900 Polish words maximum. Give the main cause, a compact before/current/keep-change-defer table and up to six ranked findings with path, line, evidence and acceptance test. Mark observed, inferred and unknown. Sketch a concrete first screen in words, showing exact metrics, labels and click targets. Give a minimum working setup flow and three small changes in order, preserving offline inference on N100 alongside Frigate. Separate evidence for observation, forecasts, billing and future advice. End with tests run, limits, missing N100 proof and Git status. No implementation.
