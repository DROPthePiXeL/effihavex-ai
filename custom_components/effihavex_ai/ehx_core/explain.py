"""Structured, homeowner-friendly Polish & English explanations for advisory decisions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .advisory import AdvisoryAction, AdvisoryDecision, AdvisoryReason, AdvisoryStatus

_REASON_TEXT: dict[str, tuple[str, str]] = {
    AdvisoryReason.POLICY_DISABLED.value: (
        "Rekomendacje są wyłączone lub tryb doradczy jest nieaktywny.",
        "Recommendations are disabled or advisory mode is inactive.",
    ),
    AdvisoryReason.MISSING_MEASUREMENT.value: (
        "Brakuje jednego z wymaganych pomiarów.",
        "One or more required measurements are missing.",
    ),
    AdvisoryReason.INVALID_MEASUREMENT.value: (
        "Jeden z wymaganych pomiarów ma nieprawidłową wartość lub jednostkę.",
        "A required measurement has an invalid value or unit.",
    ),
    AdvisoryReason.STALE_MEASUREMENT.value: (
        "Ostatni odczyt przekroczył maksymalny dozwolony wiek.",
        "The latest reading exceeded the configured maximum age.",
    ),
    AdvisoryReason.FUTURE_MEASUREMENT.value: (
        "Wykryto znacznik czasu w przyszłości — wstrzymano decyzję.",
        "A future timestamp was detected; decision withheld.",
    ),
    AdvisoryReason.INCOHERENT_MEASUREMENTS.value: (
        "Czujniki nie są spójne czasowo lub przekraczają limity urządzenia.",
        "Sensor readings are incoherent or exceed configured device bounds.",
    ),
    AdvisoryReason.EXPORT_SURPLUS.value: (
        "Wykryto nadwyżkę oddawaną do sieci ponad margines bezpieczeństwa.",
        "Grid export surplus exceeds the configured guard margin.",
    ),
    AdvisoryReason.IMPORT_DEFICIT.value: (
        "Pobór z sieci przekracza ustawiony margines bezpieczeństwa.",
        "Grid import exceeds the configured guard margin.",
    ),
    AdvisoryReason.WITHIN_GUARD_MARGIN.value: (
        "Bilans mocy mieści się w strefie martwej — brak działania.",
        "Power flow is within the configured guard margin; holding steady.",
    ),
    AdvisoryReason.SOC_OUTSIDE_BOUNDS.value: (
        "Naładowanie akumulatora jest poza bezpiecznym zakresem SOC.",
        "Battery state of charge is outside configured SOC bounds.",
    ),
    AdvisoryReason.SOC_LIMIT_REACHED.value: (
        "Osiągnięto limit naładowania lub rozładowania akumulatora.",
        "Battery SOC headroom limit has been reached.",
    ),
    AdvisoryReason.BATTERY_POWER_LIMIT.value: (
        "Osiągnięto limit mocy akumulatora.",
        "Configured battery power limit has been reached.",
    ),
    AdvisoryReason.BATTERY_AT_TARGET.value: (
        "Akumulator już pracuje z docelową mocą.",
        "Battery is already operating at the target power.",
    ),
    AdvisoryReason.BATTERY_DIRECTION_CHANGE.value: (
        "Wykryto zmianę kierunku pracy — zaproponowano bezpieczne zatrzymanie przed zmianą.",
        "Opposing battery flow detected; safe stop transition proposed before reversal.",
    ),
    AdvisoryReason.INSUFFICIENT_EXPORT.value: (
        "Nadwyżka PV jest mniejsza niż moc odbiornika i margines.",
        "PV export surplus is below the load rating plus guard margin.",
    ),
}

_ACTION_TEXT: dict[str, tuple[str, str]] = {
    AdvisoryAction.ENABLE_FLEXIBLE_LOAD.value: ("Włącz elastyczny odbiornik", "Enable flexible load"),
    AdvisoryAction.CHARGE_BATTERY.value: ("Ładuj akumulator", "Charge battery"),
    AdvisoryAction.DISCHARGE_BATTERY.value: ("Rozładowuj akumulator", "Discharge battery"),
    AdvisoryAction.STOP_BATTERY.value: ("Zatrzymaj akumulator (0 kW)", "Stop battery (0 kW)"),
}


@dataclass(frozen=True, slots=True)
class DecisionExplanation:
    selected_action: str | None
    status: str
    reason_codes: tuple[str, ...]
    summary_pl: str
    summary_en: str
    data_provenance: tuple[str, ...]
    applied_constraints: tuple[str, ...]
    expected_benefit_note: str | None
    uncertainty_note: str
    rejected_alternatives: tuple[dict[str, str], ...]
    limitations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "selected_action": self.selected_action,
            "status": self.status,
            "reason_codes": list(self.reason_codes),
            "summary_pl": self.summary_pl,
            "summary_en": self.summary_en,
            "data_provenance": list(self.data_provenance),
            "applied_constraints": list(self.applied_constraints),
            "expected_benefit_note": self.expected_benefit_note,
            "uncertainty_note": self.uncertainty_note,
            "rejected_alternatives": list(self.rejected_alternatives),
            "limitations": list(self.limitations),
        }


def explain_advisory_decision(
    decision: AdvisoryDecision,
    *,
    expected_benefit_note: str | None = None,
) -> DecisionExplanation:
    """Produce a transparent, non-fabricated explanation for an AdvisoryDecision."""
    reason_key = decision.reason.value
    reason_pl, reason_en = _REASON_TEXT.get(reason_key, (reason_key, reason_key))
    action_key = decision.action.value if decision.action is not None else None
    if action_key and decision.proposed_kw is not None:
        act_pl, act_en = _ACTION_TEXT.get(action_key, (action_key, action_key))
        summary_pl = f"{act_pl} ({decision.proposed_kw} kW): {reason_pl}"
        summary_en = f"{act_en} ({decision.proposed_kw} kW): {reason_en}"
    else:
        summary_pl = f"Brak działania ({decision.status.value}): {reason_pl}"
        summary_en = f"Hold ({decision.status.value}): {reason_en}"

    provenance = []
    if decision.grid_import_kw is not None or decision.grid_export_kw is not None:
        provenance.append("grid_power_measurement")
    if decision.battery_power_kw is not None:
        provenance.append("battery_power_measurement")
    if decision.soc_percent is not None:
        provenance.append("battery_soc_measurement")

    constraints = ["non_actuating_advisory_only", f"config_revision:{decision.configuration_revision[:12]}"]
    if decision.guard_margin_kw is not None:
        constraints.append(f"guard_margin_kw:{decision.guard_margin_kw}")
    if decision.required_kw is not None:
        constraints.append(f"required_kw:{decision.required_kw}")

    rejected: list[dict[str, str]] = []
    if decision.status is AdvisoryStatus.PROPOSED and action_key == AdvisoryAction.STOP_BATTERY.value:
        rejected.append({
            "action": "immediate_reversal",
            "reason_pl": "Odrzucono natychmiastową zmianę kierunku, aby uniknąć udaru prądowego.",
            "reason_en": "Rejected immediate reversal to avoid abrupt current inversion.",
        })
    elif decision.status is not AdvisoryStatus.PROPOSED:
        rejected.append({
            "action": "issue_proposal",
            "reason_pl": reason_pl,
            "reason_en": reason_en,
        })

    return DecisionExplanation(
        selected_action=action_key,
        status=decision.status.value,
        reason_codes=(reason_key,),
        summary_pl=summary_pl,
        summary_en=summary_en,
        data_provenance=tuple(provenance),
        applied_constraints=tuple(constraints),
        expected_benefit_note=expected_benefit_note,
        uncertainty_note="Deterministic snapshot check; no calibrated confidence percentage is claimed.",
        rejected_alternatives=tuple(rejected),
        limitations=("Advisory only — EffiHavex AI never issues physical commands in development builds.",),
    )
