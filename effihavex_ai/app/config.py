"""Validated configuration loader for the HAOS Add-on MVP (L0 read-only lock)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
import re
from typing import Any

LOCKED_OPERATING_MODE = "L0_read_only"
VALID_LANGUAGES = frozenset({"pl", "en"})
VALID_TARIFF_PLANS = frozenset({"flat", "G11", "G12", "G12w"})
_TARIFF_NORM_MAP = {p.lower(): p for p in VALID_TARIFF_PLANS}
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR"})


@dataclass(frozen=True, slots=True)
class AddonConfig:
    operating_mode: str = LOCKED_OPERATING_MODE
    language: str = "pl"
    compute_threads: int = 1
    forecast_interval_minutes: int = 30
    tariff_currency: str | None = None
    tariff_confirmed: bool = False
    tariff_plan: str = "flat"
    flat_import_rate: Decimal | None = None
    off_peak_import_rate: Decimal | None = None
    flat_export_rate: Decimal | None = None
    monthly_fixed_charge: Decimal | None = None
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
        norm_lang = str(self.language).strip().lower()
        if norm_lang not in VALID_LANGUAGES:
            raise ValueError(f"language must be one of {sorted(VALID_LANGUAGES)} (got {self.language!r})")
        object.__setattr__(self, "language", norm_lang)

        norm_tariff = _TARIFF_NORM_MAP.get(str(self.tariff_plan).strip().lower())
        if norm_tariff is None:
            raise ValueError(
                f"tariff_plan must be one of {sorted(VALID_TARIFF_PLANS)} (got {self.tariff_plan!r})"
            )
        object.__setattr__(self, "tariff_plan", norm_tariff)

        if type(self.compute_threads) is not int or not 1 <= self.compute_threads <= 2:
            raise ValueError("compute_threads must be an integer between 1 and 2")
        if type(self.forecast_interval_minutes) is not int or not 15 <= self.forecast_interval_minutes <= 60:
            raise ValueError("forecast_interval_minutes must be an integer between 15 and 60")
        if self.tariff_currency is not None and not _CURRENCY_RE.fullmatch(self.tariff_currency):
            raise ValueError("tariff_currency must be a 3-letter uppercase ISO code")
        for field_name in ("flat_import_rate", "off_peak_import_rate", "flat_export_rate", "monthly_fixed_charge"):
            raw = getattr(self, field_name)
            if raw is None:
                if self.tariff_confirmed and (field_name != "off_peak_import_rate" or norm_tariff in ("G12", "G12w")):
                    raise ValueError(f"{field_name} required")
                continue
            try:
                val = Decimal(str(raw))
            except ArithmeticError as exc:
                raise ValueError("Invalid rate") from exc
            if not val.is_finite() or val < 0:
                raise ValueError(f"{field_name} must be finite and non-negative")
            object.__setattr__(self, field_name, val)
        if self.tariff_confirmed and not self.tariff_currency:
            raise ValueError("Currency required")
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

    def to_public_dict(self) -> dict[str, Any]:
        """Return read-only JSON-serializable summary of add-on configuration."""
        return {
            "operating_mode": self.operating_mode,
            "language": self.language,
            "compute_threads": self.compute_threads,
            "forecast_interval_minutes": self.forecast_interval_minutes,
            "tariff_currency": self.tariff_currency,
            "tariff_plan": self.tariff_plan,
            "flat_import_rate": float(self.flat_import_rate) if self.flat_import_rate is not None else None,
            "off_peak_import_rate": float(self.off_peak_import_rate) if self.off_peak_import_rate is not None else None,
            "flat_export_rate": float(self.flat_export_rate) if self.flat_export_rate is not None else None,
            "monthly_fixed_charge": float(self.monthly_fixed_charge) if self.monthly_fixed_charge is not None else None,
            "median_blend_weight": self.median_blend_weight,
            "duplicate_diff_threshold_pct": self.duplicate_diff_threshold_pct,
            "latitude_deg": self.latitude_deg,
            "longitude_deg": self.longitude_deg,
            "log_level": self.log_level,
        }

    @classmethod
    def from_options_dict(cls, raw: dict) -> AddonConfig:
        mode = str(raw.get("operating_mode", LOCKED_OPERATING_MODE))
        lat = raw.get("latitude_deg")
        lon = raw.get("longitude_deg")
        return cls(
            operating_mode=mode,
            language=str(raw.get("language", "pl")).strip().lower(),
            compute_threads=int(raw.get("compute_threads", 1)),
            forecast_interval_minutes=int(raw.get("forecast_interval_minutes", 30)),
            tariff_currency=str(raw["tariff_currency"]).upper() if raw.get("tariff_currency") else None,
            tariff_plan=str(raw.get("tariff_plan", "flat")).strip(),
            flat_import_rate=raw.get("flat_import_rate"),
            off_peak_import_rate=raw.get("off_peak_import_rate"),
            flat_export_rate=raw.get("flat_export_rate"),
            monthly_fixed_charge=raw.get("monthly_fixed_charge"),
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
