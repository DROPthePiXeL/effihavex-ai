"""Linux-only smoke test. Never takes an HA host, token or existing configuration."""
from __future__ import annotations

import asyncio
import base64
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
from time import perf_counter
import zipfile


def triangle():
    """A self-contained three-vertex fixture with no external references."""
    doc = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
           "accessors": [{"type": "VEC3", "componentType": 5126, "count": 3, "bufferView": 0}],
           "bufferViews": [{"buffer": 0, "byteLength": 36}], "buffers": [{"byteLength": 36}]}
    blob = json.dumps(doc).encode()
    blob += b" " * (-len(blob) % 4)
    header = struct.pack("<4s4I", b"glTF", 2, 64 + len(blob), len(blob), 0x4E4F534A)
    return base64.b64encode(header + blob + struct.pack("<II9f", 36, 0x004E4942, 0, 0, 0, 1, 0, 0, 0, 1, 0)).decode()


def browser_check(origin, token, second):
    helper = Path(__file__).resolve().parents[1] / "tests/frontend/observer-core.browser.mjs"
    path = subprocess.check_output(["wslpath", "-w", str(helper)], text=True).strip()
    result = subprocess.run(["node.exe", path], input=json.dumps(dict(origin=origin, token=token, second=second)),
                            stdout=subprocess.PIPE, text=True, timeout=60, check=True, cwd=helper.parent)
    return json.loads(result.stdout)


def local_only(event, args):
    if event == "socket.connect" and args[0].family in (socket.AF_INET, socket.AF_INET6):
        if args[1][0] not in ("127.0.0.1", "::1"):
            raise PermissionError("test accepts only loopback connections")


async def exercise(config, port, second):
    from aiohttp import ClientSession
    from homeassistant.auth.const import GROUP_ID_ADMIN
    from homeassistant import bootstrap, runner
    from homeassistant.const import __version__
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers.recorder import get_instance
    from homeassistant.core import ServiceRegistry
    from homeassistant.util import dt as dt_util

    domain = "effihavex_ai"
    origin = f"http://127.0.0.1:{port}"
    calls = []
    original = ServiceRegistry.async_call

    async def trace(self, domain, service, *args, **kwargs):
        calls.append((domain, service))
        return await original(self, domain, service, *args, **kwargs)

    ServiceRegistry.async_call = trace
    start = perf_counter()
    hass = await bootstrap.async_setup_hass(runner.RuntimeConfig(config_dir=str(config), skip_pip=True))
    assert hass is not None
    try:
        await hass.async_start()
        await hass.async_block_till_done()
        assert {"frontend", "websocket_api", "recorder"} <= hass.config.components, hass.config.components
        stats = {"core": __version__, "python": sys.version.split()[0], "restart": second,
                 "core_start_ms": round((perf_counter() - start) * 1000, 1)}
        if not second:
            user = await hass.auth.async_create_user("lab", group_ids=[GROUP_ID_ADMIN])
            flow = await hass.config_entries.flow.async_init(domain, context={"source": "user"})
            start = perf_counter()
            enrolled = await hass.config_entries.flow.async_configure(flow["flow_id"], {
                "operating_mode": "monitor", "resource_profile": "low", "simulation_step_minutes": 15})
            assert enrolled["type"] == "create_entry"
            await hass.async_block_till_done()
            stats["setup_ms"] = round((perf_counter() - start) * 1000, 1)
        else:
            user = next(u for u in await hass.auth.async_get_users() if u.name == "lab")
        entry, = hass.config_entries.async_entries(domain)
        assert entry.state.value == "loaded", entry.state
        mod = sys.modules[f"custom_components.{domain}"]
        assert Path(mod.__file__).is_relative_to(config / "custom_components" / domain)
        assert entry.runtime_data.platforms == ("binary_sensor",)
        registry = er.async_get(hass)
        meter = registry.async_get_or_create("sensor", "fixture", "canary", suggested_object_id="canary")
        attrs = {"device_class": "energy", "state_class": "total_increasing", "unit_of_measurement": "kWh"}
        midnight = dt_util.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        if not second:
            for h, val in [(-24, "1000"), (-12, "1004.25"), (0, "1009")]:
                hass.states.async_set(meter.entity_id, val, attrs, timestamp=(midnight + timedelta(hours=h)).timestamp())
        hass.states.async_set(meter.entity_id, "1010", attrs)
        await hass.async_block_till_done()
        await get_instance(hass).async_block_till_done()
        refresh = await hass.auth.async_create_refresh_token(user, client_id=origin + "/")
        token = hass.auth.async_create_access_token(refresh)
        async with ClientSession() as session, session.ws_connect(origin + "/api/websocket") as ws:
            assert (await ws.receive_json())["type"] == "auth_required"
            await ws.send_json({"type": "auth", "access_token": token})
            assert (await ws.receive_json())["type"] == "auth_ok"
            seq = 0

            async def call(name, **kwargs):
                nonlocal seq
                seq += 1
                await ws.send_json({"type": name, "id": seq, **kwargs})
                result = await ws.receive_json(timeout=30)
                assert result["id"] == seq and result["success"], (name, result.get("error"))
                return result["result"]

            root = domain + "/observer/"
            info = await call(root + "dashboard")
            stats["version"] = info["version"]
            if not second:
                assert info["binding"] is None
                await call(domain + "/glb", payload={
                    "op": "save", "revision": "", "data": triangle(), "scale": 1.5, "yaw": 45,
                    "objects": {"n0p0": {"floor_index": 2, "entity_bindings": {"temperature": "sensor.room"}}}})
            glb = await call(domain + "/glb", payload={"op": "get"})
            assert glb["asset"]["data"] == triangle() and glb["asset"]["yaw"] == 45
            stats["glb"] = True
            if os.environ.get("EHX_BROWSER_TRIAL") == "1":
                stats["browser"] = await asyncio.to_thread(browser_check, origin, token, second)
                assert await hass.config_entries.async_reload(entry.entry_id)
                await hass.async_block_till_done()
                info = await call(root + "dashboard")
            elif not second:
                info = await call(root + "save", entity_id=meter.entity_id, revision=info["revision"],
                                  unit="kWh", metric="import")
            assert info["binding"]["value"] == 1010 and info["enabled"]
            panels = await call("get_panels")
            url = panels["effihavex-ai"]["config"]["_panel_custom"]["module_url"]
            assert url.startswith("/api/effihavex_ai/panel/")
            assets = await asyncio.to_thread(lambda: sorted((config / "custom_components" / domain / "panel").glob("*")))
            start = perf_counter()
            for asset in assets:
                endpoint = url if asset.name == "advisory-panel.js" else url.rsplit("/", 1)[0] + "/" + asset.name
                async with session.get(origin + endpoint, allow_redirects=False) as response:
                    assert response.status == 200 and await response.read() == await asyncio.to_thread(asset.read_bytes)
            stats.update(assets=len(assets), assets_ms=round((perf_counter() - start) * 1000, 1))
            cold, warm, listeners = [], [], []
            gaps = []
            def tick(stamp):
                now = perf_counter()
                gaps.append(round(1000 * (now - stamp), 3))
                if len(gaps) < 400 and not hass.is_stopping:
                    hass.loop.call_later(.01, tick, now)
            hass.loop.call_later(.01, tick, perf_counter())
            for cycle in range(1 if second else 4):
                if cycle:
                    previous = entry.runtime_data
                    assert await hass.config_entries.async_reload(entry.entry_id)
                    await hass.async_block_till_done()
                    assert previous.closed and previous.observer._unsubscribe is None
                for times in (cold, warm):
                    start = perf_counter()
                    report = await call(root + "history", days=1)
                    times.append(round((perf_counter() - start) * 1000, 2))
                    assert report["days"][0]["value"] == 9, report["days"][0]
                evidence = await call(root + "export")
                assert "canary" not in json.dumps(evidence).lower()
                assert evidence["history"]["days"][0]["value"] == 9
                assert evidence["safety"]["physical_dispatches"] == 0
                assert evidence["pending"] == 0 and evidence["timings"]["cache_hits"] == 1
                listeners.append(evidence["timings"]["listeners"])
            assert set(listeners) == {1}
            await asyncio.sleep(.035)
            stats["loop_10ms"] = {"samples": len(gaps), "max_interval_ms": max(gaps)}
            stats.update(daily_kwh=9, cold_ms=cold, warm_ms=warm, listeners=listeners)
            stats["export"] = evidence
            assert await hass.config_entries.async_unload(entry.entry_id)
            await hass.async_block_till_done()
            assert "effihavex-ai" not in await call("get_panels")
            assert not hasattr(entry, "runtime_data")
        assert not calls, calls
        print("TRIAL " + json.dumps({**stats, "service_calls": len(calls), "unloaded": True}), flush=True)
    finally:
        await hass.async_stop(force=True)


def trial(archive):
    print("TRIAL " + json.dumps({"sha256": sha256(archive.read_bytes()).hexdigest(),
                                "at": datetime.now(UTC).isoformat()}), flush=True)
    with tempfile.TemporaryDirectory(prefix="ehx-core-") as directory:
        config = Path(directory)
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            for name in z.namelist():
                assert name.startswith("custom_components/effihavex_ai/") and ".." not in Path(name).parts
            z.extractall(config)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        (config / "configuration.yaml").write_text(
            "homeassistant:\n  name: Lab\n  time_zone: UTC\n  latitude: 0\n  longitude: 0\n"
            "  elevation: 0\n  unit_system: metric\n  country: PL\n"
            f"http:\n  server_host: 127.0.0.1\n  server_port: {port}\n"
            "frontend:\nwebsocket_api:\nrecorder:\n  commit_interval: 1\n", encoding="utf-8")
        (config / ".ehx-fixture").touch()
        try:
            import imageio_ffmpeg
        except ImportError:
            pass
        else:
            (config / "ffmpeg").symlink_to(imageio_ffmpeg.get_ffmpeg_exe())
            os.environ["PATH"] = str(config) + os.pathsep + os.environ["PATH"]
        jpeg = Path(sys.prefix).parent / "optional/turbo/usr/lib/x86_64-linux-gnu"
        if (jpeg / "libturbojpeg.so.0").is_file():
            os.environ["LD_LIBRARY_PATH"] = str(jpeg)
        for phase in ["setup", "restart"]:
            subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--fixture", str(port), phase],
                           cwd=config, timeout=160, check=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run the trial without -O")
    if len(sys.argv) == 4 and sys.argv[1] == "--fixture":
        assert sys.flags.isolated and Path(".ehx-fixture").is_file() and Path.cwd().name.startswith("ehx-core-")
        sys.addaudithook(local_only)
        optional = Path(sys.prefix).parent / "optional" / "site"
        if optional.is_dir():
            sys.path.append(str(optional))
        from homeassistant import runner
        asyncio.run(exercise(Path.cwd(), int(sys.argv[2]), sys.argv[3] == "restart"),
                    loop_factory=runner.create_event_loop)
    elif len(sys.argv) == 2 or (len(sys.argv) == 3 and sys.argv[2] == "--browser-wsl"):
        if sys.argv[2:] == ["--browser-wsl"]:
            os.environ["EHX_BROWSER_TRIAL"] = "1"
        trial(Path(sys.argv[1]))
    else:
        raise SystemExit("Pass a trusted EffiHavex integration ZIP")
