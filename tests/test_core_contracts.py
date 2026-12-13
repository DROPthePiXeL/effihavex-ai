from __future__ import annotations

import asyncio
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from custom_components.effihavex_ai.ehx_core import (
    DeviceCapability,
    DeviceCapabilityRegistry,
    DeviceProfile,
    DeviceProfileRegistry,
    Event,
    EventBus,
    EventType,
    OperatingMode,
    Polarity,
    PublishStatus,
    Quantity,
    TimeInterval,
    Unit,
    align_timestamp,
    interval_energy,
    local_day,
    split_signed_flow,
)
from custom_components.effihavex_ai.ehx_core.devices import (
    CapabilityAccess,
    CapabilityKey,
    CapabilitySettings,
    LimitRange,
    ProfileConfirmation,
)

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), "1_250", "22 C", "not numeric"])
def test_quantity_rejects_non_numeric_values(value):
    with pytest.raises(ValueError):
        Quantity(value, Unit.KW)


def test_quantity_preserves_engineering_dimensions():
    assert Quantity("123.45", Unit.W).canonical() == Quantity("0.12345", Unit.KW)
    assert Quantity("5.125", Unit.KWH).to(Unit.WH) == Quantity(5125, Unit.WH)
    assert Quantity(32, Unit.FAHRENHEIT).canonical() == Quantity(0, Unit.CELSIUS)
    assert Quantity(100, Unit.CELSIUS).to(Unit.FAHRENHEIT) == Quantity(212, Unit.FAHRENHEIT)
    assert Quantity("273.15", Unit.KELVIN).canonical() == Quantity(0, Unit.CELSIUS)
    with pytest.raises(ValueError):
        Quantity(1, Unit.KW).to(Unit.KWH)


@pytest.mark.parametrize(
    ("power", "polarity", "inbound", "outbound"),
    [
        (1200, Polarity.POSITIVE_INBOUND, "1.2", "0"),
        (1200, Polarity.POSITIVE_OUTBOUND, "0", "1.2"),
        (-1200, Polarity.POSITIVE_OUTBOUND, "1.2", "0"),
        (-1200, Polarity.POSITIVE_INBOUND, "0", "1.2"),
        (0, Polarity.POSITIVE_OUTBOUND, "0", "0"),
    ],
)
def test_flow_magnitudes_follow_declared_polarity(power, polarity, inbound, outbound):
    flow = split_signed_flow(Quantity(power, Unit.W), polarity)
    assert flow.inbound == Quantity(inbound, Unit.KW)
    assert flow.outbound == Quantity(outbound, Unit.KW)


def test_half_open_interval_and_interval_energy():
    interval = TimeInterval(NOW, NOW + timedelta(minutes=15))
    assert interval.contains(NOW)
    assert not interval.contains(interval.end)
    assert interval.duration_hours == Decimal("0.25")
    assert interval_energy(Quantity(1200, Unit.W), interval) == Quantity("0.3", Unit.KWH)
    with pytest.raises(ValueError):
        TimeInterval(NOW.replace(tzinfo=None), NOW)
    with pytest.raises(ValueError):
        TimeInterval(NOW, NOW)


def test_dst_days_and_fold_use_real_elapsed_time():
    try:
        warsaw = ZoneInfo("Europe/Warsaw")
    except ZoneInfoNotFoundError:
        pytest.skip("IANA timezone data unavailable")
    assert local_day(date(2026, 3, 29), warsaw).duration_hours == 23
    assert local_day(date(2026, 10, 25), warsaw).duration_hours == 25
    first = datetime(2026, 10, 25, 2, 30, tzinfo=warsaw, fold=0)
    second = first.replace(fold=1)
    assert TimeInterval(first, second).duration_hours == 1


def test_grid_alignment_checks_tolerance_and_uses_earlier_point_at_tie():
    step = timedelta(minutes=10)
    assert align_timestamp(NOW + timedelta(seconds=5), step=step, tolerance=timedelta(seconds=5)) == NOW
    assert align_timestamp(NOW + timedelta(seconds=6), step=step, tolerance=timedelta(seconds=5)) is None
    assert align_timestamp(NOW + step / 2, step=step, tolerance=step / 2) == NOW
    assert align_timestamp(NOW + timedelta(minutes=9), step=step, tolerance=timedelta(minutes=1)) == NOW + step
    assert align_timestamp(NOW - timedelta(seconds=4), step=step, tolerance=timedelta(seconds=4), origin=NOW) == NOW


def test_mode_values_are_stable():
    assert OperatingMode("assisted_control") is OperatingMode.ASSISTED_CONTROL
    assert len(OperatingMode) == 7


def test_device_registry_indexes_discovery_by_full_scope():
    registry = DeviceCapabilityRegistry()
    key = CapabilityKey("meter-1", "import")
    cap = DeviceCapability(key, Unit.KWH, CapabilityAccess.READ, "registry", NOW, "revision-a")
    registry.register(cap)
    registry.register(replace(cap, key=CapabilityKey("meter-2", "import")))
    assert registry.get(key) is cap
    assert registry.for_device("meter-1") == (cap,)
    assert registry.for_device("missing") == ()
    with pytest.raises(ValueError, match="already registered"):
        registry.register(cap)
    with pytest.raises(ValueError, match="schema"):
        replace(cap, schema_version=True)


def test_profiles_require_confirmation_and_pin_revisions():
    limits = LimitRange(Quantity(50, Unit.W), Quantity("1.5", Unit.KW))
    settings = CapabilitySettings("charging", Unit.KW, manufacturer_limits=limits)
    source = [settings]
    draft = DeviceProfile("battery", 1, source, "manufacturer", NOW, "revision-a")
    registry = DeviceProfileRegistry()
    with pytest.raises(ValueError, match="confirmation"):
        registry.register(draft)
    confirmed = replace(draft, confirmation=ProfileConfirmation("owner", NOW))
    registry.register(confirmed)
    registry.register(replace(confirmed, version=2, configuration_revision="revision-b"))
    source.clear()
    assert registry.versions("battery") == (1, 2)
    assert registry.get("battery", 1).capabilities == (settings,)
    assert limits.contains(Quantity("1.5", Unit.KW))
    assert not limits.contains(Quantity("1.5001", Unit.KW))
    with pytest.raises(FrozenInstanceError):
        confirmed.version = 3
    with pytest.raises(ValueError):
        registry.register(confirmed)
    with pytest.raises(ValueError):
        replace(settings, unit=Unit.KWH)


def _event(identifier: str) -> Event:
    return Event(identifier, EventType.MEASUREMENT_RECEIVED, NOW, "acquisition", "meter", "request-id", "revision-a")


def test_bus_admission_backpressure_and_fifo():
    bus = EventBus(capacity=2, history_limit=1)
    first, second, third = (_event(identifier) for identifier in ("1", "2", "3"))
    assert bus.publish(first) is PublishStatus.ACCEPTED
    assert bus.publish(second) is PublishStatus.ACCEPTED
    assert bus.publish(first) is PublishStatus.DUPLICATE
    assert bus.publish(third) is PublishStatus.FULL
    assert bus.receive_nowait() is first
    assert bus.receive_nowait() is second
    assert bus.publish(second) is PublishStatus.DUPLICATE
    assert bus.publish(third) is PublishStatus.ACCEPTED
    assert bus.depth == 1


def test_bus_depth_and_rate_limits_do_not_consume_history():
    clock = [0.0]
    bus = EventBus(max_depth=1, rate_per_second=1, clock=lambda: clock[0])
    root = _event("1")
    child = root.child("2", EventType.OPTIMIZATION_REQUESTED, NOW, "optimizer", "job")
    excessive = child.child("3", EventType.OPTIMIZATION_REQUESTED, NOW, "optimizer", "job2")
    assert child.correlation_id == root.correlation_id
    assert child.parent_event_id == root.event_id
    assert bus.publish(excessive) is PublishStatus.DEPTH_LIMIT
    assert bus.publish(root) is PublishStatus.ACCEPTED
    assert bus.publish(child) is PublishStatus.RATE_LIMITED
    clock[0] = 1.0
    assert bus.publish(child) is PublishStatus.ACCEPTED


def test_consumer_can_wait_for_event_without_background_tasks():
    async def consume():
        bus = EventBus()
        expected = _event("pending")
        waiting = asyncio.create_task(bus.receive())
        await asyncio.sleep(0)
        assert not waiting.done()
        bus.publish(expected)
        assert await waiting is expected
        assert bus.depth == 0

    asyncio.run(consume())
