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
VERSION = "0.11.0-alpha.12"
DEFAULT_ARCHIVE = ROOT / "dist" / "worker-trial" / VERSION / f"effihavex-worker-0.4.6-pc-{VERSION}-r3.zip"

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
    archive: str | Path = DEFAULT_ARCHIVE, *, tls: Path | None = None, pair_wsl: bool = False,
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
            interpreter, output = [sys.executable], str(tls)
            if pair_wsl:
                _require(sys.platform == "win32", "WSL pairing requires Windows")
                wsl = ["wsl.exe", "-d", "Ubuntu", "--exec"]
                output = subprocess.check_output(
                    [*wsl, "wslpath", "-u", str(tls)], timeout=15, text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                ).strip()
                _require(output.startswith("/"), "Invalid WSL fixture path")
                interpreter = [*wsl, "python3"]
            subprocess.run(
                [*interpreter, "-I", "-B", "worker_private.py", "pair", "--worker-ip", "127.0.0.1",
                 "--output", output], cwd=folder, stdout=subprocess.DEVNULL, check=True, timeout=40,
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
        day = DatasetSnapshot.from_rows(
            purpose=DatasetPurpose.SUMMARY, features=(DatasetFeature.DAILY_IMPORT_KWH,),
            rows=((9.0,),), source_id="fixture", pseudonym_key=secrets.token_bytes(32),
        )
        ticket = await client.submit_dataset_summary(day, current_revision=revision, lifetime=12.0)
        async with asyncio.timeout(10):
            while True:
                status = await client.poll(ticket, current_revision=revision)
                if status.state == "succeeded":
                    break
                _require(status.state in ("running", "queued"), "Daily job failed")
                await asyncio.sleep(.05)
        _require(status.result == SeriesSummary(1, 9.0, 9.0, 9.0), "Daily import mismatch")
        result["daily_import"] = asdict(status.result)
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
        # Exercise remote_import_forecast when advertised (r3), or confirm clean refusal on r2.
        from custom_components.effihavex_ai.ehx_core.import_forecast import (
            REMOTE_IMPORT_FORECAST_CAPABILITY,
            QualifiedImportDay,
            RemoteImportForecastRequest,
            RemoteImportForecastResult,
        )
        req_fc = RemoteImportForecastRequest.from_qualified(
            [
                QualifiedImportDay("2026-01-01", 10, 3, "history"),
                QualifiedImportDay("2026-01-02", 12, 4, "history"),
                QualifiedImportDay("2026-01-03", 14, 5, "history"),
                QualifiedImportDay("2026-01-04", 16, 6, "history"),
            ],
            target_date="2026-01-05",
            pseudonym_key=secrets.token_bytes(32),
        )
        if REMOTE_IMPORT_FORECAST_CAPABILITY in health.capabilities:
            fc_ticket = await client.submit_remote_import_forecast(req_fc, current_revision=revision)
            async with asyncio.timeout(10):
                while True:
                    fc_status = await client.poll(fc_ticket, current_revision=revision)
                    if fc_status.state == "succeeded":
                        break
                    _require(fc_status.state in ("running", "queued"), "Remote forecast job failed")
                    await asyncio.sleep(0.05)
            _require(isinstance(fc_status.result, RemoteImportForecastResult), "Invalid remote forecast result")
            _require(fc_status.result.rows_used == 4 and abs(fc_status.result.predicted_kwh - 13.0) < 1e-6,
                     "Remote forecast arithmetic mismatch")
            result["remote_import_forecast"] = {
                "supported": True, "rows_used": fc_status.result.rows_used,
                "predicted_kwh": fc_status.result.predicted_kwh,
            }
        else:
            try:
                await client.submit_remote_import_forecast(req_fc, current_revision=revision)
            except WorkerIncompatible:
                result["remote_import_forecast"] = {"supported": False, "refused_before_send": True}
            else:
                raise RuntimeError("Older worker unexpectedly accepted remote_import_forecast")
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


def _client_test(endpoint: str, token: str, keys: Path | None = None) -> dict:
    # Selector sockets avoid Proactor's spurious WinError 10054 traceback on
    # an expected negative TLS handshake without a client certificate.
    if sys.platform == "win32":
        return asyncio.run(_exercise(endpoint, token, keys), loop_factory=asyncio.SelectorEventLoop)
    return asyncio.run(_exercise(endpoint, token, keys))


def _foreground_trial(archive: Path, keys: Path) -> dict:
    """Test the packaged foreground command with the freshly created loopback identity."""
    _require(sys.platform in ("linux", "win32"), "Foreground trial supports Windows and Linux")
    # Avoid the Windows venv launcher process. Always own the actual listening PID.
    executable = sys._base_executable if sys.platform == "win32" else sys.executable
    pc = keys / "pc"
    _require(json.loads((pc / "peer.json").read_bytes())["ip"] == "127.0.0.1", "Loopback required")
    with tempfile.TemporaryDirectory(prefix="ehx serve ") as tmp:
        folder = Path(tmp)
        _unpack(archive, folder)
        # A misquoted command on Windows may print a syntax error and still
        # exit 0. Check the regular (non-isolated) launcher without any keys.
        empty = folder / "missing files"
        empty.mkdir()
        (empty / "peer.json").write_text(json.dumps({"ip": "127.0.0.1", "client_pin": "0"*64}), encoding="ascii")
        failed = subprocess.run(
            [sys.executable, "-B", "worker_private.py", "serve", "--pc", str(empty)],
            cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        _require(failed.returncode == 2 and b"Cannot start the worker listener" in failed.stderr,
                 "Launcher did not propagate the missing-key error")
        token = (keys / "core/worker.token").read_text(encoding="ascii").strip()
        log = folder / ".stderr"
        with log.open("xb") as diagnostics, subprocess.Popen(
            [executable, "-I", "-S", "-B", "worker_private.py", "serve", "--pc", str(pc)],
            cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=diagnostics,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            try:
                # Never contact a pre-existing endpoint if our own bind failed.
                started = monotonic()
                while b"is ready." not in log.read_bytes():
                    _require(process.poll() is None, "PC launch failed or loopback port 8765 busy")
                    _require(monotonic() - started < 15, "PC launch timed out")
                    sleep(0.03)
                _require(process.poll() is None, "PC worker no longer active")
                report = _client_test("https://127.0.0.1:8765", token, keys)
                report["missing_keys_rejected"] = True
            finally:
                if process.poll() is None:
                    process.terminate()
                try:
                    code = process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
                    raise RuntimeError("PC worker required forced termination") from None
            if sys.platform == "win32":
                _require(code == 1, "Unexpected TerminateProcess status")
                report["shutdown"] = "TerminateProcess (Ctrl+C not tested)"
            else:
                _require(code == 0, "PC worker did not handle SIGTERM")
                report["shutdown"] = "SIGTERM"
            return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--mtls", action="store_true", help="Also test pairing with local OpenSSL")
    parser.add_argument("--serve", action="store_true", help="Also test the PC launcher on loopback TCP 8765")
    parser.add_argument("--pair-wsl", action="store_true", help="Use Ubuntu's OpenSSL only for Windows fixture pairing")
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
        report["local"] = _client_test(endpoint, token)
    if args.mtls or args.serve or args.pair_wsl:
        report["pairing"] = "WSL Ubuntu" if args.pair_wsl else "native"
        with tempfile.TemporaryDirectory(prefix="ehx keys ") as directory:
            keys = Path(directory) / "pair"
            with worker_process(args.archive, tls=keys, pair_wsl=args.pair_wsl) as (endpoint, token):
                report["mtls"] = _client_test(endpoint, token, keys)
            if args.serve:
                report["launcher"] = _foreground_trial(args.archive, keys)
    report.update(clean_shutdown=not (args.serve and sys.platform == "win32"), status="PASS",
                  utc_end=datetime.now(UTC).isoformat())
    output = json.dumps(report, indent=2, allow_nan=False)
    print(output)
    if args.report:
        with args.report.open("x", encoding="utf-8") as file:
            file.write(output + "\n")


if __name__ == "__main__":
    main()
