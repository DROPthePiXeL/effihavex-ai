from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from custom_components.effihavex_ai.ehx_core import TimeInterval
from custom_components.effihavex_ai.ehx_core.tariff_profiles import (
    MAX_TARIFF_PROFILES,
    InvalidPriceUnit,
    PriceCurrencyMismatch,
    PriceSource,
    PriceSourceMode,
    TariffCatalog,
    indicative_energy_value,
    normalize_entity_price,
    parse_price_unit,
)
from custom_components.effihavex_ai.ehx_core.tariffs import (
    GridEnergy, PriceWindow, SettlementRule, TariffSchedule, settle,
)


def _wire_profile(profile_id="local", name="Local tariff"):
    return {
        "id": profile_id,
        "name": name,
        "currency": "pln",
        "import_price": {"mode": "manual", "value": "0.6100", "entity_id": None},
        "export_price": {"mode": "entity", "value": None, "entity_id": "sensor.export_price"},
    }


def test_catalog_preserves_independent_price_sources_and_canonical_revision():
    body = {"schema_version": 1, "active_profile_id": "local", "profiles": [_wire_profile()]}
    catalog = TariffCatalog.from_dict(body)
    profile = catalog.active_profile
    assert profile is not None
    assert profile.currency == "PLN"
    assert profile.max_age_seconds == 3600
    assert profile.import_price.mode is PriceSourceMode.MANUAL
    assert profile.import_price.value == Decimal("0.61")
    assert profile.export_price.mode is PriceSourceMode.ENTITY
    assert profile.export_price.entity_id == "sensor.export_price"
    assert catalog.as_dict()["profiles"][0]["import_price"]["value"] == "0.61"
    assert TariffCatalog.from_dict(catalog.as_dict()) == catalog
    assert TariffCatalog.from_dict(catalog.as_dict()).revision == catalog.revision

    changed = deepcopy(body)
    changed["profiles"][0]["import_price"]["value"] = "0.62"
    assert TariffCatalog.from_dict(changed).revision != catalog.revision
    assert TariffCatalog.from_dict({}).active_profile is None


@pytest.mark.parametrize("price_source", [
    {"mode": "manual", "value": False},
    {"mode": "manual", "value": "nan"},
    {"mode": "manual", "value": "1e1000000"},
    {"mode": "manual", "value": "1e-1000000"},
    {"mode": "manual", "value": "1.1", "entity_id": "sensor.export_price"},
    {"mode": "entity", "entity_id": "switch.grid"},
    {"mode": "entity", "entity_id": "sensor.tariff", "value": "0"},
    {"mode": "unconfigured", "value": "0"},
])
def test_price_sources_reject_misleading_values(price_source):
    with pytest.raises(ValueError):
        PriceSource.from_dict(price_source)


@pytest.mark.parametrize("entity_id", ["sensor.grid", "number.price", "input_number.price"])
def test_configured_numeric_entity_domains(entity_id):
    source = PriceSource.from_dict({"mode": "entity", "entity_id": entity_id})
    assert source.entity_id == entity_id


def test_catalog_enforces_size_uniqueness_and_active_reference():
    with pytest.raises(ValueError, match="distinct"):
        TariffCatalog.from_dict({"profiles": [_wire_profile(), _wire_profile()]})
    with pytest.raises(ValueError, match="distinct"):
        TariffCatalog.from_dict({"profiles": [_wire_profile(), _wire_profile("other", "local tariff")]})
    with pytest.raises(ValueError, match="must exist"):
        TariffCatalog.from_dict({"active_profile_id": "other", "profiles": [_wire_profile()]})
    with pytest.raises(ValueError, match="eight"):
        TariffCatalog.from_dict({"profiles": [_wire_profile(str(i), str(i)) for i in range(MAX_TARIFF_PROFILES + 1)]})
    with pytest.raises(ValueError, match="schema version"):
        TariffCatalog.from_dict({"schema_version": 2})


def test_price_unit_conversion_preserves_sign_and_rejects_mismatch():
    assert parse_price_unit("zł / kWh").currency == "PLN"
    assert parse_price_unit("PLN/MWh").factor_to_kwh == Decimal("0.001")
    assert normalize_entity_price("-280.25", "zł/MWh", "PLN") == Decimal("-0.28025")
    assert normalize_entity_price("0", "EUR/kWh", "eur") == Decimal(0)
    assert normalize_entity_price("0.30000000000000004", "EUR/kWh", "EUR") == Decimal("0.30000000000000004")
    with pytest.raises(PriceCurrencyMismatch):
        normalize_entity_price("0.50", "EUR/kWh", "PLN")


@pytest.mark.parametrize("unit", [None, "", "PLN", "kWh", "ct/kWh", "PLN/mWh", "PLN/kW"])
def test_ambiguous_or_incompatible_price_unit_is_rejected(unit):
    with pytest.raises(InvalidPriceUnit):
        parse_price_unit(unit)


def test_indicative_value_matches_one_window_variable_energy_settlement():
    start = datetime(2026, 12, 12, 22, tzinfo=UTC)
    hour = TimeInterval(start, start + timedelta(hours=1))
    rates = PriceWindow(hour, "0.61", "-0.28")
    schedule = TariffSchedule("reference", "t1", start, "PLN", (rates,), "fixture")
    rule = SettlementRule("billing", "r1", hour, "PLN")
    energy = GridEnergy(hour, "1.25", "0.35")
    expected = settle(schedule, rule, hour, (energy,), as_of=start)

    estimate = indicative_energy_value(
        import_kwh=energy.import_kwh, export_kwh=energy.export_kwh,
        import_rate=rates.import_rate, export_rate=rates.export_rate,
    )
    assert estimate.as_dict() == {"import_cost": "0.7625", "export_value": "-0.098", "net_cost": "0.8605"}
    assert estimate.import_cost == expected.import_cost
    assert estimate.export_value == expected.export_credit
    assert estimate.net_cost == expected.unrounded_total


def test_zero_and_missing_price_or_energy_data_are_kept_distinct():
    result = indicative_energy_value(import_kwh="3", export_kwh="0", import_rate="-0.15", export_rate=None)
    assert result.as_dict() == {"import_cost": "-0.45", "export_value": None, "net_cost": None}
    result = indicative_energy_value(import_kwh=None, export_kwh="1.75", import_rate="0.5", export_rate="0")
    assert result.as_dict() == {"import_cost": None, "export_value": "0", "net_cost": None}
    with pytest.raises(ValueError, match="nonnegative"):
        indicative_energy_value(import_kwh="-1", export_kwh="0", import_rate="0.5", export_rate="0")
