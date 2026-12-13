"""Bounded in-process scheduler for the development analytics capability."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from http import HTTPStatus
from statistics import mean
from threading import Condition, Event, Thread, current_thread
from uuid import UUID
from zoneinfo import ZoneInfo

from custom_components.effihavex_ai.ehx_core.engineering import Quantity
from custom_components.effihavex_ai.ehx_core.forecast_wire import BaselineForecastInput, encode_baseline_result
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastSnapshot
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval

from .forecast import ForecastRequest, HistoricalPoint, issue_forecast
from .protocol import (
    API_VERSION, SCHEMA_VERSION, JobRequest, Priority, ProtocolError, format_time, utc_now,
)


class JobState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class SeriesSummary:
    count: int
    minimum: float
    maximum: float
    mean: float


def summarize(values: tuple[float, ...], cancelled: Event) -> SeriesSummary | None:
    if cancelled.is_set():
        return None
    # statistics.mean uses exact intermediate sums, including for large finite values.
    return SeriesSummary(len(values), min(values), max(values), mean(values))


def _forecast(input_data: BaselineForecastInput, revision: str, cancelled: Event) -> ForecastSnapshot | None:
    if cancelled.is_set():
        return None
    unit = input_data.target.unit
    request = ForecastRequest(
        input_data.signal_id, input_data.target, input_data.issued_at, input_data.grid.intervals(),
        revision, input_data.input_revision, Quantity(input_data.default, unit),
        UTC if input_data.zone == "UTC" else ZoneInfo(input_data.zone),
        upper_bound=Quantity(input_data.upper_bound, unit) if input_data.upper_bound is not None else None,
    )
    history = []
    step = input_data.grid.step
    for observation in input_data.observations:
        if cancelled.is_set():
            return None
        history.append(HistoricalPoint(
            observation.observation_id, input_data.signal_id, TimeInterval(observation.start, observation.start + step),
            Quantity(observation.value, unit), observation.available_at, observation.source,
        ))
    return issue_forecast(request, history, model=input_data.model)


@dataclass(slots=True)
class _Job:
    request: JobRequest
    deadline: float
    cancelled: Event
    state: JobState = JobState.QUEUED
    result: SeriesSummary | ForecastSnapshot | None = None

    def snapshot(self) -> dict[str, object]:
        response: dict[str, object] = {
            "api_version": API_VERSION,
            "schema_version": SCHEMA_VERSION,
            "request_id": str(self.request.request_id),
            "config_revision": self.request.config_revision,
            "expires_at": format_time(self.request.expires_at),
            "state": self.state.value,
        }
        snapshot_id = self.request.dataset_snapshot_id
        if snapshot_id is not None:
            response["dataset_snapshot_id"] = snapshot_id
        if isinstance(self.result, SeriesSummary):
            response["result"] = {
                "count": self.result.count,
                "minimum": self.result.minimum,
                "maximum": self.result.maximum,
                "mean": self.result.mean,
            }
        elif isinstance(self.result, ForecastSnapshot):
            response["result"] = encode_baseline_result(self.result)
        if self.state is JobState.FAILED:
            response["error"] = {"code": "job_failed", "message": "Analytics could not finish."}
        return response


class Scheduler:
    """Run independent jobs in a bounded pool and retain a bounded replay window."""

    def __init__(
        self,
        *,
        queue_capacity: int = 8,
        history_capacity: int = 128,
        worker_count: int = 1,
        runner: Callable[[tuple[float, ...], Event], SeriesSummary | None] = summarize,
        clock: Callable[[], datetime] = utc_now,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if not 1 <= queue_capacity < history_capacity <= 1024:
            raise ValueError("Require 1 <= queue capacity < history capacity <= 1024.")
        if type(worker_count) is not int or not 1 <= worker_count <= history_capacity - queue_capacity:
            raise ValueError("Workers must be positive and fit beside the queue in retained history.")
        self._queue_capacity = queue_capacity
        self._history_capacity = history_capacity
        self._worker_count = worker_count
        self._runner = runner
        self._clock = clock
        self._latest_utc = clock()
        self._monotonic = monotonic
        self._jobs: dict[UUID, _Job] = {}
        self._current: deque[UUID] = deque()
        self._background: deque[UUID] = deque()
        self._running: dict[int, _Job] = {}
        self._condition = Condition()
        self._closed = False
        self._threads: list[Thread] = []
        try:
            for index in range(worker_count):
                thread = Thread(target=self._serve, args=(index,), name=f"ehx-analytics-{index + 1}", daemon=True)
                thread.start()
                self._threads.append(thread)
        except RuntimeError:
            self.close()
            raise

    def submit(self, request: JobRequest) -> dict[str, object]:
        with self._condition:
            now = self._observed_utc()
            tick = self._monotonic()
            self._prune(now, tick)
            remaining = request.remaining_seconds(now)
            if self._closed:
                raise ProtocolError(
                    HTTPStatus.SERVICE_UNAVAILABLE, "worker_closed", "The worker is shutting down."
                )
            previous = self._jobs.get(request.request_id)
            if previous is not None:
                if previous.request != request:
                    raise ProtocolError(
                        HTTPStatus.CONFLICT, "duplicate_request", "This request ID is already in use."
                    )
                if self._expired(previous, now, tick):
                    raise ProtocolError(HTTPStatus.GONE, "request_expired", "The request has expired.")
                return previous.snapshot()
            if self._queue_depth >= self._queue_capacity or len(self._jobs) >= self._history_capacity:
                raise ProtocolError(
                    HTTPStatus.SERVICE_UNAVAILABLE, "queue_full", "The worker has reached capacity."
                )
            job = _Job(request, tick + remaining, Event())
            self._jobs[request.request_id] = job
            self._queue(request.priority).append(request.request_id)
            self._condition.notify()
            return job.snapshot()

    def status(
        self, request_id: UUID, *, cancel: bool = False, dataset_scope: bool | None = None,
    ) -> dict[str, object]:
        with self._condition:
            now = self._observed_utc()
            tick = self._monotonic()
            self._prune(now, tick)
            job = self._jobs.get(request_id)
            if job is None or (
                dataset_scope is not None
                and (job.request.dataset_snapshot_id is not None) != dataset_scope
            ):
                raise ProtocolError(HTTPStatus.NOT_FOUND, "job_missing", "The job is unavailable.")
            if self._expired(job, now, tick):
                raise ProtocolError(HTTPStatus.GONE, "request_expired", "The request has expired.")
            if cancel and job.state in (JobState.QUEUED, JobState.RUNNING):
                if job.state is JobState.QUEUED:
                    self._queue(job.request.priority).remove(request_id)
                job.cancelled.set()
                job.state = JobState.CANCELLED
            return job.snapshot()

    def resources(self) -> dict[str, object]:
        with self._condition:
            self._prune(self._observed_utc(), self._monotonic())
            live = sum(thread.is_alive() for thread in self._threads)
            return {
                "queue_depth": self._queue_depth,
                "queue_capacity": self._queue_capacity,
                "running_jobs": len(self._running),
                "compute_threads": self._worker_count,
                "worker_capacity": self._worker_count,
                "live_workers": live,
                "retained_jobs": len(self._jobs),
                "history_capacity": self._history_capacity,
                "scheduler_available": not self._closed and live > 0,
            }

    def close(self) -> None:
        with self._condition:
            self._closed = True
            for job in self._jobs.values():
                if job.state in (JobState.QUEUED, JobState.RUNNING):
                    job.cancelled.set()
                    job.state = JobState.CANCELLED
            self._current.clear()
            self._background.clear()
            self._condition.notify_all()
        deadline = time.monotonic() + 2.0
        for thread in self._threads:
            if thread is not current_thread():
                thread.join(timeout=max(0.0, deadline - time.monotonic()))

    @property
    def _queue_depth(self) -> int:
        return len(self._current) + len(self._background)

    def _queue(self, priority: Priority) -> deque[UUID]:
        return self._current if priority is Priority.CURRENT else self._background

    def _observed_utc(self) -> datetime:
        # A wall clock rollback must not make an expired snapshot admissible again.
        self._latest_utc = max(self._latest_utc, self._clock())
        return self._latest_utc

    @staticmethod
    def _expired(job: _Job, now: datetime, tick: float) -> bool:
        return tick >= job.deadline or now >= job.request.expires_at

    def _prune(self, now: datetime, tick: float) -> None:
        for request_id, job in tuple(self._jobs.items()):
            if self._expired(job, now, tick):
                if job.state is JobState.QUEUED:
                    self._queue(job.request.priority).remove(request_id)
                job.cancelled.set()
                job.state = JobState.EXPIRED
                job.result = None
                # Keep the replay record until both clocks pass the deadline.
                if tick >= job.deadline and now >= job.request.expires_at:
                    del self._jobs[request_id]

    def _serve(self, worker_index: int) -> None:
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._closed or self._queue_depth > 0)
                if self._closed:
                    return
                self._prune(self._observed_utc(), self._monotonic())
                if self._queue_depth == 0:
                    continue
                request_id = (self._current or self._background).popleft()
                job = self._jobs[request_id]
                job.state = JobState.RUNNING
                self._running[worker_index] = job
            result = None
            try:
                if job.request.forecast is not None:
                    result = _forecast(job.request.forecast, job.request.config_revision, job.cancelled)
                else:
                    result = self._runner(job.request.values, job.cancelled)
            except Exception:
                # The protocol reports failure without exposing exception contents.
                result = None
            finally:
                with self._condition:
                    if job.state is JobState.RUNNING:
                        if self._expired(job, self._observed_utc(), self._monotonic()):
                            job.state = JobState.EXPIRED
                        elif result is None:
                            job.state = JobState.FAILED
                        else:
                            job.result = result
                            job.state = JobState.SUCCEEDED
                    del self._running[worker_index]
