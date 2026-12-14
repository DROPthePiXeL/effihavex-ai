# Owner issues

| Priority | Observed issue | Status and evidence |
|---|---|---|
| P1 | Sidebar missing after the initial installation | Resolved in the late-frontend 0.4.1 increment. The owner confirmed the panel opens. [Tests](TEST_REPORT.md) |
| P1 | New cards initially absent after replacing files and restarting HA | Owner confirmed the cards are visible on 2026-12-14. Versions 0.8.0 and 0.8.1 have identical panel assets. A stale custom element in an open tab was reproduced independently and addressed in 0.8.2. The exact cause on the owner's instance is unverified. [Tests](TEST_REPORT.md) |
| P2 | Enter prices manually and read prices from a HA entity | Implemented in 0.6.0 with independent import and export settings. [Tariff profiles](user_manual/TARIFF_PROFILES.md) |

No unresolved owner-reported P0 or P1 issue is recorded.
