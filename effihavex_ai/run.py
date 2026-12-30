"""Entrypoint for the standalone EffiHavex AI HAOS Add-on (L0 read-only + Ingress HTTP).

Zero heavy frameworks: pure Python stdlib ``ThreadingHTTPServer``.
Never silently falls back to demo data when running in ``supervisor`` mode.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import signal
import sys
import threading
from typing import Any

# Ensure repo root (dev) or /app (container) is importable for standalone ehx_core and app.*
_ADDON_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _ADDON_DIR.parent
for _p in (str(_ADDON_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.config import VALID_LANGUAGES, AddonConfig  # noqa: E402
from app.mvp_pipeline import run_mvp_cycle  # noqa: E402
from app.store import MvpStore  # noqa: E402
from app.supervisor_client import DemoHaDataSource, HaDataSource, SupervisorApiError, SupervisorHaClient  # noqa: E402

_UI_DIR = _ADDON_DIR / "ui"
_STATIC_ASSETS: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/assets/tokens.css": ("tokens.css", "text/css; charset=utf-8"),
    "/assets/style.css": ("style.css", "text/css; charset=utf-8"),
    "/assets/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
    "/assets/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/assets/locales/pl.json": ("locales/pl.json", "application/json; charset=utf-8"),
    "/assets/locales/en.json": ("locales/en.json", "application/json; charset=utf-8"),
}
_MAX_SETTINGS_BODY_BYTES = 4096
_ALLOWED_SETTING_KEYS = frozenset({"language"})
_LOG = logging.getLogger("effihavex_addon")


def build_data_source(mode: str, config: AddonConfig) -> HaDataSource:
    if mode == "demo":
        return DemoHaDataSource(
            end_time=datetime.now(UTC).replace(minute=0, second=0, microsecond=0),
            latitude_deg=config.latitude_deg if config.latitude_deg is not None else 52.23,
            longitude_deg=config.longitude_deg if config.longitude_deg is not None else 21.01,
        )
    if mode == "supervisor":
        return SupervisorHaClient()
    raise ValueError(f"Unsupported mode: {mode!r}")


class AddonState:
    def __init__(self, *, mode: str, config: AddonConfig, store: MvpStore, source: HaDataSource | None = None) -> None:
        self.mode = mode
        self.config = config
        self.store = store
        self._explicit_source = source
        self._lock = threading.Lock()
        self.last_error: str | None = None
        self.latest: dict[str, Any] | None = store.latest_run()

    def get_settings_payload(self) -> dict[str, Any]:
        override = self.store.get_setting("language")
        if override in VALID_LANGUAGES:
            eff_lang = override
            lang_source = "user_override"
        else:
            eff_lang = self.config.language
            lang_source = "addon_config"
        return {
            "language": eff_lang,
            "language_source": lang_source,
            "supported_languages": ["pl", "en"],
            "addon_config": self.config.to_public_dict(),
        }

    def refresh(self) -> dict[str, Any]:
        with self._lock:
            try:
                src = self._explicit_source or build_data_source(self.mode, self.config)
                summary = run_mvp_cycle(src, self.config, self.store, mode=self.mode)
                self.latest = summary
                self.last_error = None
                return summary
            except (SupervisorApiError, ValueError, RuntimeError) as exc:
                self.last_error = str(exc)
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
                self._send_json(HTTPStatus.OK, {"history": state.store.list_accuracy_trend(30)})
                return
            if path == "/api/mvp/summary":
                if state.latest is None:
                    try:
                        state.refresh()
                    except Exception as exc:
                        self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {
                            "error": str(exc),
                            "mode": state.mode,
                            "operating_mode": state.config.operating_mode,
                        })
                        return
                assert state.latest is not None
                payload = dict(state.latest)
                payload["accuracy_history"] = state.store.list_accuracy_trend(30)
                self._send_json(HTTPStatus.OK, payload)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/api/settings":
                raw_len = self.headers.get("Content-Length", "0")
                try:
                    length = int(raw_len)
                except ValueError:
                    length = -1
                if length <= 0 or length > _MAX_SETTINGS_BODY_BYTES:
                    self._send_json(HTTPStatus.BAD_REQUEST, {
                        "error": "invalid_settings",
                        "allowed_keys": sorted(_ALLOWED_SETTING_KEYS),
                        "allowed_languages": sorted(VALID_LANGUAGES),
                    })
                    return
                try:
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                except (UnicodeDecodeError, ValueError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {
                        "error": "invalid_settings",
                        "allowed_keys": sorted(_ALLOWED_SETTING_KEYS),
                        "allowed_languages": sorted(VALID_LANGUAGES),
                    })
                    return
                if (
                    not isinstance(body, dict)
                    or set(body.keys()) != _ALLOWED_SETTING_KEYS
                    or not isinstance(body.get("language"), str)
                    or body["language"] not in VALID_LANGUAGES
                ):
                    self._send_json(HTTPStatus.BAD_REQUEST, {
                        "error": "invalid_settings",
                        "allowed_keys": sorted(_ALLOWED_SETTING_KEYS),
                        "allowed_languages": sorted(VALID_LANGUAGES),
                    })
                    return
                # Strictly local SQLite persistence only; zero Home Assistant Supervisor calls.
                state.store.set_setting("language", body["language"])
                self._send_json(HTTPStatus.OK, state.get_settings_payload())
                return
            if path == "/api/mvp/refresh":
                try:
                    summary = state.refresh()
                except Exception as exc:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc), "mode": state.mode})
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
    except Exception as exc:
        _LOG.warning("Initial MVP refresh failed (%s): %s", args.mode, exc)

    port = args.port if args.port is not None else config.ingress_port
    server = create_server(state, host=args.host, port=port)
    stop_event = threading.Event()

    def _scheduler() -> None:
        interval_s = config.forecast_interval_minutes * 60
        while not stop_event.wait(interval_s):
            try:
                state.refresh()
            except Exception as exc:
                _LOG.warning("Scheduled MVP refresh failed: %s", exc)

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
    raise SystemExit(main())
