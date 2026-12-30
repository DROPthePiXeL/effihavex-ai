"""Static containment and isolated observer policy regression checks."""

import ast
import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

from custom_components.effihavex_ai.ehx_core.backtest_faults import observer_backtest
from custom_components.effihavex_ai.ehx_core.canonical_model import AutonomyLevel, ExecutionContext
from custom_components.effihavex_ai.ehx_core.safe_control import (
    ControlCapability, DevicePermissionPolicy, SafeControlGateway,
)
from custom_components.effihavex_ai.worker_bridge import WorkerBridge


def test_observer_has_no_service_or_foreign_state_write_path():
    root = Path(__file__).resolve().parents[1] / "custom_components" / "effihavex_ai"
    handlers = 0
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, ast.Attribute):
                assert node.attr != "services", (path, node.lineno)
                if isinstance(node.value, ast.Attribute) and node.value.attr == "states":
                    assert node.attr not in {"async_set", "set", "async_remove", "remove"}, (path, node.lineno)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                decorators = [ast.unparse(d) for d in node.decorator_list]
                if any(d.startswith("websocket_api.websocket_command(") for d in decorators):
                    handlers += 1
                    assert "websocket_api.require_admin" in decorators, (path, node.name)
    assert handlers >= 20
    for path in (root / "panel").glob("*.js"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\b(?:callService|call_service|sendBeacon|XMLHttpRequest)\b|/api/services/", text), path


def test_all_contexts_keep_archived_l4_inert_through_audit_eviction():
    gateway = SafeControlGateway(max_audit=16)
    archived = DevicePermissionPolicy(
        "legacy", capability=ControlCapability.APPROVAL_REQUIRED, allowed_actions=("turn_on",),
        autonomy_level=AutonomyLevel.L4, hardware_qualified=True,
    )
    gateway.register_policy(archived)
    assert archived.autonomy_level == AutonomyLevel.L4 and archived.hardware_qualified
    effective = gateway.status()["policies"]["legacy"]
    assert effective["autonomy_level"] == "l0" and not effective["hardware_qualified"]
    for _ in range(5):
        for context in ExecutionContext:
            decision = gateway.evaluate_live_dispatch(
                device_id="legacy", action="turn_on", target_value=1, context=context,
                now=datetime.now(UTC), data_age_s=10000, approval_granted=True,
            )
            assert not decision["physical_execution_allowed"] and not decision["accepted"]
            assert {"stale_telemetry", "autonomy_l0_monitor_only", "hardware_not_qualified",
                    "physical_control_locked"} <= set(decision["rejection_reasons"])
    assert len(gateway.audit_log()) == 16
    assert gateway.observer_status()["blocked_dispatches"] == 5 * len(ExecutionContext)
    assert gateway.observer_status()["physical_dispatches"] == 0


def test_cancelled_worker_job_is_cancelled_once_and_never_resubmitted():
    async def exercise():
        started = asyncio.Event()

        async def hold(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()

        client = SimpleNamespace(
            health=AsyncMock(), poll=hold, cancel=AsyncMock(),
            submit_thermal_calibration=AsyncMock(return_value="ticket"),
        )
        bridge = WorkerBridge(client)
        task = asyncio.create_task(bridge.async_calibrate_thermal([], current_revision=lambda: "entry"))
        await asyncio.wait_for(started.wait(), 2)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled()
        client.cancel.assert_awaited_once()
        client.submit_thermal_calibration.assert_awaited_once()
        assert bridge.status()["requests_ok"] == 0

    asyncio.run(exercise())


def test_replay_preserves_zeros_and_skips_partial_or_late_data():
    issued = datetime(2026, 3, 31, 12, tzinfo=UTC)
    days = [{
        "date": (issued.date() - timedelta(days=30 - i)).isoformat(),
        "end": (issued - timedelta(days=29 - i, hours=12)).isoformat(),
        "source_type": "history", "value": 0.0, "coverage": 1.0, "unit": "kWh", "reason": None,
    } for i in range(30)]
    source = {"days": days, "metric": "import", "unit": "kWh"}
    full = observer_backtest(source, issued_at=issued)
    assert full["coverage"] == 1 and full["forecast"]["value"] == 0
    assert full["sample_count"] == 26 and full["benchmark_comparison"][0]["mae"] == 0
    days[-1]["value"] = 9
    revised = observer_backtest(source, issued_at=issued)
    assert revised["series"]["predictions"] == full["series"]["predictions"]
    assert revised["forecast"]["value"] == 3
    days[-1]["source_type"] = "statistics"
    days[-2]["coverage"] = 0.75
    partial = observer_backtest(source, issued_at=issued)
    assert partial["forecast"] is None and partial["sample_count"] == 24
    for day in days:
        day["value"] = None
    empty = observer_backtest(source, issued_at=issued)
    assert empty["status"] == "insufficient_data"
    assert empty["forecast"] is None and empty["benchmark_comparison"] == []
