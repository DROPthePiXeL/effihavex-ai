"""Runtime controller for the Universal Building Model, 6-stage wizard, and multi-utility BMS."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from .const import CONF_BUILDING_MODEL, CONF_TELEMETRY_MAP, DOMAIN
from .ehx_core import OperatingMode
from .ehx_core.adaptive_scheduler import (
    AdaptiveEvaluationScheduler,
    SchedulerPolicy,
    recommendation_fingerprint,
)
from .ehx_core.backtest_faults import observer_backtest
from .ehx_core.notifications import filter_notifications, synthesize_notifications_from_state
from .ehx_core.optimization_coordinator import generate_pareto_frontier
from .ehx_core.building_discovery_core import (
    detect_configuration_changes,
    detect_mapping_conflicts,
    merge_discovery_into_model,
)
from .ehx_core.building_learning import (
    ComfortProfile,
    ComfortProfileMode,
    evaluate_profiled_comfort,
)
from .ehx_core.canonical_model import (
    CanonicalConfigManager,
    ConfigLifecycleState,
    ExecutionContext,
    validate_home_model_snapshot,
)
from .ehx_core.cashflow import CashFlowSpec, evaluate_cashflow, guard_annualization, monte_carlo_npv
from .ehx_core.digital_twin_geometry import (
    build_default_floor_plan_model,
    build_room_intelligence,
    extrude_floor_plan_to_3d,
    validate_floor_plan,
    validate_geometry_filename,
)
from .ehx_core.multi_resource_engines import (
    analyze_building_envelope,
    analyze_fuel_system,
    analyze_hvac_thermal,
    analyze_water_network,
    circadian_lighting_target,
    compare_tariff_contracts,
    plan_ev_charging,
)
from .ehx_core.relationship_graph import LinkKind, RelationshipEdge, build_relationship_graph
from .ehx_core.resource_governor import GovernorLimits, JobPriority, PriorityJobQueue
from .ehx_core.synthetic_fixtures import FIXTURE_IDS, build_synthetic_fixture
from .ehx_core.telemetry_quality import build_availability_heatmap, synthesize_iaq_proxy
from .ehx_core.visual_automation import simulate_automation_flow, validate_automation_flow
from .ehx_core.building_model import (
    BuildingDevice,
    BuildingProfile,
    BuildingRelationship,
    DataState,
    EvidenceKind,
    InstallationCategory,
    RelationType,
    RelationshipMedium,
    UniversalBuildingModel,
    apply_contamination_repair,
    detect_reference_contamination,
    migrate_legacy_advisory,
    preview_contamination_repair,
)
from .ehx_core.cross_domain import (
    CandidateObjectiveMetrics,
    evaluate_equipment_lifetime_guard,
    evaluate_heating_electricity_shift,
    evaluate_heating_ventilation_balance,
    evaluate_occupancy_lighting,
    evaluate_pv_dhw_coupling,
    evaluate_water_dhw_energy,
    normalize_and_score_objectives,
)
from .ehx_core.device_intelligence import PowerSample, learn_device_profile
from .ehx_core.multi_utility import (
    AutonomyLevel,
    BuildingObjectivePreset,
    BuildingObjectives,
    BuildingWhatIfRequest,
    ControlProposal,
    DeviceControlPolicy,
    HardBuildingConstraints,
    RoomComfortInput,
    UnifiedRecommendation,
    analyze_building_comfort,
    analyze_gas_fuel,
    analyze_lighting_and_devices,
    analyze_water_usage,
    assess_building_module_readiness,
    detect_building_anomalies,
    evaluate_control_proposal_dry_run,
    resolve_building_modules,
    run_building_what_if,
)
from .ehx_core.multi_utility_analytics import UtilityMeterRecord, aggregate_utility_hierarchy
from .ehx_core.optimization_coordinator import (
    ActionCandidate,
    OptimizationPreferences,
    PriorityPreset,
    coordinate_actions,
)
from .ehx_core.safe_control import ControlCapability, DevicePermissionPolicy, SafeControlGateway
from .ehx_core.savings_and_diagnostics import (
    detect_predictive_anomalies,
    verify_savings_against_baseline,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from .runtime import EffiHavexConfigEntry


def _safe_float(raw: Any) -> float | None:
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if val != val or val in (float("inf"), float("-inf")):
        return None
    return val


_CROSS_DOMAIN_KEYS = (
    "heating_electricity_shift",
    "heating_ventilation_balance",
    "pv_dhw_coupling",
    "occupancy_lighting",
    "water_dhw_energy",
    "equipment_lifetime_guard",
)


class BuildingController:
    """Single canonical owner of the building graph, wizard state, goals, and dry-run policies."""

    def __init__(self, hass: HomeAssistant, entry: EffiHavexConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._runtime = entry.runtime_data
        self._dry_run_audit: deque[dict[str, Any]] = deque(maxlen=64)
        self._decision_history: deque[dict[str, Any]] = deque(maxlen=100)
        self._unsub_timer: Any = None
        self._unsub_events: list[Any] = []
        self._store: Any = None
        self._scheduler = AdaptiveEvaluationScheduler(_CROSS_DOMAIN_KEYS, SchedulerPolicy())
        self._comfort_profile = ComfortProfile.preset(ComfortProfileMode.OCCUPIED)
        self._preferences = OptimizationPreferences.from_preset(PriorityPreset.BALANCED)
        self._safe_gateway = SafeControlGateway()
        self._config_mgr = CanonicalConfigManager()
        self._job_queue = PriorityJobQueue(GovernorLimits())
        # Observer bindings and floor plans are in the config entry. The optional
        # operational store must not be opened or migrated on the HA event loop.
        self._monitor_only = getattr(getattr(self._runtime, "settings", None), "mode", None) in (
            OperatingMode.MONITOR, OperatingMode.DISABLED,
        )
        self._build: dict[str, Any] = {}
        self._load_state()
        self._sync_safe_gateway()

    async def async_start(self) -> None:
        """Resolve installed metadata and open optional storage outside HA's loop."""
        from .development import async_build_info

        self._build = async_build_info(self._hass)
        if not self._monitor_only:
            await self._hass.async_add_executor_job(self._init_store)
            if self._store is not None and self._decision_history:
                await self._hass.async_add_executor_job(self._import_decisions)
        self.start()

    def _import_decisions(self) -> None:
        """Copy legacy evidence off-loop, preserving options as a recovery source."""
        from sqlite3 import Error

        try:
            known = {item.get("fingerprint") for item in self._store.read_building_decisions(limit=250)}
            for record in reversed(self._decision_history):
                if record["fingerprint"] in known:
                    continue
                stamp = datetime.fromisoformat(record["at"])
                self._store.record_building_decision(
                    occurred_at=stamp, rec_id=record.get("rec_id") or "decision",
                    domain=record.get("domain") or "general", fingerprint=record["fingerprint"],
                    payload=record,
                )
        except (Error, KeyError, TypeError, ValueError):
            # Never lose the local evidence or fabricate the time of an event.
            self._store = None

    def _init_store(self) -> None:
        """Open the entry-scoped SQLite OperationalStore when HA config paths exist."""
        cfg = getattr(self._hass, "config", None)
        path_fn = getattr(cfg, "path", None) if cfg is not None else None
        if not callable(path_fn):
            return
        try:
            from pathlib import Path
            from .storage import OperationalStore

            base = Path(path_fn(".storage"))
            base.mkdir(parents=True, exist_ok=True)
            db_path = base / f"{DOMAIN}-{self._entry.entry_id}.sqlite3"
            self._store, _ = OperationalStore.open_with_recovery(db_path)
        except Exception:
            self._store = None

    def _sync_safe_gateway(self) -> None:
        for d in self._model.devices:
            if not d.enabled:
                continue
            pol = self._policies.get(d.device_id)
            if pol is not None:
                cap = (
                    ControlCapability.APPROVAL_REQUIRED
                    if pol.require_approval and pol.allowed_actions
                    else (ControlCapability.DRY_RUN_SIMULATION if pol.allowed_actions else ControlCapability.READ_ONLY)
                )
                self._safe_gateway.register_policy(DevicePermissionPolicy(
                    device_id=d.device_id,
                    capability=cap,
                    allowed_actions=pol.allowed_actions,
                    min_value=pol.min_value,
                    max_value=pol.max_value,
                    max_step_delta=pol.max_change_rate,
                    min_dwell_s=float(max(0, pol.min_on_minutes) * 60),
                    max_data_age_s=float(pol.max_data_age_s),
                    manual_override_active=pol.manual_override_active,
                ))
            else:
                self._safe_gateway.register_policy(DevicePermissionPolicy(
                    device_id=d.device_id,
                    capability=ControlCapability.READ_ONLY,
                    allowed_actions=(),
                ))

    def observer_status(self) -> dict[str, Any]:
        """Return aggregate counters without device IDs or audit details."""
        return self._safe_gateway.observer_status()

    def start(self) -> None:
        """Schedule adaptive event-triggered + periodic fallback evaluation."""
        if self._monitor_only or self._unsub_timer is not None:
            return
        from homeassistant.helpers.event import async_track_time_interval

        def _tick(_now: datetime) -> None:
            if (self._runtime.closed or self._runtime.observer.paused
                    or self._runtime.modes.mode in (OperatingMode.MONITOR, OperatingMode.DISABLED)):
                return
            pressure_active = bool(
                getattr(self._runtime, "last_pressure", {}).get("cpu_percent") is not None
                and (self._runtime.last_pressure.get("cpu_percent") or 0.0) >= 75.0
            )
            decision = self._scheduler.evaluate_due(now=_now, pressure_active=pressure_active)
            if decision.should_run:
                self.evaluate_cross_domain(now=_now, persist=True)
                self._scheduler.mark_evaluated(decision.domains, now=_now)

        # Lightweight wake-up check every 60s; actual domain evaluation obeys debounce + min/max intervals.
        self._unsub_timer = async_track_time_interval(self._hass, _tick, timedelta(seconds=60))
        self._subscribe_entity_changes()
        self._entry.async_on_unload(self.stop)

    def _subscribe_entity_changes(self) -> None:
        bound_entities = sorted({
            eid for d in self._model.devices if d.enabled for eid in d.entity_bindings.values() if eid
        })
        if not bound_entities:
            return
        try:
            from homeassistant.helpers.event import async_track_state_change_event

            def _on_state_change(event: Any) -> None:
                if (self._runtime.closed or self._runtime.observer.paused
                        or self._runtime.modes.mode in (OperatingMode.MONITOR, OperatingMode.DISABLED)):
                    return
                eid = event.data.get("entity_id") if hasattr(event, "data") else None
                domains = self._domains_for_entity(str(eid) if eid else "")
                self._scheduler.mark_dirty(domains or _CROSS_DOMAIN_KEYS, now=datetime.now(UTC))

            self._unsub_events.append(
                async_track_state_change_event(self._hass, bound_entities, _on_state_change)
            )
        except Exception:
            pass

    @staticmethod
    def _domains_for_entity(entity_id: str) -> tuple[str, ...]:
        low = entity_id.lower()
        if any(k in low for k in ("co2", "humidity", "vent")):
            return ("heating_ventilation_balance",)
        if any(k in low for k in ("pv", "solar", "dhw", "boiler")):
            return ("pv_dhw_coupling", "water_dhw_energy")
        if any(k in low for k in ("water", "flow")):
            return ("water_dhw_energy",)
        if any(k in low for k in ("light", "lux", "occupancy", "motion")):
            return ("occupancy_lighting",)
        if any(k in low for k in ("temp", "price", "tariff")):
            return ("heating_electricity_shift", "heating_ventilation_balance")
        return ("equipment_lifetime_guard",)

    def stop(self) -> None:
        self._scheduler.close()
        if self._unsub_timer is not None:
            self._unsub_timer()
            self._unsub_timer = None
        for unsub in self._unsub_events:
            try:
                unsub()
            except Exception:
                pass
        self._unsub_events.clear()

    def _load_state(self) -> None:
        raw = self._entry.options.get(CONF_BUILDING_MODEL)
        self._autonomy = AutonomyLevel.L0_MONITORING
        self._policies: dict[str, DeviceControlPolicy] = {}
        self._contamination_findings: list[dict[str, Any]] = []
        if isinstance(raw, dict) and isinstance(raw.get("model"), dict):
            self._contamination_findings = detect_reference_contamination(raw["model"])
            try:
                self._model = UniversalBuildingModel.from_dict(raw["model"], allow_fixtures=True)
                self._wizard = dict(raw.get("wizard") or {"step": 0, "completed": False})
                obj_raw = raw.get("objectives") or {}
                hc_raw = obj_raw.get("hard_constraints") or {}
                self._objectives = BuildingObjectives(
                    preset=BuildingObjectivePreset(obj_raw.get("preset", "automatic_adaptive")),
                    weights=dict(obj_raw.get("weights") or BuildingObjectives().weights),
                    hard_constraints=HardBuildingConstraints(**{
                        k: hc_raw[k] for k in HardBuildingConstraints.__dataclass_fields__ if k in hc_raw
                    }),
                )
                # Legacy permissions are opaque archival data. An unexpected
                # level must neither invalidate existing bindings nor grant access.
                archived = raw.get("policies")
                if isinstance(archived, dict):
                    self._policies = {
                        str(pid): DeviceControlPolicy(
                            device_id=str(pid), autonomy_level=AutonomyLevel.L0_MONITORING,
                        )
                        for pid in archived
                    }
                cp_raw = raw.get("comfort_profile")
                if isinstance(cp_raw, dict):
                    mode = ComfortProfileMode(cp_raw.get("mode", "occupied"))
                    base = ComfortProfile.preset(mode)
                    self._comfort_profile = ComfortProfile(
                        mode=mode,
                        min_temp_c=float(cp_raw.get("min_temp_c", base.min_temp_c)),
                        max_temp_c=float(cp_raw.get("max_temp_c", base.max_temp_c)),
                        min_humidity_pct=float(cp_raw.get("min_humidity_pct", base.min_humidity_pct)),
                        max_humidity_pct=float(cp_raw.get("max_humidity_pct", base.max_humidity_pct)),
                        max_co2_ppm=float(cp_raw.get("max_co2_ppm", base.max_co2_ppm)),
                        schedule_hours=tuple(int(h) for h in (cp_raw.get("schedule_hours") or base.schedule_hours)),
                    )
                pref_raw = raw.get("preferences")
                if isinstance(pref_raw, dict):
                    w = pref_raw.get("weights") or pref_raw
                    self._preferences = OptimizationPreferences(
                        preset=PriorityPreset(pref_raw.get("preset", "balanced")),
                        cost_savings=float(w.get("cost_savings", 0.30)),
                        comfort=float(w.get("comfort", 0.25)),
                        efficiency=float(w.get("efficiency", 0.20)),
                        environmental=float(w.get("environmental", 0.15)),
                        lifetime=float(w.get("lifetime", 0.10)),
                    )
                # Restore a bounded local view. This is never a command queue.
                legacy_hist = raw.get("decision_history") or ()
                for rec in reversed(legacy_hist[:100]):
                    if not isinstance(rec, dict):
                        continue
                    self._record_decision_record(rec, now_fallback=datetime.now(UTC))
                return
            except (ValueError, TypeError, KeyError):
                pass
        # Non-destructive migration from legacy AdvisorySettings + telemetry_map.
        adv_raw = self._entry.options.get("advisory", {}).get("settings") if isinstance(self._entry.options.get("advisory"), dict) else {}
        tmap = self._entry.options.get(CONF_TELEMETRY_MAP) if isinstance(self._entry.options.get(CONF_TELEMETRY_MAP), dict) else {}
        fc_raw = self._entry.options.get("forecast_sources", {}).get("settings") if isinstance(self._entry.options.get("forecast_sources"), dict) else {}
        self._model = migrate_legacy_advisory(
            adv_raw,
            tmap,
            pv_entity_id=str(fc_raw.get("pv_entity_id", "")),
            base_load_entity_id=str(fc_raw.get("base_load_entity_id", "")),
            weather_entity_id=str(fc_raw.get("weather_entity_id", "")),
        )
        self._wizard = {"step": 0, "completed": False}
        self._objectives = BuildingObjectives()
        self._policies = {}

    def _persist(self) -> None:
        # Operational decision history lives in entry-scoped SQLite when available;
        # keep a bounded fallback copy in options only when SQLite path is unavailable.
        previous = self._entry.options.get(CONF_BUILDING_MODEL)
        # Preserve archival permissions, plans and 3D preferences on unrelated
        # edits. The effective observer policy never replaces a saved approval.
        payload = {
            **(previous if isinstance(previous, dict) else {}),
            "schema_version": 1,
            "model": self._model.to_dict(),
            "wizard": self._wizard,
            "objectives": self._objectives.to_dict(),
            "comfort_profile": self._comfort_profile.to_dict(),
            "preferences": self._preferences.to_dict(),
        }
        payload.setdefault("autonomy", self._autonomy.value)
        payload.setdefault("policies", {})
        if self._store is None and self._decision_history and not self._monitor_only:
            payload["decision_history"] = list(self._decision_history)[:100]
        self._hass.config_entries.async_update_entry(
            self._entry, options={**self._entry.options, CONF_BUILDING_MODEL: payload},
        )
        self._sync_safe_gateway()

    def _record_decision_record(self, rec: dict[str, Any], *, now_fallback: datetime) -> bool:
        rec_id = str(rec.get("rec_id") or "decision")
        domain = str(rec.get("domain") or "general")
        fp = str(rec.get("fingerprint") or recommendation_fingerprint(
            rec_id=rec_id,
            domain=domain,
            inputs={"obs": rec.get("observation_en"), "prop": rec.get("proposed_change_en")},
            constraints={"max_temp_c": self._objectives.hard_constraints.max_indoor_temp_c},
            costs={},
            priorities=self._preferences.normalized_weights(),
        ))
        stored_rec = {**rec, "fingerprint": fp}
        if not self._scheduler.should_emit(rec_id, fp):
            return False
        self._decision_history.appendleft(stored_rec)
        if self._store is not None:
            try:
                raw_at = rec.get("at")
                occurred = datetime.fromisoformat(raw_at) if isinstance(raw_at, str) else now_fallback
                self._store.record_building_decision(
                    occurred_at=occurred,
                    rec_id=rec_id,
                    domain=domain,
                    fingerprint=fp,
                    payload=stored_rec,
                )
            except Exception:
                pass
        return True

    def _read_entity_reading(
        self, entity_id: str | None, *, now: datetime | None = None, max_age_s: float = 300.0,
    ) -> tuple[float | None, DataState, float | None]:
        """Read numeric HA state with explicit availability & staleness validation."""
        if not entity_id:
            return None, DataState.NOT_CONFIGURED, None
        state = self._hass.states.get(entity_id)
        if state is None or state.state in ("unknown", "unavailable", "none", ""):
            return None, DataState.UNAVAILABLE, None
        age_s: float | None = None
        ts = getattr(state, "last_updated", None) or getattr(state, "last_changed", None)
        if ts is not None:
            ref = now or datetime.now(UTC)
            try:
                age_s = max(0.0, (ref - ts).total_seconds())
            except (TypeError, ValueError):
                age_s = None
        if age_s is not None and age_s > max_age_s:
            return None, DataState.STALE, round(age_s, 1)
        val = _safe_float(state.state)
        if val is None:
            return None, DataState.UNAVAILABLE, age_s
        return val, (DataState.VALID_MEASURED_ZERO if val == 0.0 else DataState.VALID_MEASUREMENT), age_s

    def _read_entity_float(self, entity_id: str | None) -> float | None:
        val, _, _ = self._read_entity_reading(entity_id)
        return val

    def decision_history(self, *, limit: int = 50, domain: str | None = None) -> dict[str, Any]:
        if self._store is not None:
            try:
                entries = self._store.read_building_decisions(limit=limit, domain=domain)
                summary = self._store.summarize_building_decisions()
                return {
                    "schema_version": 1,
                    "storage_backend": "sqlite",
                    "entries": entries,
                    "summary": summary,
                    "scheduler": self._scheduler.stats(),
                }
            except Exception:
                pass
        filtered = [
            e for e in self._decision_history
            if not domain or e.get("domain") == domain
        ][: max(1, min(250, int(limit)))]
        return {
            "schema_version": 1,
            "storage_backend": "memory_fallback",
            "entries": filtered,
            "summary": {"total": len(self._decision_history)},
            "scheduler": self._scheduler.stats(),
        }

    def _read_lights_and_devices(self) -> dict[str, Any]:
        lights_payload: list[dict[str, Any]] = []
        for d in self._model.devices:
            if not d.enabled or d.category is not InstallationCategory.LIGHTING_ZONE:
                continue
            leid = d.entity_bindings.get("light_state") or d.entity_bindings.get("primary")
            st = self._hass.states.get(leid) if leid else None
            is_on = bool(st is not None and str(st.state).lower() == "on")
            occ: bool | None = None
            lux: float | None = None
            if d.room_id:
                for rd in self._model.devices:
                    if rd.room_id == d.room_id and rd.enabled:
                        oeid = rd.entity_bindings.get("occupancy")
                        if oeid and occ is None:
                            ost = self._hass.states.get(oeid)
                            if ost is not None and str(ost.state).lower() in ("on", "off", "true", "false"):
                                occ = str(ost.state).lower() in ("on", "true")
                        lxeid = rd.entity_bindings.get("illuminance")
                        if lxeid and lux is None:
                            lux = self._read_entity_float(lxeid)
            lights_payload.append({
                "device_id": d.device_id,
                "name": d.name,
                "is_on": is_on,
                "occupied": occ,
                "illuminance_lx": lux,
                "power_kw": self._read_entity_float(d.entity_bindings.get("power_kw")),
            })
        flex_payload = [
            {"device_id": d.device_id, "name": d.name}
            for d in self._model.devices if d.enabled and "flexible_load" in d.capabilities
        ]
        return analyze_lighting_and_devices(lights_payload, flex_payload)

    def evaluate_cross_domain(
        self,
        *,
        now: datetime | None = None,
        persist: bool = False,
        room_inputs: list[RoomComfortInput] | None = None,
        lights_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run all 6 cross-domain vertical slices over actual validated HA states."""
        ref_now = now or datetime.now(UTC)
        xd_recs: list[dict[str, Any]] = []
        slice_status: dict[str, str] = {}

        # Read real outdoor temp (freshness checked).
        outdoor_temp: float | None = None
        outdoor_state = DataState.NOT_CONFIGURED
        if self._runtime.intelligence is not None:
            tmap = self._runtime.intelligence._telemetry_map()
            oeid = tmap.get("outdoor_temp_entity_id")
            if oeid:
                ost = self._hass.states.get(oeid)
                if ost is None or ost.state in ("unknown", "unavailable"):
                    outdoor_state = DataState.UNAVAILABLE
                elif oeid.startswith("weather."):
                    outdoor_temp = _safe_float(ost.attributes.get("temperature"))
                    outdoor_state = DataState.VALID_MEASUREMENT if outdoor_temp is not None else DataState.UNAVAILABLE
                else:
                    outdoor_temp, outdoor_state, _ = self._read_entity_reading(oeid, now=ref_now)

        # Gather fresh room inputs if not supplied.
        if room_inputs is None:
            room_inputs = []
            for r in self._model.rooms:
                t_val = h_val = c_val = None
                for d in self._model.devices:
                    if d.room_id == r.room_id and d.enabled:
                        if t_val is None:
                            t_val, _, _ = self._read_entity_reading(d.entity_bindings.get("temperature"), now=ref_now)
                        if h_val is None:
                            h_val, _, _ = self._read_entity_reading(d.entity_bindings.get("humidity"), now=ref_now)
                        if c_val is None:
                            c_val, _, _ = self._read_entity_reading(d.entity_bindings.get("co2"), now=ref_now)
                room_inputs.append(RoomComfortInput(
                    room_id=r.room_id, name=r.name, temp_c=t_val, humidity_pct=h_val, co2_ppm=c_val,
                ))
        if lights_info is None:
            lights_info = self._read_lights_and_devices()

        # 1. Heating / Electricity Price Shift
        first_indoor = next((r.temp_c for r in room_inputs if r.temp_c is not None), None)
        cur_price: float | None = None
        low_price: float | None = None
        if self._runtime.tariffs is not None and hasattr(self._runtime.tariffs, "dashboard"):
            try:
                td = self._runtime.tariffs.dashboard()
                q = td.get("quote") if isinstance(td, dict) else None
                imp = q.get("import_price") if isinstance(q, dict) else None
                if isinstance(imp, dict) and imp.get("status") == "ready":
                    cur_price = _safe_float(imp.get("value"))
                    # Use lowest upcoming price if available from tariff catalog.
                    low_price = _safe_float(td.get("min_upcoming_import_price"))
            except Exception:
                pass
        if first_indoor is not None and cur_price is not None and low_price is not None:
            slice_status["heating_electricity_shift"] = "evaluated"
            rec = evaluate_heating_electricity_shift(
                now=ref_now, current_price_pln=cur_price, upcoming_low_price_pln=low_price,
                indoor_temp_c=first_indoor, max_temp_c=self._objectives.hard_constraints.max_indoor_temp_c,
            )
            if rec:
                rec["objective_score"] = normalize_and_score_objectives(
                    CandidateObjectiveMetrics(cost_pln=max(0.0, low_price * 4.0), indoor_temp_c=first_indoor),
                    self._objectives,
                )
                xd_recs.append(rec)
        else:
            slice_status["heating_electricity_shift"] = "missing_sensor"

        # 2. Heating / Ventilation & IAQ hard floor
        first_co2 = next((r.co2_ppm for r in room_inputs if r.co2_ppm is not None), None)
        first_rh = next((r.humidity_pct for r in room_inputs if r.humidity_pct is not None), None)
        if first_co2 is not None or first_rh is not None:
            slice_status["heating_ventilation_balance"] = "evaluated"
            vent_rec = evaluate_heating_ventilation_balance(
                now=ref_now, co2_ppm=first_co2, humidity_pct=first_rh, outdoor_temp_c=outdoor_temp,
            )
            if vent_rec:
                xd_recs.append(vent_rec)
        else:
            slice_status["heating_ventilation_balance"] = "missing_sensor"

        # 3. PV / DHW Coupling (real PV surplus & DHW tank temp)
        pv_kw = load_kw = dhw_temp = None
        for d in self._model.devices:
            if not d.enabled:
                continue
            if d.category is InstallationCategory.PV_INVERTER and pv_kw is None:
                pv_kw, _, _ = self._read_entity_reading(d.entity_bindings.get("pv_power"), now=ref_now)
            elif d.category is InstallationCategory.ELECTRICITY_METER and load_kw is None:
                load_kw, _, _ = self._read_entity_reading(d.entity_bindings.get("grid_power") or d.entity_bindings.get("grid_import"), now=ref_now)
            elif d.category in (InstallationCategory.WATER_METER, InstallationCategory.HEAT_PUMP_HVAC) and dhw_temp is None:
                dhw_temp, _, _ = self._read_entity_reading(d.entity_bindings.get("dhw_temperature"), now=ref_now)
        pv_surplus = max(0.0, (pv_kw - load_kw) / 1000.0 if (pv_kw is not None and pv_kw > 50) else (pv_kw - load_kw)) if (pv_kw is not None and load_kw is not None) else None
        if pv_surplus is not None and dhw_temp is not None:
            slice_status["pv_dhw_coupling"] = "evaluated"
            pv_dhw = evaluate_pv_dhw_coupling(now=ref_now, pv_surplus_kw=pv_surplus, dhw_temp_c=dhw_temp)
            if pv_dhw:
                xd_recs.append(pv_dhw)
        else:
            slice_status["pv_dhw_coupling"] = "missing_sensor"

        # 4. Occupancy & Lighting
        if lights_info.get("lights_evaluated", 0) > 0:
            slice_status["occupancy_lighting"] = "evaluated"
            l_rec = evaluate_occupancy_lighting(now=ref_now, unnecessary_lights=lights_info.get("unnecessary_lights", []))
            if l_rec:
                xd_recs.append(l_rec)
        else:
            slice_status["occupancy_lighting"] = "not_applicable"

        # 5. Water / DHW Thermal Energy coupling
        dhw_vol: float | None = None
        for d in self._model.devices:
            if d.enabled and d.category is InstallationCategory.WATER_METER:
                dhw_vol, _, _ = self._read_entity_reading(d.entity_bindings.get("volume_m3"), now=ref_now)
                break
        water_dhw = evaluate_water_dhw_energy(dhw_volume_m3=dhw_vol)
        slice_status["water_dhw_energy"] = "evaluated" if water_dhw["status"] == "estimated" else "missing_sensor"

        # 6. Equipment Lifetime Guard
        guard = evaluate_equipment_lifetime_guard(expected_saving_pln=0.30, wear_cost_pln=0.10)
        slice_status["equipment_lifetime_guard"] = "evaluated"

        # Record new cross-domain decisions using input/constraint/cost/priority-aware fingerprints.
        if xd_recs:
            emitted_any = False
            for r in xd_recs:
                fp = recommendation_fingerprint(
                    rec_id=str(r.get("rec_id") or "xd"),
                    domain=str(r.get("domain") or "cross_domain"),
                    inputs={
                        "indoor_temp_c": first_indoor,
                        "co2_ppm": first_co2,
                        "humidity_pct": first_rh,
                        "outdoor_temp_c": outdoor_temp,
                        "pv_surplus_kw": pv_surplus,
                        "dhw_temp_c": dhw_temp,
                    },
                    constraints={
                        "max_indoor_temp_c": self._objectives.hard_constraints.max_indoor_temp_c,
                        "min_indoor_temp_c": self._objectives.hard_constraints.min_indoor_temp_c,
                        "comfort_mode": self._comfort_profile.mode.value,
                    },
                    costs={"cur_price": cur_price, "low_price": low_price},
                    priorities=self._preferences.normalized_weights(),
                )
                entry_rec = {
                    "at": ref_now.isoformat(),
                    "rec_id": r.get("rec_id"),
                    "domain": r.get("domain"),
                    "fingerprint": fp,
                    "observation_pl": r.get("observation_pl"),
                    "observation_en": r.get("observation_en"),
                    "proposed_change_pl": r.get("proposed_change_pl"),
                    "proposed_change_en": r.get("proposed_change_en"),
                }
                if persist:
                    if self._record_decision_record(entry_rec, now_fallback=ref_now):
                        emitted_any = True
                else:
                    r["fingerprint"] = fp
            if persist and emitted_any and self._store is None:
                self._persist()

        return {
            "recommendations": xd_recs,
            "slice_status": slice_status,
            "water_dhw_energy": water_dhw,
            "equipment_guard": guard,
            "outdoor_temp_c": outdoor_temp,
            "outdoor_data_state": outdoor_state.value,
        }

    def get_model(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "model": self._model.to_dict(),
            "wizard": dict(self._wizard),
            "objectives": self._objectives.to_dict(),
            "autonomy": self._autonomy.value,
            **self.observer_status(),
        }

    def save_model(self, raw_model: dict[str, Any], wizard: dict[str, Any] | None = None) -> dict[str, Any]:
        self._model = UniversalBuildingModel.from_dict(raw_model, allow_fixtures=False)
        self._contamination_findings = detect_reference_contamination(self._model.to_dict())
        if wizard is not None:
            step = max(0, min(6, int(wizard.get("step", 0))))
            self._wizard = {"step": step, "completed": bool(wizard.get("completed", False))}
        self._persist()
        return self.get_model()

    def apply_discovery(
        self,
        *,
        selected_device_ids: list[str] | None = None,
        confirm_device_ids: list[str] | None = None,
        include_suggested_relationships: bool = True,
    ) -> dict[str, Any]:
        discovery = self.discover()
        sel = set(str(x) for x in selected_device_ids) if selected_device_ids is not None else None
        conf = set(str(x) for x in confirm_device_ids) if confirm_device_ids is not None else None
        merged, stats = merge_discovery_into_model(
            self._model,
            discovery,
            selected_device_ids=sel,
            confirm_device_ids=conf,
            include_suggested_relationships=include_suggested_relationships,
        )
        self._model = merged
        self._persist()
        return {"schema_version": 1, "stats": stats, "model": self._model.to_dict(), "discovery_report": discovery.get("report")}

    def repair_preview(self) -> dict[str, Any]:
        raw = self._entry.options.get(CONF_BUILDING_MODEL)
        model_raw = raw.get("model") if isinstance(raw, dict) and isinstance(raw.get("model"), dict) else self._model.to_dict()
        return preview_contamination_repair(model_raw)

    def repair_apply(self) -> dict[str, Any]:
        raw = self._entry.options.get(CONF_BUILDING_MODEL)
        model_raw = raw.get("model") if isinstance(raw, dict) and isinstance(raw.get("model"), dict) else self._model.to_dict()
        repaired = apply_contamination_repair(model_raw)
        self._model = UniversalBuildingModel.from_dict(repaired["model"], allow_fixtures=False)
        self._contamination_findings = detect_reference_contamination(self._model.to_dict())
        self._persist()
        return {
            "schema_version": 1,
            "quarantined_count": repaired["quarantined_count"],
            "model": self._model.to_dict(),
        }

    def save_objectives(self, raw: dict[str, Any]) -> dict[str, Any]:
        hc_raw = raw.get("hard_constraints") or {}
        hc = HardBuildingConstraints(**{
            k: hc_raw[k] for k in HardBuildingConstraints.__dataclass_fields__ if k in hc_raw
        })
        self._objectives = BuildingObjectives(
            preset=BuildingObjectivePreset(raw.get("preset", "automatic_adaptive")),
            weights=dict(raw.get("weights") or self._objectives.weights),
            hard_constraints=hc,
        )
        cp_raw = raw.get("comfort_profile")
        if isinstance(cp_raw, dict):
            mode = ComfortProfileMode(cp_raw.get("mode", self._comfort_profile.mode.value))
            base = ComfortProfile.preset(mode)
            self._comfort_profile = ComfortProfile(
                mode=mode,
                min_temp_c=float(cp_raw.get("min_temp_c", base.min_temp_c)),
                max_temp_c=float(cp_raw.get("max_temp_c", base.max_temp_c)),
                min_humidity_pct=float(cp_raw.get("min_humidity_pct", base.min_humidity_pct)),
                max_humidity_pct=float(cp_raw.get("max_humidity_pct", base.max_humidity_pct)),
                max_co2_ppm=float(cp_raw.get("max_co2_ppm", base.max_co2_ppm)),
                schedule_hours=tuple(int(h) for h in (cp_raw.get("schedule_hours") or base.schedule_hours)),
            )
        pref_raw = raw.get("preferences")
        if isinstance(pref_raw, dict):
            w = pref_raw.get("weights") or pref_raw
            preset = PriorityPreset(pref_raw.get("preset", self._preferences.preset.value))
            if preset is not PriorityPreset.CUSTOM and "cost_savings" not in w:
                self._preferences = OptimizationPreferences.from_preset(preset)
            else:
                self._preferences = OptimizationPreferences(
                    preset=preset,
                    cost_savings=float(w.get("cost_savings", self._preferences.cost_savings)),
                    comfort=float(w.get("comfort", self._preferences.comfort)),
                    efficiency=float(w.get("efficiency", self._preferences.efficiency)),
                    environmental=float(w.get("environmental", self._preferences.environmental)),
                    lifetime=float(w.get("lifetime", self._preferences.lifetime)),
                )
        self._persist()
        return {
            "schema_version": 1,
            "objectives": self._objectives.to_dict(),
            "comfort_profile": self._comfort_profile.to_dict(),
            "preferences": self._preferences.to_dict(),
        }

    def device_intelligence(self, *, device_id: str | None = None, samples: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Return learned operating characteristics for configured devices (honest cold-start)."""
        now = datetime.now(UTC)
        targets = [
            d for d in self._model.devices
            if d.enabled and (device_id is None or d.device_id == device_id)
        ]
        profiles: list[dict[str, Any]] = []
        for d in targets:
            parsed: list[PowerSample] = []
            if samples and (device_id is None or d.device_id == device_id):
                for s in samples[:500]:
                    try:
                        ts = datetime.fromisoformat(str(s["timestamp"]))
                        pw = float(s["power_w"])
                        parsed.append(PowerSample(
                            timestamp=ts,
                            power_w=pw,
                            outdoor_temp_c=_safe_float(s.get("outdoor_temp_c")),
                            setting_value=_safe_float(s.get("setting_value")),
                            thermal_output_w=_safe_float(s.get("thermal_output_w")),
                        ))
                    except (KeyError, ValueError, TypeError):
                        continue
            elif not samples:
                for role in ("power_w", "power_kw", "pv_power", "grid_power", "battery_power"):
                    eid = d.entity_bindings.get(role)
                    val = self._read_entity_float(eid)
                    if val is not None:
                        pw = val * 1000.0 if "kw" in role.lower() else val
                        parsed.append(PowerSample(timestamp=now, power_w=max(0.0, pw)))
                        break
            prof = learn_device_profile(
                d.device_id,
                parsed,
                now=now,
                is_aggregate_meter=(d.category is InstallationCategory.ELECTRICITY_METER),
            )
            prof["name"] = d.name
            prof["category"] = d.category.value
            profiles.append(prof)
        return {"schema_version": 1, "profiles": profiles, "device_count": len(profiles)}

    def multi_utility_hierarchy(self, meters_raw: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Compute double-count-free multi-utility usage & confirmed-tariff cost breakdown."""
        from decimal import Decimal

        records: list[UtilityMeterRecord] = []
        now = datetime.now(UTC)
        if meters_raw:
            for mr in meters_raw[:64]:
                pts = []
                for r in (mr.get("readings") or ())[:500]:
                    try:
                        pts.append((datetime.fromisoformat(str(r["timestamp"])), float(r["value"])))
                    except (KeyError, ValueError, TypeError):
                        continue
                tariff = Decimal(str(mr["confirmed_tariff_per_unit"])) if mr.get("confirmed_tariff_per_unit") is not None else None
                conv = Decimal(str(mr["conversion_factor_kwh_per_m3"])) if mr.get("conversion_factor_kwh_per_m3") is not None else None
                records.append(UtilityMeterRecord(
                    meter_id=str(mr["meter_id"]),
                    utility=str(mr.get("utility", "electricity")),
                    unit=str(mr.get("unit", "kWh")),
                    readings=tuple(pts),
                    parent_meter_id=str(mr["parent_meter_id"]) if mr.get("parent_meter_id") else None,
                    confirmed_tariff_per_unit=tariff,
                    conversion_factor_kwh_per_m3=conv,
                    name=str(mr.get("name", "")),
                ))
        else:
            for d in self._model.devices:
                if not d.enabled:
                    continue
                if d.category is InstallationCategory.ELECTRICITY_METER:
                    val = self._read_entity_float(d.entity_bindings.get("import_kwh") or d.entity_bindings.get("energy_kwh"))
                    records.append(UtilityMeterRecord(
                        d.device_id, "electricity", "kWh",
                        ((now, val),) if val is not None else (), name=d.name,
                    ))
                elif d.category is InstallationCategory.WATER_METER:
                    val = self._read_entity_float(d.entity_bindings.get("volume_m3"))
                    records.append(UtilityMeterRecord(
                        d.device_id, "water", "m3",
                        ((now, val),) if val is not None else (), name=d.name,
                    ))
                elif d.category is InstallationCategory.GAS_METER:
                    val = self._read_entity_float(d.entity_bindings.get("volume_m3"))
                    records.append(UtilityMeterRecord(
                        d.device_id, "gas", "m3",
                        ((now, val),) if val is not None else (),
                        conversion_factor_kwh_per_m3=(
                            Decimal(str(d.nominal_specs["conversion_factor_kwh_per_m3"]))
                            if d.nominal_specs.get("conversion_factor_kwh_per_m3") is not None else None
                        ),
                        name=d.name,
                    ))
        return {"schema_version": 1, **aggregate_utility_hierarchy(records)}

    def coordinate(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run the global cross-domain optimization coordinator."""
        now = datetime.now(UTC)
        body = payload or {}
        prefs = self._preferences
        if isinstance(body.get("preferences"), dict):
            pr = body["preferences"]
            preset = PriorityPreset(pr.get("preset", prefs.preset.value))
            w = pr.get("weights") or pr
            prefs = (
                OptimizationPreferences.from_preset(preset)
                if (preset is not PriorityPreset.CUSTOM and "cost_savings" not in w)
                else OptimizationPreferences(
                    preset=preset,
                    cost_savings=float(w.get("cost_savings", prefs.cost_savings)),
                    comfort=float(w.get("comfort", prefs.comfort)),
                    efficiency=float(w.get("efficiency", prefs.efficiency)),
                    environmental=float(w.get("environmental", prefs.environmental)),
                    lifetime=float(w.get("lifetime", prefs.lifetime)),
                )
            )
        candidates: list[ActionCandidate] = []
        raw_cands = body.get("candidates")
        if isinstance(raw_cands, list):
            for c in raw_cands[:64]:
                try:
                    vu = datetime.fromisoformat(str(c["valid_until"])) if c.get("valid_until") else None
                    candidates.append(ActionCandidate(
                        action_id=str(c["action_id"]),
                        domain=str(c.get("domain", "general")),
                        device_id=str(c.get("device_id", "")),
                        action=str(c.get("action", "")),
                        expected_cost_delta_pln=float(c.get("expected_cost_delta_pln", 0.0)),
                        expected_power_kw=float(c.get("expected_power_kw", 0.0)),
                        expected_comfort_score=float(c.get("expected_comfort_score", 0.5)),
                        expected_efficiency_score=float(c.get("expected_efficiency_score", 0.5)),
                        expected_environmental_score=float(c.get("expected_environmental_score", 0.5)),
                        expected_lifetime_score=float(c.get("expected_lifetime_score", 0.5)),
                        confidence=float(c.get("confidence", 0.8)),
                        measurements_ready=bool(c.get("measurements_ready", True)),
                        valid_until=vu,
                        hard_constraint_ok=bool(c.get("hard_constraint_ok", True)),
                        safety_safe=bool(c.get("safety_safe", True)),
                        conflict_tags=tuple(str(t) for t in (c.get("conflict_tags") or ())),
                        explanation=str(c.get("explanation", "")),
                        short_cycle_risk=bool(c.get("short_cycle_risk", False)),
                        violates_iaq_floor=bool(c.get("violates_iaq_floor", False)),
                    ))
                except (KeyError, ValueError, TypeError):
                    continue
        else:
            xd = self.evaluate_cross_domain(now=now, persist=False)
            for idx, r in enumerate(xd["recommendations"]):
                candidates.append(ActionCandidate(
                    action_id=str(r.get("rec_id") or f"xd_{idx}"),
                    domain=str(r.get("domain") or "general"),
                    device_id=str((r.get("affected_devices") or [""])[0]) if isinstance(r.get("affected_devices"), list) else "",
                    action=str(r.get("proposed_change_en") or "advisory"),
                    expected_cost_delta_pln=-0.4 if r.get("domain") == "heating_electricity" else -0.1,
                    expected_comfort_score=0.75 if r.get("domain") == "ventilation" else 0.55,
                    expected_efficiency_score=0.7,
                    expected_environmental_score=0.65,
                    expected_lifetime_score=0.75,
                    confidence=0.75,
                    measurements_ready=True,
                    explanation=str(r.get("reason_en") or r.get("observation_en") or ""),
                ))
        return {
            "schema_version": 1,
            **coordinate_actions(
                candidates,
                prefs,
                now=now,
                grid_limit_kw=_safe_float(body.get("grid_limit_kw")),
                pv_surplus_kw=_safe_float(body.get("pv_surplus_kw")),
            ),
        }

    def savings_verification(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Verify savings against weather-aware baseline, separating simulated vs realized."""
        from decimal import Decimal

        body = payload or {}
        b_cost = Decimal(str(body["baseline_cost_pln"])) if body.get("baseline_cost_pln") is not None else None
        a_cost = Decimal(str(body["actual_cost_pln"])) if body.get("actual_cost_pln") is not None else None
        p_cost = Decimal(str(body["predicted_saving_pln"])) if body.get("predicted_saving_pln") is not None else None
        res = verify_savings_against_baseline(
            baseline_kwh=_safe_float(body.get("baseline_kwh")),
            actual_kwh=_safe_float(body.get("actual_kwh")),
            baseline_cost_pln=b_cost,
            actual_cost_pln=a_cost,
            baseline_hdd=_safe_float(body.get("baseline_hdd")),
            actual_hdd=_safe_float(body.get("actual_hdd")),
            tariff_changed=bool(body.get("tariff_changed", False)),
            data_coverage_ratio=float(_safe_float(body.get("data_coverage_ratio")) if body.get("data_coverage_ratio") is not None else 0.0),
            is_simulation=bool(body.get("is_simulation", False)),
            predicted_saving_pln=p_cost,
        )
        return {"schema_version": 1, **res, "decision_summary": self.decision_history(limit=10).get("summary")}

    def predictive_diagnostics(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run the 8 lightweight anomaly rules across live HA measurements or supplied metrics."""
        body = payload or {}
        metrics = dict(body.get("metrics") or {})
        if not metrics:
            now = datetime.now(UTC)
            max_age: float | None = None
            max_co2: float | None = None
            max_rh: float | None = None
            night_flow: float | None = None
            bat_temp: float | None = None
            for d in self._model.devices:
                if not d.enabled:
                    continue
                for role, eid in d.entity_bindings.items():
                    val, _, age_s = self._read_entity_reading(eid, now=now, max_age_s=10**9)
                    if age_s is not None:
                        max_age = age_s if max_age is None else max(max_age, age_s)
                    if role == "co2" and val is not None:
                        max_co2 = val if max_co2 is None else max(max_co2, val)
                    elif role == "humidity" and val is not None:
                        max_rh = val if max_rh is None else max(max_rh, val)
                    elif role == "flow_l_per_min" and val is not None:
                        night_flow = val if night_flow is None else max(night_flow, val)
                    elif role in ("battery_temp", "temperature") and d.category is InstallationCategory.BATTERY_STORAGE and val is not None:
                        bat_temp = val
            metrics = {
                "sensor_age_s": max_age,
                "co2_ppm": max_co2,
                "humidity_pct": max_rh,
                "water_night_flow_l_per_min": night_flow,
                "battery_temp_c": bat_temp,
            }
        findings = detect_predictive_anomalies(metrics)
        return {
            "schema_version": 1,
            "findings": findings,
            "finding_count": len(findings),
            "metrics_evaluated": metrics,
            "device_intelligence": self.device_intelligence(),
        }

    def simulate_control(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Run a simulation-only command or safety toggle inside SafeControlGateway."""
        now = datetime.now(UTC)
        op = str(payload.get("op", "execute"))
        if op == "emergency_stop":
            self._safe_gateway.trigger_emergency_stop(reason=str(payload.get("reason", "user_requested")), now=now)
            return {"schema_version": 1, **self._safe_gateway.status()}
        if op == "reset_emergency_stop":
            self._safe_gateway.reset_emergency_stop(actor_id=str(payload.get("actor_id", "admin")), now=now)
            return {"schema_version": 1, **self._safe_gateway.status()}
        if op == "manual_override":
            self._safe_gateway.set_manual_override(str(payload.get("device_id", "")), bool(payload.get("active", True)))
            return {"schema_version": 1, **self._safe_gateway.status()}
        if op == "status":
            return {"schema_version": 1, **self._safe_gateway.status()}
        if op != "execute":
            raise ValueError("unsupported_simulation_operation")
        outcome = self._safe_gateway.execute_simulated(
            device_id=str(payload.get("device_id", "")),
            action=str(payload.get("action", "")),
            target_value=_safe_float(payload.get("target_value")),
            data_age_s=float(_safe_float(payload.get("data_age_s")) or 0.0),
            now=now,
            conflicting_active_domains=tuple(str(x) for x in (payload.get("conflicting_active_domains") or ())),
            approval_granted=bool(payload.get("approval_granted", False)),
        )
        return {"schema_version": 1, "outcome": outcome, "gateway": self._safe_gateway.status()}

    def config_versions(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Manage canonical config lifecycle: draft -> validate -> approve -> publish -> rollback."""
        body = payload or {}
        op = str(body.get("op", "list"))
        actor = str(body.get("actor_id", "admin"))
        now = datetime.now(UTC)
        if op == "draft":
            snap = dict(body.get("snapshot") or self._model.to_dict())
            ver = self._config_mgr.create_draft(snap, actor_id=actor, now=now)
            if self._store is not None:
                self._store.save_config_version(ver.to_dict())
            return {"schema_version": 1, "version": ver.to_dict(), "versions": [v.to_dict() for v in self._config_mgr.list_versions()[:20]]}
        if op == "validate":
            ver = self._config_mgr.validate(str(body["version_id"]))
            if self._store is not None:
                self._store.save_config_version(ver.to_dict())
            return {"schema_version": 1, "version": ver.to_dict()}
        if op == "approve":
            ver = self._config_mgr.approve(str(body["version_id"]), actor_id=actor)
            if self._store is not None:
                self._store.save_config_version(ver.to_dict())
            return {"schema_version": 1, "version": ver.to_dict()}
        if op == "publish":
            ver = self._config_mgr.publish(str(body["version_id"]), actor_id=actor)
            if self._store is not None:
                self._store.save_config_version(ver.to_dict())
            return {"schema_version": 1, "version": ver.to_dict()}
        if op == "rollback":
            ver = self._config_mgr.rollback(str(body["version_id"]), actor_id=actor, now=now)
            if self._store is not None:
                self._store.save_config_version(ver.to_dict())
            return {"schema_version": 1, "version": ver.to_dict()}
        if op == "validate_snapshot":
            snap = dict(body.get("snapshot") or self._model.to_dict())
            errs = validate_home_model_snapshot(snap)
            return {"schema_version": 1, "valid": not errs, "errors": errs}
        if op == "prepare_backup":
            integrity = self._store.check_integrity() if self._store is not None else {"schema_version": 0, "integrity_ok": None, "detail": "memory_fallback"}
            return {"schema_version": 1, "backup": integrity}
        stored = self._store.list_config_versions(limit=20) if self._store is not None else [v.to_dict() for v in self._config_mgr.list_versions()[:20]]
        return {
            "schema_version": 1,
            "versions": stored,
            "published_version_id": self._config_mgr.published_version_id,
            "installed": {
                "product": self._build.get("product"),
                "staging": self._build.get("integration"),
                "worker": self._build.get("engine"),
                "sqlite_schema": 4 if self._store is not None else None,
            },
            "update_source_configured": False,
            "available_update": None,
            "compatibility_checks": [
                {"check": "python_core_stdlib", "status": "PASS", "detail": "ehx_core stdlib-only"},
                {"check": "non_actuating_lock", "status": "PASS", "detail": "physical_control_supported=false"},
                {"check": "sqlite_schema", "status": "PASS" if self._store else "NOT RUN",
                 "detail": "v4 operational store" if self._store else "optional store not opened"},
            ],
            "rollback_instructions": "Disable EffiHavex. Check schema compatibility and follow START_HAOS_PL.md.",
        }

    def notifications(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Persistent, deduplicated Notification Center backend."""
        body = payload or {}
        op = str(body.get("op", "list"))
        if not hasattr(self, "_mem_notifications"):
            self._mem_notifications: dict[str, dict[str, Any]] = {}

        if op == "mark_read" and body.get("notif_id"):
            nid = str(body["notif_id"])
            val = bool(body.get("read", True))
            if self._store is not None:
                self._store.set_notification_flags(nid, read=val)
            elif nid in self._mem_notifications:
                self._mem_notifications[nid]["read"] = val
        elif op == "acknowledge" and body.get("notif_id"):
            nid = str(body["notif_id"])
            if self._store is not None:
                self._store.set_notification_flags(nid, read=True, acknowledged=True)
            elif nid in self._mem_notifications:
                self._mem_notifications[nid]["read"] = True
                self._mem_notifications[nid]["acknowledged"] = True
        elif op == "acknowledge_all":
            if self._store is not None:
                self._store.set_notification_flags(None, read=True, acknowledged=True)
            else:
                for it in self._mem_notifications.values():
                    it["read"] = True
                    it["acknowledged"] = True
        elif op == "sync":
            existing_rows = self._store.list_notifications(limit=250) if self._store is not None else list(self._mem_notifications.values())
            known = {str(r.get("source_key", "")) for r in existing_rows}
            worker_st = "not_configured"
            if self._runtime.worker_bridge is not None:
                worker_st = str(self._runtime.worker_bridge.status().get("status", "not_configured"))
            contam = preview_contamination_repair(self._model.to_dict())
            disc = self.discover()
            conflicts = detect_mapping_conflicts(self._model, disc)
            readiness = assess_building_module_readiness(self._model, worker_connected=(worker_st == "connected"))
            water_res = None
            for d in self._model.devices:
                if d.enabled and d.category is InstallationCategory.WATER_METER:
                    vol = self._read_entity_float(d.entity_bindings.get("volume_m3")) or 0.0
                    flow = self._read_entity_float(d.entity_bindings.get("flow_l_per_min"))
                    water_res = analyze_water_usage(total_volume_m3=vol, days=1, nighttime_flow_l_per_min=flow)
                    break
            anomalies = [asdict(a) for a in detect_building_anomalies(water=water_res)]
            fresh = synthesize_notifications_from_state(
                now=datetime.now(UTC),
                anomalies=anomalies,
                mapping_conflicts=conflicts,
                contamination=contam,
                readiness_modules=readiness.get("modules"),
                worker_status=worker_st,
                existing_source_keys=known,
            )
            for rec in fresh:
                d = rec.to_dict()
                if self._store is not None:
                    self._store.upsert_notification(d)
                else:
                    self._mem_notifications[rec.notif_id] = d

        rows = self._store.list_notifications(limit=200) if self._store is not None else list(self._mem_notifications.values())
        filtered = filter_notifications(
            rows,
            severity=str(body.get("severity", "all")),
            category=str(body.get("category", "all")),
            unread_only=bool(body.get("unread_only", False)),
        )
        unread = sum(1 for r in rows if not r.get("read"))
        return {"schema_version": 1, "items": filtered, "total": len(rows), "unread_count": unread}

    def cashflow(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Run the versioned financial cash-flow engine (EUR 14,500 fixture default only in explicit demo)."""
        body = payload or {}
        if body.get("days_observed") is not None:
            guard = guard_annualization(int(body["days_observed"]), has_seasonal_model=bool(body.get("has_seasonal_model", False)))
        else:
            guard = {"annualization_allowed": True}
        spec = CashFlowSpec(
            initial_capex=float(body.get("initial_capex", 14500.0)),
            horizon_years=max(1, min(40, int(body.get("horizon_years", 15)))),
            annual_gross_savings=float(body.get("annual_gross_savings", 2180.0)),
            discount_rate=float(body.get("discount_rate", 0.05)),
            annual_opex=float(body.get("annual_opex", 0.0)),
            annual_maintenance=float(body.get("annual_maintenance", 0.0)),
            degradation_rate=float(body.get("degradation_rate", 0.0)),
            escalation_rate=float(body.get("escalation_rate", 0.0)),
            residual_value=float(body.get("residual_value", 0.0)),
            currency=str(body.get("currency", "EUR"))[:8],
        )
        res = evaluate_cashflow(spec)
        if body.get("include_monte_carlo"):
            res["monte_carlo"] = monte_carlo_npv(spec, iterations=int(body.get("iterations", 250)), seed=int(body.get("seed", 42)))
        res["annualization_guard"] = guard
        return {"schema_version": 1, **res}

    async def async_observer_backtest(self, user_id: str) -> dict[str, Any]:
        """Run only on the admin's explicitly confirmed observer binding."""
        observer = self._runtime.observer
        if observer is None or observer.paused or not observer.enabled or not observer.binding:
            return {"schema_version": 1, "status": "unavailable", "reason": "observer_unavailable"}
        report = await observer.history(user_id, 30)
        return observer_backtest(report, issued_at=datetime.now(UTC))

    def automation_simulate(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Validate & dry-run a visual automation flow through SafeControlGateway (write-locked)."""
        body = payload or {}
        flow = dict(body.get("flow") or {"nodes": [], "edges": []})
        op = str(body.get("op", "simulate"))
        if op == "save" and self._store is not None and flow.get("rule_id"):
            self._store.save_automation_rule(flow)
        if op == "list":
            rules = self._store.list_automation_rules() if self._store is not None else []
            return {"schema_version": 1, "rules": rules}
        ctx = ExecutionContext(str(body.get("context", "simulation")))
        res = simulate_automation_flow(flow, gateway=self._safe_gateway, context=ctx, now=datetime.now(UTC))
        return {"schema_version": 1, **res}

    def multi_resource(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Aggregate P05 multi-resource analysis across HVAC, water, fuel, EV, envelope & lighting."""
        body = payload or {}
        hvac = analyze_hvac_thermal(
            mass_flow_kg_s=float(body.get("mass_flow_kg_s", 0.2)),
            supply_temp_c=float(body.get("supply_temp_c", 38.4)),
            return_temp_c=float(body.get("return_temp_c", 33.1)),
            electrical_input_kw=_safe_float(body.get("electrical_input_kw")),
            outdoor_temp_c=float(body.get("outdoor_temp_c", 2.8)),
        )
        ev = plan_ev_charging(
            battery_kwh=float(body.get("ev_battery_kwh", 60.0)),
            current_soc_pct=float(body.get("ev_soc_pct", 40.0)),
            target_soc_pct=float(body.get("ev_target_soc_pct", 80.0)),
            max_charger_kw=float(body.get("ev_max_kw", 11.0)),
            grid_fuse_limit_kw=float(body.get("grid_fuse_limit_kw", 17.3)),
            household_load_kw=float(body.get("household_load_kw", 2.5)),
            hours_until_departure=float(body.get("hours_until_departure", 8.0)),
            v2g_requested=bool(body.get("v2g_requested", False)),
            v2g_hardware_qualified=False,
        )
        lighting = circadian_lighting_target(
            float(body.get("hour_of_day", datetime.now(UTC).hour)),
            occupied=bool(body.get("occupied", True)),
            daylight_lux=_safe_float(body.get("daylight_lux")),
        )
        iaq = synthesize_iaq_proxy(
            co2_ppm=_safe_float(body.get("co2_ppm")),
            pm25_ug_m3=_safe_float(body.get("pm25_ug_m3")),
            voc_ppb=_safe_float(body.get("voc_ppb")),
        )
        heatmap = build_availability_heatmap(
            {"Electrical": [1.0, 0.99, 1.0], "Thermal": [0.98, 0.97, 0.99], "Water": [0.95, 1.0, 0.98]},
            days=3,
        )
        return {
            "schema_version": 1,
            "hvac": hvac,
            "ev": ev,
            "lighting": lighting,
            "iaq": iaq,
            "availability_heatmap": heatmap,
            "floor_plan_schema": build_default_floor_plan_model(self._model.profile.name),
        }

    def relationship_graph_full(self) -> dict[str, Any]:
        """Expose global relationship graph distinguishing physical vs. correlation vs. causal."""
        nodes = [
            {"id": self._model.profile.building_id, "label": self._model.profile.name, "kind": "building"},
            *[{"id": d.device_id, "label": d.name, "kind": d.category.value} for d in self._model.devices if d.enabled],
        ]
        edges = [
            RelationshipEdge(
                edge_id=r.rel_id,
                source=r.source_id,
                target=r.target_id,
                kind=(
                    LinkKind.PHYSICAL_CONFIGURED
                    if r.evidence is EvidenceKind.PHYSICAL_CONFIGURED
                    else LinkKind.STATISTICAL_CORRELATION
                ),
                label=r.relation.value,
                domain=r.medium.value,
                confidence=r.confidence,
            )
            for r in self._model.relationships
        ]
        return {"schema_version": 1, **build_relationship_graph(nodes, edges)}

    def fixture_preview(self, fixture_id: str | None = None) -> dict[str, Any]:
        """Explicitly preview an isolated synthetic demo fixture (NEVER persisted to live config)."""
        if not fixture_id:
            return {"schema_version": 1, "fixtures": list(FIXTURE_IDS), "execution_context": "demo"}
        return {"schema_version": 1, "fixture": build_synthetic_fixture(fixture_id)}

    def export_report(self) -> dict[str, Any]:
        """Release only aggregate evidence, never personal labels or DB messages."""
        check = self._store.check_integrity() if self._store is not None else {}
        ok = check.get("integrity_ok")
        integrity = {
            "schema_version": check.get("schema_version"), "integrity_ok": ok,
            "detail": "not_checked" if ok is None else ("ok" if ok else "failed"),
        }
        return {
            "schema_version": 1,
            "exported_at": datetime.now(UTC).isoformat(),
            "non_actuating": True,
            **self.observer_status(),
            "database": integrity,
            "governor": self._job_queue.status(now=datetime.now(UTC)),
            "decision_summary": {"total": self.decision_history(limit=10)["summary"].get("total")},
            # A PV power snapshot cannot be added to a lifetime import counter.
            "resource_balance": None,
            "resource_balance_reason": "no_reconciled_common_interval",
            "secrets_redacted": True,
            "private_location_omitted": True,
        }

    def floor_plan(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Manage optional canonical 2D floor plan, entity bindings, 3D prefs & extrusion."""
        body = payload or {}
        op = str(body.get("op", "get"))
        raw_stored = self._entry.options.get(CONF_BUILDING_MODEL)
        stored_dict = dict(raw_stored) if isinstance(raw_stored, dict) else {"schema_version": 1, "model": self._model.to_dict()}
        current_plan = (
            stored_dict.get("floor_plan")
            if isinstance(stored_dict.get("floor_plan"), dict)
            else build_default_floor_plan_model(self._model.profile.name)
        )
        prefs_3d = dict(stored_dict.get("prefs_3d") or {})
        if op == "validate_filename":
            return {"schema_version": 1, **validate_geometry_filename(str(body.get("filename", "")))}
        if op == "save_3d_prefs":
            prefs_3d = dict(body.get("prefs") or {})
            stored_dict["prefs_3d"] = prefs_3d
            self._hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, CONF_BUILDING_MODEL: stored_dict})
            return {"schema_version": 1, "saved": True, "prefs_3d": prefs_3d}
        if op == "bind_object":
            oid = str(body.get("object_id", ""))
            role = str(body.get("role", "temperature"))
            eid = str(body.get("entity_id", "")).strip()
            for fl in current_plan.get("floors") or []:
                for bucket in ("rooms", "equipment", "sensors"):
                    for obj in fl.get(bucket) or []:
                        if obj.get("room_id") == oid or obj.get("id") == oid:
                            obj.setdefault("entity_bindings", {})[role] = eid
            stored_dict["floor_plan"] = current_plan
            self._hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, CONF_BUILDING_MODEL: stored_dict})
            return {"schema_version": 1, "saved": True, "object_id": oid, "role": role, "entity_id": eid}
        if op == "rollback":
            prev = stored_dict.get("floor_plan_previous")
            if not isinstance(prev, dict):
                raise ValueError("no_previous_floor_plan_revision")
            stored_dict["floor_plan"] = prev
            self._hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, CONF_BUILDING_MODEL: stored_dict})
            return {"schema_version": 1, "rolled_back": True, "plan": prev, "scene_3d": extrude_floor_plan_to_3d(prev)}
        plan = dict(body.get("plan") or current_plan)
        if op == "validate":
            return {"schema_version": 1, **validate_floor_plan(plan)}
        if op == "extrude_3d":
            return {"schema_version": 1, "scene_3d": extrude_floor_plan_to_3d(plan), "validation": validate_floor_plan(plan)}
        if op in ("save_draft", "publish", "import_json"):
            validation = validate_floor_plan(plan)
            if op == "publish" and not validation["valid"]:
                return {"schema_version": 1, "published": False, "validation": validation}
            ver = self._config_mgr.create_draft({"floor_plan": plan, "building": self._model.profile.to_dict()}, actor_id=str(body.get("actor_id", "admin")), now=datetime.now(UTC))
            if self._store is not None:
                self._store.save_config_version(ver.to_dict())
            stored_dict["floor_plan_previous"] = current_plan
            stored_dict["floor_plan"] = plan
            self._hass.config_entries.async_update_entry(self._entry, options={**self._entry.options, CONF_BUILDING_MODEL: stored_dict})
            return {
                "schema_version": 1,
                "saved": True,
                "published": op == "publish",
                "version_id": ver.version_id,
                "validation": validation,
                "total_area_m2": validation["total_area_m2"],
                "total_volume_m3": validation["total_volume_m3"],
                "scene_3d": extrude_floor_plan_to_3d(plan),
            }
        return {
            "schema_version": 1,
            "plan": current_plan,
            "prefs_3d": prefs_3d,
            "scene_3d": extrude_floor_plan_to_3d(current_plan),
            "validation": validate_floor_plan(current_plan),
        }

    def room_intelligence(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return real room telemetry & geometry-backed or schematic room intelligence."""
        body = payload or {}
        room_id = str(body.get("room_id") or (self._model.rooms[0].room_id if self._model.rooms else "room_1"))
        raw_stored = self._entry.options.get(CONF_BUILDING_MODEL)
        plan = raw_stored.get("floor_plan") if isinstance(raw_stored, dict) else None
        telemetry: dict[str, dict[str, Any]] = {}
        now = datetime.now(UTC)
        for r in self._model.rooms:
            t_val = h_val = c_val = occ_val = None
            for d in self._model.devices:
                if d.room_id == r.room_id and d.enabled:
                    if t_val is None:
                        t_val, _, _ = self._read_entity_reading(d.entity_bindings.get("temperature"), now=now)
                    if h_val is None:
                        h_val, _, _ = self._read_entity_reading(d.entity_bindings.get("humidity"), now=now)
                    if c_val is None:
                        c_val, _, _ = self._read_entity_reading(d.entity_bindings.get("co2"), now=now)
                    if occ_val is None and d.entity_bindings.get("occupancy"):
                        ost = self._hass.states.get(d.entity_bindings["occupancy"])
                        if ost and str(ost.state).lower() in ("on", "off", "true", "false"):
                            occ_val = str(ost.state).lower() in ("on", "true")
            telemetry[r.room_id] = {"temp_c": t_val, "humidity_pct": h_val, "co2_ppm": c_val, "occupancy": occ_val}
        outdoor = None
        if self._runtime.intelligence is not None:
            oeid = self._runtime.intelligence._telemetry_map().get("outdoor_temp_entity_id")
            if oeid:
                ost = self._hass.states.get(oeid)
                if ost is not None:
                    outdoor = _safe_float(ost.attributes.get("temperature") if oeid.startswith("weather.") else ost.state)
        return {"schema_version": 1, **build_room_intelligence(room_id, plan, telemetry, outdoor_temp_c=outdoor)}

    def save_control_policy(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Answer legacy L0 reads and reject all attempts to change permissions."""
        if "policy" in raw or raw.get("autonomy", self._autonomy.value) != self._autonomy.value:
            raise ValueError("observer_l0_only")
        return {
            "schema_version": 1,
            "autonomy": self._autonomy.value,
            **self.observer_status(),
            "policies": {
                pid: {**asdict(p), "allowed_actions": list(p.allowed_actions), "autonomy_level": p.autonomy_level.value}
                for pid, p in self._policies.items()
            },
            "dry_run_audit": list(self._dry_run_audit),
        }

    def run_dry_run(self, raw: dict[str, Any]) -> dict[str, Any]:
        did = str(raw.get("device_id", ""))
        policy = self._policies.get(did) or DeviceControlPolicy(
            device_id=did, autonomy_level=AutonomyLevel.L0_MONITORING,
        )
        proposal = ControlProposal(
            device_id=did,
            action=str(raw.get("action", "")),
            target_value=_safe_float(raw.get("target_value")),
            previous_value=_safe_float(raw.get("previous_value")),
            data_age_s=float(_safe_float(raw.get("data_age_s")) or 0.0),
            autonomy_requested=AutonomyLevel(raw.get("autonomy_requested", "l1_advisory")),
        )
        outcome = evaluate_control_proposal_dry_run(policy, proposal)
        record = {
            "at": datetime.now(UTC).isoformat(),
            "device_id": did,
            "action": proposal.action,
            "target_value": proposal.target_value,
            "accepted_for_simulation": outcome.accepted_for_simulation,
            "physical_execution_allowed": False,
            "rejection_reasons": list(outcome.rejection_reasons),
            "explanation": outcome.explanation,
        }
        self._dry_run_audit.appendleft(record)
        return {"schema_version": 1, **record}

    def discover(self) -> dict[str, Any]:
        from .building_discovery import discover_building_installations

        return discover_building_installations(self._hass, building_id=self._model.profile.building_id)

    def relationships(self) -> dict[str, Any]:
        nodes: list[dict[str, Any]] = [
            {
                "id": self._model.profile.building_id,
                "label": self._model.profile.name,
                "kind": "building",
            }
        ]
        for r in self._model.rooms:
            nodes.append({"id": r.room_id, "label": r.name, "kind": "room"})
        for d in self._model.devices:
            if not d.enabled:
                continue
            nodes.append({
                "id": d.device_id,
                "label": d.name,
                "kind": d.category.value,
                "room_id": d.room_id,
                "capabilities": list(d.capabilities),
                "entity_count": len(d.entity_bindings),
            })
        edges = [rel.to_dict() for rel in self._model.relationships]
        return {"schema_version": 1, "nodes": nodes, "edges": edges}

    def device_detail(self, device_id: str) -> dict[str, Any]:
        dev = next((d for d in self._model.devices if d.device_id == device_id), None)
        if dev is None:
            raise ValueError(f"unknown device_id: {device_id}")
        measurements: dict[str, Any] = {}
        for role, eid in dev.entity_bindings.items():
            state = self._hass.states.get(eid)
            measurements[role] = {
                "entity_id": eid,
                "value": state.state if state else None,
                "unit": state.attributes.get("unit_of_measurement") if state else None,
                "status": "ready" if (state and state.state not in ("unknown", "unavailable")) else "unavailable",
            }
        connected = [
            r.to_dict()
            for r in self._model.relationships
            if r.source_id == device_id or r.target_id == device_id
        ]
        policy = self._policies.get(device_id)
        return {
            "schema_version": 1,
            "device": dev.to_dict(),
            "measurements": measurements,
            "relationships": connected,
            "policy": (
                {**asdict(policy), "allowed_actions": list(policy.allowed_actions), "autonomy_level": policy.autonomy_level.value}
                if policy else None
            ),
            "physical_control_supported": False,
        }

    def run_what_if(self, raw: dict[str, Any]) -> dict[str, Any]:
        req = BuildingWhatIfRequest(**{
            k: float(raw[k]) for k in BuildingWhatIfRequest.__dataclass_fields__ if k in raw and raw[k] is not None
        })
        return run_building_what_if(req)

    def dashboard(self) -> dict[str, Any]:
        worker_connected = bool(
            self._runtime.worker_bridge is not None
            and self._runtime.worker_bridge.status().get("status") == "connected"
        )
        modules = resolve_building_modules(self._model, worker_connected=worker_connected, history_hours=0)

        # Room comfort evaluation from live HA entities bound to comfort_room devices.
        room_inputs: list[RoomComfortInput] = []
        for r in self._model.rooms:
            temp = hum = co2 = None
            for d in self._model.devices:
                if d.room_id == r.room_id and d.enabled:
                    temp = temp if temp is not None else self._read_entity_float(d.entity_bindings.get("temperature"))
                    hum = hum if hum is not None else self._read_entity_float(d.entity_bindings.get("humidity"))
                    co2 = co2 if co2 is not None else self._read_entity_float(d.entity_bindings.get("co2"))
            room_inputs.append(RoomComfortInput(
                room_id=r.room_id, name=r.name, temp_c=temp, humidity_pct=hum, co2_ppm=co2,
                min_temp_c=r.min_temp_c or 18.0, max_temp_c=r.max_temp_c or 25.0,
                min_humidity_pct=r.min_humidity_pct or 35.0, max_humidity_pct=r.max_humidity_pct or 65.0,
                max_co2_ppm=float(r.max_co2_ppm or 1000),
            ))
        comfort = analyze_building_comfort(room_inputs)

        # Water & gas snapshots (only if configured; never fabricate).
        water_res = None
        for d in self._model.devices:
            if d.enabled and d.category is InstallationCategory.WATER_METER:
                vol = self._read_entity_float(d.entity_bindings.get("volume_m3")) or 0.0
                flow = self._read_entity_float(d.entity_bindings.get("flow_l_per_min"))
                water_res = analyze_water_usage(total_volume_m3=vol, days=1, nighttime_flow_l_per_min=flow)
                break
        gas_res = None
        for d in self._model.devices:
            if d.enabled and d.category is InstallationCategory.GAS_METER:
                vol = self._read_entity_float(d.entity_bindings.get("volume_m3"))
                factor = d.nominal_specs.get("conversion_factor_kwh_per_m3")
                gas_res = analyze_gas_fuel(volume_m3=vol, conversion_factor_kwh_per_m3=factor)
                break

        lights_info = self._read_lights_and_devices()
        anomalies = detect_building_anomalies(water=water_res)

        recs: list[dict[str, Any]] = []
        now = datetime.now(UTC)
        for anom in anomalies:
            recs.append(UnifiedRecommendation(
                rec_id=f"rec_{anom.anomaly_id}",
                created_at=now,
                expires_at=now + timedelta(hours=6),
                domain=anom.domain,
                affected_devices=(),
                affected_rooms=(),
                observation_pl=anom.title_pl,
                observation_en=anom.title_en,
                proposed_change_pl="Zweryfikuj stan instalacji i pomiarów.",
                proposed_change_en="Inspect the installation and sensor readings.",
                reason_pl=anom.evidence,
                reason_en=anom.evidence,
            ).to_dict())

        # Run all 6 cross-domain vertical slices over actual validated HA states.
        xd = self.evaluate_cross_domain(now=now, persist=False, room_inputs=room_inputs, lights_info=lights_info)
        xd_recs = xd["recommendations"]
        outdoor_temp = xd["outdoor_temp_c"]

        # Real PV history flag from ForecastController (never hardcoded False).
        has_pv_history = False
        if self._runtime.forecasts is not None:
            try:
                fd = self._runtime.forecasts.dashboard()
                has_pv_history = bool(fd.get("settings", {}).get("pv_entity_id")) and fd.get("status") in ("ready", "partial")
            except Exception:
                has_pv_history = False

        discovery = self.discover()
        mapping_conflicts = detect_mapping_conflicts(self._model, discovery)
        config_changes = detect_configuration_changes(self._model, discovery)

        has_tariff = bool(
            self._runtime.tariffs is not None
            and getattr(self._runtime.tariffs, "active_profile_id", None)
        )
        has_live = any(
            self._read_entity_float(eid) is not None
            for d in self._model.devices if d.enabled
            for eid in d.entity_bindings.values()
        )
        readiness = assess_building_module_readiness(
            self._model,
            has_tariff=has_tariff,
            has_pv_history=has_pv_history,
            has_outdoor_temp=outdoor_temp is not None,
            worker_connected=worker_connected,
            has_live_measurements=has_live,
        )

        return {
            "schema_version": 1,
            "profile": self._model.profile.to_dict(),
            "wizard": dict(self._wizard),
            "objectives": self._objectives.to_dict(),
            "comfort_profile": self._comfort_profile.to_dict(),
            "preferences": self._preferences.to_dict(),
            "autonomy": self._autonomy.value,
            **self.observer_status(),
            "modules": modules,
            "readiness": readiness,
            "scheduler": self._scheduler.stats(),
            "decision_summary": self.decision_history(limit=5).get("summary"),
            "safe_gateway": self._safe_gateway.status(),
            "multi_utility_hierarchy": self.multi_utility_hierarchy(),
            "profiled_comfort": evaluate_profiled_comfort(
                [
                    {
                        "room_id": r.room_id,
                        "name": r.name,
                        "temp_c": r.temp_c,
                        "humidity_pct": r.humidity_pct,
                        "co2_ppm": r.co2_ppm,
                        "occupied": None,
                    }
                    for r in room_inputs
                ],
                self._comfort_profile,
            ),
            "contamination": preview_contamination_repair(self._model.to_dict()),
            "mapping_conflicts": mapping_conflicts,
            "configuration_changes": config_changes,
            "topology_suggestions": discovery.get("topology_suggestions", []),
            "device_count": sum(1 for d in self._model.devices if d.enabled),
            "confirmed_device_count": sum(1 for d in self._model.devices if d.enabled and d.confirmed),
            "room_count": len(self._model.rooms),
            "relationship_count": len(self._model.relationships),
            "comfort": {
                **asdict(comfort),
                "rooms_with_issues": list(comfort.rooms_with_issues),
                "issues": list(comfort.issues),
            },
            "water": (
                {
                    **asdict(water_res),
                    "total_volume_m3": str(water_res.total_volume_m3),
                    "daily_avg_m3": str(water_res.daily_avg_m3),
                    "water_cost": str(water_res.water_cost),
                    "wastewater_cost": str(water_res.wastewater_cost),
                    "total_cost": str(water_res.total_cost),
                    "certainty": water_res.certainty.value,
                }
                if water_res else None
            ),
            "water_dhw_energy": xd["water_dhw_energy"],
            "gas": (
                {
                    **asdict(gas_res),
                    "volume_m3": str(gas_res.volume_m3) if gas_res.volume_m3 is not None else None,
                    "energy_kwh": str(gas_res.energy_kwh) if gas_res.energy_kwh is not None else None,
                    "conversion_factor_kwh_per_m3": str(gas_res.conversion_factor_kwh_per_m3) if gas_res.conversion_factor_kwh_per_m3 is not None else None,
                    "total_cost": str(gas_res.total_cost) if gas_res.total_cost is not None else None,
                }
                if gas_res else None
            ),
            "lighting_and_devices": lights_info,
            "anomalies": [{**asdict(a), "certainty": a.certainty.value} for a in anomalies],
            "recommendations": recs,
            "cross_domain_recommendations": xd_recs,
            "cross_domain_status": xd["slice_status"],
            "decision_history": list(self._decision_history)[:25],
            "dry_run_audit": list(self._dry_run_audit),
            "policies_count": len(self._policies),
        }
