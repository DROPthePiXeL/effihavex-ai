# Security and privacy

The default Home Assistant configuration is local. Monitor reads only
explicitly selected state sensors. SQLite storage belongs to this
integration, and diagnostics aggregates capture health without exporting
entity histories. Protect the development workspace and the Home Assistant
configuration directory where opted-in measurements reside.

The worker uses a dedicated token on each request. Use a distinct,
high-entropy token and verify TLS for explicitly enabled non-loopback
connections. Containers carry no production tokens, supervisor API grant
or physical interfaces. Keep credentials and certificates outside source
archives. The worker's protocol bounds requests, sessions, queued jobs and
history, and the Tier A client rejects invalid or stale responses.

Non-loopback local TLS accepts a single configured private IPv4 peer.
For explicitly enabled LAN work, Tier A verifies the server identity and
the worker verifies both the dedicated client CA and a pinned client
leaf certificate before accepting its scoped bearer token. Remote
dataset schemas reject unapproved fields and identifiers. An approved
feature can still reveal private patterns. Only send fields authorized
for the particular remote task.

Optional ONNX jobs accept locally approved model bytes bound to an
ordered input schema, run in a deadline-bound child and disable runtime
telemetry before model use. Accelerator packages stay outside Tier A.
[ORT telemetry API](https://onnxruntime.ai/docs/api/python/api_summary.html) · [OpenVINO telemetry](https://docs.openvino.ai/2025/about-openvino/additional-resources/telemetry.html)

Simulation is the only mode that can use the execution gateway. The
gateway accepts its built-in virtual load and validates every command
against current state. Authorization artifacts are data contracts and
physical access remains subject to qualification. See the [constraint
catalog](safety/CONSTRAINT_CATALOG.md).

The development server, dependency vulnerability review, backup security
and full privacy assessment remain pending. Record threats and confirmed
findings in [the review register](REVIEW_FINDINGS_REGISTER.md).
