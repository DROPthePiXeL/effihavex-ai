"""Tier B client for the official PSE RCE public API (api.raporty.pse.pl).

Strictly outside custom_components/effihavex_ai/ to preserve Tier A network boundaries.
Uses Python stdlib urllib with verified TLS and bounded timeouts.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
import json
import ssl
from typing import Any
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from custom_components.effihavex_ai.ehx_core.dynamic_prices import (
    DynamicPriceSeries,
    parse_pse_rce_payload,
)

PSE_RCE_BASE_URL = "https://api.raporty.pse.pl/api/rce-pln"
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_USER_AGENT = "EffiHavex-AI-Worker/0.4.6 (read-only market price client)"


def build_pse_rce_url(business_date: date) -> str:
    """Build the OData-filtered official PSE RCE endpoint URL for one trading day."""
    filt = quote(f"business_date eq '{business_date.isoformat()}'", safe="'=")
    return f"{PSE_RCE_BASE_URL}?$filter={filt}"


def fetch_pse_rce(
    business_date: date,
    *,
    timeout_s: float = 10.0,
    fetched_at: datetime | None = None,
    max_age: timedelta = timedelta(hours=26),
    opener: Callable[..., Any] | None = None,
) -> DynamicPriceSeries:
    """Fetch and parse RCE market prices (PLN/MWh -> PLN/kWh) with verified TLS."""
    url = build_pse_rce_url(business_date)
    req = Request(url, headers={"Accept": "application/json", "User-Agent": _USER_AGENT})
    ctx = ssl.create_default_context()
    open_fn = opener or urlopen
    try:
        kwargs: dict[str, Any] = {"timeout": timeout_s}
        if opener is None:
            kwargs["context"] = ctx
        with open_fn(req, **kwargs) as resp:
            body = resp.read(_MAX_RESPONSE_BYTES + 1)
    except (OSError, URLError) as exc:
        raise RuntimeError(f"PSE RCE request failed: {exc}") from exc
    if len(body) > _MAX_RESPONSE_BYTES:
        raise ValueError("PSE RCE response exceeded maximum allowed size")
    payload = json.loads(body.decode("utf-8"))
    return parse_pse_rce_payload(
        payload,
        fetched_at=fetched_at or datetime.now(UTC),
        max_age=max_age,
    )
