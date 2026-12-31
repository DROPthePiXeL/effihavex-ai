"""Exercise the v1.4 remote worker through ephemeral loopback mutual TLS."""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime, timedelta
import hashlib
import http.client
from http import HTTPStatus
import json
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from uuid import uuid4

from custom_components.effihavex_ai.ehx_core.compute import DatasetFeature, DatasetPurpose, DatasetSnapshot
from custom_components.effihavex_ai.ehx_core.compute_capability import (
    GIB, AcceleratorDevice, AcceleratorKind, ComputeCapabilityReport, HardwareClass,
)
from custom_components.effihavex_ai.worker_client import (
    RemoteWorkerTLS, WorkerClient, WorkerIncompatible, WorkerStale, WorkerUnavailable,
)
from ehx_worker.__main__ import _tls_context
from ehx_worker.http import WorkerServer
from ehx_worker.protocol import format_time
from ehx_worker.scheduler import Scheduler


_OPENSSL = shutil.which("openssl")


def _openssl(*arguments: str) -> None:
    subprocess.run([_OPENSSL, *arguments], check=True, capture_output=True, timeout=10)


def _root_certificate(directory: Path, label: str) -> tuple[Path, Path]:
    certificate = directory / f"{label}.pem"
    key = directory / f"{label}.key"
    _openssl(
        "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2",
        "-subj", f"/CN=EffiHavex integration test {label}", "-keyout", str(key), "-out", str(certificate),
        "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
    )
    return certificate, key


def _leaf_certificate(
    directory: Path, label: str, authority: tuple[Path, Path], *, usage: str, ip_san: str | None = None,
) -> tuple[Path, Path]:
    request = directory / f"{label}.csr"
    certificate = directory / f"{label}.pem"
    key = directory / f"{label}.key"
    extensions = directory / f"{label}.cnf"
    config = f"basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage={usage}\n"
    if ip_san is not None:
        config += f"subjectAltName=IP:{ip_san}\n"
    extensions.write_text(config, encoding="ascii")
    _openssl(
        "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
        "-subj", f"/CN=EffiHavex integration test {label}", "-keyout", str(key), "-out", str(request),
    )
    _openssl(
        "x509", "-req", "-in", str(request), "-CA", str(authority[0]), "-CAkey", str(authority[1]),
        "-set_serial", f"0x{uuid4().hex}", "-days", "2", "-extfile", str(extensions), "-out", str(certificate),
    )
    return certificate, key


def _envelope(capability: str, payload: dict[str, object], *, revision: str = "a" * 64) -> dict[str, object]:
    now = datetime.now(UTC)
    return {
        "api_version": 1,
        "schema_version": 1,
        "request_id": str(uuid4()),
        "config_revision": revision,
        "created_at": format_time(now),
        "expires_at": format_time(now + timedelta(seconds=10)),
        "priority": "current",
        "capability": capability,
        "payload": payload,
    }


@unittest.skipUnless(_OPENSSL, "requires openssl CLI to generate ephemeral mutual TLS fixtures")
class RemoteWorkerTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls) -> None:
        temporary = TemporaryDirectory(prefix="ehx-test-pki-")
        cls.addClassCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        server_ca = _root_certificate(directory, "server-ca")
        client_ca = _root_certificate(directory, "client-ca")
        cls.server_ca = server_ca[0]
        cls.client_ca = client_ca[0]
        cls.server_files = _leaf_certificate(directory, "server", server_ca, usage="serverAuth", ip_san="127.0.0.1")
        cls.wrong_ip_files = _leaf_certificate(directory, "other-server", server_ca, usage="serverAuth", ip_san="192.0.2.1")
        cls.client_files = _leaf_certificate(directory, "client", client_ca, usage="clientAuth")
        cls.other_client_files = _leaf_certificate(directory, "other-client", client_ca, usage="clientAuth")
        cls.foreign_client_files = _leaf_certificate(directory, "foreign-client", server_ca, usage="clientAuth")
        certificate_der = ssl.PEM_cert_to_DER_cert(cls.client_files[0].read_text(encoding="ascii"))
        cls.fingerprint = hashlib.sha256(certificate_der).hexdigest()

    async def asyncSetUp(self) -> None:
        self.scheduler = Scheduler()
        self.addCleanup(self.scheduler.close)
        self.token = secrets.token_urlsafe(32)
        self.compute_capabilities = ComputeCapabilityReport(
            "AMD64", 12, physical_cores=6, memory_bytes=32 * GIB, memory_limit_bytes=12 * GIB + 1023,
            storage_total_bytes=256 * GIB, cpu_model="private-cpu-model", cpu_quota_cores=5.5,
            accelerators=(AcceleratorDevice(
                "private-vendor", "private-model", AcceleratorKind.INTEGRATED_GPU,
                memory_bytes=4 * GIB, driver_version="private-driver", verified=True,
            ),), operating_system="private-system",
        )
        self.server = self._server(self.server_files)
        self.endpoint = f"https://127.0.0.1:{self.server.server_port}"
        self.remote_tls = RemoteWorkerTLS(self.server_ca, *self.client_files)
        self.client = WorkerClient(self.endpoint, self.token, remote_tls=self.remote_tls)
        self.current_revision = lambda: "local-private-config"
        self.data = DatasetSnapshot.from_rows(
            purpose=DatasetPurpose.SUMMARY, features=(DatasetFeature.PV_POWER_KW,), rows=((0.5,), (1.5,), (4.0,)),
            source_id="sensor.private_entity_name", pseudonym_key=secrets.token_bytes(32),
        )

    def _server(self, files: tuple[Path, Path] | None = None, *, remote: bool = True) -> WorkerServer:
        context = None
        fingerprint = self.fingerprint if files is not None and remote else None
        if files is not None:
            context = _tls_context(argparse.Namespace(
                certfile=files[0], keyfile=files[1], client_ca_file=self.client_ca if remote else None,
                client_cert_sha256=fingerprint,
            ))
        server = WorkerServer(
            self.scheduler, self.token, port=0, tls_context=context,
            client_cert_sha256=fingerprint, compute_capabilities=self.compute_capabilities,
        )
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        return server

    def _request(
        self, method: str, path: str, body: dict[str, object] | None = None, *, server: WorkerServer | None = None,
    ) -> tuple[int, dict[str, object]]:
        active = server or self.server
        if active.dataset_scope:
            connection = http.client.HTTPSConnection(
                "127.0.0.1", active.server_port, timeout=2, context=self.remote_tls.context(),
            )
        else:
            connection = http.client.HTTPConnection("127.0.0.1", active.server_port, timeout=2)
        try:
            connection.request(
                method, path, body=json.dumps(body) if body is not None else None,
                headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
            )
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    async def test_authenticated_summary_exposes_only_minimized_fields(self) -> None:
        health = await self.client.health()
        self.assertTrue(health.dataset_scope)
        self.assertEqual(health.capabilities, ("dataset_summary", "remote_import_forecast"))
        original_call = self.client._call
        sent = []

        async def capture(method, path, body=None, **options):
            if method == "POST" and path == "/v1/jobs":
                sent.append(body)
            return await original_call(method, path, body, **options)

        with patch.object(self.client, "_call", capture):
            ticket = await self.client.submit_dataset_summary(self.data, current_revision=self.current_revision)
        self.assertEqual(sent[0]["payload"], self.data.to_wire())
        self.assertEqual(sent[0]["config_revision"], ticket.wire_config_revision)
        self.assertNotIn("sensor.private_entity_name", json.dumps(sent))
        self.assertNotIn(self.current_revision(), json.dumps(sent))
        for _attempt in range(50):
            report = await self.client.poll(ticket, current_revision=self.current_revision)
            if report.result is not None:
                break
            await asyncio.sleep(0.01)
        self.assertIsNotNone(report.result)
        self.assertEqual(report.result.count, 3)
        self.assertEqual(report.result.mean, 2.0)
        self.assertEqual(report.result.minimum, 0.5)
        self.assertEqual(report.result.maximum, 4.0)
        with self.assertRaises(WorkerStale):
            await self.client.poll(ticket, current_revision=lambda: "other-config")

    async def test_authenticated_health_exposes_only_allowlisted_compute_summary(self) -> None:
        status, response = await asyncio.to_thread(self._request, "GET", "/v1/health")
        self.assertEqual(status, HTTPStatus.OK)
        self.assertEqual(response["compute_capabilities"], {
            "schema_version": 1,
            "hardware_class": "HC3",
            "architecture": "x86_64",
            "effective_cpu_cores": 5.5,
            "effective_memory_mib": 12288,
            "compute_thread_budget": 4,
            "accelerator_kind_counts": {"integrated_gpu": 1},
        })
        self.assertNotIn("private-", json.dumps(response))
        health = await self.client.health()
        self.assertIs(health.compute.hardware_class, HardwareClass.HC3)
        self.assertEqual(health.compute.compute_thread_budget, 4)
        self.assertEqual(health.compute.accelerator_kind_counts, ((AcceleratorKind.INTEGRATED_GPU, 1),))
        self.assertEqual((await self.client.health()).compute, health.compute)

    async def test_missing_untrusted_and_unpinned_client_certificates_fail_closed(self) -> None:
        context = ssl.create_default_context(cafile=self.server_ca)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        without_certificate = WorkerClient(self.endpoint, self.token, ssl_context=context)
        with self.assertRaises(WorkerUnavailable):
            await without_certificate.health()
        for files in (self.other_client_files, self.foreign_client_files):
            bad = WorkerClient(self.endpoint, self.token, remote_tls=RemoteWorkerTLS(self.server_ca, *files))
            with self.subTest(files=files[0].name), self.assertRaises(WorkerUnavailable):
                await bad.health()
        with self.assertRaises(WorkerUnavailable):
            await WorkerClient(self.endpoint, secrets.token_urlsafe(32), remote_tls=self.remote_tls).health()
        self.assertEqual(self.scheduler.resources()["retained_jobs"], 0)

    async def test_tier_a_rejects_untrusted_server_ca_and_ip_mismatch(self) -> None:
        wrong_ca = WorkerClient(
            self.endpoint, self.token, remote_tls=RemoteWorkerTLS(self.client_ca, *self.client_files),
        )
        with self.assertRaises(WorkerUnavailable):
            await wrong_ca.health()
        other = self._server(self.wrong_ip_files)
        endpoint = f"https://127.0.0.1:{other.server_port}"
        with self.assertRaises(WorkerUnavailable):
            await WorkerClient(endpoint, self.token, remote_tls=self.remote_tls).health()

    async def test_verified_local_tls_is_not_remote_scope_and_offline_worker_fails_closed(self) -> None:
        local_tls = self._server(self.server_files, remote=False)
        endpoint = f"https://127.0.0.1:{local_tls.server_port}"
        with self.assertRaises(WorkerIncompatible):
            await WorkerClient(endpoint, self.token, remote_tls=self.remote_tls).submit_dataset_summary(
                self.data, current_revision=self.current_revision,
            )
        self.assertEqual(self.scheduler.resources()["retained_jobs"], 0)
        await asyncio.to_thread(self.server.shutdown)
        await asyncio.to_thread(self.server.server_close)
        with self.assertRaises(WorkerUnavailable):
            await self.client.health()

    async def test_scope_rejects_raw_forecast_and_additional_private_fields(self) -> None:
        with self.assertRaises(WorkerIncompatible):
            await self.client.submit_summary((0.5,), current_revision=self.current_revision)
        with self.assertRaises(WorkerIncompatible):
            await self.client.submit_baseline_forecast(
                None, current_revision=self.current_revision, current_input_revision=lambda: "never-read",
            )
        for private_field in ("credentials", "coordinates", "entity_id", "occupancy"):
            request = _envelope("dataset_summary", {**self.data.to_wire(), private_field: "synthetic private data"})
            status, reply = await asyncio.to_thread(self._request, "POST", "/v1/jobs", request)
            self.assertEqual((status, reply["error"]["code"]), (HTTPStatus.BAD_REQUEST, "invalid_request"))
        for capability in ("series_summary", "baseline_forecast"):
            request = _envelope(capability, {"values": [1.0]})
            status, reply = await asyncio.to_thread(self._request, "POST", "/v1/jobs", request)
            self.assertEqual((status, reply["error"]["code"]), (HTTPStatus.BAD_REQUEST, "unsupported_capability"))
        raw_revision = _envelope("dataset_summary", self.data.to_wire(), revision="sensor.private_entity")
        status, _reply = await asyncio.to_thread(self._request, "POST", "/v1/jobs", raw_revision)
        self.assertEqual(status, HTTPStatus.BAD_REQUEST)
        self.assertEqual(self.scheduler.resources()["retained_jobs"], 0)

    async def test_remote_import_forecast_and_r2_backward_compatibility(self) -> None:
        from custom_components.effihavex_ai.ehx_core.import_forecast import (
            QualifiedImportDay, RemoteImportForecastRequest, RemoteImportForecastResult,
        )

        # Verify r2 backward compatibility: health advertising only dataset_summary is accepted.
        r2_health = {
            "api_version": 1, "schema_version": 1, "status": "ready", "scope": "minimized_dataset",
            "capabilities": ["dataset_summary"], "worker_instance": str(uuid4()),
            "worker_time": format_time(datetime.now(UTC)),
        }
        parsed_r2 = self.client._parse_health(r2_health)
        self.assertEqual(parsed_r2.capabilities, ("dataset_summary",))
        # Unscoped capability in remote mode must still be rejected.
        with self.assertRaises(WorkerIncompatible):
            self.client._parse_health({**r2_health, "capabilities": ["dataset_summary", "series_summary"]})

        # Now run remote_import_forecast against the Alpha.12 mTLS worker.
        days = [
            QualifiedImportDay("2026-01-01", 10, 3, "history"),
            QualifiedImportDay("2026-01-02", 12, 4, "history"),
            QualifiedImportDay("2026-01-03", 14, 5, "history"),
            QualifiedImportDay("2026-01-04", 16, 6, "history"),
        ]
        req = RemoteImportForecastRequest.from_qualified(
            days, target_date="2026-01-05", pseudonym_key=secrets.token_bytes(32),
        )
        ticket = await self.client.submit_remote_import_forecast(req, current_revision=self.current_revision)
        for _attempt in range(50):
            report = await self.client.poll(ticket, current_revision=self.current_revision)
            if report.result is not None:
                break
            await asyncio.sleep(0.01)
        self.assertIsInstance(report.result, RemoteImportForecastResult)
        self.assertEqual(report.result.rows_used, 4)
        self.assertAlmostEqual(report.result.predicted_kwh, 13.0)
        self.assertAlmostEqual(report.result.baseline_last_day_kwh, 16.0)
        self.assertIsNone(report.result.baseline_same_weekday_kwh)

    async def test_local_and_remote_jobs_cannot_be_accessed_across_scopes(self) -> None:
        local = self._server()
        local_client = WorkerClient(f"http://127.0.0.1:{local.server_port}", self.token)
        local_job = await local_client.submit_summary([2], current_revision=self.current_revision)
        remote_job = await self.client.submit_dataset_summary(self.data, current_revision=self.current_revision)
        for method in ("GET", "DELETE"):
            status, _reply = await asyncio.to_thread(self._request, method, f"/v1/jobs/{local_job.request_id}")
            self.assertEqual(status, HTTPStatus.NOT_FOUND)
            status, _reply = await asyncio.to_thread(
                self._request, method, f"/v1/jobs/{remote_job.request_id}", server=local,
            )
            self.assertEqual(status, HTTPStatus.NOT_FOUND)


class RemoteConfigurationTests(unittest.TestCase):
    def test_remote_requires_both_credentials_and_private_https(self) -> None:
        token = secrets.token_urlsafe(32)
        remote_tls = RemoteWorkerTLS("ca.pem", "client.pem", "client.key")
        with self.assertRaisesRegex(ValueError, "mutual TLS"):
            WorkerClient("http://127.0.0.1:8765", token, remote_tls=remote_tls)
        with self.assertRaises(ValueError):
            WorkerClient("https://8.8.8.8:8765", token, remote_tls=remote_tls)
        with self.assertRaisesRegex(ValueError, "client CA file"):
            _tls_context(argparse.Namespace(client_ca_file="client-ca.pem", client_cert_sha256=None))
        scheduler = Scheduler()
        self.addCleanup(scheduler.close)
        with self.assertRaisesRegex(ValueError, "client CA"):
            WorkerServer(scheduler, token, port=0, client_cert_sha256="f" * 64)

    def test_non_loopback_local_tls_requires_a_single_private_peer(self) -> None:
        scheduler = Scheduler()
        self.addCleanup(scheduler.close)
        token = secrets.token_urlsafe(32)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        default = {"bind": "0.0.0.0", "port": 0, "tls_context": tls}
        with self.assertRaisesRegex(ValueError, "explicit RFC1918 same-host peer"):
            WorkerServer(scheduler, token, **default)
        for peer in ("127.0.0.1", "192.0.2.1", "0.0.0.0", "192.168.10.2/32", "host.local"):
            with self.subTest(peer=peer), self.assertRaises(ValueError):
                WorkerServer(scheduler, token, **default, same_host_peer=peer)
        with self.assertRaisesRegex(ValueError, "private or wildcard"):
            WorkerServer(scheduler, token, **{**default, "bind": "192.0.2.1"}, same_host_peer="192.168.10.2")
        with self.assertRaisesRegex(ValueError, "remote mutual TLS"):
            WorkerServer(scheduler, token, **default, client_cert_sha256="f" * 64, same_host_peer="192.168.10.2")
        with self.assertRaisesRegex(ValueError, "only supported for non-loopback"):
            WorkerServer(scheduler, token, port=0, tls_context=tls, same_host_peer="192.168.10.2")

    def test_same_host_filter_runs_before_connection_worker_dispatch(self) -> None:
        scheduler = Scheduler()
        self.addCleanup(scheduler.close)
        token = secrets.token_urlsafe(32)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        with patch.object(WorkerServer, "server_bind"), patch.object(WorkerServer, "server_activate"):
            server = WorkerServer(scheduler, token, bind="0.0.0.0", port=0, tls_context=tls, same_host_peer="192.168.10.2")
        self.addCleanup(server.server_close)
        request = object()
        with patch("ehx_worker.http.ThreadingHTTPServer.process_request") as dispatch, patch.object(server, "shutdown_request") as close:
            for peer in ("192.168.10.3", "10.0.10.2", "127.0.0.1"):
                server.process_request(request, (peer, 4567))
            self.assertEqual(close.call_count, 3)
            dispatch.assert_not_called()
            server.process_request(request, ("192.168.10.2", 4567))
            dispatch.assert_called_once_with(request, ("192.168.10.2", 4567))
