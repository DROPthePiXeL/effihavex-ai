"""Optional weather-aware PV/thermal adjustments, split-conformal intervals, and daytime metrics."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil, fsum, isfinite, sqrt

from .solar import SolarSite, interval_has_daylight
from .temporal import TimeInterval


@dataclass(frozen=True, slots=True)
class WeatherInput:
    """Optional local weather observation or forecast (kept strictly on-host)."""

    interval: TimeInterval
    outdoor_temp_c: float | None = None
    cloud_cover_pct: float | None = None
    irradiance_wm2: float | None = None

    def __post_init__(self) -> None:
        if self.outdoor_temp_c is not None and (not isfinite(self.outdoor_temp_c) or self.outdoor_temp_c < -90 or self.outdoor_temp_c > 65):
            raise ValueError("outdoor_temp_c out of physical bounds")
        if self.cloud_cover_pct is not None and (not isfinite(self.cloud_cover_pct) or not 0 <= self.cloud_cover_pct <= 100):
            raise ValueError("cloud_cover_pct must be within [0, 100]")
        if self.irradiance_wm2 is not None and (not isfinite(self.irradiance_wm2) or not 0 <= self.irradiance_wm2 <= 1500):
            raise ValueError("irradiance_wm2 must be within [0, 1500]")


def pv_weather_factor(weather: WeatherInput | None) -> float:
    """Estimate a conservative PV output factor [0, 1] from cloud cover when irradiance is absent."""
    if weather is None or weather.cloud_cover_pct is None:
        return 1.0
    # Kasten-Czeplak clear-sky cloud attenuation approximation (pessimistic floor 0.25).
    c = weather.cloud_cover_pct / 100.0
    return max(0.25, min(1.0, 1.0 - 0.75 * (c ** 3.4)))


def estimate_pv_from_irradiance(
    weather: WeatherInput,
    *,
    rated_dc_kw: float,
    system_derate: float = 0.85,
    inverter_ac_kw: float | None = None,
) -> float | None:
    """Convert plane-of-array or GHI irradiance (W/m²) to AC kW with inverter clipping."""
    if weather.irradiance_wm2 is None:
        return None
    if rated_dc_kw < 0 or not 0 < system_derate <= 1:
        raise ValueError("invalid PV sizing parameters")
    dc_kw = rated_dc_kw * (weather.irradiance_wm2 / 1000.0) * system_derate
    if inverter_ac_kw is not None and inverter_ac_kw > 0:
        return min(dc_kw, inverter_ac_kw)
    return dc_kw


def estimate_thermal_demand_kw(
    outdoor_temp_c: float,
    *,
    indoor_setpoint_c: float = 21.0,
    heat_loss_coeff_kw_per_k: float = 0.2,
    internal_gain_kw: float = 0.3,
) -> float:
    """Simple steady-state heating-degree-hour demand estimate in kW."""
    if heat_loss_coeff_kw_per_k <= 0 or internal_gain_kw < 0:
        raise ValueError("invalid thermal demand parameters")
    gross = max(0.0, indoor_setpoint_c - outdoor_temp_c) * heat_loss_coeff_kw_per_k
    return max(0.0, gross - internal_gain_kw)


def split_conformal_quantile(residuals: Sequence[float], *, coverage: float = 0.80) -> float:
    """Return split-conformal half-width for symmetric target coverage (e.g. 0.80 for P10-P90)."""
    if not 0.0 < coverage < 1.0:
        raise ValueError("coverage must be in (0, 1)")
    abs_res = sorted(abs(r) for r in residuals if isfinite(r))
    n = len(abs_res)
    if n == 0:
        raise ValueError("calibration requires at least one finite residual")
    rank = ceil((n + 1) * coverage)
    index = min(n - 1, max(0, rank - 1))
    return abs_res[index]


@dataclass(frozen=True, slots=True)
class ForecastQualityReport:
    count: int
    mae_kw: float | None
    rmse_kw: float | None
    wape: float | None
    bias_kw: float | None
    interval_coverage: float | None
    mean_interval_width_kw: float | None


def score_forecast(
    actuals: Sequence[float],
    predictions: Sequence[float],
    *,
    intervals: Sequence[TimeInterval] | None = None,
    solar_site: SolarSite | None = None,
    daylight_only: bool = False,
    lowers: Sequence[float] | None = None,
    uppers: Sequence[float] | None = None,
) -> ForecastQualityReport:
    """Compute honest MAE, RMSE, WAPE, bias, and optional P10-P90 coverage/width.

    Set ``daylight_only=True`` with ``solar_site`` so PV metrics are not deflated
    by trivial midnight zeros.
    """
    if len(actuals) != len(predictions):
        raise ValueError("actuals and predictions must have equal length")
    if daylight_only and (intervals is None or solar_site is None or len(intervals) != len(actuals)):
        raise ValueError("daylight_only requires matching intervals and solar_site")
    selected = []
    for i, (y, yhat) in enumerate(zip(actuals, predictions, strict=True)):
        if daylight_only and not interval_has_daylight(solar_site, intervals[i]):  # type: ignore[index,arg-type]
            continue
        if isfinite(y) and isfinite(yhat):
            selected.append((i, float(y), float(yhat)))
    if not selected:
        return ForecastQualityReport(0, None, None, None, None, None, None)
    errors = [yhat - y for _, y, yhat in selected]
    mae = fsum(abs(e) for e in errors) / len(selected)
    rmse = sqrt(fsum(e * e for e in errors) / len(selected))
    denom = fsum(abs(y) for _, y, _ in selected)
    wape = (fsum(abs(e) for e in errors) / denom) if denom > 1e-9 else None
    bias = fsum(errors) / len(selected)
    cov = width = None
    if lowers is not None and uppers is not None and len(lowers) == len(predictions) and len(uppers) == len(predictions):
        hits = 0
        widths = []
        for idx, y, _ in selected:
            lo, hi = float(lowers[idx]), float(uppers[idx])
            if lo <= y <= hi:
                hits += 1
            widths.append(max(0.0, hi - lo))
        cov = hits / len(selected)
        width = fsum(widths) / len(selected)
    return ForecastQualityReport(len(selected), mae, rmse, wape, bias, cov, width)


@dataclass(frozen=True, slots=True)
class ColdStartAssessment:
    is_cold_start: bool
    history_hours: int
    min_required_hours: int
    recommended_mode: str
    warning: str | None


def assess_cold_start(history_hours: int, *, min_required_hours: int = 24) -> ColdStartAssessment:
    """Explicitly surface cold-start limitations without fabricating confidence."""
    if type(history_hours) is not int or history_hours < 0 or min_required_hours < 1:
        raise ValueError("history_hours must be non-negative and min_required_hours positive")
    if history_hours == 0:
        return ColdStartAssessment(
            True, 0, min_required_hours, "unavailable",
            "No historical data available; forecasts withheld without fabricated baselines.",
        )
    if history_hours < min_required_hours:
        return ColdStartAssessment(
            True, history_hours, min_required_hours, "persistence_only_limited",
            f"Only {history_hours} h available (< {min_required_hours} h); confidence intervals unavailable.",
        )
    if history_hours < 168:
        return ColdStartAssessment(
            False, history_hours, min_required_hours, "daily_profile",
            "Less than 7 days of history; weekly seasonality not yet captured.",
        )
    return ColdStartAssessment(False, history_hours, min_required_hours, "weekly_profile", None)


@dataclass(frozen=True, slots=True)
class RollingConformalCalibration:
    target_coverage: float
    calibration_points: int
    latest_half_width_kw: float | None
    out_of_sample: ForecastQualityReport
    lowers: tuple[float | None, ...]
    uppers: tuple[float | None, ...]


def rolling_origin_conformal_calibrate(
    actuals: Sequence[float],
    predictions: Sequence[float],
    *,
    intervals: Sequence[TimeInterval] | None = None,
    solar_site: SolarSite | None = None,
    daylight_only: bool = False,
    min_train_points: int = 24,
    coverage: float = 0.80,
) -> RollingConformalCalibration:
    """Strictly causal rolling-origin split-conformal P10-P90 interval calibration.

    Each forecast interval at index ``i`` is calibrated using only residuals from
    strictly earlier indices ``< i`` (zero future-data leakage).
    """
    if len(actuals) != len(predictions):
        raise ValueError("actuals and predictions must have equal length")
    if daylight_only and (intervals is None or solar_site is None or len(intervals) != len(actuals)):
        raise ValueError("daylight_only requires matching intervals and solar_site")
    if min_train_points < 3 or not 0.0 < coverage < 1.0:
        raise ValueError("invalid min_train_points or coverage")

    past_residuals: list[float] = []
    lowers: list[float | None] = []
    uppers: list[float | None] = []
    eval_actuals: list[float] = []
    eval_preds: list[float] = []
    eval_lows: list[float] = []
    eval_highs: list[float] = []
    eval_intervals: list[TimeInterval] = []
    latest_hw: float | None = None

    for i, (y, yhat) in enumerate(zip(actuals, predictions, strict=True)):
        in_day = (not daylight_only) or interval_has_daylight(solar_site, intervals[i])  # type: ignore[index,arg-type]
        if in_day and len(past_residuals) >= min_train_points and isfinite(yhat):
            hw = split_conformal_quantile(past_residuals, coverage=coverage)
            latest_hw = hw
            lo = max(0.0, float(yhat) - hw)
            hi = max(lo, float(yhat) + hw)
            lowers.append(lo)
            uppers.append(hi)
            if isfinite(y):
                eval_actuals.append(float(y))
                eval_preds.append(float(yhat))
                eval_lows.append(lo)
                eval_highs.append(hi)
                if intervals is not None:
                    eval_intervals.append(intervals[i])
        else:
            lowers.append(None)
            uppers.append(None)
        if in_day and isfinite(y) and isfinite(yhat):
            past_residuals.append(float(yhat) - float(y))

    report = score_forecast(
        eval_actuals,
        eval_preds,
        intervals=eval_intervals if eval_intervals else None,
        solar_site=solar_site if eval_intervals else None,
        daylight_only=False,
        lowers=eval_lows if eval_lows else None,
        uppers=eval_highs if eval_highs else None,
    )
    return RollingConformalCalibration(
        target_coverage=coverage,
        calibration_points=len(eval_actuals),
        latest_half_width_kw=latest_hw,
        out_of_sample=report,
        lowers=tuple(lowers),
        uppers=tuple(uppers),
    )
