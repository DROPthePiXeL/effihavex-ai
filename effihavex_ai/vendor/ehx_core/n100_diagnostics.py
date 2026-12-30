"""Lightweight N100 diagnostic counters and recursive secret/location sanitizer (pure stdlib)."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import re
from typing import Any

_SENSITIVE_KEY_RE = re.compile(
    r"(token|secret|password|passwd|api_key|private_key|tls_key|tls_cert|tls_ca|"
    r"cookie|auth|authorization|credential|latitude|longitude|location|gps|email|address)",
    re.IGNORECASE,
)
_URL_CREDS_RE = re.compile(r"(https?://)[^/@\s]+:[^/@\s]+@", re.IGNORECASE)
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-~+/]+=*", re.IGNORECASE)


def sanitize_diagnostic_value(value: Any) -> Any:
    """Recursively redact sensitive fields, URL credentials, and bearer tokens."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if _SENSITIVE_KEY_RE.search(key_str):
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = sanitize_diagnostic_value(v)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [sanitize_diagnostic_value(item) for item in value]
    if isinstance(value, str):
        cleaned = _URL_CREDS_RE.sub(r"\1[REDACTED]@", value)
        cleaned = _BEARER_RE.sub(r"\1[REDACTED]", cleaned)
        return cleaned
    return value


def sanitize_diagnostic_report(raw: dict[str, Any]) -> dict[str, Any]:
    """Return a JSON-safe, credential- and location-free copy of a diagnostic report."""
    out = sanitize_diagnostic_value(raw)
    return out if isinstance(out, dict) else {}


@dataclass(slots=True)
class RuntimeTelemetryCounters:
    """Bounded in-memory operational counters with negligible N100 overhead."""

    reloads: int = 0
    failed_requests: int = 0
    pressure_events: int = 0
    data_quality_events: int = 0
    forecast_durations_ms: deque[float] = field(default_factory=lambda: deque(maxlen=64))
    worker_durations_ms: deque[float] = field(default_factory=lambda: deque(maxlen=64))

    def record_forecast_ms(self, duration_ms: float) -> None:
        if duration_ms >= 0:
            self.forecast_durations_ms.append(round(float(duration_ms), 2))

    def record_worker_ms(self, duration_ms: float) -> None:
        if duration_ms >= 0:
            self.worker_durations_ms.append(round(float(duration_ms), 2))

    def as_dict(self) -> dict[str, Any]:
        def _stats(buf: deque[float]) -> dict[str, Any]:
            if not buf:
                return {"count": 0, "avg_ms": None, "max_ms": None}
            items = list(buf)
            return {
                "count": len(items),
                "avg_ms": round(sum(items) / len(items), 2),
                "max_ms": round(max(items), 2),
            }

        return {
            "reloads": self.reloads,
            "failed_requests": self.failed_requests,
            "pressure_events": self.pressure_events,
            "data_quality_events": self.data_quality_events,
            "forecast_timing": _stats(self.forecast_durations_ms),
            "worker_timing": _stats(self.worker_durations_ms),
        }
