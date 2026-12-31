"""Entrypoint for the standalone EffiHavex AI HAOS Add-on (L0 read-only + Ingress HTTP).

Zero heavy frameworks: pure Python stdlib ``ThreadingHTTPServer``.
Never silently falls back to demo data when running in ``supervisor`` mode.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import signal
import sys
import threading
from typing import Any

# Use the packaged core in development too. The Dockerfile copies it to /app.
_ADDON_DIR = Path(__file__).resolve().parent
_BUNDLED = _ADDON_DIR / "vendor"
if _BUNDLED.is_dir():
    sys.path.insert(0, str(_BUNDLED))
if str(_ADDON_DIR) not in sys.path:
    sys.path.insert(0, str(_ADDON_DIR))

from app import __version__ as ADDON_VERSION
from app.config import VALID_LANGUAGES, AddonConfig  # noqa: E402
from app.mvp_pipeline import run_mvp_cycle  # noqa: E402
from app.preferences import read_preference, read_tariffs, save_edit
from app.store import MvpStore
from app.resources import DEFAULTS, BudgetError, bounded_cycle, describe_capacity, worker_main  # noqa: E402
from app.supervisor_client import DemoHaDataSource, HaDataSource, SupervisorHaClient  # noqa: E402

_UI_DIR = _ADDON_DIR / "ui"
_STATIC_ASSETS: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/assets/tokens.css": ("tokens.css", "text/css; charset=utf-8"),
    "/assets/style.css": ("style.css", "text/css; charset=utf-8"),
    "/assets/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
    "/assets/resources.js": ("resources.js", "text/javascript; charset=utf-8"),
    "/assets/resources.css": ("resources.css", "text/css; charset=utf-8"),
    "/assets/advanced_rates.js": ("advanced_rates.js", "text/javascript; charset=utf-8"),
    "/assets/advanced_rates.css": ("advanced_rates.css", "text/css; charset=utf-8"),
    "/assets/learning.js": ("learning.js", "text/javascript; charset=utf-8"),
    "/assets/learning.css": ("learning.css", "text/css; charset=utf-8"),
    "/assets/media.js": ("media.js", "text/javascript; charset=utf-8"),
    "/assets/media.css": ("media.css", "text/css; charset=utf-8"),
    "/assets/rates.js": ("rates.js", "text/javascript; charset=utf-8"),
    "/assets/rates.css": ("rates.css", "text/css; charset=utf-8"),
    "/assets/insights.js": ("insights.js", "text/javascript; charset=utf-8"),
    "/assets/insights.css": ("insights.css", "text/css; charset=utf-8"),
    "/assets/outlook.js": ("outlook.js", "text/javascript; charset=utf-8"),
    "/assets/outlook.css": ("outlook.css", "text/css; charset=utf-8"),
    "/assets/planner.js": ("planner.js", "text/javascript; charset=utf-8"),
    "/assets/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
    "/assets/dashboard.css": ("dashboard.css", "text/css; charset=utf-8"),
    "/assets/home.js": ("home.js", "text/javascript; charset=utf-8"),
    "/assets/home.css": ("home.css", "text/css; charset=utf-8"),
    "/assets/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/assets/locales/pl.json": ("locales/pl.json", "application/json; charset=utf-8"),
    "/assets/locales/en.json": ("locales/en.json", "application/json; charset=utf-8"),
}
_MAX_SETTINGS_BODY_BYTES = 192 * 1024  # Up to two bounded local series of hourly rates.
_LOG = logging.getLogger("effihavex_addon")


def build_data_source(mode: str, config: AddonConfig, store: MvpStore) -> HaDataSource:
    if mode == "demo":
        return DemoHaDataSource(
            end_time=datetime.now(UTC).replace(minute=0, second=0, microsecond=0),
            latitude_deg=config.latitude_deg if config.latitude_deg is not None else 52.23,
            longitude_deg=config.longitude_deg if config.longitude_deg is not None else 21.01,
        )
    if mode == "supervisor":
        return SupervisorHaClient(on_denial=store.increment_denials)
    raise ValueError(f"Unsupported mode: {mode!r}")


def stale_snapshot(snapshot: dict[str, Any], reason: str) -> dict[str, Any]:
    """Retain dated evidence, never present cached predictions as current."""
    result = dict(snapshot)
    result.update(insights=None, outlook=None, tariff_comparison=None, price_entities=[],
                  media=None, media_candidates=[], learning=None, worker=None)
    result["availability"] = {**snapshot["availability"], "state": "stale", "reason": reason}
    result["tomorrow_forecast"] = {"status": "stale", "hourly": [], "total_p50_kwh": None}
    result["monthly_bill"] = {"status": "stale", "projected_month_bill": None}
    def age_rows(rows):
        return [{**row, "state": "stale"} if row.get("state") == "fresh" else row for row in rows]

    for key in ("sources", "home_candidates"):
        if key in snapshot:
            result[key] = age_rows(snapshot[key])
    if "home" in snapshot:
        result["home"] = {**snapshot["home"], "bindings": age_rows(snapshot["home"].get("bindings", []))}
    if "energy" in snapshot:
        profile = snapshot["energy"]
        result["energy"] = {**profile, "states": {
            key: "stale" if state == "fresh" else state for key, state in profile["states"].items()
        }}
    auto = snapshot["autonomy"]
    result["autonomy"] = {**auto, "readiness_gates": [
        {**g, "passed": False, "actual": False} if g["gate_id"] == "fresh_meter" else g
        for g in auto["readiness_gates"]
    ]}
    return result


class AddonState:
    def __init__(self, *, mode: str, config: AddonConfig, store: MvpStore, source: HaDataSource | None = None) -> None:
        self.mode = mode
        self.config = config
        self.store = store
        self._explicit_source = source
        self.capacity = describe_capacity(store.path)
        self.capacity["isolated"] = self.capacity["linux"] and source is None
        self._lock = threading.RLock()
        self.last_error: str | None = None
        previous = store.latest_run(mode, store.settings_revision(mode))
        self.latest = stale_snapshot(previous, "restart") if previous else None

    def history(self):
        return self.store.list_accuracy_trend(30, self.mode, self.store.settings_revision(self.mode))

    def snapshot(self):
        with self._lock:
            if self.latest is None:
                return None
            if (datetime.now(UTC) - datetime.fromisoformat(self.latest["issued_at"]) >
                    timedelta(minutes=2 * self.config.forecast_interval_minutes)):
                self.latest = stale_snapshot(self.latest, "expired")
            return {
                **self.latest,
                "autonomy": {**self.latest["autonomy"], "blocked_commands_count": self.store.denial_count()},
                "accuracy_history": self.history(),
            }

    def update_settings(self, body: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if not isinstance(body, dict):
                raise ValueError("Invalid preferences")
            if set(body) == {"language"} and isinstance(body["language"], str) and body["language"] in VALID_LANGUAGES:
                self.store.set_setting("language", body["language"])
            else:
                save_edit(self.store, self.mode, self.latest, body)
                self.latest = None
            return self.get_settings_payload()

    def get_settings_payload(self) -> dict[str, Any]:
        with self._lock:
            return self._settings()

    def _settings(self) -> dict[str, Any]:
        override = self.store.get_setting("language")
        if override in VALID_LANGUAGES:
            eff_lang = override
            lang_source = "user_override"
        else:
            eff_lang = self.config.language
            lang_source = "addon_config"
        return {
            "addon_version": ADDON_VERSION,
            "language": eff_lang,
            "language_source": lang_source,
            "supported_languages": ["pl", "en"],
            "addon_config": self.config.to_public_dict(),
            "revision": self.store.settings_revision(self.mode),
            "meters": read_preference(self.store, self.mode, "meters"),
            "tariff": read_preference(self.store, self.mode, "tariff"),
            "tariffs": read_tariffs(self.store, self.mode),
            "weather_entity": read_preference(self.store, self.mode, "weather_entity"),
            "home": read_preference(self.store, self.mode, "home"),
            "mode": self.mode,
            "resources": read_preference(self.store, self.mode, "resources"),
            "resource_capacity": self.capacity,
            "worker_error": self.last_error,
            "learning": read_preference(self.store, self.mode, "learning"),
            "media": read_preference(self.store, self.mode, "media"),
            "advanced_rates": read_preference(self.store, self.mode, "advanced_rates"),
        }

    def refresh(self) -> dict[str, Any]:
        with self._lock:
            try:
                if self.capacity["isolated"]:
                    limits = read_preference(self.store, self.mode, "resources") or DEFAULTS
                    summary = bounded_cycle(self.config, self.store, self.mode, limits)
                else:
                    src = self._explicit_source or build_data_source(self.mode, self.config, self.store)
                    summary = run_mvp_cycle(src, self.config, self.store, mode=self.mode)
                self.latest = summary
                self.last_error = None
                return summary
            except Exception as exc:
                self.last_error = str(exc) if isinstance(exc, BudgetError) else "refresh_failed"
                if self.latest:
                    self.latest = stale_snapshot(self.latest, self.last_error)
                raise


def make_handler(state: AddonState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            _LOG.debug(format, *args)

        def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", body)

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path in _STATIC_ASSETS:
                filename, ctype = _STATIC_ASSETS[path]
                asset = _UI_DIR / filename
                if not asset.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "asset_not_found"})
                    return
                self._send_bytes(HTTPStatus.OK, ctype, asset.read_bytes())
                return
            if path == "/api/health":
                self._send_json(HTTPStatus.OK, {
                    "status": "ok",
                    "operating_mode": state.config.operating_mode,
                    "physical_control_supported": False,
                    "mode": state.mode,
                    "has_data": state.latest is not None,
                    "last_error": state.last_error,
                    "sqlite": state.store.check_integrity(),
                })
                return
            if path == "/api/settings":
                self._send_json(HTTPStatus.OK, state.get_settings_payload())
                return
            if path == "/api/history":
                self._send_json(HTTPStatus.OK, {"history": state.history()})
                return
            if path == "/api/mvp/summary":
                payload = state.snapshot()
                if payload is None:
                    try:
                        payload = state.refresh()
                    except Exception:
                        self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {
                            "error": state.last_error or "refresh_failed", "mode": state.mode,
                            "operating_mode": state.config.operating_mode,
                        })
                        return
                self._send_json(HTTPStatus.OK, payload)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/api/settings":
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= _MAX_SETTINGS_BODY_BYTES:
                        self.close_connection = True
                        raise ValueError("Invalid settings size")
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    payload = state.update_settings(body)
                except (ValueError, RecursionError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_settings"})
                    return
                self._send_json(HTTPStatus.OK, payload)
                return
            if path == "/api/mvp/refresh":
                try:
                    summary = state.refresh()
                except Exception:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {
                        "error": state.last_error or "refresh_failed", "mode": state.mode, "snapshot": state.snapshot(),
                    })
                    return
                self._send_json(HTTPStatus.OK, summary)
                return
            self._send_json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method_not_allowed"})

    return Handler


def create_server(state: AddonState, *, host: str = "0.0.0.0", port: int = 8099) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(state))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EffiHavex AI HAOS Add-on MVP (L0 read-only)")
    parser.add_argument("--mode", choices=("supervisor", "demo"), default="supervisor")
    parser.add_argument("--options", type=Path, default=Path("/data/options.json"))
    parser.add_argument("--db", type=Path, default=Path("/data/effihavex_mvp.sqlite3"))
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--once", action="store_true", help="Run one MVP cycle, print JSON summary, and exit")
    args = parser.parse_args(argv)

    config = AddonConfig.load(args.options)
    logging.basicConfig(level=getattr(logging, config.log_level, logging.INFO), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    store = MvpStore(args.db)
    state = AddonState(mode=args.mode, config=config, store=store)

    if args.once:
        summary = state.refresh()
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    try:
        state.refresh()
    except Exception:
        _LOG.warning("Initial MVP refresh failed (%s)", args.mode)

    port = args.port if args.port is not None else config.ingress_port
    server = create_server(state, host=args.host, port=port)
    stop_event = threading.Event()

    def _scheduler() -> None:
        interval_s = config.forecast_interval_minutes * 60
        while not stop_event.wait(interval_s):
            try:
                state.refresh()
            except Exception:
                _LOG.warning("Scheduled MVP refresh failed")

    sched = threading.Thread(target=_scheduler, name="ehx-mvp-scheduler", daemon=True)
    sched.start()

    def _shutdown(_signum: int, _frame: object) -> None:
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)
    _LOG.info("EffiHavex AI Add-on MVP listening on http://%s:%d (mode=%s, L0_read_only)", args.host, port, args.mode)
    try:
        server.serve_forever()
    finally:
        stop_event.set()
        server.server_close()
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--analysis-worker"]:
        raise SystemExit(worker_main(build_data_source))
    raise SystemExit(main())
