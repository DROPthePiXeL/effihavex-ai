"""Home Assistant Repairs helpers for EffiHavex AI operational issues."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from .const import DOMAIN

ISSUE_STORAGE_CORRUPT = "storage_corrupt_quarantined"
ISSUE_WORKER_UNAVAILABLE = "worker_unavailable"
ISSUE_CONFIG_INVALID = "configuration_invalid"


def async_report_issue(
    hass: HomeAssistant,
    issue_id: str,
    *,
    translation_key: str,
    is_fixable: bool = False,
    severity: str = "warning",
    placeholders: dict[str, str] | None = None,
) -> None:
    """Create or update a non-blocking Repair issue when HA repairs helper is available."""
    try:
        from homeassistant.helpers import issue_registry as ir
    except ImportError:
        return
    sev_map = {
        "warning": ir.IssueSeverity.WARNING,
        "error": ir.IssueSeverity.ERROR,
        "critical": ir.IssueSeverity.CRITICAL,
    }
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=is_fixable,
        severity=sev_map.get(severity, ir.IssueSeverity.WARNING),
        translation_key=translation_key,
        translation_placeholders=placeholders or {},
    )


def async_clear_issue(hass: HomeAssistant, issue_id: str) -> None:
    try:
        from homeassistant.helpers import issue_registry as ir
    except ImportError:
        return
    ir.async_delete_issue(hass, DOMAIN, issue_id)
