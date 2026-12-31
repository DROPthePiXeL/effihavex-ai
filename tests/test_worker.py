"""Foundational worker protocol, queue, and Tier A roundtrip tests."""

from __future__ import annotations

import asyncio
import http.client
import json
import secrets
import time
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from threading import Event, Thread
from unittest.mock import patch
from uuid import uuid4

from custom_components.effihavex_ai.worker_client import (
    WorkerClient,
    WorkerIncompatible,
    WorkerStale,
    WorkerUnavailable,
)
from ehx_worker import ENGINE_VERSION
from ehx_worker.http import WorkerServer
from ehx_worker.protocol import JobRequest, Priority, ProtocolError, format_time
from ehx_worker.scheduler import Scheduler, SeriesSummary, summarize


def _wire_job(now: datetime) -> dict[str, object]:
    return {
        "api_version": 1,
        "schema_version": 1,
        "request_id": str(uuid4()),
        "config_revision": "model-1",
        "created_at": format_time(now),
        "expires_at": format_time(now + timedelta(seconds=20)),
        "priority": "current",
        "capability": "series_summary",
        "payload": {"values": [1.5, 2, -3.5]},
    }


class ProtocolTests(unittest.TestCase):
    def test_immutable_snapshot_and_validation(self) -> None:
        now = datetime.now(timezone.utc)
        wire = _wire_job(now)
        request = JobRequest.parse(wire, now)
        wire["payload"]["values"][0] = 100
        self.assertEqual(request.values, (1.5, 2.0, -3.5))
        invalid_fields = {
            "api_version": True,
            "schema_version": 2,
            "request_id": "invalid",
            "config_revision": "contains spaces",
            "created_at": now.isoformat(),
            "expires_at": format_time(now + timedelta(minutes=6)),
            "priority": "urgent",
            "capability": "device_control",
            "payload": {"values": [float("inf")]},
        }
        for field, value in invalid_fields.items():
            with self.subTest(field=field), self.assertRaises(ProtocolError):
                JobRequest.parse({**wire, field: value}, now)

    def test_series_mean_handles_large_finite_intermediates(self) -> None:
        observed = summarize((1.7e308, 1.7e308), Event())
        self.assertEqual(observed, SeriesSummary(2, 1.7e308, 1.7e308, 1.7e308))

    def test_worker_client_requires_a_local_endpoint(self) -> None:
        for endpoint in (
            "http://192.168.10.2:8765",
            "https://8.8.8.8:8765",
            "https://example.test:8765",
            "http://user:pass@127.0.0.1:8765",
            "http://127.0.0.1:8765/v1",
            "http://127.0.0.1:8765?query=true",
        ):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                WorkerClient(endpoint, secrets.token_urlsafe(32))


class SchedulerTests(unittest.TestCase):
    def test_listener_requires_encrypted_non_loopback_transport(self) -> None:
        scheduler = Scheduler()
        self.addCleanup(scheduler.close)
        with self.assertRaisesRegex(ValueError, "requires TLS"):
            WorkerServer(scheduler, secrets.token_urlsafe(32), bind="0.0.0.0", port=0)

    def test_priority_backpressure_cancellation_and_idempotency(self) -> None:
        started = Event()
        release = Event()
        visited: list[float] = []

        def runner(values: tuple[float, ...], cancelled: Event) -> SeriesSummary | None:
            visited.append(values[0])
            if values == (0.0,):
                started.set()
                if not release.wait(5):
                    raise RuntimeError("The test did not release its first job.")
            return summarize(values, cancelled)

        scheduler = Scheduler(queue_capacity=3, history_capacity=5, runner=runner)
        self.addCleanup(scheduler.close)
        self.addCleanup(release.set)
        now = datetime.now(timezone.utc)
        first = replace(JobRequest.parse(_wire_job(now), now), values=(0.0,))
        self.assertEqual(scheduler.submit(first)["state"], "queued")
        self.assertTrue(started.wait(5))
        background = replace(first, request_id=uuid4(), priority=Priority.BACKGROUND, values=(1.0,))
        current = replace(first, request_id=uuid4(), values=(2.0,))
        cancelled = replace(background, request_id=uuid4(), values=(3.0,))
        for request in (background, current, cancelled, cancelled):
            self.assertEqual(scheduler.submit(request)["state"], "queued")
        self.assertEqual(scheduler.resources()["queue_depth"], 3)
        with self.assertRaises(ProtocolError) as full:
            scheduler.submit(replace(current, request_id=uuid4()))
        self.assertEqual(full.exception.code, "queue_full")
        with self.assertRaises(ProtocolError) as duplicate:
            scheduler.submit(replace(current, values=(4.0,)))
        self.assertEqual(duplicate.exception.code, "duplicate_request")
        self.assertEqual(scheduler.status(cancelled.request_id, cancel=True)["state"], "cancelled")
        self.assertEqual(scheduler.resources()["queue_depth"], 2)
        release.set()
        self._wait_for_completion(scheduler, background)
        self.assertEqual(visited, [0.0, 2.0, 1.0])

    def test_expired_result_cannot_be_resurrected_by_a_clock_rollback(self) -> None:
        initial = datetime.now(timezone.utc)
        wall = initial
        monotonic = 10.0
        scheduler = Scheduler(clock=lambda: wall, monotonic=lambda: monotonic)
        self.addCleanup(scheduler.close)
        request = JobRequest.parse(_wire_job(initial), initial)
        scheduler.submit(request)
        self._wait_for_completion(scheduler, request)
        monotonic += 21.0
        with self.assertRaises(ProtocolError) as expired:
            scheduler.status(request.request_id)
        self.assertEqual(expired.exception.status, HTTPStatus.GONE)
        wall += timedelta(seconds=21)
        self.assertEqual(scheduler.resources()["retained_jobs"], 0)
        wall = initial
        with self.assertRaises(ProtocolError) as replay:
            scheduler.submit(request)
        self.assertEqual(replay.exception.status, HTTPStatus.GONE)

    def _wait_for_completion(self, scheduler: Scheduler, request: JobRequest) -> None:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            state = scheduler.status(request.request_id)["state"]
            if state == "succeeded":
                return
            self.assertIn(state, ("queued", "running"))
            time.sleep(0.005)
        self.fail("Worker job did not finish.")


class RoundtripTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.scheduler = Scheduler()
        self.addCleanup(self.scheduler.close)
        self.token = secrets.token_urlsafe(32)
        self.server = WorkerServer(self.scheduler, self.token, port=0)
        self.addCleanup(self.server.server_close)
        self._thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        self._thread.start()
        self.addCleanup(self._thread.join, 2.0)
        self.addCleanup(self.server.shutdown)
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}"
        self.client = WorkerClient(self.endpoint, self.token)
        self.revision = "model-1"

    def current_revision(self) -> str:
        return self.revision

    async def test_health_job_and_configuration_change(self) -> None:
        health = await self.client.health()
        self.assertEqual(
            health.capabilities,
            ("series_summary", "baseline_forecast", "s1_optimization", "s2_optimization",
             "thermal_calibration", "mpc_backtest", "joint_load_schedule", "remote_import_forecast"),
        )
        self.assertEqual(health.engine_version, ENGINE_VERSION)
        self.assertIsNone(health.compute)
        self.assertEqual((await self.client.health()).worker_instance, health.worker_instance)
        ticket = await self.client.submit_summary([-3, 0, 6], current_revision=self.current_revision)
        for _attempt in range(50):
            report = await self.client.poll(ticket, current_revision=self.current_revision)
            if report.result is not None:
                break
            await asyncio.sleep(0.01)
        self.assertIsNotNone(report.result)
        self.assertEqual(report.result.count, 3)
        self.assertEqual(report.result.mean, 1.0)
        self.assertEqual(report.result.minimum, -3.0)
        self.assertEqual(report.result.maximum, 6.0)
        self.revision = "model-2"
        with self.assertRaises(WorkerStale):
            await self.client.poll(ticket, current_revision=self.current_revision)
        self.revision = "model-1"
        self.server.worker_instance = str(uuid4())
        with self.assertRaises(WorkerStale):
            await self.client.poll(ticket, current_revision=self.current_revision)

    async def test_protocol_mismatch_is_reported(self) -> None:
        initial_health = self.server.health

        def incompatible_health() -> dict[str, object]:
            return {**initial_health(), "schema_version": 2}

        with patch.object(self.server, "health", incompatible_health):
            with self.assertRaisesRegex(WorkerIncompatible, "worker API 1 with wire schema 1"):
                await self.client.health()

    async def test_v1_worker_without_a_valid_engine_version_remains_compatible(self) -> None:
        initial_health = self.server.health

        def old_health() -> dict[str, object]:
            report = initial_health()
            del report["engine_version"]
            return report

        with patch.object(self.server, "health", old_health):
            health = await self.client.health()
            self.assertIsNone(health.engine_version)
        with patch.object(self.server, "health", lambda: {**initial_health(), "engine_version": "extra\nline"}):
            self.assertIsNone((await self.client.health()).engine_version)

    async def test_malformed_optional_compute_summary_does_not_change_readiness(self) -> None:
        initial_health = self.server.health

        def malformed_health() -> dict[str, object]:
            return {**initial_health(), "compute_capabilities": {"schema_version": 1, "cpu_model": "private"}}

        with patch.object(self.server, "health", malformed_health):
            health = await self.client.health()
        self.assertIsNone(health.compute)
        self.assertEqual(
            health.capabilities,
            ("series_summary", "baseline_forecast", "s1_optimization", "s2_optimization",
             "thermal_calibration", "mpc_backtest", "joint_load_schedule", "remote_import_forecast"),
        )

    async def test_revision_changed_during_io_is_rejected(self) -> None:
        ticket = await self.client.submit_summary([2], current_revision=self.current_revision)
        original_call = self.client._call

        async def change_revision(*args: object, **kwargs: object) -> dict[str, object]:
            response = await original_call(*args, **kwargs)
            self.revision = "model-2"
            return response

        with patch.object(self.client, "_call", change_revision):
            with self.assertRaises(WorkerStale):
                await self.client.poll(ticket, current_revision=self.current_revision)

    async def test_unauthenticated_or_incompatible_requests_are_denied(self) -> None:
        unauthenticated = WorkerClient(self.endpoint, secrets.token_urlsafe(32))
        with self.assertRaises(WorkerUnavailable):
            await unauthenticated.health()
        status, reply = await asyncio.to_thread(
            self._request, "POST", "/v1/negotiate", {"api_versions": [2], "schema_versions": [1]}
        )
        self.assertEqual(status, HTTPStatus.CONFLICT)
        self.assertEqual(reply["error"]["code"], "version_mismatch")
        self.assertEqual(self.scheduler.resources()["retained_jobs"], 0)

    async def test_health_reports_resources_and_body_is_bounded(self) -> None:
        status, reply = await asyncio.to_thread(self._request, "GET", "/v1/heartbeat")
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(reply["resources"]["compute_threads"], 1)
        self.assertEqual(reply["resources"]["queue_capacity"], 8)
        self.assertTrue(reply["resources"]["scheduler_available"])
        self.assertIn("process_peak_rss_bytes", reply["resources"])
        status, reply = await asyncio.to_thread(
            self._request, "POST", "/v1/jobs", announced_size=(128 * 1024) + 1,
        )
        self.assertEqual(status, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        self.assertEqual(reply["error"]["code"], "body_size")
        self.scheduler.close()
        with self.assertRaises(WorkerUnavailable):
            await self.client.health()

    def _request(
        self, method: str, path: str, body: dict[str, object] | None = None,
        *, announced_size: int | None = None,
    ) -> tuple[int, dict[str, object]]:
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        try:
            headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
            if announced_size is not None:
                headers["Content-Length"] = str(announced_size)
            connection.request(
                method, path, headers=headers,
                body=json.dumps(body) if body is not None else None,
            )
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main()
