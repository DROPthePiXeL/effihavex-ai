"""Authenticated private HTTP interface for the development worker."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import re
import socket
import ssl
import sys
import time
from collections import Counter
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from threading import BoundedSemaphore, Timer, active_count
from uuid import uuid4

from custom_components.effihavex_ai.ehx_core.compute_capability import MIB, ComputeCapabilityReport

from . import ENGINE_VERSION
from .protocol import (
    API_VERSION,
    CAPABILITIES,
    DATASET_SUMMARY_CAPABILITY,
    MAX_BODY_BYTES,
    SCHEMA_VERSION,
    JobRequest,
    ProtocolError,
    format_time,
    invalid,
    negotiate,
    parse_request_id,
    utc_now,
    validate_token,
)
from .scheduler import Scheduler

_LOG = logging.getLogger(__name__)
_HTTP_DEADLINE = 4.0
_IO_TIMEOUT = 2.0
_CONTENT_LENGTH = re.compile(r"[0-9]{1,6}")
_CERTIFICATE_DIGEST = re.compile(r"[a-fA-F0-9]{64}")
_PRIVATE_NETWORKS = tuple(
    ipaddress.IPv4Network(prefix)
    for prefix in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
_ARCHITECTURES = {
    "amd64": "x86_64", "x86_64": "x86_64", "x86": "x86", "i386": "x86", "i686": "x86",
    "arm64": "arm64", "aarch64": "arm64", "arm": "arm", "armv6l": "arm", "armv7l": "arm",
    "riscv64": "riscv64", "ppc64le": "ppc64le", "s390x": "s390x",
}


def _is_private_lan(address: ipaddress.IPv4Address) -> bool:
    return any(address in network for network in _PRIVATE_NETWORKS)


def _without_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON member.")
        result[key] = value
    return result


def _reject_constant(_value: str) -> object:
    raise ValueError("Non-finite JSON constant.")


def _interrupt_connection(connection: socket.socket) -> None:
    try:
        connection.shutdown(socket.SHUT_RDWR)
    except OSError:
        # The handler completed before its deadline timer was cancelled.
        return


def _peak_rss_bytes() -> int | None:
    if sys.platform not in {"linux", "darwin"}:
        return None
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak * 1024 if sys.platform == "linux" else peak


def _compute_health(report: ComputeCapabilityReport) -> dict[str, object]:
    memory = report.effective_memory_bytes
    return {
        "schema_version": report.schema_version,
        "hardware_class": report.hardware_class.value,
        "architecture": _ARCHITECTURES.get(report.architecture.lower(), "unknown"),
        "effective_cpu_cores": report.effective_cpu_cores,
        "effective_memory_mib": memory // MIB if memory is not None else None,
        "compute_thread_budget": report.compute_thread_budget,
        "accelerator_kind_counts": dict(Counter(item.kind.value for item in report.accelerators)),
    }


class WorkerServer(ThreadingHTTPServer):
    """Bounded HTTP server with no implicit public bind."""

    request_queue_size = 8
    daemon_threads = False

    def __init__(
        self,
        scheduler: Scheduler,
        token: str,
        *,
        bind: str = "127.0.0.1",
        port: int = 8765,
        tls_context: ssl.SSLContext | None = None,
        max_connections: int = 8,
        client_cert_sha256: str | None = None,
        same_host_peer: str | None = None,
        compute_capabilities: ComputeCapabilityReport | None = None,
    ) -> None:
        bind_ip = ipaddress.IPv4Address(bind)
        if not bind_ip.is_loopback and tls_context is None:
            raise ValueError("A non-loopback bind requires TLS.")
        if same_host_peer is not None and client_cert_sha256 is not None:
            raise ValueError("A same-host peer is incompatible with remote mutual TLS.")
        if client_cert_sha256 is not None:
            if (
                not isinstance(client_cert_sha256, str) or not _CERTIFICATE_DIGEST.fullmatch(client_cert_sha256)
                or not (bind_ip.is_loopback or _is_private_lan(bind_ip))
                or tls_context is None or tls_context.protocol != ssl.PROTOCOL_TLS_SERVER
                or tls_context.verify_mode != ssl.CERT_REQUIRED or tls_context.minimum_version < ssl.TLSVersion.TLSv1_2
                or tls_context.cert_store_stats()["x509_ca"] == 0
            ):
                raise ValueError("Remote mode requires a LAN bind, TLS 1.2+, client CA and a SHA-256 leaf pin.")
        elif not bind_ip.is_loopback:
            if not isinstance(same_host_peer, str) or not _is_private_lan(ipaddress.IPv4Address(same_host_peer)):
                raise ValueError("Non-loopback local TLS requires one explicit RFC1918 same-host peer.")
            if not (bind_ip.is_unspecified or _is_private_lan(bind_ip)):
                raise ValueError("Same-host TLS requires a private or wildcard bind address.")
            if (
                tls_context.protocol != ssl.PROTOCOL_TLS_SERVER or tls_context.verify_mode != ssl.CERT_NONE
                or tls_context.minimum_version < ssl.TLSVersion.TLSv1_2
            ):
                raise ValueError("Same-host peer restriction requires a local TLS 1.2+ server context.")
        elif same_host_peer is not None:
            raise ValueError("A same-host peer is only supported for non-loopback local TLS.")
        if not 1 <= max_connections <= 32:
            raise ValueError("Set the connection cap between 1 and 32.")
        self.token_digest = hashlib.sha256(validate_token(token)).digest()
        self.scheduler = scheduler
        self._compute_capabilities = compute_capabilities
        self.tls_context = tls_context
        self._same_host_peer = same_host_peer
        self._client_cert_digest = bytes.fromhex(client_cert_sha256) if client_cert_sha256 is not None else None
        self.dataset_scope = self._client_cert_digest is not None
        self.capabilities = (DATASET_SUMMARY_CAPABILITY,) if self.dataset_scope else CAPABILITIES
        self.worker_instance = str(uuid4())
        self._running_since = time.monotonic()
        self._max_connections = max_connections
        self._slots = BoundedSemaphore(max_connections)
        super().__init__((str(bind_ip), port), WorkerHandler)

    def server_bind(self) -> None:
        # The bind address is already numeric. Avoid HTTPServer's reverse lookup.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def process_request(self, request: socket.socket, client_address: tuple[str, int]) -> None:
        if self._same_host_peer is not None and client_address[0] != self._same_host_peer:
            self.shutdown_request(request)
            return
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request: socket.socket, client_address: tuple[str, int]) -> None:
        connection = request
        deadline: Timer | None = None
        try:
            connection.settimeout(_IO_TIMEOUT)
            if self.tls_context is not None:
                connection = self.tls_context.wrap_socket(
                    connection, server_side=True, do_handshake_on_connect=False
                )
            deadline = Timer(_HTTP_DEADLINE, _interrupt_connection, args=(connection,))
            deadline.daemon = True
            deadline.start()
            if isinstance(connection, ssl.SSLSocket):
                connection.do_handshake()
            if self._client_cert_digest is not None:
                peer = connection.getpeercert(binary_form=True) if isinstance(connection, ssl.SSLSocket) else None
                if not peer or not hmac.compare_digest(hashlib.sha256(peer).digest(), self._client_cert_digest):
                    return
            self.finish_request(connection, client_address)
        except OSError:
            # Normal disconnect, idle timeout or failed TLS handshake.
            return
        except Exception:
            self.handle_error(connection, client_address)
        finally:
            if deadline is not None:
                deadline.cancel()
            self.shutdown_request(connection)
            self._slots.release()

    def handle_error(self, request: socket.socket, client_address: tuple[str, int]) -> None:
        _LOG.error("Worker request failed.")

    def health(self) -> dict[str, object]:
        resources = self.scheduler.resources()
        resources.update(
            connection_capacity=self._max_connections,
            process_cpu_seconds=time.process_time(),
            process_peak_rss_bytes=_peak_rss_bytes(),
            process_threads=active_count(),
        )
        report: dict[str, object] = {
            "status": "ready" if resources["scheduler_available"] else "unavailable",
            "worker_instance": self.worker_instance,
            "api_version": API_VERSION,
            "schema_version": SCHEMA_VERSION,
            "engine_version": ENGINE_VERSION,
            "capabilities": list(self.capabilities),
            "worker_time": format_time(utc_now()),
            "uptime_seconds": time.monotonic() - self._running_since,
            "resources": resources,
        }
        if self.dataset_scope:
            report["scope"] = "minimized_dataset"
        if self._compute_capabilities is not None:
            report["compute_capabilities"] = _compute_health(self._compute_capabilities)
        return report


class WorkerHandler(BaseHTTPRequestHandler):
    server: WorkerServer
    server_version = "EffiHavexWorker"
    sys_version = ""

    def log_message(self, _format: str, *args: object) -> None:
        # Never log HTTP lines, credential headers, or job payloads.
        return

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self._write_error(HTTPStatus(code), "invalid_http", "Invalid HTTP request.")

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def _dispatch(self, method: str) -> None:
        try:
            self._authenticate()
            status, body = self._route(method)
        except ProtocolError as exc:
            self._write_error(exc.status, exc.code, str(exc))
        else:
            self._write_json(status, body)

    def _authenticate(self) -> None:
        headers = self.headers.get_all("Authorization", [])
        if len(headers) == 1 and headers[0].startswith("Bearer ") and len(headers[0]) <= 263:
            token = headers[0][7:].encode("latin-1")
            if hmac.compare_digest(self.server.token_digest, hashlib.sha256(token).digest()):
                return
        raise ProtocolError(
            HTTPStatus.UNAUTHORIZED, "unauthorized", "Valid worker credentials are required."
        )

    def _route(self, method: str) -> tuple[HTTPStatus, dict[str, object]]:
        if method == "GET" and self.path in {"/v1/health", "/v1/heartbeat"}:
            return HTTPStatus.OK, self.server.health()
        if method == "POST" and self.path == "/v1/negotiate":
            negotiate(self._read_json())
            return HTTPStatus.OK, self.server.health()
        if method == "POST" and self.path == "/v1/jobs":
            envelope = self._read_json()
            if isinstance(envelope, dict) and envelope.get("capability") not in self.server.capabilities:
                raise ProtocolError(
                    HTTPStatus.BAD_REQUEST, "unsupported_capability", "The requested job is unavailable in this scope."
                )
            request = JobRequest.parse(envelope, utc_now())
            result = self.server.scheduler.submit(request)
            result["worker_instance"] = self.server.worker_instance
            return HTTPStatus.ACCEPTED, result
        if method in {"GET", "DELETE"} and self.path.startswith("/v1/jobs/"):
            request_id = parse_request_id(self.path.removeprefix("/v1/jobs/"))
            result = self.server.scheduler.status(
                request_id, cancel=method == "DELETE", dataset_scope=self.server.dataset_scope,
            )
            result["worker_instance"] = self.server.worker_instance
            return HTTPStatus.OK, result
        raise ProtocolError(HTTPStatus.NOT_FOUND, "route_missing", "Worker endpoint is unavailable.")

    def _read_json(self) -> object:
        if self.headers.get_all("Transfer-Encoding"):
            raise invalid("Use a bounded Content-Length body.")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not _CONTENT_LENGTH.fullmatch(lengths[0]):
            raise invalid("Specify one valid Content-Length.")
        length = int(lengths[0])
        if not 1 <= length <= MAX_BODY_BYTES:
            raise ProtocolError(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "body_size", "The JSON body size is unsupported."
            )
        if self.headers.get_content_type() != "application/json":
            raise ProtocolError(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "media_type", "Send an application/json body."
            )
        payload = self.rfile.read(length)
        if len(payload) != length:
            raise invalid("The JSON body is incomplete.")
        try:
            return json.loads(
                payload.decode("utf-8"),
                object_pairs_hook=_without_duplicate_keys,
                parse_constant=_reject_constant,
            )
        except (ValueError, RecursionError) as exc:
            raise invalid("The body must be valid JSON.") from exc

    def _write_error(self, status: HTTPStatus, code: str, message: str) -> None:
        self._write_json(status, {"error": {"code": code, "message": message}})

    def _write_json(self, status: HTTPStatus, body: dict[str, object]) -> None:
        payload = json.dumps(body, allow_nan=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        if status == HTTPStatus.UNAUTHORIZED:
            self.send_header("WWW-Authenticate", "Bearer")
        if status == HTTPStatus.SERVICE_UNAVAILABLE:
            self.send_header("Retry-After", "1")
        self.end_headers()
        self.wfile.write(payload)
