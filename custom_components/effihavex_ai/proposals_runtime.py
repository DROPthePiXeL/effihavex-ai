"""User proposals, 7-question explainability, staleness invalidation & persistent journal.

Zero physical actuation: accepting a proposal ONLY persists a human decision
inside EffiHavex SQLite storage.
"""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .ehx_core.temporal import as_utc
from .storage import OperationalStore
from .timeline_runtime import TariffCycleRequest

_DECISIONS = frozenset({"accepted_to_plan", "rejected", "deferred", "keep_current"})


def _params_hash(params: dict[str, Any]) -> str:
    return sha256(json.dumps(params, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()[:32]


def _evaluate_staleness(
    record: dict[str, Any],
    *,
    now: datetime,
    tariff_revision: str | None,
    observer_revision: str | None,
) -> dict[str, Any]:
    """Return a copy of the proposal with live staleness flags (never deletes history)."""
    out = dict(record)
    if out.get("status") != "calculated":
        return out
    reasons: list[str] = []
    valid_until = out.get("valid_until")
    if valid_until:
        try:
            if as_utc(now) >= as_utc(datetime.fromisoformat(str(valid_until))):
                reasons.append("expired")
        except ValueError:
            reasons.append("expired")
    if out.get("tariff_revision") != tariff_revision:
        reasons.append("tariff_changed")
    if out.get("observer_revision") != observer_revision:
        reasons.append("source_changed")
    if reasons:
        out["status"] = "stale"
        out["stale_reasons"] = reasons
    return out


def _read_state(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not path.is_file():
        return [], []
    store = OperationalStore(path)
    return store.list_user_proposals(limit=50), store.read_decision_journal(limit=60)


def _save_proposal(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    OperationalStore(path).save_user_proposal(record)


def _get_proposal(path: Path, proposal_id: str) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return OperationalStore(path).get_user_proposal(proposal_id)


def _record_calculation(
    path: Path, proposal: dict[str, Any], occurred_at: datetime,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    store = OperationalStore(path)
    store.save_user_proposal(proposal)
    exp = proposal.get("explanation") or {}
    store.append_decision_journal(
        occurred_at=occurred_at,
        kind="proposal",
        origin="user_proposal",
        proposal_id=str(proposal["proposal_id"]),
        request_id=f"calc:{proposal['proposal_id']}:{proposal['calculation_seq']}",
        revision=str(proposal.get("tariff_revision") or ""),
        outcome=str(proposal.get("calculation_status") or "calculated"),
        payload={
            "title": str(proposal["title"])[:80],
            "currency": exp.get("currency"),
            "cost_delta": exp.get("estimated_delta"),
            "tariff_revision": proposal.get("tariff_revision"),
            "effect_status": "effect_unverified",
        },
    )


def _record_decision(
    path: Path,
    *,
    proposal: dict[str, Any],
    decision: str,
    actor_id: str,
    request_id: str,
    reason_note: str,
    occurred_at: datetime,
) -> tuple[bool, dict[str, Any], dict[str, Any]]:
    path.parent.mkdir(parents=True, exist_ok=True)
    store = OperationalStore(path)
    inserted, journal_entry = store.append_decision_journal(
        occurred_at=occurred_at,
        kind="human_decision",
        origin=f"admin:{actor_id[:16]}",
        proposal_id=str(proposal["proposal_id"]),
        request_id=request_id,
        revision=str(proposal.get("tariff_revision") or ""),
        outcome=decision,
        payload={
            "decision": decision,
            "reason_note": reason_note[:300],
            "tariff_revision": proposal.get("tariff_revision"),
            "effect_status": "effect_unverified",
            "currency": (proposal.get("explanation") or {}).get("currency"),
            "cost_delta": (proposal.get("explanation") or {}).get("estimated_delta"),
        },
    )
    if inserted:
        proposal = dict(proposal)
        proposal["status"] = decision
        proposal["updated_at"] = as_utc(occurred_at).isoformat()
        proposal["decided_at"] = as_utc(occurred_at).isoformat()
        proposal["decided_by"] = actor_id[:64]
        proposal["decision_request_id"] = request_id
        proposal["decision_reason_note"] = reason_note[:300]
        proposal["effect_status"] = "effect_unverified"
        store.save_user_proposal(proposal)
    else:
        existing = store.get_user_proposal(str(proposal["proposal_id"]))
        if existing is not None:
            proposal = existing
    return inserted, proposal, journal_entry


class ProposalsController:
    """Manages user proposals and persistent human decision history."""

    def __init__(self, hass, entry) -> None:
        self._hass = hass
        self._runtime = entry.runtime_data
        self._path = Path(hass.config.path(".storage", f"{DOMAIN}-{entry.entry_id}.sqlite3"))

    def _revisions(self) -> tuple[str | None, str | None]:
        tariffs = self._runtime.tariffs
        observer = self._runtime.observer
        t_rev = None
        if tariffs is not None:
            catalog, _ = tariffs.planning_inputs
            t_rev = catalog.revision
        o_rev = observer.revision if observer is not None else None
        return t_rev, o_rev

    async def async_list(self) -> dict[str, Any]:
        proposals, journal = await self._hass.async_add_executor_job(_read_state, self._path)
        now = dt_util.utcnow()
        t_rev, o_rev = self._revisions()
        checked = [
            _evaluate_staleness(item, now=now, tariff_revision=t_rev, observer_revision=o_rev)
            for item in proposals
        ]
        return {
            "schema_version": 1,
            "proposals": checked,
            "journal": journal,
            "tariff_revision": t_rev,
            "observer_revision": o_rev,
            "physical_control_supported": False,
            "effect_status": "effect_unverified",
        }

    async def async_save_draft(
        self,
        *,
        proposal_id: str | None,
        title: str,
        note: str,
        parameters: dict[str, Any],
        actor_id: str,
    ) -> dict[str, Any]:
        clean_title = str(title or "").strip()
        if not 1 <= len(clean_title) <= 80:
            raise ValueError("title must contain 1 to 80 characters")
        clean_note = str(note or "").strip()[:500]
        # Validate explicit calculation parameters strictly via TariffCycleRequest.
        req = TariffCycleRequest.from_payload({**parameters, "name": clean_title})
        clean_params = {
            "hourly_kwh": list(req.hourly_kwh),
            "horizon_hours": req.horizon_hours,
            "earliest_offset_hours": req.earliest_offset_hours,
            "latest_end_offset_hours": req.latest_end_offset_hours,
            "reference_start_offset": req.reference_start_offset,
            "power_limit_kw": req.power_limit_kw,
        }
        now_iso = as_utc(dt_util.utcnow()).isoformat()
        existing = (
            await self._hass.async_add_executor_job(_get_proposal, self._path, proposal_id)
            if proposal_id else None
        )
        pid = existing["proposal_id"] if existing else f"prop-{uuid4().hex[:16]}"
        record = {
            "schema_version": 1,
            "proposal_id": pid,
            "title": clean_title,
            "note": clean_note,  # Strictly inert descriptive text; excluded from redacted exports.
            "parameters": clean_params,
            "parameters_hash": _params_hash(clean_params),
            "status": "draft",
            "created_at": existing["created_at"] if existing else now_iso,
            "updated_at": now_iso,
            "created_by": existing.get("created_by", actor_id[:64]) if existing else actor_id[:64],
            "tariff_revision": None,
            "observer_revision": None,
            "valid_until": None,
            "explanation": None,
            "comparison": None,
            "calculation_seq": int(existing.get("calculation_seq", 0)) if existing else 0,
            "stale_reasons": [],
            "effect_status": "effect_unverified",
            "physical_control_supported": False,
        }
        await self._hass.async_add_executor_job(_save_proposal, self._path, record)
        return record

    async def async_calculate(self, proposal_id: str, *, actor_id: str) -> dict[str, Any]:
        existing = await self._hass.async_add_executor_job(_get_proposal, self._path, proposal_id)
        if existing is None:
            raise KeyError("proposal not found")
        params = dict(existing["parameters"])
        req = TariffCycleRequest(
            name=str(existing["title"]),
            hourly_kwh=tuple(params["hourly_kwh"]),
            horizon_hours=int(params["horizon_hours"]),
            earliest_offset_hours=int(params["earliest_offset_hours"]),
            latest_end_offset_hours=params.get("latest_end_offset_hours"),
            reference_start_offset=params.get("reference_start_offset"),
            power_limit_kw=params.get("power_limit_kw"),
        )
        comparison = await self._runtime.timeline.async_compare_tariff_cycle(req)
        t_rev, o_rev = self._revisions()
        now = dt_util.utcnow()
        best_idx = comparison.get("best_index")
        ref_idx = comparison.get("reference_index")
        candidates = comparison.get("candidates") or []
        best = candidates[best_idx] if best_idx is not None and best_idx < len(candidates) else None
        ref = candidates[ref_idx] if ref_idx is not None and ref_idx < len(candidates) else None
        explanation = {
            "what": f"{req.name} ({comparison.get('total_kwh')} kWh / {comparison.get('duration_hours')} h)",
            "when": {"start": best["start"], "end": best["end"]} if best else None,
            "why": comparison.get("benefit_status"),
            "compared_to": {"start": ref["start"], "end": ref["end"], "cost": ref["cost"]} if ref else None,
            "estimated_delta": comparison.get("cost_delta"),
            "currency": comparison.get("currency"),
            "best_cost": best["cost"] if best else None,
            "constraints_and_assumptions": {
                "assumption": "grid_import_only",
                "fixed_fee_excluded": True,
                "excluded_reasons": comparison.get("excluded_reasons") or {},
                "power_limit_kw": params.get("power_limit_kw"),
            },
            "valid_until": comparison.get("expires_at"),
            "keep_current_option": True,
            "effect_status": "effect_unverified",
        }
        updated = {
            **existing,
            "status": "calculated" if best is not None else "draft",
            "updated_at": as_utc(now).isoformat(),
            "tariff_revision": comparison.get("tariff_revision") or t_rev,
            "observer_revision": o_rev,
            "valid_until": comparison.get("expires_at"),
            "calculation_seq": int(existing.get("calculation_seq", 0)) + 1,
            "calculation_status": comparison.get("status"),
            "explanation": explanation,
            "comparison": comparison,
            "stale_reasons": [],
            "effect_status": "effect_unverified",
            "physical_control_supported": False,
        }
        await self._hass.async_add_executor_job(_record_calculation, self._path, updated, now)
        return updated

    async def async_decide(
        self,
        proposal_id: str,
        *,
        decision: str,
        actor_id: str,
        request_id: str,
        reason_note: str = "",
    ) -> dict[str, Any]:
        if decision not in _DECISIONS:
            raise ValueError("unsupported decision")
        clean_req = str(request_id or "").strip()
        if not 4 <= len(clean_req) <= 128:
            raise ValueError("request_id must be 4 to 128 characters")
        existing = await self._hass.async_add_executor_job(_get_proposal, self._path, proposal_id)
        if existing is None:
            raise KeyError("proposal not found")
        # Idempotency check BEFORE staleness check so a retried double-click returns the original decision.
        if existing.get("decision_request_id") == clean_req and existing.get("status") == decision:
            return {"proposal": existing, "inserted": False, "physical_control_supported": False}
        now = dt_util.utcnow()
        t_rev, o_rev = self._revisions()
        checked = _evaluate_staleness(existing, now=now, tariff_revision=t_rev, observer_revision=o_rev)
        if checked["status"] != "calculated":
            raise PermissionError(f"stale_proposal:{checked['status']}")
        inserted, saved, journal_entry = await self._hass.async_add_executor_job(
            lambda: _record_decision(
                self._path,
                proposal=checked,
                decision=decision,
                actor_id=actor_id,
                request_id=clean_req,
                reason_note=str(reason_note or "").strip(),
                occurred_at=now,
            )
        )
        return {
            "proposal": saved,
            "journal_entry": journal_entry,
            "inserted": inserted,
            "physical_control_supported": False,
            "effect_status": "effect_unverified",
        }
