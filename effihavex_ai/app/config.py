"""Validated configuration loader for the HAOS Add-on MVP (L0 read-only lock)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
import re

LOCKED_OPERATING_MODE = "L0_read_only"
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR"})


@dataclass(frozen=True, slots=True)
class AddonConfig:
    operating_mode: str = LOCKED_OPERATING_MODE
    compute_threads: int = 1
    forecast_interval_minutes: int = 30
    tariff_currency: str = "PLN"
    flat_import_rate: Decimal = Decimal("1.15")
    flat_export_rate: Decimal = Decimal("0.35")
    monthly_fixed_charge: Decimal = Decimal("0.00")
    median_blend_weight: float = 0.625
    duplicate_diff_threshold_pct: float = 1.5
    latitude_deg: float | None = None
    longitude_deg: float | None = None
    log_level: str = "INFO"
    ingress_port: int = 8099

    def __post_init__(self) -> None:
        if self.operating_mode != LOCKED_OPERATING_MODE:
            raise ValueError(
                f"Only '{LOCKED_OPERATING_MODE}' is permitted in MVP (got {self.operating_mode!r})"
            )
        if type(self.compute_threads) is not int or not 1 <= self.compute_threads <= 2:
            raise ValueError("compute_threads must be an integer between 1 and 2")
        if type(self.forecast_interval_minutes) is not int or not 15 <= self.forecast_interval_minutes <= 60:
            raise ValueError("forecast_interval_minutes must be an integer between 15 and 60")
        if not _CURRENCY_RE.match(self.tariff_currency):
            raise ValueError("tariff_currency must be a 3-letter uppercase ISO code")
        for field_name in ("flat_import_rate", "flat_export_rate", "monthly_fixed_charge"):
            val = Decimal(str(getattr(self, field_name)))
            if not val.is_finite() or val < 0:
                raise ValueError(f"{field_name} must be finite and non-negative")
            object.__setattr__(self, field_name, val)
        if not 0.0 <= float(self.median_blend_weight) <= 1.0:
            raise ValueError("median_blend_weight must be within [0, 1]")
        if not 0.1 <= float(self.duplicate_diff_threshold_pct) <= 10.0:
            raise ValueError("duplicate_diff_threshold_pct must be within [0.1, 10.0]")
        if (self.latitude_deg is None) != (self.longitude_deg is None):
            raise ValueError("latitude_deg and longitude_deg must be provided together")
        if self.latitude_deg is not None and not -90.0 <= float(self.latitude_deg) <= 90.0:
            raise ValueError("latitude_deg out of range [-90, 90]")
        if self.longitude_deg is not None and not -180.0 <= float(self.longitude_deg) <= 180.0:
            raise ValueError("longitude_deg out of range [-180, 180]")
        if self.log_level not in _VALID_LOG_LEVELS:
            raise ValueError(f"log_level must be one of {sorted(_VALID_LOG_LEVELS)}")
        if type(self.ingress_port) is not int or not 1 <= self.ingress_port <= 65535:
            raise ValueError("ingress_port must be a valid TCP port")

    @classmethod
    def from_options_dict(cls, raw: dict) -> AddonConfig:
        mode = str(raw.get("operating_mode", LOCKED_OPERATING_MODE))
        lat = raw.get("latitude_deg")
        lon = raw.get("longitude_deg")
        return cls(
            operating_mode=mode,
            compute_threads=int(raw.get("compute_threads", 1)),
            forecast_interval_minutes=int(raw.get("forecast_interval_minutes", 30)),
            tariff_currency=str(raw.get("tariff_currency", "PLN")).upper(),
            flat_import_rate=Decimal(str(raw.get("flat_import_rate", "1.15"))),
            flat_export_rate=Decimal(str(raw.get("flat_export_rate", "0.35"))),
            monthly_fixed_charge=Decimal(str(raw.get("monthly_fixed_charge", "0.00"))),
            median_blend_weight=float(raw.get("median_blend_weight", 0.625)),
            duplicate_diff_threshold_pct=float(raw.get("duplicate_diff_threshold_pct", 1.5)),
            latitude_deg=float(lat) if lat is not None else None,
            longitude_deg=float(lon) if lon is not None else None,
            log_level=str(raw.get("log_level", "INFO")).upper(),
            ingress_port=int(raw.get("ingress_port", 8099)),
        )

    @classmethod
    def load(cls, options_path: Path = Path("/data/options.json")) -> AddonConfig:
        if options_path.is_file():
            raw = json.loads(options_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("options.json must contain a JSON object")
            return cls.from_options_dict(raw)
        return cls()
