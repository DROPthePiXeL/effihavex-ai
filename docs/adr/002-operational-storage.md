# ADR-002 Operational storage

Status: implemented for development.

Tier A owns its SQLite file and handles SQL operations outside the Home
Assistant event loop. Short lived operations use bounded lock waits and
atomic transactions. Schema versions protect against incompatible writes.
Measurements preserve original and normalized evidence. Normalized records
have immutable content per observation ID. Re-evaluating old quality
should produce a distinct derived record or an ephemeral result.

Forecast replay reads by issue time and local availability. Version 1
vintages lack a verified local availability timestamp and remain stored
after migration. Replay excludes them until the caller supplies verified
availability for the same record.

Default row retention is seven days for measurements, 365 days for
forecasts and 90 days for command decisions. Acquire only opted-in sensor
states, periodically prune owned data, and track failures. File size quotas,
compaction, backup and recovery qualification remain open.
