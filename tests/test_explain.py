"""Unit tests for PL/EN DecisionExplanation contracts."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from custom_components.effihavex_ai.ehx_core.advisory import (
    AdvisoryAction,
    AdvisoryDecision,
    AdvisoryReason,
    AdvisoryStatus,
)
from custom_components.effihavex_ai.ehx_core.explain import explain_advisory_decision

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)


def test_explain_stop_battery_and_standby_decisions():
    stop_dec = AdvisoryDecision(
        AdvisoryStatus.PROPOSED,
        AdvisoryReason.BATTERY_DIRECTION_CHANGE,
        NOW,
        "rev-abcdef123456",
        action=AdvisoryAction.STOP_BATTERY,
        proposed_kw=Decimal("0"),
        valid_until=NOW + timedelta(minutes=5),
        grid_import_kw=Decimal("5.0"),
        battery_power_kw=Decimal("-2.0"),
        soc_percent=Decimal("60"),
        guard_margin_kw=Decimal("0.2"),
    )
    exp = explain_advisory_decision(stop_dec)
    assert exp.selected_action == "stop_battery"
    assert "Zatrzymaj akumulator" in exp.summary_pl
    assert "Stop battery" in exp.summary_en
    assert "grid_power_measurement" in exp.data_provenance
    assert exp.rejected_alternatives[0]["action"] == "immediate_reversal"
    assert "confidence percentage" in exp.uncertainty_note
    assert exp.to_dict()["schema_version"] == 1
