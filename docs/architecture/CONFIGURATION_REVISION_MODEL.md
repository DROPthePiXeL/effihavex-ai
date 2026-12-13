# Advisory configuration revisions

`AdvisorySettings` defines version 2 of the settings schema. Home Assistant
stores accepted values in the EffiHavex entry options. An old entry starts in
its existing mode with advisory disabled until an administrator selects the
sources and enables a strategy. Advisory polls every 30 seconds in the
Advisory mode. It calls no physical Home Assistant service.

Version 2 adds an alternative mapping for separate import and export
power sensors. Previously stored version 1 settings select the signed
mapping implicitly, including its configured polarity. Applying a change
stores schema version 2. Sensor distinctness is evaluated across the active
mapping and battery roles. Recorder coverage runs on request for the
saved mapping and its revision. One query may be in flight per entry.
Completed checks and query failures are cached locally for five minutes.
Changes invalidate the cache and prevent an older result from being published.

The admin-only preview command validates types, bounds, distinct required
sensors and engineering units. It returns changed values, current data
readiness and an opaque token tied to the administrator, advisory settings
hash and mode generation. A preview is held in memory for up to five minutes.
There are at most 16 live previews per entry and one active preview per
administrator. Apply checks the token and revalidates the sources. A mode
change, subsequent saved settings, a supervisory stop or an entry reload
invalidates earlier previews. Runtime validity is reassessed whenever an
advisory suggestion is made or displayed.

The panel shows SQLite events for accepted configuration revisions,
evaluations, supervisory stop and user-reported outcomes. Admin identity is
present when available. Sensor IDs and raw measurement histories stay out of
advisory event rows. The live view displays source evidence retained with its
current decision in memory. The database holds the latest event metadata
after a reload. Audit entries older than 90 days become eligible for hourly
pruning, with proposal linkage preserved where needed. Existing monitor
readings and forecast tables survive the additive schema migration.

HA entry persistence and the SQLite audit are separate. A failed audit write
shows a storage fault and prevents publishing an unaudited recommendation.
Full previous-value history, transactional configuration rollback, scheduled
apply and automatic update recovery require further implementation. A
supervisory stop persists in the entry options, latches the virtual gateway
and clears displayed recommendations. Resuming advisory creates no device
authorization.
