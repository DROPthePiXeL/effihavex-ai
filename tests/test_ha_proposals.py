"""Native Home Assistant tests for tariff-only cycles, proposals, staleness & persistent journal."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("pytest_homeassistant", reason="requires the Home Assistant test environment")

from pytest_homeassistant.common import MockConfigEntry

from custom_components.effihavex_ai.const import CONF_OPERATING_MODE, DOMAIN
from custom_components.effihavex_ai.storage import OperationalStore

pytestmark = pytest.mark.asyncio


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir):
    return hass_tmp_config_dir


async def _call(client, endpoint, **fields):
    await client.send_json_auto_id({"type": f"{DOMAIN}/{endpoint}", **fields})
    return await client.receive_json()


def _tariff_payload(rate_a: str, rate_b: str) -> dict:
    return {
        "active_profile_id": "test_pln",
        "profiles": [{
            "id": "test_pln",
            "name": "Test Two-Zone",
            "currency": "PLN",
            "max_age_seconds": 3600,
            "import_price": {"mode": "manual", "value": rate_a, "entity_id": None},
            "export_price": {"mode": "manual", "value": "0.20", "entity_id": None},
            "calendar": {
                "time_zone": "UTC",
                "rules": [{
                    "id": "off_peak",
                    "name": "Off-peak",
                    "weekdays": [0, 1, 2, 3, 4, 5, 6],
                    "start": "00:00",
                    "end": "08:00",
                    "import_price": {"mode": "manual", "value": rate_b, "entity_id": None},
                    "export_price": None,
                    "effective_from": None,
                    "effective_until": None,
                }],
            },
        }],
    }


async def _save_tariff(admin, rate_a: str, rate_b: str) -> None:
    dash = (await _call(admin, "tariff/dashboard"))["result"]
    settings = _tariff_payload(rate_a, rate_b)
    preview = await _call(
        admin, "tariff/preview", settings=settings,
        configuration_revision=dash["configuration_revision"],
    )
    assert preview["success"], preview
    saved = await _call(admin, "tariff/configure", preview_id=preview["result"]["preview_id"])
    assert saved["success"], saved


async def test_single_meter_tariff_cycle_and_proposal_lifecycle(
    recorder_mock, hass, hass_ws_client, hass_read_only_access_token,
):
    await hass.config.async_set_time_zone("UTC")
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_OPERATING_MODE: "monitor"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    admin = await hass_ws_client()
    viewer = await hass_ws_client(access_token=hass_read_only_access_token)
    assert (await _call(viewer, "proposals/list"))["error"]["code"] == "unauthorized"
    assert (await _call(viewer, "timeline/compare_tariff_cycle", name="X", power_kw="2", duration_hours=2))["error"]["code"] == "unauthorized"

    await _save_tariff(admin, "1.00", "0.50")

    # Works in MONITOR mode with ZERO PV/base-load sensors configured!
    cmp_res = await _call(
        admin, "timeline/compare_tariff_cycle",
        name="Dishwasher", power_kw="2", duration_hours=2, horizon_hours=24,
        earliest_offset_hours=0, latest_end_offset_hours=24,
    )
    assert cmp_res["success"], cmp_res
    assert cmp_res["result"]["assumption"] == "grid_import_only"
    assert cmp_res["result"]["fixed_fee_excluded"] is True
    assert cmp_res["result"]["valid_count"] > 0

    # Save draft with private note & XSS payload (strictly inert data).
    secret_note = "PRIVATE_NOTE_CANARY <script>alert(1)</script>"
    draft = await _call(
        admin, "proposals/save_draft",
        title="Finish before morning",
        note=secret_note,
        parameters={"power_kw": "2", "duration_hours": 2, "horizon_hours": 24,
                    "earliest_offset_hours": 0, "latest_end_offset_hours": 24},
    )
    assert draft["success"], draft
    pid = draft["result"]["proposal_id"]
    assert draft["result"]["status"] == "draft"

    # Calculate -> answers all 7 questions + effect_unverified.
    calc = await _call(admin, "proposals/calculate", proposal_id=pid)
    assert calc["success"], calc
    exp = calc["result"]["explanation"]
    assert exp["what"] and exp["when"] and exp["why"] and exp["compared_to"] is not None
    assert exp["constraints_and_assumptions"]["assumption"] == "grid_import_only"
    assert exp["valid_until"] and exp["keep_current_option"] is True
    assert exp["effect_status"] == "effect_unverified"

    # Change tariff -> proposal becomes stale and blocks decision until recalculated.
    await _save_tariff(admin, "1.20", "0.40")
    listed = (await _call(admin, "proposals/list"))["result"]
    prop = next(p for p in listed["proposals"] if p["proposal_id"] == pid)
    assert prop["status"] == "stale" and "tariff_changed" in prop["stale_reasons"]
    blocked = await _call(admin, "proposals/decide", proposal_id=pid,
                          decision="accepted_to_plan", request_id="req-stale-001")
    assert blocked["error"]["code"] == "stale_configuration"

    # Recalculate, then double-click Accept with identical request_id -> exactly ONE journal decision and ZERO service calls.
    recalc = await _call(admin, "proposals/calculate", proposal_id=pid)
    assert recalc["result"]["status"] == "calculated"
    with patch.object(type(hass.services), "async_call", autospec=True) as calls:
        first = await _call(admin, "proposals/decide", proposal_id=pid,
                            decision="accepted_to_plan", request_id="req-accept-001",
                            reason_note="PRIVATE_DECISION_NOTE")
        second = await _call(admin, "proposals/decide", proposal_id=pid,
                             decision="accepted_to_plan", request_id="req-accept-001",
                             reason_note="PRIVATE_DECISION_NOTE")
        calls.assert_not_called()
    assert first["success"] and first["result"]["inserted"] is True
    assert second["success"] and second["result"]["inserted"] is False
    assert first["result"]["physical_control_supported"] is False

    # Reload integration -> decision persists in SQLite & redacted export strips private notes.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    after = (await _call(admin, "proposals/list"))["result"]
    decisions = [j for j in after["journal"] if j["kind"] == "human_decision"]
    assert len(decisions) == 1 and decisions[0]["outcome"] == "accepted_to_plan"

    db_path = Path(hass.config.path(".storage", f"{DOMAIN}-{entry.entry_id}.sqlite3"))
    redacted = OperationalStore(db_path).export_redacted_journal(limit=20)
    assert "PRIVATE_NOTE_CANARY" not in str(redacted)
    assert "PRIVATE_DECISION_NOTE" not in str(redacted)
    assert "<script>" not in str(redacted)
