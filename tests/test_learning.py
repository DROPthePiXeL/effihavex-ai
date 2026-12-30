"""Unit tests for emergency learning rollback and auto-repromotion protection."""

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.effihavex_ai.ehx_core import learning
from custom_components.effihavex_ai.ehx_core.engineering import Quantity, Unit
from custom_components.effihavex_ai.ehx_core.forecast_baseline import HistoricalPoint
from custom_components.effihavex_ai.ehx_core.solar import SolarSite
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


def _series(count: int = 120) -> tuple[HistoricalPoint, ...]:
    start = NOW.replace(minute=0, second=0, microsecond=0) - timedelta(hours=count)
    return tuple(
        HistoricalPoint(
            f"p-{i}", "pv", TimeInterval(start + i * HOUR, start + (i + 1) * HOUR),
            Quantity(float(i), Unit.KW), start + (i + 1) * HOUR, "recorder_hourly_mean",
        )
        for i in range(count)
    )


def test_immediate_rollback_works_in_any_mode_and_prevents_auto_repromotion():
    report = learning.benchmark(_series(), "pv", "rev-1", NOW, UTC, solar_site=SolarSite(52.2, 21.0))
    state = learning.new_registry()
    state = learning.select(state, "challenger", "linear")
    state = learning.record(state, report)
    state = learning.promote(state, now=NOW)
    assert state["champion"] == "linear"
    assert state["previous"] == "profile"

    # Drop the report and switch mode to auto; emergency rollback must still succeed immediately.
    stale_state = {**state, "mode": "auto", "report": None}
    rolled = learning.rollback(stale_state, now=NOW + timedelta(days=5), reason="field_drift")
    assert rolled["champion"] == "profile"
    assert rolled["mode"] == "pinned"
    assert rolled["previous"] is None
    assert rolled["rejected_model"] == "linear"
    assert rolled["audit"][0]["action"] == "rollback"
    assert rolled["audit"][0]["reason"] == "field_drift"

    # Even if re-enabled in auto mode, the rejected model must not be auto-promoted again.
    auto_again = learning.select(rolled, "auto", "linear")
    after_record = learning.record(auto_again, report)
    assert after_record["champion"] != "linear"


def test_rollback_requires_previous_model():
    with pytest.raises(ValueError, match="no previously validated model"):
        learning.rollback(learning.new_registry(), now=NOW)
