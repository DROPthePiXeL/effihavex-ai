"""Tests for weather-aware PV/thermal forecasting helpers and conformal scoring."""

from datetime import UTC, datetime, timedelta

from custom_components.effihavex_ai.ehx_core.forecast_weather import (
    WeatherInput,
    estimate_pv_from_irradiance,
    estimate_thermal_demand_kw,
    pv_weather_factor,
    score_forecast,
    split_conformal_quantile,
)
from custom_components.effihavex_ai.ehx_core.solar import SolarSite
from custom_components.effihavex_ai.ehx_core.temporal import TimeInterval

WARSAW = SolarSite(52.2297, 21.0122)
HOUR = timedelta(hours=1)


def test_weather_pv_clipping_and_thermal_demand():
    t0 = datetime(2026, 6, 21, 10, 0, tzinfo=UTC)
    clear = WeatherInput(TimeInterval(t0, t0 + HOUR), outdoor_temp_c=22.0, cloud_cover_pct=0.0, irradiance_wm2=1000.0)
    overcast = WeatherInput(TimeInterval(t0, t0 + HOUR), outdoor_temp_c=15.0, cloud_cover_pct=100.0, irradiance_wm2=200.0)
    assert pv_weather_factor(clear) == 1.0
    assert pv_weather_factor(overcast) < 0.5
    # 10.8 kWp DC clipped at 8.0 kW AC
    assert estimate_pv_from_irradiance(clear, rated_dc_kw=10.8, system_derate=0.9, inverter_ac_kw=8.0) == 8.0
    assert estimate_thermal_demand_kw(-5.0, indoor_setpoint_c=21.0, heat_loss_coeff_kw_per_k=0.25, internal_gain_kw=0.5) == 6.0


def test_conformal_interval_and_daylight_only_scoring():
    q = split_conformal_quantile([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0], coverage=0.8)
    assert q >= 0.8
    night = TimeInterval(datetime(2026, 12, 21, 0, tzinfo=UTC), datetime(2026, 12, 21, 1, tzinfo=UTC))
    noon = TimeInterval(datetime(2026, 12, 21, 11, tzinfo=UTC), datetime(2026, 12, 21, 12, tzinfo=UTC))
    all_hours = score_forecast([0.0, 2.0], [0.0, 1.0], intervals=[night, noon], solar_site=WARSAW)
    day_only = score_forecast([0.0, 2.0], [0.0, 1.0], intervals=[night, noon], solar_site=WARSAW, daylight_only=True)
    assert all_hours.mae_kw == 0.5 and all_hours.count == 2
    assert day_only.mae_kw == 1.0 and day_only.count == 1
    assert day_only.wape == 0.5
