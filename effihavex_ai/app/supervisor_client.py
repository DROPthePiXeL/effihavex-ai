"""Strict read-only Home Assistant Supervisor REST + WebSocket adapter (pure stdlib).

Zero third-party dependencies. Never calls HA services or mutating endpoints.
Includes an explicit deterministic ``DemoHaDataSource`` for offline local runs
and tests; live ``supervisor`` mode never falls back to demo data silently.
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha1
import json
from math import isfinite, pi, sin
import os
import re
import socket
import ssl
import struct
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from ehx_core.solar import SolarSite, interval_has_daylight
from ehx_core.temporal import TimeInterval, as_utc

ALLOWED_REST_PATTERNS = (
    re.compile(r"^/config$"),
    re.compile(r"^/states$"),
    re.compile(r"^/states/[a-z0-9_]+\.[a-z0-9_]+$"),
)

# Only the argument shapes used by this reader. The envelope (id, type,
# authentication) is constructed exclusively by the adapter.
_WS_FIELDS = {
    "energy/get_prefs": frozenset(),
    "weather/subscribe_forecast": frozenset({"entity_id", "forecast_type"}),
    "config/entity_registry/list": frozenset(),
    "config/label_registry/list": frozenset(),
    "recorder/get_statistics_metadata": frozenset({"statistic_ids"}),
    "recorder/statistics_during_period": frozenset({"statistic_ids", "start_time", "end_time", "period", "types"}),
}
ALLOWED_WS_COMMANDS = frozenset(_WS_FIELDS)

_WS_MAGIC = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_CHUNK_DAYS = 14


class ReadOnlyViolationError(PermissionError):
    """Raised whenever code attempts a non-read-only HA REST or WS operation."""


class SupervisorApiError(RuntimeError):
    """Raised on Supervisor REST/WS connectivity, auth, or protocol failure."""


class HaDataSource(Protocol):
    """Read-only interface consumed by the MVP pipeline."""

    is_demo: bool

    def get_config(self) -> dict[str, Any]: ...
    def get_energy_prefs(self) -> dict[str, Any]: ...
    def get_label_registry(self) -> list[dict[str, Any]]: ...
    def get_entity_registry(self) -> list[dict[str, Any]]: ...
    def get_statistics_metadata(self, statistic_ids: list[str]) -> dict[str, dict[str, Any]]: ...
    def get_hourly_statistics(
        self,
        statistic_ids: list[str],
        start: datetime,
        end: datetime,
    ) -> dict[str, list[dict[str, Any]]]: ...


def assert_rest_allowed(path: str) -> str:
    clean = "/" + path.removeprefix("/") if type(path) is str else ""
    if not any(pattern.fullmatch(clean) for pattern in ALLOWED_REST_PATTERNS):
        raise ReadOnlyViolationError("REST path forbidden in L0 read-only mode")
    return clean


def assert_ws_command_allowed(command_type: str) -> str:
    if type(command_type) is not str or command_type not in ALLOWED_WS_COMMANDS:
        raise ReadOnlyViolationError("WebSocket command forbidden in L0 read-only mode")
    return command_type


def _final_ws_request(index: int, command: tuple[str, dict[str, Any]]) -> dict[str, Any]:
    """Freeze and check the complete outbound payload before opening a socket."""
    if not isinstance(command, tuple) or len(command) != 2 or type(command[1]) is not dict:
        raise ReadOnlyViolationError("Invalid L0 request")
    name = assert_ws_command_allowed(command[0])
    fields = command[1].copy()
    if fields.keys() != _WS_FIELDS[name]:
        raise ReadOnlyViolationError("Unsupported L0 request fields")
    for field, value in fields.items():
        if field in ("statistic_ids", "types"):
            if type(value) is not list:
                raise ReadOnlyViolationError("Invalid L0 list")
            values = value.copy()
            if not values or any(type(v) is not str or not v.strip() for v in values):
                raise ReadOnlyViolationError("Invalid L0 list items")
            fields[field] = values
        elif type(value) is not str or not value:
            raise ReadOnlyViolationError("Invalid L0 parameter")
    if name == "weather/subscribe_forecast" and (
        not re.fullmatch(r"weather\.[a-z0-9_]+", fields["entity_id"]) or
        fields["forecast_type"] not in ("hourly", "daily")
    ):
        raise ReadOnlyViolationError("Unsupported L0 weather request")
    if name == "recorder/statistics_during_period" and (
        fields["period"] != "hour" or not set(fields["types"]) <= {"sum", "state", "mean"}
    ):
        raise ReadOnlyViolationError("Unsupported L0 statistics query")
    return {**fields, "id": index, "type": name}


def chunk_time_range(start: datetime, end: datetime, *, max_days: int = _MAX_CHUNK_DAYS) -> list[tuple[datetime, datetime]]:
    s = as_utc(start)
    e = as_utc(end)
    if s >= e:
        return []
    step = timedelta(days=max(1, max_days))
    chunks: list[tuple[datetime, datetime]] = []
    cur = s
    while cur < e:
        nxt = min(e, cur + step)
        chunks.append((cur, nxt))
        cur = nxt
    return chunks


def _epoch_seconds(value: Any) -> float:
    """Recorder fields may be epoch milliseconds or already in UTC seconds."""
    stamp = float(value)
    if not isfinite(stamp):
        raise ValueError("Invalid statistic time")
    return stamp / 1000.0 if stamp >= 1e12 else stamp


class _MinimalWebSocket:
    """Tiny RFC 6455 text-frame client using Python stdlib sockets only."""

    def __init__(self, url: str, *, timeout_s: float = 15.0) -> None:
        parsed = urlparse(url)
        if parsed.scheme not in ("ws", "wss") or not parsed.hostname:
            raise SupervisorApiError(f"Invalid WebSocket URL: {url}")
        self._port = parsed.port or (443 if parsed.scheme == "wss" else 80)
        self._host = parsed.hostname
        self._path = parsed.path or "/"
        if parsed.query:
            self._path += f"?{parsed.query}"
        raw_sock = socket.create_connection((self._host, self._port), timeout=timeout_s)
        raw_sock.settimeout(timeout_s)
        if parsed.scheme == "wss":
            ctx = ssl.create_default_context()
            self._sock: socket.socket = ctx.wrap_socket(raw_sock, server_hostname=self._host)
        else:
            self._sock = raw_sock
        self._buf = bytearray()
        self._handshake()

    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise SupervisorApiError("WebSocket connection closed unexpectedly")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def _handshake(self) -> None:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        expected = base64.b64encode(sha1((key + _WS_MAGIC).encode("ascii")).digest()).decode("ascii")
        host_hdr = f"{self._host}:{self._port}" if self._port not in (80, 443) else self._host
        req = (
            f"GET {self._path} HTTP/1.1\r\n"
            f"Host: {host_hdr}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.sendall(req.encode("ascii"))
        while b"\r\n\r\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise SupervisorApiError("WebSocket handshake closed before headers")
            self._buf.extend(chunk)
        sep = self._buf.index(b"\r\n\r\n")
        header_block = bytes(self._buf[:sep]).decode("latin-1")
        del self._buf[: sep + 4]
        status_line = header_block.splitlines()[0] if header_block else ""
        if "101" not in status_line:
            raise SupervisorApiError(f"WebSocket handshake failed: {status_line}")
        headers: dict[str, str] = {}
        for line in header_block.splitlines()[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        if headers.get("sec-websocket-accept") != expected:
            raise SupervisorApiError("WebSocket handshake accept mismatch")

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        mask = os.urandom(4)
        header = bytearray([0x80 | opcode])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        header.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + masked)

    def send_json(self, obj: dict[str, Any]) -> None:
        self._send_frame(0x1, json.dumps(obj, separators=(",", ":")).encode("utf-8"))

    def recv_json(self) -> dict[str, Any]:
        chunks: list[bytes] = []
        while True:
            b0, b1 = self._recv_exact(2)
            fin = bool(b0 & 0x80)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            if length > 32 * 1024 * 1024:
                raise SupervisorApiError("WebSocket frame exceeds 32 MiB safety cap")
            mask_key = self._recv_exact(4) if masked else b""
            data = self._recv_exact(length)
            if masked:
                data = bytes(b ^ mask_key[i & 3] for i, b in enumerate(data))
            if opcode == 0x8:
                raise SupervisorApiError("WebSocket closed by server")
            if opcode == 0x9:
                self._send_frame(0xA, data)
                continue
            if opcode == 0xA:
                continue
            chunks.append(data)
            if fin:
                break
        return json.loads(b"".join(chunks).decode("utf-8"))

    def close(self) -> None:
        try:
            self._send_frame(0x8, b"")
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass

    def __enter__(self) -> _MinimalWebSocket:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class SupervisorHaClient:
    """Strictly read-only client for Home Assistant via Supervisor proxy."""

    is_demo = False

    def __init__(
        self,
        *,
        token: str | None = None,
        rest_base: str = "http://supervisor/core/api",
        ws_url: str = "ws://supervisor/core/websocket",
        timeout_s: float = 15.0,
        rest_opener: Any = None,
        ws_factory: Any = None,
        on_denial: Callable[[], None] | None = None,
    ) -> None:
        self._token = token if token is not None else os.environ.get("SUPERVISOR_TOKEN", "")
        if not self._token:
            raise SupervisorApiError("SUPERVISOR_TOKEN is missing; cannot connect to HA Supervisor API")
        self._rest_base = rest_base.rstrip("/")
        self._ws_url = ws_url
        self._timeout_s = timeout_s
        self._rest_opener = rest_opener or urlopen
        self._ws_factory = ws_factory or (lambda url: _MinimalWebSocket(url, timeout_s=timeout_s))
        self._on_denial = on_denial

    def rest_get(self, path: str) -> Any:
        try:
            safe_path = assert_rest_allowed(path)
        except ReadOnlyViolationError:
            if self._on_denial:
                self._on_denial()
            raise
        req = Request(
            f"{self._rest_base}{safe_path}",
            method="GET",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with self._rest_opener(req, timeout=self._timeout_s) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (HTTPError, URLError, OSError, TimeoutError, ValueError) as exc:
            raise SupervisorApiError(f"Supervisor REST GET {safe_path} failed: {exc}") from exc

    def ws_call(self, command_type: str, **kwargs: Any) -> Any:
        return self.ws_call_batch([(command_type, kwargs)])[0]

    def ws_call_batch(self, commands: list[tuple[str, dict[str, Any]]]) -> list[Any]:
        """Run several allowlisted read-only WS commands over a single socket."""
        try:
            payloads = [_final_ws_request(i, cmd) for i, cmd in enumerate(commands, start=1)]
        except ReadOnlyViolationError:
            if self._on_denial:
                self._on_denial()  # One redacted count per blocked request or batch.
            raise
        if not payloads:
            return []
        with self._ws_factory(self._ws_url) as ws:
            hello = ws.recv_json()
            if hello.get("type") != "auth_required":
                raise SupervisorApiError(f"Unexpected WS greeting: {hello.get('type')}")
            ws.send_json({"type": "auth", "access_token": self._token})
            auth_res = ws.recv_json()
            if auth_res.get("type") != "auth_ok":
                raise SupervisorApiError(f"Supervisor WS auth failed: {auth_res.get('message', auth_res.get('type'))}")
            results: list[Any] = []
            for payload in payloads:
                ws.send_json(payload)
                reply = ws.recv_json()
                if not reply.get("success", False):
                    err = reply.get("error") or {}
                    raise SupervisorApiError(f"WS command {payload['type']} failed: {err.get('message', err)}")
                if payload["type"] == "weather/subscribe_forecast":
                    # Consume only the initial forecast. Closing this socket ends the subscription.
                    event = ws.recv_json()
                    body = event.get("event") or {}
                    if (event.get("type") != "event" or event.get("id") != payload["id"] or
                            not isinstance(body, dict) or body.get("type") != payload["forecast_type"]):
                        raise SupervisorApiError("Unexpected weather event")
                    results.append(body.get("forecast"))
                else:
                    results.append(reply.get("result"))
            return results

    def get_context_states(self) -> list[dict[str, Any]]:
        rows = self.rest_get("/states")
        return rows if isinstance(rows, list) else []

    def get_weather_forecast(self, entity_id: str, forecast_type: str) -> list[dict]:
        rows = self.ws_call("weather/subscribe_forecast", entity_id=entity_id, forecast_type=forecast_type)
        return [r for r in rows[:240] if isinstance(r, dict)] if isinstance(rows, list) else []

    def get_config(self) -> dict[str, Any]:
        data = self.rest_get("/config")
        return data if isinstance(data, dict) else {}

    def get_energy_prefs(self) -> dict[str, Any]:
        res = self.ws_call("energy/get_prefs")
        return res if isinstance(res, dict) else {}

    def get_label_registry(self) -> list[dict[str, Any]]:
        res = self.ws_call("config/label_registry/list")
        return res if isinstance(res, list) else []

    def get_entity_registry(self) -> list[dict[str, Any]]:
        res = self.ws_call("config/entity_registry/list")
        return res if isinstance(res, list) else []

    def get_statistics_metadata(self, statistic_ids: list[str]) -> dict[str, dict[str, Any]]:
        requested = {s for s in statistic_ids if isinstance(s, str) and s.strip()}
        if not requested:
            return {}
        rows = self.ws_call("recorder/get_statistics_metadata", statistic_ids=sorted(requested))
        if not isinstance(rows, list):
            return {}
        return {r["statistic_id"]: r for r in rows if isinstance(r, dict)
                and isinstance(r.get("statistic_id"), str) and r["statistic_id"] in requested}

    def get_hourly_statistics(
        self,
        statistic_ids: list[str],
        start: datetime,
        end: datetime,
    ) -> dict[str, list[dict[str, Any]]]:
        return self._hourly_rows(statistic_ids, start, end, ["sum", "state", "mean"])

    def get_hourly_prices(self, statistic_ids: list[str], start: datetime, end: datetime) -> dict:
        """Only time-weighted observed price means, never cumulative energy or last price."""
        return self._hourly_rows(statistic_ids, start, end, ["mean"])

    def _hourly_rows(self, statistic_ids: list[str], start: datetime, end: datetime,
                     fields: list[str]) -> dict[str, list[dict[str, Any]]]:
        clean_ids = sorted({sid for sid in statistic_ids if isinstance(sid, str) and sid.strip()})
        if not clean_ids:
            return {}
        chunks = chunk_time_range(start, end, max_days=_MAX_CHUNK_DAYS)
        if not chunks:
            return {}
        commands = [
            (
                "recorder/statistics_during_period",
                {
                    "start_time": c_start.isoformat(),
                    "end_time": c_end.isoformat(),
                    "statistic_ids": clean_ids,
                    "period": "hour",
                    "types": fields,
                },
            )
            for c_start, c_end in chunks
        ]
        merged: dict[str, dict[float, dict[str, Any]]] = {sid: {} for sid in clean_ids}
        for batch in self.ws_call_batch(commands):
            if not isinstance(batch, dict):
                continue
            for sid, rows in batch.items():
                if sid not in merged or not isinstance(rows, list):
                    continue
                for row in rows:
                    if not isinstance(row, dict) or "start" not in row:
                        continue
                    try:
                        ts = _epoch_seconds(row["start"])
                        stop = _epoch_seconds(row["end"]) if "end" in row else ts + 3600
                    except (TypeError, ValueError, OverflowError):
                        continue
                    if stop - ts == 3600:
                        merged[sid][ts] = {**row, "start": ts, "end": stop}
        return {sid: [rows[t] for t in sorted(rows)] for sid, rows in merged.items()}


@dataclass(frozen=True, slots=True)
class DemoHaDataSource:
    """Explicit 56-day synthetic HAOS dataset matching real pilot traits.

    Includes:
      - Primary import meter + near-duplicate import meter (~0.35% diff)
      - Export meter
      - PV inverter that sleeps naturally after sunset + 1 daytime telemetry gap
      - 56 days of realistic hourly load with weekday/weekend seasonality
    """

    end_time: datetime
    latitude_deg: float = 52.23
    longitude_deg: float = 21.01
    time_zone: str = "Europe/Warsaw"
    days: int = 56
    is_demo: bool = True

    def get_statistics_metadata(self, statistic_ids: list[str]) -> dict[str, dict[str, Any]]:
        return {
            sid: {"statistic_id": sid, "statistics_unit_of_measurement": "kWh",
                  "display_unit_of_measurement": "kWh", "has_sum": True, "unit_class": "energy"}
            for sid in statistic_ids
        }

    def get_config(self) -> dict[str, Any]:
        return {
            "time_zone": self.time_zone,
            "latitude": self.latitude_deg,
            "longitude": self.longitude_deg,
            "currency": "PLN",
            "version": "demo-mock",
        }

    def get_energy_prefs(self) -> dict[str, Any]:
        return {
            "energy_sources": [
                {
                    "type": "grid",
                    "flow_from": [{"stat_energy_from": "sensor.demo_grid_import_kwh"}],
                    "flow_to": [{"stat_energy_to": "sensor.demo_grid_export_kwh"}],
                },
                {
                    "type": "solar",
                    "stat_energy_from": "sensor.demo_pv_energy_kwh",
                },
            ]
        }

    def get_label_registry(self) -> list[dict[str, Any]]:
        return [
            {"label_id": "lbl_imp", "name": "EffiHavex import"},
            {"label_id": "lbl_exp", "name": "EffiHavex eksport"},
            {"label_id": "lbl_pv", "name": "EffiHavex PV"},
        ]

    def get_entity_registry(self) -> list[dict[str, Any]]:
        return [
            {"entity_id": "sensor.demo_grid_import_kwh", "labels": ["lbl_imp"], "original_name": "Demo Grid Import"},
            # Near-duplicate import meter (~0.35% difference) to prove deduplication.
            {"entity_id": "sensor.demo_grid_import_mirror_kwh", "labels": ["lbl_imp"], "original_name": "Demo Grid Import Mirror"},
            {"entity_id": "sensor.demo_grid_export_kwh", "labels": ["lbl_exp"], "original_name": "Demo Grid Export"},
            {"entity_id": "sensor.demo_pv_energy_kwh", "labels": ["lbl_pv"], "original_name": "Demo PV Inverter Energy"},
        ]

    def get_hourly_statistics(
        self,
        statistic_ids: list[str],
        start: datetime,
        end: datetime,
    ) -> dict[str, list[dict[str, Any]]]:
        s = as_utc(start).replace(minute=0, second=0, microsecond=0)
        e = as_utc(end).replace(minute=0, second=0, microsecond=0)
        site = SolarSite(self.latitude_deg, self.longitude_deg)
        out: dict[str, list[dict[str, Any]]] = {sid: [] for sid in statistic_ids}
        cum = {sid: 1000.0 for sid in statistic_ids}
        total_hours = max(0, int((e - s).total_seconds() // 3600))
        # Seed baseline row at s - 1h so first delta is exact.
        seed_start = s - timedelta(hours=1)
        for sid in statistic_ids:
            out[sid].append({
                "start": seed_start.timestamp(),
                "end": s.timestamp(),
                "state": round(cum[sid], 4),
                "sum": round(cum[sid], 4),
            })

        for h in range(total_hours):
            slot_start = s + timedelta(hours=h)
            slot_end = slot_start + timedelta(hours=1)
            day_idx = h // 24
            hour = slot_start.hour
            is_weekend = slot_start.weekday() >= 5

            # Realistic residential profile with diurnal + weekday/weekend pattern.
            base = 0.42 + 0.38 * sin(max(0.0, (hour - 6) / 17.0) * pi)
            evening = 0.95 if 17 <= hour <= 21 else (0.35 if 7 <= hour <= 9 else 0.0)
            weekend_shift = 0.22 if is_weekend and 9 <= hour <= 16 else 0.0
            # Deterministic small variation; mild outlier on day 14 so median beats mean/week-ago.
            jitter = ((day_idx * 7 + hour * 13) % 11 - 5) * 0.025
            spike = 2.6 if (day_idx in (14, 28, 42) and hour == 18) else 0.0
            imp_kwh = max(0.18, round(base + evening + weekend_shift + jitter + spike, 4))

            # Slight seasonal daylight PV curve; inverter sleeps at night (omitted rows).
            has_sun = interval_has_daylight(site, TimeInterval(slot_start, slot_end))
            pv_kwh = round(max(0.0, 2.2 * sin(max(0.0, (hour - 6) / 12.0) * pi) * (0.75 + 0.25 * ((day_idx * 5) % 4) / 3.0)), 4) if has_sun else 0.0
            exp_kwh = round(max(0.0, pv_kwh - imp_kwh * 0.55), 4) if has_sun else 0.0

            for sid in statistic_ids:
                if sid == "sensor.demo_grid_import_kwh":
                    delta = imp_kwh
                elif sid == "sensor.demo_grid_import_mirror_kwh":
                    # Mirror meter within ~0.35% of primary import meter.
                    delta = round(imp_kwh * (1.0035 if h % 2 == 0 else 0.9968), 4)
                elif sid == "sensor.demo_grid_export_kwh":
                    delta = exp_kwh
                elif sid == "sensor.demo_pv_energy_kwh":
                    # Simulate natural inverter night sleep (omit night rows) + 1 midday dropout.
                    if not has_sun:
                        continue
                    if day_idx == self.days - 3 and hour == 12:
                        continue
                    delta = pv_kwh
                else:
                    continue
                cum[sid] = round(cum[sid] + delta, 4)
                out[sid].append({
                    "start": slot_start.timestamp(),
                    "end": slot_end.timestamp(),
                    "state": cum[sid],
                    "sum": cum[sid],
                })
        return out
