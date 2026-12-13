# ADR-003 Development worker transport

Status: implemented for private development use.

Tier A and Tier B negotiate versioned JSON over bounded HTTP connections.
All requests require a dedicated secret. The worker binds IPv4 loopback by
default. A non-loopback listener requires explicit TLS certificate and key
configuration. Tier A checks endpoint type and TLS trust, and rejects
expired, uncorrelated, obsolete or superseded results.

The worker exposes series statistics and bounded baseline forecasting
through the transport. Forecast jobs validate a finite UTC grid, the
declared model and both input and configuration revisions. The Tier A
client establishes local receipt time after decoding. Thermal modelling
and optimization remain offline entry points. Use a reviewed production
server before qualifying network operation.
