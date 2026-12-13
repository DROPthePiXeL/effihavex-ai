"""Validate the bounded E04 forecast protocol and Tier A receipt semantics."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import secrets
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import uuid4

from custom_components.effihavex_ai.ehx_core.forecast_wire import (
    FORECAST_MAX_OBSERVATIONS,
    FORECAST_MAX_STEPS,
    BaselineForecastInput,
    BaselineModel,
    BaselineObservation,
    ForecastGrid,
    ForecastTarget,
)
from custom_components.effihavex_ai.ehx_core.forecasts import ForecastSnapshot
from custom_components.effihavex_ai.worker_client import WorkerClient, WorkerIncompatible, WorkerStale, WorkerUnavailable
from ehx_worker.http import WorkerServer
from ehx_worker.protocol import JobRequest, ProtocolError, format_time
from ehx_worker.scheduler import Scheduler


def _forecast(issued: datetime) -> BaselineForecastInput:
    step = timedelta(minutes=15)
    return BaselineForecastInput(
        "pv-source", ForecastTarget.PV, BaselineModel.PERSISTENCE, issued, ForecastGrid(issued, 15, 2),
        "history-v1", Decimal("0.25"), (
            BaselineObservation("reading-1", issued - 2 * step, issued - step, Decimal("1.5")),
            BaselineObservation("reading-2", issued - step, issued + step, Decimal("999")),
        ), upper_bound=Decimal("4.0"),
    )


def _envelope(now: datetime, payload: dict[str, object]) -> dict[str, object]:
    return {
        "api_version": 1,
        "schema_version": 1,
        "request_id": str(uuid4()),
        "config_revision": "forecast-v1",
        "created_at": format_time(now),
        "expires_at": format_time(now + timedelta(seconds=20)),
        "priority": "current",
        "capability": "baseline_forecast",
        "payload": payload,
    }


class ForecastProtocolTests(unittest.TestCase):
    def test_strict_request_validation_and_immutable_snapshot(self) -> None:
        now = datetime.now(UTC)
        forecast = _forecast(now)
        payload = forecast.to_wire()
        request = JobRequest.parse(_envelope(now, payload), now)
        self.assertEqual(request.forecast, forecast)
        payload["observations"][0][3] = "2.5"
        self.assertEqual(request.forecast.observations[0].value, Decimal("1.5"))

        row = forecast.observations[0].to_wire()
        invalid = {
            "steps": FORECAST_MAX_STEPS + 1,
            "step_minutes": True,
            "issued_at": format_time(now + timedelta(seconds=1)),
            "forecast_start": format_time(now + timedelta(days=8)),
            "upper_bound": "0.01",
            "default": "1e-100000000",
            "model": "unbounded_training",
            "target": "arbitrary_device_command",
            "zone": "../../other",
            "observations": [row] * (FORECAST_MAX_OBSERVATIONS + 1),
            "unit": "W",
        }
        for field, value in invalid.items():
            with self.subTest(field=field), self.assertRaises(ProtocolError):
                JobRequest.parse(_envelope(now, {**forecast.to_wire(), field: value}), now)
        for item in (True, "Infinity", "-0.1", "1e200", "1e-50"):
            altered = [*row[:3], item, row[-1]]
            with self.subTest(item=item), self.assertRaises(ProtocolError):
                JobRequest.parse(_envelope(now, {**forecast.to_wire(), "observations": [altered]}), now)

    def test_observations_require_complete_matching_intervals(self) -> None:
        forecast = _forecast(datetime.now(UTC))
        first = forecast.observations[0]
        for observation in (
            replace(first, start=first.start - timedelta(seconds=1)),
            replace(first, available_at=first.start),
        ):
            with self.subTest(observation=observation), self.assertRaises(ValueError):
                replace(forecast, observations=(observation,))


class ForecastWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.scheduler = Scheduler()
        self.addCleanup(self.scheduler.close)
        token = secrets.token_urlsafe(32)
        self.server = WorkerServer(self.scheduler, token, port=0)
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(thread.join, 2.0)
        self.addCleanup(self.server.shutdown)
        endpoint = f"http://127.0.0.1:{self.server.server_port}"
        self.client = WorkerClient(endpoint, token)
        self.config_revision = "forecast-v1"
        self.input_revision = "history-v1"

    def _config_revision(self) -> str:
        return self.config_revision

    def _input_revision(self) -> str:
        return self.input_revision

    async def _submit(self, forecast: BaselineForecastInput):
        return await self.client.submit_baseline_forecast(
            forecast, current_revision=self._config_revision, current_input_revision=self._input_revision,
        )

    async def _result(self, ticket):
        for _attempt in range(100):
            report = await self.client.poll(ticket, current_revision=self._config_revision)
            if report.state == "succeeded":
                return report
            self.assertIn(report.state, ("queued", "running"))
            await asyncio.sleep(0.01)
        self.fail("Worker did not finish its forecast job.")

    async def test_real_forecast_hides_late_observation_and_timestamps_local_receipt(self) -> None:
        submitted_at = datetime.now(UTC)
        request = _forecast(submitted_at)
        ticket = await self._submit(request)
        self.assertEqual(ticket.forecast.observation_count, 2)
        report = await self._result(ticket)
        self.assertIsInstance(report.result, ForecastSnapshot)
        self.assertEqual(report.result.issued_at, submitted_at)
        self.assertLessEqual(submitted_at, report.received_at)
        self.assertLessEqual(report.received_at, datetime.now(UTC))
        self.assertEqual(report.result.configuration_revision, self.config_revision)
        self.assertEqual(report.result.input_revision, self.input_revision)
        self.assertEqual(tuple(point.quantity.value for point in report.result.points), (Decimal("1.5"),) * 2)
        self.assertTrue(all(point.method == "persistence" for point in report.result.points))

    async def test_rejects_context_mutation_during_and_after_transport(self) -> None:
        request = _forecast(datetime.now(UTC))
        ticket = await self._submit(request)
        await self._result(ticket)
        original_call = self.client._call

        async def change_input(*args, **kwargs):
            reply = await original_call(*args, **kwargs)
            self.input_revision = "history-v2"
            return reply

        with patch.object(self.client, "_call", change_input), self.assertRaises(WorkerStale):
            await self.client.poll(ticket, current_revision=self._config_revision)
        self.input_revision = request.input_revision

        original_status = self.scheduler.status

        def incorrect_issue(*args, **kwargs):
            reply = original_status(*args, **kwargs)
            reply["result"]["issued_at"] = format_time(request.issued_at + timedelta(seconds=1))
            return reply

        with patch.object(self.scheduler, "status", incorrect_issue), self.assertRaises(WorkerStale):
            await self.client.poll(ticket, current_revision=self._config_revision)

        def malformed_prediction(*args, **kwargs):
            reply = original_status(*args, **kwargs)
            reply["result"]["points"][0][0] = "100"
            return reply

        with patch.object(self.scheduler, "status", malformed_prediction), self.assertRaises(WorkerUnavailable):
            await self.client.poll(ticket, current_revision=self._config_revision)

    async def test_absent_capability_and_future_issue_are_rejected(self) -> None:
        with self.assertRaises(WorkerStale):
            await self._submit(_forecast(datetime.now(UTC) + timedelta(minutes=1)))
        original_health = self.server.health

        def series_only():
            return {**original_health(), "capabilities": ["series_summary"]}

        with patch.object(self.server, "health", series_only), self.assertRaises(WorkerIncompatible):
            await self._submit(_forecast(datetime.now(UTC)))
        self.assertEqual(self.scheduler.resources()["retained_jobs"], 0)

    async def test_oversized_request_body_is_rejected_before_jobs_admission(self) -> None:
        issued = datetime.now(UTC)
        point = _forecast(issued).observations[0]
        forecast = replace(
            _forecast(issued),
            observations=tuple(
                replace(point, observation_id=f"{index:04}" + "x" * 124, source="s" * 128)
                for index in range(512)
            ),
        )
        with self.assertRaisesRegex(ValueError, "body size limit"):
            await self._submit(forecast)
        self.assertEqual(self.scheduler.resources()["retained_jobs"], 0)

    async def test_largest_fixed_grid_returns_a_bounded_forecast(self) -> None:
        issued = datetime.now(UTC)
        forecast = BaselineForecastInput(
            "outdoor", ForecastTarget.OUTDOOR_TEMPERATURE, BaselineModel.SEASONAL_EWMA,
            issued, ForecastGrid(issued, 15, FORECAST_MAX_STEPS), self.input_revision,
            Decimal("-0.000000000001"),
            tuple(
                BaselineObservation(
                    f"point-{index}", issued - timedelta(minutes=15 * (index + 1)),
                    issued - timedelta(minutes=15 * index), Decimal(index % 17) / Decimal("1000000000000"),
                )
                for index in range(FORECAST_MAX_OBSERVATIONS)
            ),
        )
        report = await self._result(await self._submit(forecast))
        self.assertEqual(len(report.result.points), FORECAST_MAX_STEPS)
        self.assertEqual(report.result.horizon, timedelta(hours=72))
        self.assertEqual(report.result.confidence, "empirical_uncalibrated")
        self.assertTrue(all(point.p10.value <= point.p50.value <= point.p90.value for point in report.result.points))
