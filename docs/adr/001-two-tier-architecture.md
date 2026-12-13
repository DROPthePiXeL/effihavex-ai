# ADR-001 Two-tier architecture

Status: accepted provisionally by EHX-MDP-003, performance review pending.

Tier A is a Home Assistant custom component. It owns mode, configuration,
native entities, user-approved acquisition, operational SQLite storage, and
the only simulation execution gateway. It remains usable without Tier B.
Tier B is a private process with its own standard-library entry point,
authenticated local protocol and no Home Assistant API or physical device
adapter. Model and simulation packages run offline and do not call Tier A.

Use the native integration as the distribution boundary for Tier A. The
canonical shared code is under `custom_components/effihavex_ai/ehx_core`,
so the native archive carries everything needed to import it. Worker images
and archives copy the same domain library into a Python namespace and omit
Tier A. Static tests check the source import boundaries.

Use current Home Assistant OS as the principal deployment target and
Container as the alternate. Benchmark the two tiers independently on the
shared N100 before reconsidering process structure.
