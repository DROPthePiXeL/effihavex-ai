"""Job-level worker capacity, queue order, and independent cancellation."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from queue import Queue
from threading import Event
from uuid import uuid4

import pytest

from ehx_worker.protocol import JobRequest, Priority, ProtocolError
from ehx_worker.scheduler import Scheduler, summarize


def _job(number: int, priority: Priority = Priority.CURRENT) -> JobRequest:
    now = datetime.now(UTC)
    return JobRequest(uuid4(), "test", now, now + timedelta(seconds=30), priority, (float(number),))


def test_workers_and_queue_are_independently_bounded_and_current_work_has_priority() -> None:
    gates = {number: Event() for number in range(4)}
    started: Queue[int] = Queue()

    def run(values, cancelled):
        number = int(values[0])
        started.put(number)
        if not gates[number].wait(5):
            raise RuntimeError("Test did not release a job.")
        return summarize(values, cancelled)

    scheduler = Scheduler(worker_count=2, queue_capacity=2, history_capacity=6, runner=run)
    first, second = _job(0), _job(1)
    background, current = _job(2, Priority.BACKGROUND), _job(3)
    try:
        scheduler.submit(first)
        scheduler.submit(second)
        assert {started.get(timeout=5), started.get(timeout=5)} == {0, 1}
        assert scheduler.resources()["running_jobs"] == 2
        assert scheduler.resources()["worker_capacity"] == 2
        scheduler.submit(background)
        scheduler.submit(current)
        assert scheduler.resources()["queue_depth"] == 2
        with pytest.raises(ProtocolError) as full:
            scheduler.submit(_job(4))
        assert full.value.code == "queue_full"

        assert scheduler.status(second.request_id, cancel=True)["state"] == "cancelled"
        # A cancelled job keeps its worker slot until the runner actually returns.
        assert scheduler.resources()["running_jobs"] == 2
        gates[0].set()
        assert started.get(timeout=5) == 3
        assert scheduler.status(first.request_id)["result"]["mean"] == 0
        assert scheduler.resources()["queue_depth"] == 1
        gates[1].set()
        assert started.get(timeout=5) == 2
        status = scheduler.status(second.request_id)
        assert status["state"] == "cancelled" and "result" not in status
    finally:
        for gate in gates.values():
            gate.set()
        scheduler.close()


def test_scheduler_capacity_is_explicit_and_independent_of_reference_host() -> None:
    scheduler = Scheduler(worker_count=9, queue_capacity=3, history_capacity=16)
    try:
        assert scheduler.resources()["worker_capacity"] == 9
        assert scheduler.resources()["compute_threads"] == 9
    finally:
        scheduler.close()
    with pytest.raises(ValueError, match="retained history"):
        Scheduler(worker_count=9, queue_capacity=3, history_capacity=11)
    with pytest.raises(ValueError, match="positive"):
        Scheduler(worker_count=True)


def test_dataset_scope_is_checked_before_a_job_can_be_cancelled() -> None:
    release = Event()

    def run(values, cancelled):
        release.wait(5)
        return summarize(values, cancelled)

    scheduler = Scheduler(runner=run)
    remote = replace(_job(0), dataset_snapshot_id="9" * 64)
    try:
        assert scheduler.submit(remote)["dataset_snapshot_id"] == remote.dataset_snapshot_id
        with pytest.raises(ProtocolError) as hidden:
            scheduler.status(remote.request_id, cancel=True, dataset_scope=False)
        assert hidden.value.code == "job_missing"
        assert scheduler.status(remote.request_id, dataset_scope=True)["state"] in {"queued", "running"}
    finally:
        release.set()
        scheduler.close()
