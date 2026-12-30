"""Pure stdlib Polish dynamic electricity price abstractions and PSE RCE parser.

Zero network imports: HTTP transport lives strictly in Tier B (ehx_worker/pse_client.py).
Explicitly distinguishes wholesale RCE market prices, prosumer export settlement
prices, and homeowner retail import prices. Never zero-fills missing intervals.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
import re
from zoneinfo import ZoneInfo

from .engineering import finite_decimal
from .tariff_forecast import MAX_TARIFF_FORECAST, TariffForecast, compile_dynamic_tariff_forecast
from .temporal import TimeInterval, as_utc

_WARSAW = ZoneInfo("Europe/Warsaw")
_THOUSAND = Decimal("1000")
_PERIOD_RE = re.compile(r"^\s*(\d{2}):(\d{2})\s*[-–]\s*(\d{2}):(\d{2})\s*$")


class PriceRole(StrEnum):
    WHOLESALE_RCE = "wholesale_rce"
    EXPORT_SETTLEMENT = "export_settlement"
    RETAIL_IMPORT = "retail_import"


@dataclass(frozen=True, slots=True)
class DynamicPricePoint:
    interval: TimeInterval
    price_pln_per_kwh: Decimal
    role: PriceRole
    source: str
    published_at: datetime | None = None
    resolution_minutes: int = 15

    def __post_init__(self) -> None:
        price = finite_decimal(self.price_pln_per_kwh)
        if self.resolution_minutes not in (15, 60):
            raise ValueError("supported resolutions are 15 or 60 minutes")
        if self.published_at is not None:
            object.__setattr__(self, "published_at", as_utc(self.published_at))
        object.__setattr__(self, "price_pln_per_kwh", price)
        object.__setattr__(self, "role", PriceRole(self.role))


@dataclass(frozen=True, slots=True)
class DynamicPriceSeries:
    points: tuple[DynamicPricePoint, ...]
    role: PriceRole
    source: str
    fetched_at: datetime
    published_at: datetime | None
    resolution_minutes: int
    missing_intervals: tuple[TimeInterval, ...] = ()
    duplicate_count: int = 0
    stale: bool = False
    timezone_name: str = "Europe/Warsaw"

    def __post_init__(self) -> None:
        object.__setattr__(self, "fetched_at", as_utc(self.fetched_at))
        if self.published_at is not None:
            object.__setattr__(self, "published_at", as_utc(self.published_at))
        object.__setattr__(self, "role", PriceRole(self.role))

    def is_fresh(self, as_of: datetime, max_age: timedelta) -> bool:
        if self.stale or max_age <= timedelta():
            return False
        now = as_utc(as_of)
        ref = self.published_at or self.fetched_at
        if ref > now:
            return False
        return (now - ref) <= max_age

    def to_tariff_forecast(
        self,
        *,
        profile_id: str,
        revision: str,
        as_of: datetime,
        role_for_import: bool = True,
        max_hours: int = 48,
    ) -> TariffForecast:
        """Convert contiguous slots into a TariffForecast, keeping gaps explicitly as None."""
        if not self.points:
            raise ValueError("cannot build forecast from empty price series")
        step = timedelta(minutes=self.resolution_minutes)
        by_start = {p.interval.start: p.price_pln_per_kwh for p in self.points}
        start = self.points[0].interval.start
        end = min(self.points[-1].interval.end, start + timedelta(hours=min(max_hours, 48)))
        if end - start > MAX_TARIFF_FORECAST:
            end = start + MAX_TARIFF_FORECAST
        windows: list[tuple[TimeInterval, Decimal | None, Decimal | None]] = []
        cursor = start
        while cursor < end:
            nxt = cursor + step
            rate = by_start.get(cursor)
            imp = rate if role_for_import else None
            exp = None if role_for_import else rate
            windows.append((TimeInterval(cursor, nxt), imp, exp))
            cursor = nxt
        pub = self.published_at or self.fetched_at
        return compile_dynamic_tariff_forecast(
            profile_id=profile_id,
            currency="PLN",
            revision=revision,
            published_at=pub,
            as_of=as_utc(as_of),
            windows=tuple(windows),
        )


def _parse_ts_utc(raw: object) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip().replace("T", " ")
    if text.endswith("Z"):
        text = text[:-1]
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(raw.strip())
        return as_utc(parsed) if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    except ValueError:
        return None


def _parse_period_minutes(period: object) -> int | None:
    if not isinstance(period, str):
        return None
    match = _PERIOD_RE.match(period)
    if not match:
        return None
    sh, sm, eh, em = (int(x) for x in match.groups())
    start_m = sh * 60 + sm
    end_m = eh * 60 + em
    diff = (end_m - start_m) % (24 * 60)
    if diff in (15, 60):
        return diff
    return None


def _parse_local_interval(item: dict[str, object], resolution_minutes: int) -> TimeInterval | None:
    """Resolve interval start/end in UTC, preferring PSE dtime_utc for exact DST handling."""
    step = timedelta(minutes=resolution_minutes)
    end_utc = _parse_ts_utc(item.get("dtime_utc"))
    if end_utc is not None:
        return TimeInterval(end_utc - step, end_utc)

    dtime_raw = item.get("dtime")
    if isinstance(dtime_raw, str) and dtime_raw.strip():
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
            try:
                naive_end = datetime.strptime(dtime_raw.strip(), fmt)
                local_end = naive_end.replace(tzinfo=_WARSAW)
                utc_end = local_end.astimezone(UTC)
                return TimeInterval(utc_end - step, utc_end)
            except ValueError:
                continue

    bdate_raw = item.get("business_date")
    period_raw = item.get("period")
    if isinstance(bdate_raw, str) and isinstance(period_raw, str):
        match = _PERIOD_RE.match(period_raw)
        if match:
            try:
                d = date.fromisoformat(bdate_raw.strip())
            except ValueError:
                return None
            sh, sm = int(match.group(1)), int(match.group(2))
            local_start = datetime(d.year, d.month, d.day, sh, sm, tzinfo=_WARSAW)
            utc_start = local_start.astimezone(UTC)
            return TimeInterval(utc_start, utc_start + step)
    return None


def parse_pse_rce_payload(
    raw: object,
    *,
    fetched_at: datetime,
    max_age: timedelta = timedelta(hours=26),
) -> DynamicPriceSeries:
    """Parse official PSE api.raporty.pse.pl/api/rce-pln JSON (PLN/MWh -> Decimal PLN/kWh).

    Accepts both ``{"value": [...]}`` (OData) and ``{"result": [...]}`` envelopes.
    Deduplicates duplicate intervals keeping the latest ``publication_ts_utc``,
    preserves negative prices verbatim, and reports missing gaps explicitly.
    """
    now = as_utc(fetched_at)
    if isinstance(raw, dict):
        records = raw.get("value") if isinstance(raw.get("value"), list) else raw.get("result")
    else:
        records = None
    if not isinstance(records, list):
        raise ValueError("PSE RCE payload must contain a 'value' or 'result' list")

    dedup: dict[datetime, tuple[DynamicPricePoint, datetime]] = {}
    duplicates = 0
    inferred_res: int | None = None
    latest_pub: datetime | None = None

    for item in records:
        if not isinstance(item, dict):
            continue
        raw_price = item.get("rce_pln")
        if raw_price is None or isinstance(raw_price, bool):
            continue
        try:
            price_kwh = finite_decimal(raw_price) / _THOUSAND
        except ValueError:
            continue
        res = _parse_period_minutes(item.get("period_utc")) or _parse_period_minutes(item.get("period")) or 15
        interval = _parse_local_interval(item, res)
        if interval is None:
            continue
        if inferred_res is None:
            inferred_res = res
        pub = _parse_ts_utc(item.get("publication_ts_utc"))
        if pub is None:
            pub_local_raw = item.get("publication_ts")
            if isinstance(pub_local_raw, str) and pub_local_raw.strip():
                for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
                    try:
                        pub = datetime.strptime(pub_local_raw.strip(), fmt).replace(tzinfo=_WARSAW).astimezone(UTC)
                        break
                    except ValueError:
                        continue
        if pub is not None and (latest_pub is None or pub > latest_pub):
            latest_pub = pub

        point = DynamicPricePoint(
            interval=interval,
            price_pln_per_kwh=price_kwh,
            role=PriceRole.WHOLESALE_RCE,
            source="pse:rce-pln",
            published_at=pub,
            resolution_minutes=res,
        )
        rank = pub or datetime.min.replace(tzinfo=UTC)
        existing = dedup.get(interval.start)
        if existing is not None:
            duplicates += 1
            if rank >= existing[1]:
                dedup[interval.start] = (point, rank)
        else:
            dedup[interval.start] = (point, rank)

    resolution = inferred_res or 15
    points = tuple(entry[0] for _, entry in sorted(dedup.items(), key=lambda kv: kv[0]))
    missing: list[TimeInterval] = []
    if len(points) >= 2:
        step = timedelta(minutes=resolution)
        present = {p.interval.start for p in points}
        cursor = points[0].interval.start
        end = points[-1].interval.start
        while cursor < end:
            if cursor not in present:
                missing.append(TimeInterval(cursor, cursor + step))
            cursor += step

    stale = False
    if latest_pub is not None and (now - latest_pub) > max_age:
        stale = True
    return DynamicPriceSeries(
        points=points,
        role=PriceRole.WHOLESALE_RCE,
        source="pse:rce-pln",
        fetched_at=now,
        published_at=latest_pub,
        resolution_minutes=resolution,
        missing_intervals=tuple(missing),
        duplicate_count=duplicates,
        stale=stale,
        timezone_name="Europe/Warsaw",
    )


@dataclass(frozen=True, slots=True)
class SupplierRetailTariff:
    """Explicit retail tariff adder separating wholesale PSE RCE from homeowner import cost."""

    supplier_name: str
    commodity_markup_pln_per_kwh: Decimal = Decimal("0")
    variable_distribution_pln_per_kwh: Decimal = Decimal("0")
    capacity_fee_pln_per_kwh: Decimal = Decimal("0")
    excise_pln_per_kwh: Decimal = Decimal("0.005")
    vat_rate: Decimal = Decimal("0.23")

    def __post_init__(self) -> None:
        if not self.supplier_name.strip():
            raise ValueError("supplier_name must be non-empty")
        for key in (
            "commodity_markup_pln_per_kwh",
            "variable_distribution_pln_per_kwh",
            "capacity_fee_pln_per_kwh",
            "excise_pln_per_kwh",
            "vat_rate",
        ):
            val = finite_decimal(getattr(self, key))
            if key != "commodity_markup_pln_per_kwh" and val < 0:
                raise ValueError(f"{key} must be non-negative")
            object.__setattr__(self, key, val)

    def apply_to_wholesale(self, series: DynamicPriceSeries) -> DynamicPriceSeries:
        """Transform wholesale PLN/kWh net series into gross retail import PLN/kWh."""
        adders = (
            self.commodity_markup_pln_per_kwh
            + self.variable_distribution_pln_per_kwh
            + self.capacity_fee_pln_per_kwh
            + self.excise_pln_per_kwh
        )
        multiplier = Decimal(1) + self.vat_rate
        retail_points = tuple(
            DynamicPricePoint(
                interval=p.interval,
                price_pln_per_kwh=(p.price_pln_per_kwh + adders) * multiplier,
                role=PriceRole.RETAIL_IMPORT,
                source=f"retail:{self.supplier_name}",
                published_at=p.published_at,
                resolution_minutes=p.resolution_minutes,
            )
            for p in series.points
        )
        return DynamicPriceSeries(
            points=retail_points,
            role=PriceRole.RETAIL_IMPORT,
            source=f"retail:{self.supplier_name}",
            fetched_at=series.fetched_at,
            published_at=series.published_at,
            resolution_minutes=series.resolution_minutes,
            missing_intervals=series.missing_intervals,
            duplicate_count=series.duplicate_count,
            stale=series.stale,
            timezone_name=series.timezone_name,
        )


def normalize_ha_price_series(
    entries: Iterable[tuple[TimeInterval, Decimal | float | str]],
    *,
    unit: str,
    role: PriceRole,
    source: str,
    fetched_at: datetime,
    resolution_minutes: int = 60,
) -> DynamicPriceSeries:
    """Normalize HA entity price records in PLN/kWh or PLN/MWh without zero-filling gaps."""
    norm_unit = unit.strip().upper()
    if norm_unit == "PLN/MWH":
        divisor = _THOUSAND
    elif norm_unit == "PLN/KWH":
        divisor = Decimal(1)
    else:
        raise ValueError(f"unsupported price unit: {unit}")
    dedup: dict[datetime, DynamicPricePoint] = {}
    dups = 0
    for interval, raw_val in entries:
        val = finite_decimal(raw_val) / divisor
        if interval.start in dedup:
            dups += 1
        dedup[interval.start] = DynamicPricePoint(
            interval=interval,
            price_pln_per_kwh=val,
            role=role,
            source=source,
            published_at=fetched_at,
            resolution_minutes=resolution_minutes,
        )
    points = tuple(dedup[k] for k in sorted(dedup))
    return DynamicPriceSeries(
        points=points,
        role=role,
        source=source,
        fetched_at=fetched_at,
        published_at=fetched_at,
        resolution_minutes=resolution_minutes,
        duplicate_count=dups,
    )


class ManualSchedulePriceProvider:
    """Builds a DynamicPriceSeries from explicit local PLN/kWh schedule entries."""

    def __init__(self, source: str = "manual:schedule") -> None:
        self._source = source

    def build(
        self,
        entries: Sequence[tuple[TimeInterval, Decimal | str]],
        *,
        role: PriceRole,
        as_of: datetime,
        resolution_minutes: int = 60,
    ) -> DynamicPriceSeries:
        return normalize_ha_price_series(
            entries,
            unit="PLN/kWh",
            role=role,
            source=self._source,
            fetched_at=as_of,
            resolution_minutes=resolution_minutes,
        )


class CachedPriceProvider:
    """In-memory bounded cache providing stale fallback on provider outage or delay."""

    def __init__(self, *, max_entries: int = 32, max_age: timedelta = timedelta(hours=26)) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        self._max_entries = max_entries
        self._max_age = max_age
        self._cache: dict[str, DynamicPriceSeries] = {}

    def put(self, key: str, series: DynamicPriceSeries) -> None:
        if len(self._cache) >= self._max_entries and key not in self._cache:
            oldest = next(iter(self._cache))
            del self._cache[oldest]
        self._cache[key] = series

    def get(self, key: str, *, as_of: datetime) -> DynamicPriceSeries | None:
        cached = self._cache.get(key)
        if cached is None:
            return None
        if cached.is_fresh(as_of, self._max_age):
            return cached
        return replace(cached, stale=True)

    def get_or_fallback(self, key: str, fetched: DynamicPriceSeries | None, *, as_of: datetime) -> DynamicPriceSeries | None:
        """Store freshly fetched series, or return cached series marked stale on outage."""
        if fetched is not None and fetched.points:
            self.put(key, fetched)
            return fetched
        return self.get(key, as_of=as_of)
