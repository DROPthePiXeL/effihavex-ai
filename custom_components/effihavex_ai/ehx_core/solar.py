"""Pure stdlib solar geometry (NOAA approximation) for PV daylight masking."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import acos, asin, cos, degrees, isfinite, radians, sin, tan

from .temporal import TimeInterval, as_utc

# Standard sunrise/sunset depression including refraction and solar semi-diameter.
STANDARD_DAYLIGHT_MIN_ELEVATION_DEG = -0.833


@dataclass(frozen=True, slots=True)
class SolarSite:
    """Geographic coordinates used locally for solar elevation checks."""

    latitude_deg: float
    longitude_deg: float

    def __post_init__(self) -> None:
        if (
            type(self.latitude_deg) not in (int, float)
            or type(self.longitude_deg) not in (int, float)
            or not isfinite(self.latitude_deg)
            or not isfinite(self.longitude_deg)
            or not -90.0 <= float(self.latitude_deg) <= 90.0
            or not -180.0 <= float(self.longitude_deg) <= 180.0
        ):
            raise ValueError("solar site latitude/longitude must be finite valid degrees")
        object.__setattr__(self, "latitude_deg", float(self.latitude_deg))
        object.__setattr__(self, "longitude_deg", float(self.longitude_deg))


def _julian_day(instant: datetime) -> float:
    utc = as_utc(instant)
    # Unix epoch 1970-01-01T00:00:00Z is JD 2440587.5.
    return utc.timestamp() / 86400.0 + 2440587.5


def solar_elevation_deg(site: SolarSite, instant: datetime) -> float:
    """Compute geometric solar elevation angle in degrees using NOAA equations."""
    utc = as_utc(instant)
    jd = _julian_day(utc)
    jc = (jd - 2451545.0) / 36525.0

    geom_mean_long = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360.0
    geom_mean_anom = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    eccent = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)

    anom_rad = radians(geom_mean_anom)
    eq_center = (
        sin(anom_rad) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
        + sin(2.0 * anom_rad) * (0.019993 - 0.000101 * jc)
        + sin(3.0 * anom_rad) * 0.000289
    )
    sun_true_long = geom_mean_long + eq_center
    omega = 125.04 - 1934.136 * jc
    sun_app_long = sun_true_long - 0.00569 - 0.00478 * sin(radians(omega))

    mean_obliq = 23.0 + (26.0 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60.0) / 60.0
    obliq_corr = mean_obliq + 0.00256 * cos(radians(omega))
    obliq_rad = radians(obliq_corr)
    app_rad = radians(sun_app_long)

    decl_rad = asin(max(-1.0, min(1.0, sin(obliq_rad) * sin(app_rad))))
    y = tan(obliq_rad / 2.0) ** 2
    long_rad = radians(geom_mean_long)
    eq_of_time = 4.0 * degrees(
        y * sin(2.0 * long_rad)
        - 2.0 * eccent * sin(anom_rad)
        + 4.0 * eccent * y * sin(anom_rad) * cos(2.0 * long_rad)
        - 0.5 * y * y * sin(4.0 * long_rad)
        - 1.25 * eccent * eccent * sin(2.0 * anom_rad)
    )

    utc_minutes = utc.hour * 60.0 + utc.minute + utc.second / 60.0 + utc.microsecond / 60_000_000.0
    true_solar_time = (utc_minutes + eq_of_time + 4.0 * site.longitude_deg) % 1440.0
    hour_angle = true_solar_time / 4.0 - 180.0 if true_solar_time / 4.0 >= 0 else true_solar_time / 4.0 + 180.0

    lat_rad = radians(site.latitude_deg)
    ha_rad = radians(hour_angle)
    cos_zenith = sin(lat_rad) * sin(decl_rad) + cos(lat_rad) * cos(decl_rad) * cos(ha_rad)
    zenith_deg = degrees(acos(max(-1.0, min(1.0, cos_zenith))))
    return 90.0 - zenith_deg


def interval_has_daylight(
    site: SolarSite,
    interval: TimeInterval,
    *,
    min_elevation_deg: float = STANDARD_DAYLIGHT_MIN_ELEVATION_DEG,
    samples: int = 5,
) -> bool:
    """Return True if any sample within the half-open interval exceeds the elevation threshold."""
    if type(samples) is not int or samples < 2:
        raise ValueError("daylight sampling requires at least two points")
    if not isfinite(min_elevation_deg) or not -90.0 <= min_elevation_deg <= 90.0:
        raise ValueError("minimum solar elevation must be within [-90, 90] degrees")
    span = interval.end - interval.start
    for idx in range(samples):
        fraction = idx / (samples - 1)
        # Avoid sampling strictly past end for the closed check; use interior epsilon for final sample.
        sample_time = interval.start + span * (fraction if idx < samples - 1 else 0.999)
        if solar_elevation_deg(site, sample_time) > min_elevation_deg:
            return True
    return False
