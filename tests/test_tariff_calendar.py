from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import json

import pytest

from custom_components.effihavex_ai.ehx_core.tariff_calendar import MAX_TARIFF_CALENDAR_RULES, TariffCalendar
from custom_components.effihavex_ai.ehx_core.tariff_profiles import PriceSourceMode, TariffCatalog, TariffProfile


_MANUAL = {"mode": "manual", "value": "0.37", "entity_id": None}
_ENTITY = {"mode": "entity", "value": None, "entity_id": "sensor.sale_price"}


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def _rule(**fields):
    return {
        "id": "off_peak", "name": "Off peak", "weekdays": [0, 1, 2, 3, 4], "start": "06:00", "end": "22:00",
        "effective_from": None, "effective_until": None, "import_price": _MANUAL, "export_price": None,
        **fields,
    }


def _profile(*rules, time_zone="Europe/Warsaw"):
    return TariffProfile.from_dict({
        "id": "grid", "name": "Grid", "currency": "PLN",
        "import_price": {"mode": "manual", "value": "1.20", "entity_id": None}, "export_price": _ENTITY,
        "calendar": {"time_zone": time_zone, "rules": list(rules)},
    })


def test_weekly_clock_selection_is_half_open_and_inherits_each_direction():
    profile = _profile(_rule())
    start = _instant("2026-12-14T05:00:00")
    end = _instant("2026-12-14T21:00:00")
    before = profile.resolve_prices(start - timedelta(microseconds=1))
    active = profile.resolve_prices(start)
    after = profile.resolve_prices(end)

    assert before.import_price.value == after.import_price.value == Decimal("1.2")
    assert before.rule_id is after.rule_id is None
    assert before.next_boundary == start
    assert active.rule_id == "off_peak"
    assert active.rule_name == "Off peak"
    assert active.import_price.value == Decimal("0.37")
    assert active.export_price.entity_id == "sensor.sale_price"
    assert active.next_boundary == end
    assert after.next_boundary == _instant("2026-12-15T05:00:00")


def test_explicit_unconfigured_override_does_not_inherit():
    profile = _profile(_rule(import_price=None, export_price={"mode": "unconfigured"}))
    active = profile.resolve_prices(_instant("2026-12-14T05:00:00"))
    assert active.import_price.value == Decimal("1.2")
    assert active.export_price.mode is PriceSourceMode.UNCONFIGURED


def test_local_effective_dates_and_midnight_are_exclusive_at_end():
    weekdays = list(range(7))
    old = _rule(id="old", weekdays=weekdays, start="00:00", end="24:00",
                effective_from="2026-12-13", effective_until="2026-12-15")
    new = _rule(id="new", weekdays=weekdays, start="00:00", end="24:00",
                effective_from="2026-12-15", effective_until="2026-12-17")
    profile = _profile(old, new)
    start, seam, finish = (_instant(f"2026-12-{day}T23:00:00") for day in (12, 14, 16))

    assert profile.resolve_prices(start - timedelta(seconds=1)).next_boundary == start
    assert profile.resolve_prices(start).rule_id == "old"
    assert profile.resolve_prices(start).next_boundary == seam
    assert profile.resolve_prices(seam).rule_id == "new"
    assert profile.resolve_prices(seam).next_boundary == finish
    assert profile.resolve_prices(finish).rule_id is None
    assert profile.resolve_prices(finish).next_boundary is None


def test_next_boundary_considers_far_future_effective_dates():
    profile = _profile(_rule(weekdays=list(range(7)), start="00:00", end="24:00",
                             effective_from="2035-12-15", effective_until="2040-01-03"))
    before = profile.resolve_prices(_instant("2026-12-13T23:00:00"))
    assert before.rule_id is None
    assert before.next_boundary == _instant("2035-12-14T23:00:00")
    active = profile.resolve_prices(before.next_boundary)
    assert active.rule_id == "off_peak"
    assert active.next_boundary == _instant("2040-01-02T23:00:00")


def test_clock_fold_uses_the_same_rule_in_both_occurrences():
    profile = _profile(_rule(weekdays=[6], start="02:15", end="02:45"))
    first = profile.resolve_prices(_instant("2026-10-25T00:20:00"))
    between = profile.resolve_prices(_instant("2026-10-25T00:50:00"))
    second = profile.resolve_prices(_instant("2026-10-25T01:20:00"))

    assert first.rule_id == second.rule_id == "off_peak"
    assert first.import_price == second.import_price
    assert first.next_boundary == _instant("2026-10-25T00:45:00")
    assert between.rule_id is None
    assert between.next_boundary == _instant("2026-10-25T01:15:00")
    assert second.next_boundary == _instant("2026-10-25T01:45:00")


def test_clock_fold_can_reenter_a_rule_at_the_exact_offset_change():
    profile = _profile(_rule(weekdays=[6], start="01:55", end="02:30"))
    before = profile.resolve_prices(_instant("2026-10-25T00:40:00"))
    after = profile.resolve_prices(_instant("2026-10-25T01:00:00"))
    assert before.rule_id is None
    assert before.next_boundary == _instant("2026-10-25T01:00:00")
    assert after.rule_id == "off_peak"
    assert after.next_boundary == _instant("2026-10-25T01:30:00")


def test_offset_change_without_a_rule_change_is_not_a_boundary():
    profile = _profile(_rule(weekdays=[6], start="02:00", end="03:00"))
    active = profile.resolve_prices(_instant("2026-10-25T00:10:00"))
    assert active.rule_id == "off_peak"
    assert active.next_boundary == _instant("2026-10-25T02:00:00")


def test_spring_gap_skips_a_whole_rule_or_opens_it_at_the_jump():
    missing = _profile(_rule(weekdays=[6], start="02:10", end="02:45"))
    partial = _profile(_rule(weekdays=[6], start="02:30", end="03:30"))
    before = _instant("2026-03-29T00:55:00")
    jump = _instant("2026-03-29T01:00:00")

    assert missing.resolve_prices(before).next_boundary == _instant("2026-04-05T00:10:00")
    assert missing.resolve_prices(jump).rule_id is None
    assert partial.resolve_prices(before).next_boundary == jump
    assert partial.resolve_prices(jump).rule_id == "off_peak"
    assert partial.resolve_prices(jump).next_boundary == _instant("2026-03-29T01:30:00")


def test_non_hour_offset_jump_opens_a_partially_skipped_rule():
    profile = _profile(_rule(weekdays=[6], start="02:15", end="02:55"), time_zone="Australia/Lord_Howe")
    jump = _instant("2026-10-03T15:30:00")
    assert profile.resolve_prices(jump - timedelta(seconds=1)).next_boundary == jump
    assert profile.resolve_prices(jump).rule_id == "off_peak"
    assert profile.resolve_prices(jump).next_boundary == _instant("2026-10-03T15:55:00")


def test_overlap_detects_a_shared_weekday_inside_the_actual_date_intersection():
    old = _rule(id="old", weekdays=[0], start="10:00", end="12:00",
                effective_from="2026-12-13", effective_until="2026-12-15")
    with pytest.raises(ValueError, match="overlap"):
        _profile(old, _rule(id="collides", weekdays=[0], start="11:00", end="14:00",
                            effective_from="2026-12-14", effective_until="2026-12-16"))

    no_monday = _rule(id="unshared_date", weekdays=[0], start="11:00", end="14:00",
                     effective_from="2026-12-13", effective_until="2026-12-14")
    adjacency = _rule(id="same_day_later", weekdays=[0], start="12:00", end="14:00")
    assert _profile(old, no_monday, adjacency).calendar is not None


@pytest.mark.parametrize("overrides", [
    {"start": "24:00"},
    {"start": "22:00", "end": "06:00"},
    {"end": "22:01:00"},
    {"weekdays": [0, 0]},
    {"weekdays": [True]},
    {"weekdays": [7]},
    {"effective_from": "20261214"},
    {"effective_from": "2026-12-14", "effective_until": "2026-12-14"},
    {"import_price": None, "export_price": None},
])
def test_invalid_rule_fields_are_rejected(overrides):
    with pytest.raises(ValueError):
        _profile(_rule(**overrides))


def test_calendar_limits_rule_count_and_requires_an_available_zone():
    with pytest.raises(ValueError, match="24 rules"):
        _profile(*[_rule(id=f"rule_{i}") for i in range(MAX_TARIFF_CALENDAR_RULES + 1)])
    with pytest.raises(ValueError, match="zone"):
        _profile(_rule(), time_zone="Not/A_Zone")
    with pytest.raises(ValueError, match="distinct"):
        _profile(_rule(), _rule(weekdays=[5, 6]))
    with pytest.raises(ValueError, match="aware timestamp"):
        TariffCalendar("UTC").resolve(datetime(2026, 12, 12))


def test_calendar_wire_round_trip_preserves_legacy_revisions_without_calendar():
    legacy = {
        "schema_version": 1, "active_profile_id": "grid", "profiles": [{
            "id": "grid", "name": "Grid", "currency": "PLN",
            "import_price": _MANUAL, "export_price": _ENTITY, "max_age_seconds": 3600,
        }],
    }
    catalog = TariffCatalog.from_dict(legacy)
    expected_hash = sha256(json.dumps(legacy, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode())
    assert catalog.as_dict() == legacy
    assert catalog.revision == expected_hash.hexdigest()
    assert catalog.active_profile is not None
    assert catalog.active_profile.resolve_prices(_instant("2026-12-13T23:00:00")).next_boundary is None

    changed = deepcopy(legacy)
    changed["profiles"][0]["calendar"] = {"time_zone": "UTC", "rules": [_rule()]}
    updated = TariffCatalog.from_dict(changed)
    assert updated.as_dict() == changed
    assert updated.revision != catalog.revision
    assert TariffCatalog.from_dict(updated.as_dict()) == updated
