"""Safe Control Gateway (WP13 Batch H — SIMULATION ONLY).

Pure Python stdlib only. Implements architectural readiness for future safe
control (permissions, ranges, rate limits, dwell times, manual override,
software emergency stop, conflict detection, simulated ACK, post-state check,
and bounded audit). Physical actuation remains permanently LOCKED
(``physical_execution_allowed = False``). Zero Home Assistant service calls.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from math import isfinite
from time import monotonic
from typing import Any

from .canonical_model import AutonomyLevel, ExecutionContext, NON_LIVE_CONTEXTS
from .resource_governor import WatchdogStatus
from .temporal import as_utc


class ControlCapability(StrEnum):
    READ_ONLY = "read_only"
    DRY_RUN_SIMULATION = "dry_run_simulation"
    APPROVAL_REQUIRED = "approval_required"


@dataclass(frozen=True, slots=True)
class DevicePermissionPolicy:
    device_id: str
    capability: ControlCapability = ControlCapability.READ_ONLY
    allowed_actions: tuple[str, ...] = ()
    min_value: float | None = None
    max_value: float | None = None
    max_step_delta: float | None = None
    min_dwell_s: float = 180.0
    max_data_age_s: float = 300.0
    manual_override_active: bool = False
    autonomy_level: AutonomyLevel = AutonomyLevel.L0
    hardware_qualified: bool = False
    excluded_by_user: bool = False
    manufacturer_limits: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class SimulatedActuator:
    """In-memory virtual device used exclusively inside the SafeControlGateway."""

    device_id: str
    current_value: float = 0.0
    last_changed_at: datetime | None = None
    mode: str = "idle"
    available: bool = True


class SafeControlGateway:
    """Fail-closed dry-run control gateway with permanent physical lock."""

    def __init__(self, *, max_audit: int = 128) -> None:
        self._policies: dict[str, DevicePermissionPolicy] = {}
        self._actuators: dict[str, SimulatedActuator] = {}
        self._audit: deque[dict[str, Any]] = deque(maxlen=max(16, max_audit))
        self._emergency_stop: bool = False
        self._started = monotonic()
        self._physical_dispatches = 0
        self._blocked_dispatches = 0

    @property
    def physical_control_supported(self) -> bool:
        """A build invariant, never a setting supplied by a policy or worker."""
        return False

    def observer_status(self) -> dict[str, Any]:
        """Entry lifetime counters, independent of bounded audit history.

        These count gateway decisions only, never actions by other HA integrations.
        There is no physical transport in this build.
        """
        return {
            "physical_control_supported": self.physical_control_supported,
            "hardware_qualified": False,
            "effective_autonomy": AutonomyLevel.L0.value,
            "scope": "safe_control_gateway",
            "observation_seconds": round(monotonic() - self._started, 3),
            "physical_dispatches": self._physical_dispatches,
            "blocked_dispatches": self._blocked_dispatches,
        }

    @property
    def emergency_stop_active(self) -> bool:
        return self._emergency_stop

    def trigger_emergency_stop(self, *, reason: str, now: datetime) -> None:
        self._emergency_stop = True
        self._audit.appendleft({
            "at": as_utc(now).isoformat(),
            "event": "emergency_stop_engaged",
            "reason": str(reason)[:120],
            "physical_execution_allowed": False,
        })

    def reset_emergency_stop(self, *, actor_id: str, now: datetime) -> None:
        self._emergency_stop = False
        self._audit.appendleft({
            "at": as_utc(now).isoformat(),
            "event": "emergency_stop_reset",
            "actor_id": str(actor_id)[:64],
            "physical_execution_allowed": False,
        })

    def register_policy(self, policy: DevicePermissionPolicy) -> None:
        # A simulation may have virtual actions. A saved approval or qualification
        # can never enable a device. Leave the caller's original policy intact.
        self._policies[policy.device_id] = replace(
            policy, autonomy_level=AutonomyLevel.L0, hardware_qualified=False,
        )
        self._actuators.setdefault(policy.device_id, SimulatedActuator(device_id=policy.device_id))

    def set_manual_override(self, device_id: str, active: bool) -> None:
        pol = self._policies.get(device_id)
        if pol is None:
            return
        self._policies[device_id] = DevicePermissionPolicy(
            device_id=pol.device_id,
            capability=pol.capability,
            allowed_actions=pol.allowed_actions,
            min_value=pol.min_value,
            max_value=pol.max_value,
            max_step_delta=pol.max_step_delta,
            min_dwell_s=pol.min_dwell_s,
            max_data_age_s=pol.max_data_age_s,
            manual_override_active=bool(active),
            autonomy_level=pol.autonomy_level,
            hardware_qualified=pol.hardware_qualified,
            excluded_by_user=pol.excluded_by_user,
            manufacturer_limits=dict(pol.manufacturer_limits),
        )

    def evaluate_live_dispatch(
        self,
        *,
        device_id: str,
        action: str,
        target_value: float | None,
        context: ExecutionContext = ExecutionContext.LIVE,
        now: datetime,
        data_age_s: float = 0.0,
        approval_granted: bool = False,
    ) -> dict[str, Any]:
        """Single choke point enforcing hard write-lock in non-live contexts and HW lock."""
        reasons: list[str] = []
        ctx = ExecutionContext(context)
        if ctx in NON_LIVE_CONTEXTS:
            reasons.append("write_lock_non_live_context")
        if self._emergency_stop:
            reasons.append("emergency_stop_active")
        pol = self._policies.get(device_id)
        if pol is None:
            reasons.append("device_policy_missing")
        else:
            if pol.excluded_by_user:
                reasons.append("user_excluded_device")
            if pol.manual_override_active:
                reasons.append("manual_override_active")
            if not isfinite(data_age_s) or not 0 <= data_age_s <= pol.max_data_age_s:
                reasons.append("stale_telemetry")
        reasons.extend(("autonomy_l0_monitor_only", "hardware_not_qualified", "physical_control_locked"))
        entry = {
            "at": as_utc(now).isoformat(),
            "device_id": device_id,
            "action": action,
            "target_value": target_value,
            "context": ctx.value,
            "accepted": False,
            "physical_execution_allowed": False,
            "rejection_reasons": list(dict.fromkeys(reasons)),
        }
        if entry["physical_execution_allowed"]:
            self._physical_dispatches += 1
        else:
            self._blocked_dispatches += 1
        self._audit.appendleft(entry)
        return entry

    def execute_simulated(
        self,
        *,
        device_id: str,
        action: str,
        target_value: float | None,
        data_age_s: float = 0.0,
        now: datetime,
        conflicting_active_domains: tuple[str, ...] = (),
        approval_granted: bool = False,
    ) -> dict[str, Any]:
        """Validate and execute a virtual command inside simulation only."""
        ref = as_utc(now)
        pol = self._policies.get(device_id)
        act = self._actuators.get(device_id)
        reasons: list[str] = []

        if self._emergency_stop:
            reasons.append("emergency_stop_active")
        if pol is None or act is None:
            reasons.append("device_policy_missing")
        else:
            if not act.available:
                reasons.append("device_unavailable")
            if pol.capability is ControlCapability.READ_ONLY:
                reasons.append("read_only_policy")
            if pol.capability is ControlCapability.APPROVAL_REQUIRED and not approval_granted:
                reasons.append("approval_required")
            if pol.manual_override_active:
                reasons.append("manual_override_active")
            if action not in pol.allowed_actions:
                reasons.append("action_not_permitted")
            if not isfinite(data_age_s) or not 0 <= data_age_s <= pol.max_data_age_s:
                reasons.append("stale_telemetry")
            if conflicting_active_domains:
                reasons.append("conflicting_domain_active")
            if target_value is not None:
                if not isfinite(target_value):
                    reasons.append("non_finite_target")
                else:
                    if pol.min_value is not None and target_value < pol.min_value:
                        reasons.append("below_min_limit")
                    if pol.max_value is not None and target_value > pol.max_value:
                        reasons.append("above_max_limit")
                    if pol.max_step_delta is not None and abs(target_value - act.current_value) > pol.max_step_delta:
                        reasons.append("rate_limit_exceeded")
            if act.last_changed_at is not None:
                if (ref - act.last_changed_at).total_seconds() < pol.min_dwell_s:
                    reasons.append("dwell_time_not_elapsed")

        if reasons:
            entry = {
                "at": ref.isoformat(),
                "device_id": device_id,
                "action": action,
                "target_value": target_value,
                "accepted_for_simulation": False,
                "physical_execution_allowed": False,
                "simulated_ack": False,
                "rejection_reasons": reasons,
            }
            self._audit.appendleft(entry)
            return entry

        assert act is not None
        prev_val = act.current_value
        if target_value is not None:
            act.current_value = float(target_value)
        act.mode = action
        act.last_changed_at = ref
        post_state_ok = (target_value is None) or (abs(act.current_value - float(target_value)) < 1e-6)
        entry = {
            "at": ref.isoformat(),
            "device_id": device_id,
            "action": action,
            "previous_value": prev_val,
            "target_value": target_value,
            "post_state_value": act.current_value,
            "post_state_verified": post_state_ok,
            "accepted_for_simulation": True,
            "physical_execution_allowed": False,
            "simulated_ack": True,
            "rejection_reasons": [],
        }
        self._audit.appendleft(entry)
        return entry

    def audit_log(self) -> list[dict[str, Any]]:
        return list(self._audit)

    def status(self) -> dict[str, Any]:
        return {
            **self.observer_status(),
            "physical_execution_allowed": False,
            "emergency_stop_active": self._emergency_stop,
            "policies": {
                did: {
                    "capability": p.capability.value,
                    "autonomy_level": p.autonomy_level.value,
                    "hardware_qualified": p.hardware_qualified,
                    "allowed_actions": list(p.allowed_actions),
                    "min_value": p.min_value,
                    "max_value": p.max_value,
                    "max_step_delta": p.max_step_delta,
                    "min_dwell_s": p.min_dwell_s,
                    "manual_override_active": p.manual_override_active,
                }
                for did, p in self._policies.items()
            },
            "actuators": {
                did: {"current_value": a.current_value, "mode": a.mode, "available": a.available}
                for did, a in self._actuators.items()
            },
            "audit_count": len(self._audit),
            "audit": list(self._audit)[:20],
            "watchdog": WatchdogStatus(
                software_watchdog_ok=True,
                hardware_watchdog_verified=False,
            ).to_dict(),
        }
