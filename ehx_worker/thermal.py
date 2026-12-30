"""Simulation-only single-zone 1R1C thermal model and bounded identification."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from math import expm1, fsum, hypot, isfinite, log1p, sqrt
from numbers import Real

from custom_components.effihavex_ai.ehx_core import TimeInterval


def _finite(value: float, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{field} must be finite")
    try:
        value = float(value)
    except OverflowError as error:
        raise ValueError(f"{field} must be finite") from error
    if not isfinite(value):
        raise ValueError(f"{field} must be finite")
    return value


def _temperature(value: float, field: str) -> float:
    value = _finite(value, field)
    if value < -273.15:
        raise ValueError(f"{field} cannot be below absolute zero")
    return value


class ParameterOrigin(StrEnum):
    CONFIGURED = "configured"
    MANUFACTURER = "manufacturer"
    CALIBRATED = "calibrated"


class ParameterConfidence(StrEnum):
    UNKNOWN = "unknown"
    RESIDUAL_ESTIMATE = "residual_estimate"


class ThermalSampleKind(StrEnum):
    MEASURED = "measured"
    SIMULATED = "simulated"
    ESTIMATED = "estimated"


@dataclass(frozen=True, slots=True)
class ThermalParameter:
    value: float
    origin: ParameterOrigin
    standard_error: float | None = None

    def __post_init__(self) -> None:
        value = _finite(self.value, "thermal parameter")
        if value <= 0:
            raise ValueError("thermal parameters must be strictly positive")
        object.__setattr__(self, "value", value)
        object.__setattr__(self, "origin", ParameterOrigin(self.origin))
        if self.standard_error is not None:
            error = _finite(self.standard_error, "standard error")
            if error < 0:
                raise ValueError("standard error must be non-negative")
            object.__setattr__(self, "standard_error", error)

    @property
    def confidence(self) -> ParameterConfidence:
        if self.standard_error is None:
            return ParameterConfidence.UNKNOWN
        return ParameterConfidence.RESIDUAL_ESTIMATE


@dataclass(frozen=True, slots=True)
class ThermalForcing:
    """Constant input powers over the interval. Negative HVAC power is cooling."""

    interval: TimeInterval
    outdoor_temperature_c: float
    hvac_kw: float = 0.0
    solar_kw: float = 0.0
    internal_kw: float = 0.0

    def __post_init__(self) -> None:
        outdoor = _temperature(self.outdoor_temperature_c, "outdoor temperature")
        object.__setattr__(self, "outdoor_temperature_c", outdoor)
        for field in ("hvac_kw", "solar_kw", "internal_kw"):
            value = _finite(getattr(self, field), field)
            if field != "hvac_kw" and value < 0:
                raise ValueError("solar and internal heat gains must be non-negative")
            object.__setattr__(self, field, value)

    @property
    def gain_kw(self) -> float:
        return fsum((self.hvac_kw, self.solar_kw, self.internal_kw))


@dataclass(frozen=True, slots=True)
class ThermalStep:
    interval: TimeInterval
    start_temperature_c: float
    end_temperature_c: float
    hvac_kwh: float
    solar_gain_kwh: float
    internal_gain_kwh: float
    envelope_exchange_kwh: float
    stored_heat_delta_kwh: float

    @property
    def kind(self) -> ThermalSampleKind:
        return ThermalSampleKind.SIMULATED

    @property
    def energy_residual_kwh(self) -> float:
        return fsum((
            self.stored_heat_delta_kwh, -self.envelope_exchange_kwh,
            -self.hvac_kwh, -self.solar_gain_kwh, -self.internal_gain_kwh,
        ))


@dataclass(frozen=True, slots=True)
class ThermalModel:
    resistance_k_per_kw: ThermalParameter
    capacitance_kwh_per_k: ThermalParameter

    def __post_init__(self) -> None:
        time_constant = _finite(self.time_constant_hours, "thermal time constant")
        if time_constant <= 0:
            raise ValueError("thermal time constant must be positive")

    @classmethod
    def configured(cls, *, resistance_k_per_kw: float, capacitance_kwh_per_k: float) -> ThermalModel:
        return cls(
            ThermalParameter(resistance_k_per_kw, ParameterOrigin.CONFIGURED),
            ThermalParameter(capacitance_kwh_per_k, ParameterOrigin.CONFIGURED),
        )

    @property
    def time_constant_hours(self) -> float:
        return self.resistance_k_per_kw.value * self.capacitance_kwh_per_k.value

    def advance(self, indoor_temperature_c: float, forcing: ThermalForcing) -> ThermalStep:
        """Advance the zone with the exact piecewise-constant RC solution."""
        start = _temperature(indoor_temperature_c, "indoor temperature")
        hours = float(forcing.interval.duration_hours)
        resistance = self.resistance_k_per_kw.value
        capacitance = self.capacitance_kwh_per_k.value
        exterior_delta = forcing.outdoor_temperature_c - start
        equilibrium_delta = exterior_delta + resistance * forcing.gain_kw
        ratio = hours / self.time_constant_hours
        retargeted = -expm1(-ratio)
        increment = retargeted * equilibrium_delta
        end = _temperature(start + increment, "modeled indoor temperature")

        # Mean fraction of the equilibrium temperature shift over the interval.
        if ratio < 1e-4:
            average_response = ratio * (0.5 + ratio * (-1 / 6 + ratio * (1 / 24 - ratio / 120)))
        else:
            average_response = 1 - retargeted / ratio
        envelope_exchange = hours * (exterior_delta - average_response * equilibrium_delta) / resistance
        return ThermalStep(
            forcing.interval, start, end, forcing.hvac_kw * hours, forcing.solar_kw * hours,
            forcing.internal_kw * hours, envelope_exchange, capacitance * increment,
        )


@dataclass(frozen=True, slots=True)
class ThermalObservation:
    forcing: ThermalForcing
    start_temperature_c: float
    end_temperature_c: float
    kind: ThermalSampleKind
    source: str

    def __post_init__(self) -> None:
        for field in ("start_temperature_c", "end_temperature_c"):
            object.__setattr__(self, field, _temperature(getattr(self, field), field))
        object.__setattr__(self, "kind", ThermalSampleKind(self.kind))
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("a thermal observation requires its source")


@dataclass(frozen=True, slots=True)
class ThermalBounds:
    resistance_k_per_kw: tuple[float, float]
    capacitance_kwh_per_k: tuple[float, float]

    def __post_init__(self) -> None:
        for field in ("resistance_k_per_kw", "capacitance_kwh_per_k"):
            lower, upper = (_finite(value, field) for value in getattr(self, field))
            if not 0 < lower < upper:
                raise ValueError("thermal bounds require increasing, strictly positive limits")
            object.__setattr__(self, field, (lower, upper))


@dataclass(frozen=True, slots=True)
class ThermalFidelity:
    observations: int
    rmse_c: float
    mae_c: float
    bias_c: float
    maximum_error_c: float
    sample_kinds: tuple[ThermalSampleKind, ...]


@dataclass(frozen=True, slots=True)
class ThermalCalibration:
    model: ThermalModel
    training: ThermalFidelity
    holdout: ThermalFidelity
    excitation_score: float


def _fidelity(model: ThermalModel, observations: Sequence[ThermalObservation]) -> ThermalFidelity:
    errors = tuple(
        model.advance(item.start_temperature_c, item.forcing).end_temperature_c - item.end_temperature_c
        for item in observations
    )
    count = len(errors)
    return ThermalFidelity(
        count, hypot(*errors) / sqrt(count), fsum(map(abs, errors)) / count, fsum(errors) / count,
        max(map(abs, errors)), tuple(sorted({item.kind for item in observations})),
    )


def _ordered_observations(observations: Sequence[ThermalObservation]) -> None:
    if any(
        right.forcing.interval.start < left.forcing.interval.end
        for left, right in zip(observations, observations[1:])
    ):
        raise ValueError("thermal calibration observations must be chronological and non-overlapping")


def calibrate_thermal_model(
    training: Sequence[ThermalObservation],
    holdout: Sequence[ThermalObservation],
    *,
    bounds: ThermalBounds,
    minimum_training_samples: int = 8,
    minimum_excitation_score: float = 0.001,
) -> ThermalCalibration:
    """Fit exact fixed-cadence transitions and validate on a later holdout.

    The linear transition coefficients recover positive R and C analytically.
    Standard errors use residual variance and first-order uncertainty propagation.
    They summarize fit uncertainty; independence of errors is an assumption.
    """
    if type(minimum_training_samples) is not int or minimum_training_samples < 3:
        raise ValueError("normal-equation calibration requires at least three training samples")
    if len(training) < minimum_training_samples or len(holdout) < 2:
        raise ValueError("insufficient training or holdout observations")
    minimum_excitation_score = _finite(minimum_excitation_score, "excitation threshold")
    if not 0 < minimum_excitation_score <= 1:
        raise ValueError("excitation threshold must be above zero and at most one")
    _ordered_observations(training)
    _ordered_observations(holdout)
    if holdout[0].forcing.interval.start < training[-1].forcing.interval.end:
        raise ValueError("holdout must start after the training intervals")
    reference = training[0].forcing.interval
    if any(item.forcing.interval.duration != reference.duration for item in training):
        raise ValueError("thermal calibration training requires a fixed interval duration")

    exterior = tuple(item.forcing.outdoor_temperature_c - item.start_temperature_c for item in training)
    gains = tuple(item.forcing.gain_kw for item in training)
    changes = tuple(item.end_temperature_c - item.start_temperature_c for item in training)
    exterior_norm, gains_norm = hypot(*exterior), hypot(*gains)
    if exterior_norm == 0 or gains_norm == 0:
        raise ValueError("insufficient thermal excitation")
    standardized_exterior = tuple(value / exterior_norm for value in exterior)
    standardized_gains = tuple(value / gains_norm for value in gains)
    correlation = fsum(a * b for a, b in zip(standardized_exterior, standardized_gains, strict=True))
    excitation = 1 - correlation**2
    if excitation < minimum_excitation_score:
        raise ValueError("insufficient independent thermal excitation")

    exterior_projection = fsum(a * b for a, b in zip(standardized_exterior, changes, strict=True))
    gains_projection = fsum(a * b for a, b in zip(standardized_gains, changes, strict=True))
    response = (exterior_projection - correlation * gains_projection) / excitation / exterior_norm
    gain_response = (gains_projection - correlation * exterior_projection) / excitation / gains_norm
    if not 0 < response < 1 or gain_response <= 0:
        raise ValueError("fit returned physically invalid transition coefficients")
    decay = -log1p(-response)
    resistance = gain_response / response
    capacitance = float(reference.duration_hours) / (resistance * decay)
    if not bounds.resistance_k_per_kw[0] <= resistance <= bounds.resistance_k_per_kw[1]:
        raise ValueError("estimated resistance is outside its physical bounds")
    if not bounds.capacitance_kwh_per_k[0] <= capacitance <= bounds.capacitance_kwh_per_k[1]:
        raise ValueError("estimated capacitance is outside its physical bounds")

    residuals = (
        change - response * outside - gain_response * gain
        for change, outside, gain in zip(changes, exterior, gains, strict=True)
    )
    scaled_error = hypot(*residuals) / sqrt((len(training) - 2) * excitation)

    def standard_error(response_derivative: float, gain_derivative: float) -> float:
        a = response_derivative / exterior_norm
        b = gain_derivative / gains_norm
        return scaled_error * sqrt(max(0.0, a * a + b * b - 2 * correlation * a * b))

    resistance_error = standard_error(-resistance / response, 1 / response)
    capacitance_error = standard_error(
        capacitance * (1 / response - 1 / ((1 - response) * decay)), -capacitance / gain_response,
    )
    model = ThermalModel(
        ThermalParameter(resistance, ParameterOrigin.CALIBRATED, resistance_error),
        ThermalParameter(capacitance, ParameterOrigin.CALIBRATED, capacitance_error),
    )
    return ThermalCalibration(model, _fidelity(model, training), _fidelity(model, holdout), excitation)


@dataclass(frozen=True, slots=True)
class TwoNodeThermalStep:
    interval: TimeInterval
    start_air_c: float
    end_air_c: float
    start_slab_c: float
    end_slab_c: float
    hvac_kwh: float
    solar_gain_kwh: float
    internal_gain_kwh: float
    stored_heat_delta_kwh: float


@dataclass(frozen=True, slots=True)
class TwoNodeThermalModel:
    """Optional 2R2C model: zone air/envelope node + underfloor heating thermal mass.

    State vector x = [T_air, T_slab]^T, integrated exactly via 2x2 real-eigenvalue
    matrix exponential under piecewise-constant forcing over each interval.
    """

    r_air_ext_k_per_kw: ThermalParameter
    c_air_kwh_per_k: ThermalParameter
    r_slab_air_k_per_kw: ThermalParameter
    c_slab_kwh_per_k: ThermalParameter

    @classmethod
    def configured(
        cls,
        *,
        r_air_ext_k_per_kw: float,
        c_air_kwh_per_k: float,
        r_slab_air_k_per_kw: float,
        c_slab_kwh_per_k: float,
    ) -> TwoNodeThermalModel:
        return cls(
            ThermalParameter(r_air_ext_k_per_kw, ParameterOrigin.CONFIGURED),
            ThermalParameter(c_air_kwh_per_k, ParameterOrigin.CONFIGURED),
            ThermalParameter(r_slab_air_k_per_kw, ParameterOrigin.CONFIGURED),
            ThermalParameter(c_slab_kwh_per_k, ParameterOrigin.CONFIGURED),
        )

    def advance(
        self,
        air_temperature_c: float,
        slab_temperature_c: float,
        forcing: ThermalForcing,
        *,
        slab_fraction: float = 0.8,
    ) -> TwoNodeThermalStep:
        """Advance coupled air + floor slab temperatures with exact 2x2 matrix exp."""
        from math import exp

        t_air = _temperature(air_temperature_c, "air temperature")
        t_slab = _temperature(slab_temperature_c, "slab temperature")
        frac = _finite(slab_fraction, "slab_fraction")
        if not 0.0 <= frac <= 1.0:
            raise ValueError("slab_fraction must be within [0, 1]")
        dt = float(forcing.interval.duration_hours)
        r_ae = self.r_air_ext_k_per_kw.value
        c_a = self.c_air_kwh_per_k.value
        r_sa = self.r_slab_air_k_per_kw.value
        c_s = self.c_slab_kwh_per_k.value

        # dx/dt = A x + u
        a11 = -(1.0 / (r_ae * c_a) + 1.0 / (r_sa * c_a))
        a12 = 1.0 / (r_sa * c_a)
        a21 = 1.0 / (r_sa * c_s)
        a22 = -1.0 / (r_sa * c_s)
        q_slab = frac * forcing.hvac_kw
        q_air = (1.0 - frac) * forcing.hvac_kw + forcing.solar_kw + forcing.internal_kw
        u1 = (forcing.outdoor_temperature_c / r_ae + q_air) / c_a
        u2 = q_slab / c_s

        # Steady-state equilibrium x_eq = -A^-1 u
        det_a = a11 * a22 - a12 * a21
        t_air_eq = -(a22 * u1 - a12 * u2) / det_a
        t_slab_eq = -(-a21 * u1 + a11 * u2) / det_a

        # Eigenvalues of symmetric-similar 2x2 Hurwitz matrix are always real & negative.
        tr = a11 + a22
        disc = sqrt(max(0.0, (a11 - a22) ** 2 + 4.0 * a12 * a21))
        lam1 = 0.5 * (tr + disc)
        lam2 = 0.5 * (tr - disc)
        e1 = exp(lam1 * dt)
        e2 = exp(lam2 * dt)
        if abs(lam1 - lam2) > 1e-12:
            # Sylvester formula: exp(A dt) = c0 * I + c1 * A
            c0 = (lam1 * e2 - lam2 * e1) / (lam1 - lam2)
            c1 = (e1 - e2) / (lam1 - lam2)
        else:
            c0 = e1 * (1.0 - lam1 * dt)
            c1 = dt * e1

        d_air = t_air - t_air_eq
        d_slab = t_slab - t_slab_eq
        end_air = _temperature(t_air_eq + (c0 + c1 * a11) * d_air + (c1 * a12) * d_slab, "modeled air temperature")
        end_slab = _temperature(t_slab_eq + (c1 * a21) * d_air + (c0 + c1 * a22) * d_slab, "modeled slab temperature")
        stored_delta = c_a * (end_air - t_air) + c_s * (end_slab - t_slab)
        return TwoNodeThermalStep(
            forcing.interval, t_air, end_air, t_slab, end_slab,
            forcing.hvac_kw * dt, forcing.solar_kw * dt, forcing.internal_kw * dt, stored_delta,
        )


@dataclass(frozen=True, slots=True)
class CopCurvePoint:
    outdoor_c: float
    flow_c: float
    cop: float

    def __post_init__(self) -> None:
        _temperature(self.outdoor_c, "outdoor_c")
        _temperature(self.flow_c, "flow_c")
        cop = _finite(self.cop, "cop")
        if not 0.5 <= cop <= 10.0:
            raise ValueError("COP must be within [0.5, 10.0]")


@dataclass(frozen=True, slots=True)
class CopCurve:
    """Explicitly sourced manufacturer or estimated heat pump COP table (never invented)."""

    points: tuple[CopCurvePoint, ...]
    origin: ParameterOrigin = ParameterOrigin.ESTIMATED if hasattr(ParameterOrigin, "ESTIMATED") else ParameterOrigin.CONFIGURED
    min_modulation_kw: float = 0.0
    max_thermal_kw: float = 10.0

    def __post_init__(self) -> None:
        if not self.points:
            raise ValueError("COP curve requires at least one point")
        if self.min_modulation_kw < 0 or self.max_thermal_kw <= 0 or self.min_modulation_kw > self.max_thermal_kw:
            raise ValueError("invalid heat pump modulation bounds")

    def cop_at(self, outdoor_c: float, flow_c: float, *, part_load_ratio: float = 1.0) -> float:
        """Inverse-distance weighted lookup clamped to table domain, with optional part-load derating."""
        _temperature(outdoor_c, "outdoor_c")
        _temperature(flow_c, "flow_c")
        if not 0.0 < part_load_ratio <= 1.0:
            raise ValueError("part_load_ratio must be in (0, 1]")
        weights = []
        for p in self.points:
            dist = hypot(outdoor_c - p.outdoor_c, flow_c - p.flow_c)
            if dist < 1e-9:
                base = p.cop
                break
            weights.append((1.0 / (dist * dist), p.cop))
        else:
            w_sum = fsum(w for w, _ in weights)
            base = fsum(w * c for w, c in weights) / w_sum
        # Mild conservative part-load cycling penalty below 30% load.
        plr_factor = 1.0 if part_load_ratio >= 0.3 else max(0.75, 0.75 + 0.25 * (part_load_ratio / 0.3))
        return max(1.0, base * plr_factor)
