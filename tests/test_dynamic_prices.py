"""Tests for Polish dynamic electricity price parsing, DST, outages, and Tier B PSE client."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import io
import json
import os

import pytest

from custom_components.effihavex_ai.ehx_core.dynamic_prices import (
    CachedPriceProvider,
    ManualSchedulePriceProvider,
    PriceRole,
    SupplierRetailTariff,
    normalize_ha_price_series,
    parse_pse_rce_payload,
)
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval
from ehx_worker.pse_client import build_pse_rce_url, fetch_pse_rce


def _sample_pse_payload() -> dict:
    return {
        "value": [
            {
                "dtime": "2026-06-15 00:15:00",
                "period": "00:00 - 00:15",
                "rce_pln": 428.60,
                "dtime_utc": "2026-06-14 22:15:00",
                "period_utc": "22:00 - 22:15",
                "business_date": "2026-06-15",
                "publication_ts": "2026-06-14 13:48:15.939",
                "publication_ts_utc": "2026-06-14 11:48:15.939",
            },
            # Duplicate of 22:00-22:15 with newer publication timestamp -> should win.
            {
                "dtime": "2026-06-15 00:15:00",
                "period": "00:00 - 00:15",
                "rce_pln": 430.00,
                "dtime_utc": "2026-06-14 22:15:00",
                "period_utc": "22:00 - 22:15",
                "business_date": "2026-06-15",
                "publication_ts_utc": "2026-06-14 12:00:00.000",
            },
            # Missing 22:15-22:30 gap intentionally.
            {
                "dtime": "2026-06-15 00:45:00",
                "period": "00:30 - 00:45",
                "rce_pln": -125.50,
                "dtime_utc": "2026-06-14 22:45:00",
                "period_utc": "22:30 - 22:45",
                "business_date": "2026-06-15",
                "publication_ts_utc": "2026-06-14 12:00:00.000",
            },
        ]
    }


def test_parse_pse_rce_15min_dedup_gaps_and_negative_prices():
    now = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    series = parse_pse_rce_payload(_sample_pse_payload(), fetched_at=now)
    assert series.role is PriceRole.WHOLESALE_RCE
    assert series.resolution_minutes == 15
    assert series.duplicate_count == 1
    assert len(series.points) == 2
    assert series.points[0].price_pln_per_kwh == Decimal("0.430")
    assert series.points[1].price_pln_per_kwh == Decimal("-0.1255")
    assert len(series.missing_intervals) == 1
    assert series.missing_intervals[0].start == datetime(2026, 6, 14, 22, 15, tzinfo=UTC)
    assert series.is_fresh(now, timedelta(hours=26)) is True

    # Forecast preserves gap as None (never zero-fills).
    forecast = series.to_tariff_forecast(profile_id="pse", revision="r1", as_of=datetime(2026, 6, 14, 20, 0, tzinfo=UTC))
    assert len(forecast.windows) == 3
    assert forecast.windows[1].import_rate is None
    assert forecast.windows[2].import_rate == Decimal("-0.1255")


def test_parse_pse_warsaw_dst_23h_and_25h_days():
    # Spring forward 2026-03-29 in Europe/Warsaw (23 hours = 23 hourly slots).
    spring_start = datetime(2026, 3, 28, 23, 0, tzinfo=UTC)
    spring_rows = [
        {
            "dtime_utc": (spring_start + timedelta(hours=i + 1)).strftime("%Y-%m-%d %H:%M:%S"),
            "period_utc": f"{(spring_start + timedelta(hours=i)).strftime('%H:%M')} - {(spring_start + timedelta(hours=i + 1)).strftime('%H:%M')}",
            "rce_pln": 300.0 + i,
            "business_date": "2026-03-29",
            "publication_ts_utc": "2026-03-28 13:00:00",
        }
        for i in range(23)
    ]
    s_series = parse_pse_rce_payload({"result": spring_rows}, fetched_at=datetime(2026, 3, 29, 1, 0, tzinfo=UTC))
    assert len(s_series.points) == 23
    assert s_series.resolution_minutes == 60
    assert s_series.missing_intervals == ()

    # Fall back 2026-10-25 in Europe/Warsaw (25 hours = 25 hourly slots).
    autumn_start = datetime(2026, 10, 24, 22, 0, tzinfo=UTC)
    autumn_rows = [
        {
            "dtime_utc": (autumn_start + timedelta(hours=i + 1)).strftime("%Y-%m-%d %H:%M:%S"),
            "period_utc": f"{(autumn_start + timedelta(hours=i)).strftime('%H:%M')} - {(autumn_start + timedelta(hours=i + 1)).strftime('%H:%M')}",
            "rce_pln": 250.0 + i,
            "business_date": "2026-10-25",
            "publication_ts_utc": "2026-10-24 13:00:00",
        }
        for i in range(25)
    ]
    a_series = parse_pse_rce_payload({"value": autumn_rows}, fetched_at=datetime(2026, 10, 25, 1, 0, tzinfo=UTC))
    assert len(a_series.points) == 25
    assert a_series.missing_intervals == ()


def test_supplier_retail_tariff_and_cached_fallback():
    now = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)
    wholesale = parse_pse_rce_payload(_sample_pse_payload(), fetched_at=now)
    retail = SupplierRetailTariff(
        supplier_name="ExampleOSD",
        commodity_markup_pln_per_kwh=Decimal("0.10"),
        variable_distribution_pln_per_kwh=Decimal("0.25"),
        capacity_fee_pln_per_kwh=Decimal("0.05"),
        excise_pln_per_kwh=Decimal("0.005"),
        vat_rate=Decimal("0.23"),
    ).apply_to_wholesale(wholesale)
    assert retail.role is PriceRole.RETAIL_IMPORT
    # (0.430 + 0.405) * 1.23 = 1.02705 PLN/kWh (wholesale != retail!)
    assert retail.points[0].price_pln_per_kwh == Decimal("1.02705")

    cache = CachedPriceProvider(max_age=timedelta(hours=2))
    assert cache.get_or_fallback("2026-06-15", wholesale, as_of=now) is wholesale
    # Simulate outage 20 hours later -> returns stale cached fallback.
    fallback = cache.get_or_fallback("2026-06-15", None, as_of=now + timedelta(hours=20))
    assert fallback is not None
    assert fallback.stale is True

    # Manual schedule & HA unit conversion.
    manual = ManualSchedulePriceProvider().build(
        [(TimeInterval(now, now + timedelta(hours=1)), "0.75")],
        role=PriceRole.RETAIL_IMPORT,
        as_of=now,
    )
    assert manual.points[0].price_pln_per_kwh == Decimal("0.75")
    ha = normalize_ha_price_series(
        [(TimeInterval(now, now + timedelta(hours=1)), "500")],
        unit="PLN/MWh",
        role=PriceRole.EXPORT_SETTLEMENT,
        source="sensor.rce_mwh",
        fetched_at=now,
    )
    assert ha.points[0].price_pln_per_kwh == Decimal("0.5")


def test_fetch_pse_rce_mocked_and_url_format():
    url = build_pse_rce_url(date(2026, 6, 15))
    assert url.startswith("https://api.raporty.pse.pl/api/rce-pln?$filter=")
    assert "2026-06-15" in url

    raw_bytes = json.dumps(_sample_pse_payload()).encode("utf-8")

    def fake_opener(req, **kwargs):
        assert req.full_url == url
        return io.BytesIO(raw_bytes)

    series = fetch_pse_rce(
        date(2026, 6, 15),
        fetched_at=datetime(2026, 6, 15, 0, 0, tzinfo=UTC),
        opener=fake_opener,
    )
    assert len(series.points) == 2
    assert series.source == "pse:rce-pln"


@pytest.mark.skipif(os.environ.get("EHX_RUN_LIVE_PSE") != "1", reason="Live PSE API test disabled (set EHX_RUN_LIVE_PSE=1)")
def test_fetch_pse_rce_live_smoke():
    series = fetch_pse_rce(date.today())
    assert len(series.points) > 0
