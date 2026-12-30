"""Bounded local event transport for one asyncio event loop."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from time import monotonic

from .contracts import SCHEMA_VERSION, required_text, validate_schema
from .temporal import as_utc


class EventType(StrEnum):
    MEASUREMENT_RECEIVED = "measurement.received"
    MEASUREMENT_INVALID = "measurement.invalid"
    DEVICE_DISCOVERED = "device.discovered"
    DEVICE_STATE_CHANGED = "device.state_changed"
    DEVICE_UNAVAILABLE = "device.unavailable"
    TOPOLOGY_CHANGED = "topology.changed"
    FORECAST_UPDATED = "forecast.updated"
    TARIFF_UPDATED = "tariff.updated"
    MODEL_TRAINED = "model.trained"
    MODEL_VALIDATED = "model.validated"
    MODEL_ACTIVATED = "model.activated"
    OPTIMIZATION_REQUESTED = "optimization.requested"
    OPTIMIZATION_COMPLETED = "optimization.completed"
    OPTIMIZATION_FAILED = "optimization.failed"
    DECISION_CREATED = "decision.created"
    DECISION_REJECTED = "decision.rejected"
    SAFETY_VIOLATION = "safety.violation"
    CONTROL_REQUESTED = "control.requested"
    CONTROL_EXECUTED = "control.executed"
    CONTROL_CONFIRMED = "control.confirmed"
    CONTROL_FAILED = "control.failed"
    RESOURCE_LIMIT_REACHED = "resource.limit_reached"
    SIMULATION_COMPLETED = "simulation.completed"
    BENCHMARK_COMPLETED = "benchmark.completed"


@dataclass(frozen=True, slots=True)
class Event:
    event_id: str
    kind: EventType
    occurred_at: datetime
    source: str
    subject_id: str
    correlation_id: str
    configuration_revision: str
    parent_event_id: str | None = None
    depth: int = 0
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        validate_schema(self.schema_version)
        for field in ("event_id", "correlation_id", "source", "subject_id", "configuration_revision"):
            required_text(getattr(self, field), field)
        if type(self.depth) is not int or self.depth < 0:
            raise ValueError("event depth must be a non-negative integer")
        if self.depth:
            required_text(self.parent_event_id, "parent_event_id")
        elif self.parent_event_id is not None:
            raise ValueError("root events cannot have a parent")
        object.__setattr__(self, "occurred_at", as_utc(self.occurred_at))
        object.__setattr__(self, "kind", EventType(self.kind))

    def child(
        self,
        event_id: str,
        kind: EventType,
        occurred_at: datetime,
        source: str,
        subject_id: str,
    ) -> Event:
        return Event(
            event_id=event_id,
            kind=kind,
            occurred_at=occurred_at,
            source=source,
            subject_id=subject_id,
            correlation_id=self.correlation_id,
            configuration_revision=self.configuration_revision,
            parent_event_id=self.event_id,
            depth=self.depth + 1,
        )


class PublishStatus(StrEnum):
    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    FULL = "full"
    RATE_LIMITED = "rate_limited"
    DEPTH_LIMIT = "depth_limit"


class EventBus:
    """FIFO single-consumer queue with explicit producer backpressure.

    Delivered event IDs remain deduplicated until the bounded history rotates.
    A pending event stays deduplicated even if its ID rotates out of history.
    """

    def __init__(
        self,
        *,
        capacity: int = 128,
        history_limit: int = 512,
        rate_per_second: int = 128,
        max_depth: int = 8,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        positive = (capacity, history_limit, rate_per_second)
        if any(type(limit) is not int or limit < 1 for limit in positive):
            raise ValueError("event queue, history, and rate limits must be positive integers")
        if type(max_depth) is not int or max_depth < 0:
            raise ValueError("maximum event depth must be a non-negative integer")
        self._queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=capacity)
        self._pending_ids: set[str] = set()
        self._recent_ids: dict[str, None] = {}
        self._history_limit = history_limit
        self._admission_times: deque[float] = deque()
        self._rate_limit = rate_per_second
        self._max_depth = max_depth
        self._clock = clock

    @property
    def depth(self) -> int:
        return self._queue.qsize()

    def publish(self, event: Event) -> PublishStatus:
        if event.depth > self._max_depth:
            return PublishStatus.DEPTH_LIMIT
        if event.event_id in self._recent_ids or event.event_id in self._pending_ids:
            return PublishStatus.DUPLICATE
        if self._queue.full():
            return PublishStatus.FULL
        now = self._clock()
        while self._admission_times and self._admission_times[0] <= now - 1:
            self._admission_times.popleft()
        if len(self._admission_times) >= self._rate_limit:
            return PublishStatus.RATE_LIMITED
        self._queue.put_nowait(event)
        self._pending_ids.add(event.event_id)
        self._recent_ids[event.event_id] = None
        if len(self._recent_ids) > self._history_limit:
            del self._recent_ids[next(iter(self._recent_ids))]
        self._admission_times.append(now)
        return PublishStatus.ACCEPTED

    async def receive(self) -> Event:
        return self._consume(await self._queue.get())

    def receive_nowait(self) -> Event:
        return self._consume(self._queue.get_nowait())

    def _consume(self, event: Event) -> Event:
        self._pending_ids.remove(event.event_id)
        self._queue.task_done()
        return event
