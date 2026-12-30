"""Persistent Notification Center domain model & synthesis (pure Python stdlib).

Synthesizes actionable, deduplicated notifications from active anomalies,
mapping conflicts, contamination findings, readiness gaps, AI recommendations,
and worker status. Zero network, HA, or external dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from hashlib import sha256
from typing import Any, Mapping, Sequence


class NotificationSeverity(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


class NotificationCategory(StrEnum):
    SYSTEM_WARNING = "system_warning"
    SENSOR_FAILURE = "sensor_failure"
    EQUIPMENT_ANOMALY = "equipment_anomaly"
    AI_RECOMMENDATION = "ai_recommendation"
    CONFIG_CONFLICT = "config_conflict"
    MISSING_PREREQUISITE = "missing_prerequisite"
    OPTIMIZATION_EVENT = "optimization_event"


@dataclass(frozen=True, slots=True)
class NotificationRecord:
    notif_id: str
    created_at: str
    severity: NotificationSeverity
    category: NotificationCategory
    title_pl: str
    title_en: str
    message_pl: str
    message_en: str
    target_view: str | None = None
    device_id: str | None = None
    read: bool = False
    acknowledged: bool = False
    source_key: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "notif_id": self.notif_id,
            "created_at": self.created_at,
            "severity": self.severity.value,
            "category": self.category.value,
            "title_pl": self.title_pl,
            "title_en": self.title_en,
            "message_pl": self.message_pl,
            "message_en": self.message_en,
            "target_view": self.target_view,
            "device_id": self.device_id,
            "read": bool(self.read),
            "acknowledged": bool(self.acknowledged),
            "source_key": self.source_key,
        }


def _stable_id(source_key: str) -> str:
    return "ntf_" + sha256(source_key.encode("utf-8")).hexdigest()[:16]


def synthesize_notifications_from_state(
    *,
    now: datetime,
    anomalies: Sequence[Mapping[str, Any]] = (),
    mapping_conflicts: Sequence[Mapping[str, Any]] = (),
    contamination: Mapping[str, Any] | None = None,
    readiness_modules: Mapping[str, Mapping[str, Any]] | None = None,
    recommendations: Sequence[Mapping[str, Any]] = (),
    worker_status: str = "not_configured",
    existing_source_keys: set[str] | None = None,
) -> list[NotificationRecord]:
    """Build deduplicated notifications from actual runtime state."""
    known = set(existing_source_keys or ())
    ts = now.isoformat()
    out: list[NotificationRecord] = []

    def push(
        source_key: str,
        severity: NotificationSeverity,
        category: NotificationCategory,
        title_pl: str,
        title_en: str,
        message_pl: str,
        message_en: str,
        *,
        target_view: str | None = None,
        device_id: str | None = None,
    ) -> None:
        if source_key in known:
            return
        known.add(source_key)
        out.append(NotificationRecord(
            notif_id=_stable_id(source_key),
            created_at=ts,
            severity=severity,
            category=category,
            title_pl=title_pl,
            title_en=title_en,
            message_pl=message_pl,
            message_en=message_en,
            target_view=target_view,
            device_id=device_id,
            read=False,
            acknowledged=False,
            source_key=source_key,
        ))

    if contamination and contamination.get("contaminated"):
        push(
            "contamination:reference",
            NotificationSeverity.CRITICAL,
            NotificationCategory.CONFIG_CONFLICT,
            "Wykryto skażenie konfiguracji danymi referencyjnymi",
            "Reference installation contamination detected",
            str(contamination.get("consequences_pl") or "Uruchom naprawę w Kreatorze."),
            str(contamination.get("consequences_en") or "Run non-destructive repair in Setup Wizard."),
            target_view="setup-wizard",
        )

    for idx, c in enumerate(mapping_conflicts):
        cid = str(c.get("conflict_id") or c.get("entity_id") or idx)
        push(
            f"conflict:{cid}",
            NotificationSeverity.WARNING,
            NotificationCategory.CONFIG_CONFLICT,
            f"Konflikt mapowania czujnika: {cid}",
            f"Sensor mapping conflict: {cid}",
            str(c.get("reason") or "Ten sam sygnał lub rola przypisana wielokrotnie."),
            str(c.get("reason") or "Duplicate or conflicting entity mapping."),
            target_view="setup-wizard",
            device_id=str(c["device_id"]) if c.get("device_id") else None,
        )

    for idx, anom in enumerate(anomalies):
        aid = str(anom.get("anomaly_id") or anom.get("rule_id") or idx)
        sev_raw = str(anom.get("severity", "warning")).lower()
        sev = (
            NotificationSeverity.CRITICAL if sev_raw in ("critical", "high", "error")
            else NotificationSeverity.WARNING if sev_raw in ("warning", "medium")
            else NotificationSeverity.INFO
        )
        push(
            f"anomaly:{aid}",
            sev,
            NotificationCategory.EQUIPMENT_ANOMALY,
            str(anom.get("title_pl") or f"Anomalia: {aid}"),
            str(anom.get("title_en") or f"Anomaly: {aid}"),
            str(anom.get("evidence") or "Zweryfikuj odczyty urządzenia."),
            str(anom.get("evidence") or "Inspect device measurements."),
            target_view="predictive-maintenance",
            device_id=str(anom["device_id"]) if anom.get("device_id") else None,
        )

    for cap_id, info in (readiness_modules or {}).items():
        st = str(info.get("status", ""))
        if st in ("missing_data", "degraded", "setup_required"):
            missing = ", ".join(str(x) for x in (info.get("missing_items") or ()))
            cat = NotificationCategory.SENSOR_FAILURE if st == "degraded" else NotificationCategory.MISSING_PREREQUISITE
            push(
                f"readiness:{cap_id}:{st}",
                NotificationSeverity.WARNING if st == "degraded" else NotificationSeverity.INFO,
                cat,
                f"Brak wymagań: {cap_id}",
                f"Missing prerequisite: {cap_id}",
                f"Status: {st}" + (f" ({missing})" if missing else ""),
                f"Status: {st}" + (f" ({missing})" if missing else ""),
                target_view=str(info.get("target_view") or "setup-wizard"),
            )

    for idx, rec in enumerate(recommendations[:8]):
        rid = str(rec.get("rec_id") or idx)
        push(
            f"rec:{rid}",
            NotificationSeverity.INFO,
            NotificationCategory.AI_RECOMMENDATION,
            str(rec.get("observation_pl") or f"Rekomendacja {rid}"),
            str(rec.get("observation_en") or f"Recommendation {rid}"),
            str(rec.get("proposed_change_pl") or rec.get("reason_pl") or ""),
            str(rec.get("proposed_change_en") or rec.get("reason_en") or ""),
            target_view="decision-history",
        )

    if worker_status in ("offline", "circuit_open", "degraded"):
        push(
            f"worker:{worker_status}",
            NotificationSeverity.WARNING,
            NotificationCategory.SYSTEM_WARNING,
            "Opcjonalny worker obliczeń niedostępny",
            "Optional compute worker unavailable",
            f"Status workera: {worker_status}. System działa bezpiecznie w trybie Tier A.",
            f"Worker status: {worker_status}. System continues safely in Tier A monitoring mode.",
            target_view="resources-compute",
        )

    return out


def filter_notifications(
    items: Sequence[Mapping[str, Any]],
    *,
    severity: str = "all",
    category: str = "all",
    unread_only: bool = False,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in items:
        if severity != "all" and item.get("severity") != severity:
            continue
        if category != "all" and item.get("category") != category:
            continue
        if unread_only and item.get("read"):
            continue
        result.append(dict(item))
    return result
