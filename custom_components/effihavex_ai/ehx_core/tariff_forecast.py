"""Compile saved tariff profiles into bounded, causal UTC price windows."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from .contracts import SCHEMA_VERSION
from .tariff_profiles import TariffCatalog
from .tariff_rates import PriceSource, PriceSourceMode
from .tariffs import PriceWindow, TariffSchedule
from .temporal import TimeInterval, as_utc

MAX_TARIFF_FORECAST = timedelta(hours=48)
_MAX_WINDOWS = 256


class ForecastStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class ForecastBlocker(StrEnum):
    NO_ACTIVE_PROFILE = "no_active_profile"
    PUBLICATION_MISSING = "publication_missing"
    PUBLICATION_IN_FUTURE = "publication_in_future"
    NO_MANUAL_RATES = "no_manual_rates"


class ForecastRateGap(StrEnum):
    ENTITY_VALIDITY_UNVERIFIED = "entity_validity_unverified"
    PRICE_UNCONFIGURED = "price_unconfigured"


@dataclass(frozen=True, slots=True)
class ForecastPriceWindow:
    """Rates and gaps for a half-open interval, preserving rule provenance."""

    interval: TimeInterval
    import_rate: Decimal | None
    export_rate: Decimal | None
    import_reason: ForecastRateGap | None
    export_reason: ForecastRateGap | None
    rule_id: str | None
    rule_name: str | None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "start": self.interval.start.isoformat(),
            "end": self.interval.end.isoformat(),
            "import_rate": str(self.import_rate) if self.import_rate is not None else None,
            "export_rate": str(self.export_rate) if self.export_rate is not None else None,
            "import_reason": self.import_reason.value if self.import_reason is not None else None,
            "export_reason": self.export_reason.value if self.export_reason is not None else None,
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
        }


@dataclass(frozen=True, slots=True)
class TariffForecast:
    """One saved catalog revision evaluated for a declared future horizon."""

    interval: TimeInterval
    as_of: datetime
    published_at: datetime | None
    revision: str
    profile_id: str | None
    currency: str | None
    windows: tuple[ForecastPriceWindow, ...]
    blocker: ForecastBlocker | None

    @property
    def status(self) -> ForecastStatus:
        if self.blocker is not None:
            return ForecastStatus.UNAVAILABLE
        if any(window.import_rate is None or window.export_rate is None for window in self.windows):
            return ForecastStatus.PARTIAL
        return ForecastStatus.COMPLETE

    def as_schedule(self) -> TariffSchedule | None:
        """Return a settlement-ready vintage when every interval has both rates."""
        if self.status is not ForecastStatus.COMPLETE:
            return None
        assert self.profile_id is not None and self.currency is not None and self.published_at is not None
        windows = []
        for window in self.windows:
            assert window.import_rate is not None and window.export_rate is not None
            windows.append(PriceWindow(window.interval, window.import_rate, window.export_rate))
        return TariffSchedule(
            self.profile_id, self.revision, self.published_at, self.currency, tuple(windows), "manual_tariff_profile",
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": self.status.value,
            "reason": self.blocker.value if self.blocker is not None else None,
            "start": self.interval.start.isoformat(),
            "end": self.interval.end.isoformat(),
            "as_of": self.as_of.isoformat(),
            "published_at": self.published_at.isoformat() if self.published_at is not None else None,
            "revision": self.revision,
            "profile_id": self.profile_id,
            "currency": self.currency,
            "windows": [window.as_dict() for window in self.windows],
        }


def _future_rate(price: PriceSource) -> tuple[Decimal | None, ForecastRateGap | None]:
    if price.mode is PriceSourceMode.MANUAL:
        return price.value, None
    if price.mode is PriceSourceMode.ENTITY:
        return None, ForecastRateGap.ENTITY_VALIDITY_UNVERIFIED
    return None, ForecastRateGap.PRICE_UNCONFIGURED


def compile_tariff_forecast(
    catalog: TariffCatalog, interval: TimeInterval, *, published_at: datetime | None, as_of: datetime,
) -> TariffForecast:
    """Expand a saved profile into at most 48 hours of future price windows.

    A current entity price lacks delivery-period evidence. Its selected window
    remains visible while the affected direction has no usable future rate.
    """
    as_of = as_utc(as_of)
    if interval.start < as_of or interval.duration > MAX_TARIFF_FORECAST:
        raise ValueError("the tariff forecast requires a future interval of at most 48 hours")
    if published_at is not None:
        published_at = as_utc(published_at)
    profile = catalog.active_profile
    revision = catalog.revision
    if profile is None:
        return TariffForecast(
            interval, as_of, published_at, revision, None, None, (), ForecastBlocker.NO_ACTIVE_PROFILE,
        )
    if published_at is None or published_at > as_of:
        blocker = (
            ForecastBlocker.PUBLICATION_MISSING if published_at is None else ForecastBlocker.PUBLICATION_IN_FUTURE
        )
        return TariffForecast(interval, as_of, published_at, revision, profile.id, profile.currency, (), blocker)

    windows: list[ForecastPriceWindow] = []
    start = interval.start
    while start < interval.end:
        if len(windows) >= _MAX_WINDOWS:
            raise ValueError("tariff forecast exceeded the price window limit")
        selected = profile.resolve_prices(start)
        end = min(interval.end, selected.next_boundary or interval.end)
        import_rate, import_reason = _future_rate(selected.import_price)
        export_rate, export_reason = _future_rate(selected.export_price)
        windows.append(ForecastPriceWindow(
            TimeInterval(start, end), import_rate, export_rate, import_reason, export_reason,
            selected.rule_id, selected.rule_name,
        ))
        start = end
    blocker = (
        None if any(window.import_rate is not None or window.export_rate is not None for window in windows)
        else ForecastBlocker.NO_MANUAL_RATES
    )
    return TariffForecast(interval, as_of, published_at, revision, profile.id, profile.currency, tuple(windows), blocker)


def compile_dynamic_tariff_forecast(
    *,
    profile_id: str,
    currency: str,
    revision: str,
    published_at: datetime,
    as_of: datetime,
    windows: tuple[tuple[TimeInterval, Decimal | None, Decimal | None], ...],
) -> TariffForecast:
    """Compile verified timestamped dynamic market prices (e.g. RCE/day-ahead) causally."""
    as_of = as_utc(as_of)
    published = as_utc(published_at)
    if not windows or len(windows) > _MAX_WINDOWS:
        raise ValueError("dynamic tariff forecast requires 1 to 256 price windows")
    horizon = TimeInterval(windows[0][0].start, windows[-1][0].end)
    if horizon.duration > MAX_TARIFF_FORECAST:
        raise ValueError("dynamic tariff forecast cannot exceed 48 hours")
    if published > as_of:
        return TariffForecast(
            horizon, as_of, published, revision, profile_id, currency, (), ForecastBlocker.PUBLICATION_IN_FUTURE,
        )
    compiled: list[ForecastPriceWindow] = []
    expected_start = windows[0][0].start
    for interval, import_rate, export_rate in windows:
        if interval.start != expected_start:
            raise ValueError("dynamic tariff windows must be contiguous")
        compiled.append(ForecastPriceWindow(
            interval,
            import_rate,
            export_rate,
            None if import_rate is not None else ForecastRateGap.PRICE_UNCONFIGURED,
            None if export_rate is not None else ForecastRateGap.PRICE_UNCONFIGURED,
            "dynamic_schedule",
            "Verified dynamic schedule",
        ))
        expected_start = interval.end
    blocker = (
        None if any(w.import_rate is not None or w.export_rate is not None for w in compiled)
        else ForecastBlocker.NO_MANUAL_RATES
    )
    return TariffForecast(horizon, as_of, published, revision, profile_id, currency, tuple(compiled), blocker)
