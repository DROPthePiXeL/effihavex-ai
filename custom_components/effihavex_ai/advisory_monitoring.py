"""Summarize bounded live observations independently of advisory decisions."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal, TypedDict

from .advisory_settings import AdvisorySettings
from .ehx_core import Measurement, Polarity, QualityFlag, Unit
from .ehx_core.engineering import DirectedMagnitudes, split_signed_flow
from .ehx_core.meter_intelligence import compute_data_quality_score
from .ehx_core.readiness import (
    GridPower, ReadinessCode, ReadinessReport, SignalRole, SplitGridPower,
    assess_advisory_readiness, assess_split_grid_power,
)

_MAX_DISPLAY_MAGNITUDE = 1_000_000_000
_UNAVAILABLE_FLAGS = {QualityFlag.UNKNOWN, QualityFlag.UNAVAILABLE}

AdvisoryInputs = tuple[GridPower, Measurement | None, Measurement | None]
_RoleStatus = Literal["ready", "missing", "stale", "invalid", "unavailable", "not_configured"]


class _RoleReading(TypedDict):
    status: _RoleStatus
    value: float | None
    unit: Unit
    observed_at: str | None
    valid_until: str | None


class _GridReading(TypedDict):
    import_kw: float
    export_kw: float
    net_kw: float
    observed_at: str
    valid_until: str


class _Issue(TypedDict):
    code: str
    signal: SignalRole | None


class _DataQualitySummary(TypedDict):
    score: int
    reasons: list[str]


class MonitoringSnapshot(TypedDict):
    schema_version: Literal[1]
    status: Literal["ready", "partial", "unavailable"]
    grid_source_type: str
    roles: dict[SignalRole, _RoleReading]
    grid: _GridReading | None
    issues: list[_Issue]
    data_quality: _DataQualitySummary


def measured_grid_power(
    policy: AdvisorySettings, grid: GridPower, now: datetime,
) -> tuple[DirectedMagnitudes, datetime] | None:
    """Return coherent directed magnitudes and their oldest observation time."""
    revision = policy.revision
    freshness = timedelta(seconds=policy.max_age_seconds)
    if isinstance(grid, SplitGridPower):
        balance = assess_split_grid_power(grid, configuration_revision=revision, now=now, max_age=freshness)
        if balance.observed_at is None:
            return None
        assert grid.import_power is not None and grid.import_power.quantity is not None
        assert grid.export_power is not None and grid.export_power.quantity is not None
        return DirectedMagnitudes(grid.import_power.quantity, grid.export_power.quantity), balance.observed_at

    readiness = assess_advisory_readiness(
        grid, strategy="flexible_load", configuration_revision=revision, now=now, max_age=freshness,
    )
    if not readiness.ready:
        return None
    assert grid is not None and grid.quantity is not None and grid.observed_at is not None
    polarity = Polarity.POSITIVE_INBOUND if policy.grid_positive_import else Polarity.POSITIVE_OUTBOUND
    return split_signed_flow(grid.quantity, polarity), grid.observed_at


def _number(value: Decimal) -> float | None:
    """Use the dashboard magnitude limit and preserve the distinction from a true zero."""
    if abs(value) > _MAX_DISPLAY_MAGNITUDE:
        return None
    result = float(value)
    if result == 0:
        return 0.0 if value == 0 else None
    return result


def _role_status(
    source: str, reading: Measurement | None, code: ReadinessCode | None, *, duplicate: bool,
) -> tuple[_RoleStatus, str | None]:
    if not source:
        return "not_configured", ReadinessCode.CONFIGURATION_REQUIRED
    if duplicate:
        return "invalid", "duplicate_source"
    if reading is None:
        return "missing", ReadinessCode.MISSING_MEASUREMENT
    if code is ReadinessCode.STALE_MEASUREMENT:
        return "stale", code
    if code is not None:
        if code is ReadinessCode.INVALID_MEASUREMENT and reading.quality.flags & _UNAVAILABLE_FLAGS:
            return "unavailable", code
        return "invalid", code
    return "ready", None


def monitoring_snapshot(
    policy: AdvisorySettings, inputs: AdvisoryInputs, now: datetime, readiness: ReadinessReport,
) -> MonitoringSnapshot:
    """Serialize active mapped roles and keep direction totals unavailable when incoherent."""
    grid, battery, soc = inputs
    sources: dict[SignalRole, tuple[str, Measurement | None, Unit, bool]]
    if isinstance(grid, SplitGridPower):
        sources = {
            SignalRole.GRID_IMPORT: (policy.grid_import_entity_id, grid.import_power, Unit.KW, False),
            SignalRole.GRID_EXPORT: (policy.grid_export_entity_id, grid.export_power, Unit.KW, False),
        }
    else:
        sources = {SignalRole.GRID_POWER: (policy.grid_entity_id, grid, Unit.KW, not policy.grid_positive_import)}
    grid_roles = tuple(sources)
    if policy.strategy == "battery":
        sources[SignalRole.BATTERY_POWER] = (policy.battery_power_entity_id, battery, Unit.KW,
                                             not policy.battery_positive_discharge)
        sources[SignalRole.SOC] = (policy.battery_soc_entity_id, soc, Unit.PERCENT, False)

    occurrences = Counter(source for source, _, _, _ in sources.values() if source)
    role_codes = {issue.signal: issue.code for issue in readiness.issues if issue.signal is not None}
    freshness = timedelta(seconds=policy.max_age_seconds)
    roles: dict[SignalRole, _RoleReading] = {}
    issues: list[_Issue] = []
    for role, (source, reading, unit, reverse) in sources.items():
        status, code = _role_status(source, reading, role_codes.get(role), duplicate=occurrences[source] > 1)
        observed_at = reading.observed_at if reading is not None else None
        value = None
        if status == "ready":
            assert reading is not None and reading.quantity is not None and observed_at is not None
            value = _number(reading.quantity.value)
            if value is None:
                status, code = "invalid", ReadinessCode.INVALID_MEASUREMENT
            elif reverse and value != 0:
                value = -value
        roles[role] = {
            "status": status, "value": value, "unit": unit,
            "observed_at": observed_at.isoformat() if observed_at is not None else None,
            "valid_until": (observed_at + freshness).isoformat()
            if observed_at is not None and status in {"ready", "stale"} else None,
        }
        if code is not None:
            issues.append({"code": code, "signal": role})

    grid_reading = None
    if all(roles[role]["status"] == "ready" for role in grid_roles):
        grid_power = measured_grid_power(policy, grid, now)
        if grid_power is None:
            issues.append({"code": ReadinessCode.INCOHERENT_MEASUREMENTS, "signal": None})
        else:
            magnitudes, observed_at = grid_power
            net = _number(magnitudes.inbound.value - magnitudes.outbound.value)
            if net is None:
                issues.append({"code": ReadinessCode.INVALID_MEASUREMENT, "signal": None})
            else:
                grid_reading = {
                    "import_kw": float(magnitudes.inbound.value), "export_kw": float(magnitudes.outbound.value),
                    "net_kw": net, "observed_at": observed_at.isoformat(),
                    "valid_until": (observed_at + freshness).isoformat(),
                }

    ready = sum(role["status"] == "ready" for role in roles.values())
    total_roles = max(1, len(roles))
    configured_roles = sum(role["status"] != "not_configured" for role in roles.values())
    stale_count = sum(role["status"] == "stale" for role in roles.values())
    invalid_count = sum(role["status"] in {"invalid", "unavailable"} for role in roles.values())
    unit_mismatch = any(issue["code"] == "unit_mismatch" for issue in issues)
    coherence_ok = not any(issue["code"] in {ReadinessCode.INCOHERENT_MEASUREMENTS, "duplicate_source"} for issue in issues)
    dq = compute_data_quality_score(
        fresh_ratio=(total_roles - stale_count) / total_roles,
        completeness_ratio=configured_roles / total_roles,
        valid_ratio=(total_roles - invalid_count) / total_roles,
        coherence_ok=coherence_ok,
        unit_mismatch=unit_mismatch,
    )
    return {
        "schema_version": 1, "status": "ready" if grid_reading is not None and ready == len(roles)
        else "partial" if ready else "unavailable",
        "grid_source_type": policy.grid_source_type, "roles": roles, "grid": grid_reading, "issues": issues,
        "data_quality": {"score": dq.score, "reasons": list(dq.reasons)},
    }
