"""Verify the isolated PC worker distribution. Synthetic loopback fixtures only."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path, PurePosixPath
import secrets
import ssl
import subprocess
import sys
import tempfile
from time import monotonic, perf_counter, sleep
from typing import Iterator
from urllib.parse import urlsplit
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.11.0-alpha.11"
DEFAULT_ARCHIVE = ROOT / "dist" / "worker-trial" / VERSION / f"effihavex-worker-0.4.6-pc-{VERSION}.zip"

# Bind port 0 in the child. No listener races, credentials in argv, or access
# to site packages. Read one line from stdin to start and EOF to stop.
_BOOT = """
import argparse,json,sys,threading
from pathlib import Path
root = Path.cwd().resolve()
sys.path.insert(0,str(root))
import ehx_worker
from custom_components.effihavex_ai import ehx_core
from custom_components.effihavex_ai.ehx_core.compute_capability import detect_compute_capabilities
from ehx_worker.__main__ import _tls_context
from ehx_worker.http import WorkerServer
from ehx_worker.scheduler import Scheduler
for module in (ehx_worker, ehx_core):
    if not Path(module.__file__).resolve().is_relative_to(root):
        raise RuntimeError("Unexpected import location")
config = json.loads(sys.stdin.readline())
tls = pin = None
if config["tls"]:
    pc = Path(config["tls"])
    peer = json.loads((pc / "peer.json").read_bytes())
    if peer["ip"] != "127.0.0.1":
        raise RuntimeError("Non-loopback test refused")
    pin = peer["client_pin"]
    tls = _tls_context(argparse.Namespace(
        certfile=pc / "worker.pem", keyfile=pc / "worker.key",
        client_ca_file=pc / "ca.pem", client_cert_sha256=pin,
    ))
scheduler = Scheduler(queue_capacity=4, history_capacity=16, worker_count=1)
try:
    with WorkerServer(
        scheduler, config["token"], bind="127.0.0.1", port=0,
        tls_context=tls, client_cert_sha256=pin, compute_capabilities=detect_compute_capabilities(),
    ) as server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            Path(".ready.tmp").write_text(str(server.server_port), encoding="ascii")
            Path(".ready.tmp").rename(".ready")
            sys.stdin.readline()
        finally:
            server.shutdown()
            thread.join()
finally:
    scheduler.close()
"""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _unpack(archive: Path, destination: Path) -> None:
    expected = archive.with_suffix(".sha256").read_text(encoding="ascii").strip()
    blob = archive.read_bytes()
    _require(expected == f"{sha256(blob).hexdigest()}  {archive.name}", "ZIP checksum mismatch")
    with ZipFile(archive) as source:
        _require(source.testzip() is None, "ZIP CRC error")
        for entry in source.infolist():
            name = PurePosixPath(entry.filename)
            _require(
                name.as_posix() in ("worker_private.py", "START_PC_PL.md")
                or (name.suffix == ".py" and name.stem.isidentifier() and name.parent.as_posix() in (
                    "ehx_worker", "custom_components/effihavex_ai/ehx_core",
                )), "Unexpected worker ZIP entry",
            )
            path = destination / str(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as file:
                file.write(source.read(entry))


@contextmanager
def worker_process(
    archive: str | Path = DEFAULT_ARCHIVE, *, tls: Path | None = None,
) -> Iterator[tuple[str, str]]:
    """Yield (endpoint, token) from the extracted archive and reap the child on exit.

    Optional tls is a private, empty directory path. The context generates an
    ephemeral loopback pair there. Its caller owns cleanup of that directory.
    """
    with tempfile.TemporaryDirectory(prefix="ehx-worker-test-") as tmp:
        folder = Path(tmp)
        _unpack(Path(archive), folder)
        token = secrets.token_urlsafe(48)
        if tls is not None:
            tls = tls.resolve()
            subprocess.run(
                [sys.executable, "-I", "-B", "worker_private.py", "pair", "--worker-ip", "127.0.0.1",
                 "--output", str(tls)], cwd=folder, stdout=subprocess.DEVNULL, check=True, timeout=40,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            token = (tls / "core/worker.token").read_text(encoding="ascii").strip()
            _require((tls / "pc/worker.token").read_text(encoding="ascii").strip() == token, "Token mismatch")
        with subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", "-c", _BOOT], cwd=folder,
            stdin=subprocess.PIPE, text=True, encoding="utf-8", stdout=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            try:
                process.stdin.write(json.dumps({"token": token, "tls": str(tls / "pc") if tls else None}) + "\n")
                process.stdin.flush()
                start = monotonic()
                ready = folder / ".ready"
                while not ready.exists():
                    _require(process.poll() is None, "Worker failed to start")
                    _require(monotonic() - start < 15, "Startup timeout")
                    sleep(0.03)
                port = int(ready.read_text(encoding="ascii"))
                yield f"{'https' if tls else 'http'}://127.0.0.1:{port}", token
            finally:
                process.stdin.close()
                try:
                    code = process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
                    raise RuntimeError("Worker required forced termination") from None
                _require(code == 0, "Worker exited abnormally")


def _check_boundaries(endpoint: str, token: str) -> dict:
    """Negative fixtures addressed only to the loopback server just started."""
    port = urlsplit(endpoint).port
    results = {}
    for label, credential, method, route, wanted in (
        ("bad_token", secrets.token_urlsafe(40), "GET", "/v1/health", 401),
        ("health", token, "GET", "/v1/health", 200),
        ("unsupported_capability", token, "POST", "/v1/jobs", 400),
    ):
        connection = HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            connection.request(
                method, route, b'{"capability":"invalid.fixture"}' if method == "POST" else None,
                {"Authorization": f"Bearer {credential}", "Content-Type": "application/json"},
            )
            response = connection.getresponse()
            payload = json.loads(response.read(65536))
            _require(response.status == wanted, f"Unexpected HTTP result for {label}")
            results[label] = response.status
            if label == "health":
                _require(payload["status"] == "ready", "Worker not ready")
            elif label == "unsupported_capability":
                _require(payload["error"]["code"] == label, "Wrong protocol rejection")
        finally:
            connection.close()
    return results


async def _exercise(endpoint: str, token: str, tls: Path | None = None) -> dict:
    from custom_components.effihavex_ai.ehx_core.compute import DatasetFeature, DatasetPurpose, DatasetSnapshot
    from custom_components.effihavex_ai.worker_bridge import WorkerBridge
    from custom_components.effihavex_ai.worker_client import (
        RemoteWorkerTLS, SeriesSummary, WorkerClient, WorkerIncompatible, WorkerStale, WorkerUnavailable,
    )

    identity = None
    if tls:
        core = tls / "core"
        identity = RemoteWorkerTLS(core / "ca.pem", core / "client.pem", core / "client.key")
    client = WorkerClient(endpoint, token, remote_tls=identity)
    bridge = WorkerBridge(client)
    began = perf_counter()
    health = await bridge.async_health()
    _require(health is not None and health.dataset_scope == bool(tls), "Unexpected negotiated scope")
    _require((await client.health()).worker_instance == health.worker_instance, "Heartbeat mismatch")
    health_ms = round(1000 * (perf_counter() - began), 3)
    revision = lambda: "observer-fixture"
    values = (0.0, 4.25, 4.75, 9.0)
    start = perf_counter()
    if tls:
        dataset = DatasetSnapshot.from_rows(
            purpose=DatasetPurpose.SUMMARY, features=(DatasetFeature.DAILY_IMPORT_KWH,),
            rows=((v,) for v in values), source_id="fixture", pseudonym_key=secrets.token_bytes(32),
        )
        ticket = await client.submit_dataset_summary(dataset, current_revision=revision)
    else:
        ticket = await client.submit_summary(values, current_revision=revision)
    states = []
    async with asyncio.timeout(12):
        while True:
            status = await client.poll(ticket, current_revision=revision)
            if not states or states[-1] != status.state:
                states.append(status.state)
            if status.state == "succeeded":
                break
            _require(status.state in ("running", "queued"), "Summary job failed")
            await asyncio.sleep(0.05)
    job_ms = round(1000 * (perf_counter() - start), 3)
    _require(status.result == SeriesSummary(4, 0.0, 9.0, 4.5), "Summary arithmetic mismatch")
    try:
        await client.poll(ticket, current_revision=lambda: "changed")
    except WorkerStale:
        pass
    else:
        raise RuntimeError("Revision mismatch not rejected")
    result = {
        "engine_version": health.engine_version, "api_version": health.api_version,
        "wire_schema_version": health.schema_version, "dataset_scope": health.dataset_scope,
        "negotiation_and_heartbeat_ms": health_ms, "job_ms": job_ms, "poll_states": states,
        "summary": asdict(status.result), "stale_result_rejected": True,
    }
    if tls:
        try:
            await client.submit_summary(values, current_revision=revision)
        except WorkerIncompatible:
            result["unscoped_input_rejected"] = True
        else:
            raise RuntimeError("mTLS scope check failed")
        try:
            await WorkerClient(endpoint, secrets.token_urlsafe(48), remote_tls=identity).health()
        except WorkerUnavailable:
            result["bad_token_rejected"] = True
        else:
            raise RuntimeError("Invalid token accepted")
        try:
            unpaired = ssl.create_default_context(cafile=str(core / "ca.pem"))
            unpaired.minimum_version = ssl.TLSVersion.TLSv1_2
            await WorkerClient(endpoint, token, ssl_context=unpaired).health()
        except WorkerUnavailable:
            result["no_client_certificate_rejected"] = True
        else:
            raise RuntimeError("Unpaired client accepted")
    else:
        calibrated = await bridge.async_calibrate_thermal(
            [(20.0, 5.0, 3.0, 1.0), (20.0, 5.0, 0.0, 1.0),
             (19.25, 10.0, 4.0, 1.0), (19.7875, 0.0, 1.0, 1.0)],
            current_revision=revision,
        )
        _require(calibrated.source == "tier_b" and calibrated.result is not None
                 and calibrated.result.samples == 4, "Thermal job did not run on the worker")
        result["thermal_calibration"] = {
            "samples": calibrated.result.samples, "r": calibrated.result.resistance_c_per_kw,
            "c": calibrated.result.capacitance_kwh_per_c, "source": calibrated.source,
        }
    _require(bridge.status()["status"] == "connected", "Bridge status not connected")
    result["bridge_status"] = "connected"
    return result


def _foreground_trial(archive: Path, keys: Path) -> dict:
    """Test actual foreground serve, on POSIX only, with the freshly created loopback identity."""
    _require(sys.platform == "linux", "The foreground trial requires Linux signal semantics")
    pc = keys / "pc"
    _require(json.loads((pc / "peer.json").read_bytes())["ip"] == "127.0.0.1", "Loopback required")
    with tempfile.TemporaryDirectory(prefix="ehx-serve-") as tmp:
        folder = Path(tmp)
        _unpack(archive, folder)
        token = (keys / "core/worker.token").read_text(encoding="ascii").strip()
        log = folder / ".stderr"
        with log.open("xb") as diagnostics, subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", "worker_private.py", "serve", "--pc", str(pc)],
            cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=diagnostics,
        ) as process:
            try:
                # Never contact a pre-existing endpoint if our own bind failed.
                started = monotonic()
                while b"is ready." not in log.read_bytes():
                    _require(process.poll() is None, "PC launch failed or loopback port 8765 busy")
                    _require(monotonic() - started < 15, "PC launch timed out")
                    sleep(0.03)
                _require(process.poll() is None, "PC worker no longer active")
                report = asyncio.run(_exercise("https://127.0.0.1:8765", token, keys))
            finally:
                if process.poll() is None:
                    process.terminate()
                try:
                    code = process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
                    raise RuntimeError("PC worker required forced termination") from None
            _require(code == 0, "PC worker did not handle SIGTERM")
            return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--mtls", action="store_true", help="Also test pairing with local OpenSSL")
    parser.add_argument("--serve", action="store_true", help="Also test the PC launcher on Linux loopback TCP 8765")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    report = {
        "version": VERSION, "archive": args.archive.name, "sha256": sha256(args.archive.read_bytes()).hexdigest(),
        "utc_start": datetime.now(UTC).isoformat(), "python": sys.version.split()[0], "platform": sys.platform,
        "scope": "isolated PC ZIP, loopback only, synthetic inputs", "mtls": "NOT RUN",
    }
    with worker_process(args.archive) as (endpoint, token):
        report["http"] = _check_boundaries(endpoint, token)
        report["local"] = asyncio.run(_exercise(endpoint, token))
    if args.mtls or args.serve:
        with tempfile.TemporaryDirectory(prefix="ehx-keys-") as directory:
            keys = Path(directory) / "pair"
            with worker_process(args.archive, tls=keys) as (endpoint, token):
                report["mtls"] = asyncio.run(_exercise(endpoint, token, keys))
            if args.serve:
                report["launcher"] = _foreground_trial(args.archive, keys)
    report.update(clean_shutdown=True, status="PASS", utc_end=datetime.now(UTC).isoformat())
    output = json.dumps(report, indent=2, allow_nan=False)
    print(output)
    if args.report:
        with args.report.open("x", encoding="utf-8") as file:
            file.write(output + "\n")


if __name__ == "__main__":
    main()
