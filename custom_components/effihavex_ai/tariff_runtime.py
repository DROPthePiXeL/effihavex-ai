"""Administrator-owned tariff profiles and current Home Assistant prices."""

from __future__ import annotations

from asyncio import Lock
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, localcontext
from functools import partial
from itertools import islice
import logging
from typing import TYPE_CHECKING
from uuid import uuid4

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .const import CONF_TARIFFS, CONF_TARIFFS_SAVED_AT, DOMAIN
from .ehx_core.polish_market import NetBillingPolicy, polish_public_holidays
from .ehx_core.tariff_forecast import compile_tariff_forecast
from .ehx_core.tariff_profiles import (
    PriceSource, TariffCatalog, TariffProfile, indicative_energy_value, normalize_entity_price, parse_price_unit,
)
from .ehx_core.tariffs import TARIFF_DECIMAL_PRECISION
from .ehx_core.temporal import TimeInterval

if TYPE_CHECKING:
    from .runtime import EffiHavexConfigEntry

_LOGGER = logging.getLogger(__name__)
_PRICE_DOMAINS = ("sensor", "number", "input_number")
_SCAN_PER_DOMAIN = 1_024
_SOURCE_LIMIT = 128
_PREVIEW_LIMIT = 16
_PREVIEW_AGE = timedelta(minutes=5)
_MINUTE = timedelta(minutes=1)


class StaleTariffConfiguration(ValueError):
    """The saved tariff catalog changed after an administrator started editing."""


@dataclass(frozen=True, slots=True)
class _Rate:
    mode: str
    status: str
    value: Decimal | None = None
    observed_at: datetime | None = None
    valid_until: datetime | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "mode": self.mode, "status": self.status,
            "value": str(self.value) if self.value is not None else None,
            "observed_at": self.observed_at.isoformat() if self.observed_at is not None else None,
            "valid_until": self.valid_until.isoformat() if self.valid_until is not None else None,
        }

    def before_boundary(self, boundary: datetime | None) -> _Rate:
        """Limit a usable quote to the next configured tariff rule change."""
        if boundary is None or self.status != "ready":
            return self
        expiry = min(self.valid_until, boundary) if self.valid_until is not None else boundary
        return replace(self, valid_until=expiry)


@dataclass(frozen=True, slots=True)
class _Preview:
    catalog: TariffCatalog
    base_revision: str
    actor: str
    expires_at: datetime


class TariffController:
    """Resolve the saved tariff from local state without polling entities in Core."""

    def __init__(self, hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._previews: dict[str, _Preview] = {}
        self._preview_lock = Lock()
        self._forecast_lock = Lock()
        self._catalog = TariffCatalog()
        self._configuration_error = False
        self._saved_at: datetime | None = None

    async def async_load(self) -> None:
        """Load the catalog and its time zones outside the Home Assistant event loop."""
        try:
            self._catalog = await self._hass.async_add_executor_job(
                TariffCatalog.from_dict, self._entry.options.get(CONF_TARIFFS, {}),
            )
        except ValueError:
            _LOGGER.warning("Stored EffiHavex tariff settings are invalid")
            self._configuration_error = True
            return
        stored = self._entry.options.get(CONF_TARIFFS_SAVED_AT)
        if isinstance(stored, str) and len(stored) <= 40:
            stamp = dt_util.parse_datetime(stored)
            if stamp is not None and stamp.tzinfo is not None:
                self._saved_at = stamp.astimezone(UTC)

    def _allowed_source(self, entity_id: str) -> bool:
        registered = er.async_get(self._hass).async_get(entity_id)
        return registered is None or (registered.platform != DOMAIN and not registered.disabled)

    def _sources(self) -> list[dict[str, str]]:
        chosen = set()
        for profile in self._catalog.profiles:
            prices: list[PriceSource | None] = [profile.import_price, profile.export_price]
            if profile.calendar is not None:
                for rule in profile.calendar.rules:
                    prices.extend((rule.import_price, rule.export_price))
            chosen.update(price.entity_id for price in prices if price is not None and price.entity_id is not None)
        ids = dict.fromkeys(state.entity_id for domain in _PRICE_DOMAINS
                           for state in islice(self._hass.states.async_all(domain), _SCAN_PER_DOMAIN))
        ids.update(dict.fromkeys(sorted(chosen)))
        choices = []
        for entity_id in ids:
            if len(choices) >= _SOURCE_LIMIT and entity_id not in chosen:
                continue
            state = self._hass.states.get(entity_id)
            if state is None or state.attributes.get("restored") is True or not self._allowed_source(entity_id):
                continue
            unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
            try:
                parsed = parse_price_unit(unit)
            except ValueError:
                continue
            choices.append({
                "entity_id": entity_id, "name": str(state.name)[:256], "unit": unit, "currency": parsed.currency,
            })
        return sorted(choices, key=lambda source: (source["name"].casefold(), source["entity_id"]))

    def _rate(self, price: PriceSource, profile: TariffProfile, now: datetime) -> _Rate:
        mode = price.mode.value
        if mode == "manual":
            return _Rate(mode, "ready", price.value)
        if price.entity_id is None:
            return _Rate(mode, "not_configured")
        state = self._hass.states.get(price.entity_id)
        if state is None:
            return _Rate(mode, "missing")
        if (state.attributes.get("restored") is True or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
                or not self._allowed_source(price.entity_id)):
            return _Rate(mode, "unavailable")

        observed = state.last_reported
        expiry = observed + timedelta(seconds=profile.max_age_seconds)
        if observed > now:
            return _Rate(mode, "future", observed_at=observed)
        if expiry <= now:
            return _Rate(mode, "stale", observed_at=observed)
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        try:
            parsed = parse_price_unit(unit)
        except ValueError:
            return _Rate(mode, "invalid_unit", observed_at=observed)
        if parsed.currency != profile.currency:
            return _Rate(mode, "currency_mismatch", observed_at=observed)
        try:
            value = normalize_entity_price(state.state, unit, profile.currency)
        except ValueError:
            return _Rate(mode, "invalid_value", observed_at=observed)
        return _Rate(mode, "ready", value, observed, expiry)

    def _quote(
        self, profile: TariffProfile, now: datetime, *, saved_at: datetime | None = None,
    ) -> tuple[dict, _Rate, _Rate, datetime | None]:
        selection = profile.resolve_prices(now)
        boundary = selection.next_boundary
        inbound = self._rate(selection.import_price, profile, now).before_boundary(boundary)
        outbound = self._rate(selection.export_price, profile, now).before_boundary(boundary)
        quote = {"currency": profile.currency, "evaluated_at": now.isoformat(),
                 "import_price": inbound.as_dict(), "export_price": outbound.as_dict()}
        if profile.calendar is not None:
            quote["calendar"] = {
                "time_zone": profile.calendar.time_zone,
                "active_rule_id": selection.rule_id,
                "active_rule_name": selection.rule_name,
                "next_change_at": boundary.isoformat() if boundary is not None else None,
                "saved_at": saved_at.isoformat() if saved_at is not None else None,
            }
        return quote, inbound, outbound, boundary

    def _estimate(
        self, profile: TariffProfile, now: datetime, inbound: _Rate, outbound: _Rate, boundary: datetime | None,
    ) -> dict | None:
        advisory = self._entry.runtime_data.advisory
        snapshot = advisory.current_grid_power(now) if advisory is not None else None
        if snapshot is None:
            return None
        power, valid_until = snapshot
        minutes = 60
        if boundary is not None:
            valid_until = min(valid_until, boundary)
            minutes = min(minutes, (boundary - now) // _MINUTE)
        if minutes <= 0:
            return None
        try:
            with localcontext(prec=TARIFF_DECIMAL_PRECISION):
                import_kwh = power.inbound.value * minutes / 60
                export_kwh = power.outbound.value * minutes / 60
                estimate = indicative_energy_value(
                    import_kwh=import_kwh, export_kwh=export_kwh, import_rate=inbound.value, export_rate=outbound.value,
                )
        except ValueError:
            return None
        return {
            "currency": profile.currency, "duration_minutes": minutes,
            "valid_until": valid_until.isoformat(),
            "import_kwh": str(import_kwh), "export_kwh": str(export_kwh), **estimate.as_dict(),
        }

    def dashboard(self) -> dict:
        """Return the input catalog, current prices and a constant-power example."""
        now = dt_util.utcnow()
        quote, estimate = None, None
        if profile := self._catalog.active_profile:
            quote, inbound, outbound, boundary = self._quote(profile, now, saved_at=self._saved_at)
            estimate = self._estimate(profile, now, inbound, outbound, boundary)
        return {
            "schema_version": 1, "configuration_revision": self._catalog.revision,
            "settings": self._catalog.as_dict(), "sources": self._sources(), "quote": quote,
            "estimate": estimate, "configuration_error": self._configuration_error,
            "default_time_zone": self._hass.config.time_zone,
            "polish_market": {
                "is_polish_holiday_today": now.date() in polish_public_holidays(now.year),
                "presets": [
                    {
                        "id": "rce_2025",
                        "regime": NetBillingPolicy.poland_rce_2025().regime.value,
                        "effective_from": NetBillingPolicy.poland_rce_2025().effective_from.isoformat(),
                        "resolution_minutes": 15,
                        "refund_cap": "0.30",
                        "multiplier": "1.23",
                        "expiry_months": 12,
                        "verification_status": NetBillingPolicy.poland_rce_2025().verification_status,
                        "legal_basis": NetBillingPolicy.poland_rce_2025().legal_basis,
                    },
                    {
                        "id": "rcem_2025",
                        "regime": NetBillingPolicy.poland_rcem_2025().regime.value,
                        "effective_from": NetBillingPolicy.poland_rcem_2025().effective_from.isoformat(),
                        "resolution_minutes": 60,
                        "refund_cap": "0.20",
                        "multiplier": "1.23",
                        "expiry_months": 12,
                        "verification_status": NetBillingPolicy.poland_rcem_2025().verification_status,
                        "legal_basis": NetBillingPolicy.poland_rcem_2025().legal_basis,
                    },
                    {
                        "id": "rce_2024_pre_amendment",
                        "regime": NetBillingPolicy.poland_rce_2024_pre_amendment().regime.value,
                        "effective_from": NetBillingPolicy.poland_rce_2024_pre_amendment().effective_from.isoformat(),
                        "resolution_minutes": 60,
                        "refund_cap": "0.20",
                        "multiplier": "1.00",
                        "expiry_months": 12,
                        "verification_status": NetBillingPolicy.poland_rce_2024_pre_amendment().verification_status,
                        "legal_basis": NetBillingPolicy.poland_rce_2024_pre_amendment().legal_basis,
                    },
                ],
                "disclaimer": "Statutory indicative Ustawa o OZE parameters (Dz.U. 2024 poz. 1847 / t.j. Dz.U. 2026 poz. 68). Verify against your supplier contract.",
            },
        }

    @property
    def planning_inputs(self) -> tuple[TariffCatalog, datetime | None]:
        """Return the immutable saved catalog and its local publication time."""
        return self._catalog, self._saved_at

    async def async_forecast(self, hours: int) -> dict:
        """Compile bounded future price windows from the actually saved rules."""
        if type(hours) is not int or not 1 <= hours <= 48:
            raise ValueError("the forecast horizon must be between 1 and 48 hours")
        if self._forecast_lock.locked():
            raise ValueError("a tariff forecast is already being compiled")
        now = dt_util.utcnow()
        catalog, saved_at = self._catalog, self._saved_at
        interval = TimeInterval(now, now + timedelta(hours=hours))
        async with self._forecast_lock:
            result = await self._hass.async_add_executor_job(
                partial(compile_tariff_forecast, catalog, interval, published_at=saved_at, as_of=now),
            )
        if (self._entry.state is not ConfigEntryState.LOADED or self._entry.runtime_data.tariffs is not self
                or catalog is not self._catalog or saved_at != self._saved_at):
            raise StaleTariffConfiguration("the saved tariffs changed during forecast compilation")
        return result.as_dict()

    async def async_preview(self, settings: dict, revision: str, actor: str) -> dict:
        if revision != self._catalog.revision:
            raise StaleTariffConfiguration("load the saved tariffs before previewing changes")
        if self._preview_lock.locked():
            raise ValueError("a tariff preview is already being validated")
        async with self._preview_lock:
            catalog = await self._hass.async_add_executor_job(TariffCatalog.from_dict, settings)
        if (self._entry.state is not ConfigEntryState.LOADED or self._entry.runtime_data.tariffs is not self
                or revision != self._catalog.revision):
            raise StaleTariffConfiguration("the saved tariffs changed during preview")
        now = dt_util.utcnow()
        token = uuid4().hex
        expiry = now + _PREVIEW_AGE
        self._previews = {key: preview for key, preview in self._previews.items()
                          if preview.expires_at > now and preview.actor != actor}
        if len(self._previews) >= _PREVIEW_LIMIT:
            self._previews.pop(next(iter(self._previews)))
        self._previews[token] = _Preview(catalog, revision, actor, expiry)
        quote = self._quote(catalog.active_profile, now)[0] if catalog.active_profile is not None else None
        return {
            "preview_id": token, "expires_at": expiry.isoformat(),
            "quote": quote, "changes": self._changes(catalog),
        }

    def _changes(self, catalog: TariffCatalog) -> list[dict]:
        changes = []
        if catalog.active_profile_id != self._catalog.active_profile_id:
            changes.append({"field": "active_profile_id", "previous": self._catalog.active_profile_id,
                            "value": catalog.active_profile_id})
        old = {profile.id: profile.as_dict() for profile in self._catalog.profiles}
        new = {profile.id: profile.as_dict() for profile in catalog.profiles}
        for key in dict.fromkeys((*old, *new)):
            previous, value = old.get(key), new.get(key)
            if previous is None or value is None:
                changes.append({"field": f"profiles.{key}", "previous": previous, "value": value})
                continue
            for field in dict.fromkeys((*previous, *value)):
                old_value, new_value = previous.get(field), value.get(field)
                if old_value != new_value:
                    changes.append({"field": f"profiles.{key}.{field}", "previous": old_value, "value": new_value})
        return changes

    def configure(self, preview_id: str, actor: str) -> dict:
        preview = self._previews.get(preview_id)
        now = dt_util.utcnow()
        if (preview is None or preview.actor != actor or preview.expires_at <= now
                or preview.base_revision != self._catalog.revision):
            raise StaleTariffConfiguration("preview the current tariff settings before applying")
        catalog = preview.catalog
        if catalog != self._catalog or self._configuration_error or self._saved_at is None:
            self._hass.config_entries.async_update_entry(self._entry, options={
                **self._entry.options, CONF_TARIFFS: catalog.as_dict(), CONF_TARIFFS_SAVED_AT: now.isoformat(),
            })
            self._catalog = catalog
            self._saved_at = now
            self._configuration_error = False
        self._previews.clear()
        return self.dashboard()
