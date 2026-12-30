"""Unit tests for safe measurement normalization in local_assistant."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

pytest.importorskip("homeassistant", reason="requires Home Assistant core package")

from custom_components.effihavex_ai.local_assistant import LocalEvidence, Topic


@pytest.mark.asyncio
async def test_local_assistant_normalizes_solar_units_and_handles_missing_unit():
    now = datetime.now(UTC)
    state = SimpleNamespace(state="2500", attributes={"unit_of_measurement": "W"}, last_reported=now)
    hass = SimpleNamespace(states=SimpleNamespace(get=lambda entity: state))
    runtime = SimpleNamespace(
        closed=False,
        forecasts=SimpleNamespace(learning_sources={"pv": "sensor.pv"}, revision="rev"),
        tariffs=object(),
        advisory=object(),
    )
    facts = await LocalEvidence(hass, runtime).answer(Topic.SOLAR)
    assert any(fact.key == "solar" and fact.value == 2.5 and fact.unit == "kW" for fact in facts)

    # Missing unit_of_measurement must return () instead of KeyError.
    state = SimpleNamespace(state="2500", attributes={}, last_reported=now)
    assert await LocalEvidence(hass, runtime).answer(Topic.SOLAR) == ()

    # Stale reading must be rejected.
    state = SimpleNamespace(
        state="2500", attributes={"unit_of_measurement": "W"},
        last_reported=now - timedelta(minutes=20),
    )
    assert await LocalEvidence(hass, runtime).answer(Topic.SOLAR) == ()
