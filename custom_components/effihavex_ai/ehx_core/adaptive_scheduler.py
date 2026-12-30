"""Adaptive evaluation scheduler and input-aware recommendation deduplication.

Pure Python stdlib only. Replaces unnecessary fixed-frequency polling with
event-triggered debouncing, min/max evaluation intervals, per-domain dirty
tracking, and resource-pressure backoff.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256
import json
from typing import Any, Iterable

from .temporal import as_utc


def recommendation_fingerprint(
    *,
    rec_id: str,
    domain: str,
    inputs: dict[str, Any] | None = None,
    constraints: dict[str, Any] | None = None,
    costs: dict[str, Any] | None = None,
    priorities: dict[str, Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 fingerprint over recommendation inputs.

    A recommendation with the same ``rec_id`` is re-emitted whenever important
    inputs, constraints, costs, or priorities change — even inside the same
    hour — while identical repeats are suppressed.
    """
    payload = {
        "rec_id": str(rec_id),
        "domain": str(domain),
        "inputs": _canonicalize(inputs or {}),
        "constraints": _canonicalize(constraints or {}),
        "costs": _canonicalize(costs or {}),
        "priorities": _canonicalize(priorities or {}),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return sha256(raw.encode("utf-8")).hexdigest()[:24]


def _canonicalize(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _canonicalize(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple)):
        return [_canonicalize(v) for v in value]
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return None
        return round(value, 4)
    if isinstance(value, (str, int, bool)) or value is None:
        return value
    return str(value)


@dataclass(frozen=True, slots=True)
class SchedulerPolicy:
    """Timing and pressure bounds for adaptive domain evaluation."""

    debounce_s: float = 15.0
    min_interval_s: float = 60.0
    max_interval_s: float = 900.0
    pressure_multiplier: float = 2.5
    max_pressure_interval_s: float = 1800.0

    def __post_init__(self) -> None:
        if self.debounce_s < 0:
            raise ValueError("debounce_s must be non-negative")
        if self.min_interval_s <= 0:
            raise ValueError("min_interval_s must be positive")
        if self.max_interval_s < self.min_interval_s:
            raise ValueError("max_interval_s must be >= min_interval_s")
        if self.pressure_multiplier < 1.0:
            raise ValueError("pressure_multiplier must be >= 1.0")


@dataclass(frozen=True, slots=True)
class EvaluationDecision:
    """Result of asking whether domains should be evaluated right now."""

    should_run: bool
    reason: str
    domains: tuple[str, ...]
    next_delay_s: float


@dataclass(slots=True)
class _DomainState:
    last_evaluated_at: datetime | None = None
    dirty_since: datetime | None = None
    last_event_at: datetime | None = None
    dirty: bool = False


class AdaptiveEvaluationScheduler:
    """Track per-domain dirty state and decide when evaluation is warranted."""

    def __init__(
        self,
        domains: Iterable[str],
        policy: SchedulerPolicy | None = None,
    ) -> None:
        self._policy = policy or SchedulerPolicy()
        self._domains: dict[str, _DomainState] = {str(d): _DomainState() for d in domains}
        self._last_fingerprints: dict[str, str] = {}
        self._closed = False
        self._evaluations_count = 0
        self._suppressed_count = 0

    @property
    def policy(self) -> SchedulerPolicy:
        return self._policy

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        self._closed = True
        for st in self._domains.values():
            st.dirty = False
            st.dirty_since = None

    def mark_dirty(self, domains: Iterable[str], *, now: datetime) -> None:
        if self._closed:
            return
        ref = as_utc(now)
        for domain in domains:
            key = str(domain)
            st = self._domains.setdefault(key, _DomainState())
            if not st.dirty:
                st.dirty = True
                st.dirty_since = ref
            st.last_event_at = ref

    def evaluate_due(
        self,
        *,
        now: datetime,
        pressure_active: bool = False,
        force: bool = False,
    ) -> EvaluationDecision:
        if self._closed:
            return EvaluationDecision(False, "scheduler_closed", (), 0.0)
        ref = as_utc(now)
        pol = self._policy
        min_gap = pol.min_interval_s * (pol.pressure_multiplier if pressure_active else 1.0)
        max_gap = min(
            pol.max_pressure_interval_s,
            pol.max_interval_s * (pol.pressure_multiplier if pressure_active else 1.0),
        )

        due_event: list[str] = []
        due_periodic: list[str] = []
        next_delay = max_gap

        for name, st in sorted(self._domains.items()):
            elapsed = (
                (ref - st.last_evaluated_at).total_seconds()
                if st.last_evaluated_at is not None
                else max_gap + 1.0
            )
            if force:
                due_event.append(name)
                continue
            if st.dirty:
                quiet_for = (ref - st.last_event_at).total_seconds() if st.last_event_at else pol.debounce_s
                if elapsed >= min_gap and quiet_for >= pol.debounce_s:
                    due_event.append(name)
                else:
                    wait_min = max(0.0, min_gap - elapsed)
                    wait_deb = max(0.0, pol.debounce_s - quiet_for)
                    next_delay = min(next_delay, max(wait_min, wait_deb))
            elif elapsed >= max_gap:
                due_periodic.append(name)
            else:
                next_delay = min(next_delay, max(0.0, max_gap - elapsed))

        selected = tuple(dict.fromkeys(due_event + due_periodic))
        if not selected:
            return EvaluationDecision(False, "not_due", (), round(max(1.0, next_delay), 2))
        if force:
            reason = "forced"
        elif due_event and due_periodic:
            reason = "event_and_periodic_fallback"
        elif due_event:
            reason = "event_triggered"
        else:
            reason = "periodic_fallback"
        return EvaluationDecision(True, reason, selected, round(min(max_gap, max(pol.min_interval_s, next_delay)), 2))

    def mark_evaluated(self, domains: Iterable[str], *, now: datetime) -> None:
        ref = as_utc(now)
        for domain in domains:
            st = self._domains.setdefault(str(domain), _DomainState())
            st.last_evaluated_at = ref
            st.dirty = False
            st.dirty_since = None
        self._evaluations_count += 1

    def should_emit(self, rec_id: str, fingerprint: str) -> bool:
        """Return True when a recommendation is new or its inputs/costs/constraints changed."""
        key = str(rec_id)
        if self._last_fingerprints.get(key) == fingerprint:
            self._suppressed_count += 1
            return False
        self._last_fingerprints[key] = fingerprint
        return True

    def stats(self) -> dict[str, Any]:
        return {
            "closed": self._closed,
            "domains": len(self._domains),
            "dirty_domains": [k for k, v in sorted(self._domains.items()) if v.dirty],
            "evaluations_count": self._evaluations_count,
            "suppressed_duplicates": self._suppressed_count,
            "tracked_recommendations": len(self._last_fingerprints),
            "policy": {
                "debounce_s": self._policy.debounce_s,
                "min_interval_s": self._policy.min_interval_s,
                "max_interval_s": self._policy.max_interval_s,
                "pressure_multiplier": self._policy.pressure_multiplier,
            },
        }
