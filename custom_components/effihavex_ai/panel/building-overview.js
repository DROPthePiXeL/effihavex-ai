// Adaptive multi-utility Building Overview card with clickable readiness pills (WP12).
import { labelCapability, labelMissingItem, labelReadiness } from "./i18n.js";

export async function mount({ root, call, signal, lang, navigate }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let data = null;
  try {
    data = await call("building/dashboard");
  } catch {
    return;
  }
  if (signal?.aborted || !data) return;

  let showDemo = false;

  function draw() {
    root.replaceChildren();
    const card = add(root, "section", "", "card compact");
    const head = add(card, "div", "", "section-head");
    add(head, "h2", `${data.profile?.name || t("Przegląd budynku", "Building overview")}`);
    const controls = add(head, "div", "", "ehx-chip-row");
    add(controls, "span", t("Tylko odczyt · bez sterowania", "Read-only · non-actuating"), "ehx-badge");
    const demoBtn = add(controls, "button", showDemo ? t("Ukryj podgląd demo", "Hide demo preview") : t("Podgląd demo", "Demo preview"));
    demoBtn.type = "button";
    demoBtn.onclick = () => { showDemo = !showDemo; draw(); };

    if (showDemo) {
      add(card, "p", t(
        "TRYB DEMONSTRACYJNY: Przykładowy układ kart — żadna z tych wartości nie pochodzi z Twojego budynku.",
        "DEMO PREVIEW: Illustrative layout only — none of these values come from your building.",
      ), "ehx-demo-banner");
    }

    if (data.contamination?.contaminated) {
      add(card, "p", lang === "pl" ? data.contamination.consequences_pl : data.contamination.consequences_en, "feedback error");
    }

    const conflicts = Array.isArray(data.mapping_conflicts) ? data.mapping_conflicts : [];
    if (conflicts.length) {
      const warn = add(card, "div", "", "feedback error");
      add(warn, "span", t(`Wykryto ${conflicts.length} konflikt(ów) mapowania czujników.`, `Detected ${conflicts.length} sensor mapping conflict(s).`));
      if (typeof navigate === "function") {
        const go = add(warn, "button", t("Napraw w Kreatorze", "Fix in Wizard"));
        go.type = "button";
        go.onclick = () => navigate("setup-wizard");
      }
    }

    const grid = add(card, "div", "", "ehx-grid-cards");
    const kpi = (label, value, sub, provenance = "measured") => {
      const tile = add(grid, "div", "", "ehx-kpi-card");
      tile.dataset.provenance = provenance;
      add(tile, "span", label, "muted");
      add(tile, "strong", value);
      if (sub) add(tile, "small", sub, "muted");
    };

    const readiness = data.readiness || {};
    kpi(
      t("Urządzenia (potwierdzone / wykryte)", "Devices (confirmed / total)"),
      showDemo ? "6 / 8" : `${data.confirmed_device_count ?? 0} / ${data.device_count ?? 0}`,
      t(`${data.room_count ?? 0} pomieszczeń · ${data.relationship_count ?? 0} relacji`, `${data.room_count ?? 0} rooms · ${data.relationship_count ?? 0} links`),
      "measured",
    );
    kpi(
      t("Gotowość modułów", "Module readiness"),
      showDemo ? "5 / 7" : `${readiness.ready_count ?? 0} / ${readiness.applicable_count ?? 0}`,
      labelReadiness(readiness.overall_status || "setup_required", lang),
      "measured",
    );
    if (showDemo || (data.comfort && (data.comfort.rooms_evaluated ?? 0) > 0)) {
      kpi(t("Komfort", "Comfort"), showDemo ? "91 / 100" : (data.comfort.score == null ? "—" : `${Number(data.comfort.score).toFixed(0)} / 100`),
        showDemo ? t("Przykład demo", "Demo sample") : t(`${data.comfort.rooms_evaluated} pokoi ocenionych`, `${data.comfort.rooms_evaluated} rooms evaluated`), "estimated");
    }
    if (showDemo || data.water) {
      kpi(t("Woda (dobowo)", "Water (daily)"), showDemo ? "0.310 m³" : `${Number(data.water.daily_avg_m3 || 0).toFixed(3)} m³`,
        showDemo ? t("Przykład demo", "Demo sample") : (data.water.leak_status === "suspected_leak_indicator" ? t("Podejrzenie wycieku", "Possible leak") : t("Norma", "Normal")), "measured");
    }
    if (showDemo || (data.gas && data.gas.volume_m3 != null)) {
      kpi(t("Gaz", "Gas"), showDemo ? "3.80 m³" : `${Number(data.gas.volume_m3).toFixed(2)} m³`,
        showDemo ? t("Przykład demo", "Demo sample") : (data.gas.energy_kwh != null ? `${Number(data.gas.energy_kwh).toFixed(1)} kWh` : t("Brak przelicznika", "No factor")), "estimated");
    }
    grid.dataset.cols = String(grid.children.length);

    // Independent clickable readiness pills navigating directly to the fix view.
    const rMods = readiness.modules || {};
    const entries = Object.entries(rMods).filter(([, info]) => info.status !== "not_applicable");
    if (entries.length) {
      const rGrid = add(card, "div", "", "ehx-readiness-grid");
      for (const [capId, info] of entries.slice(0, 6)) {
        const tag = typeof navigate === "function" && info.target_view ? "button" : "div";
        const pill = add(rGrid, tag, "", "ehx-module-pill");
        if (tag === "button") {
          pill.type = "button";
          pill.style.textAlign = "left";
          pill.onclick = () => navigate(info.target_view);
        }
        pill.dataset.status = info.status;
        add(pill, "strong", labelCapability(capId, lang));
        add(pill, "small", info.missing_items?.length
          ? `${labelReadiness(info.status, lang)} · ${labelMissingItem(info.missing_items[0], lang)}`
          : labelReadiness(info.status, lang), "muted");
      }
      rGrid.dataset.cols = String(rGrid.children.length);
    }

    const allRecs = [...(data.recommendations || []), ...(data.cross_domain_recommendations || [])];
    if (allRecs.length) {
      add(card, "h3", t("Rekomendacje budynku", "Building recommendations"));
      for (const r of allRecs.slice(0, 5)) {
        const det = add(card, "details", "", "ehx-explain-box");
        add(det, "summary", `${lang === "pl" ? r.observation_pl : r.observation_en} — ${lang === "pl" ? r.proposed_change_pl : r.proposed_change_en}`);
        add(det, "p", lang === "pl" ? (r.reason_pl || "") : (r.reason_en || ""), "muted");
        if (r.expected_benefit) add(det, "p", `${t("Szacowany efekt", "Expected effect")}: ${r.expected_benefit}`);
        if (r.engineering_details?.do_nothing_outcome) {
          add(det, "p", `${t("Bez zmiany", "Do-nothing")}: ${r.engineering_details.do_nothing_outcome}`, "muted");
        }
      }
    }

    const hist = Array.isArray(data.decision_history) ? data.decision_history : [];
    if (hist.length) {
      add(card, "small", t(
        `Zapisane decyzje między-domenowe: ${hist.length} (ostatnia: ${hist[0].domain || "—"})`,
        `Recorded cross-domain decisions: ${hist.length} (latest: ${hist[0].domain || "—"})`,
      ), "muted");
    }

    // Compact Decision Centre summary (WP13)
    const dc = add(card, "div", "", "ehx-readiness-grid");
    const dcItem = (label, val, target) => {
      const tag = typeof navigate === "function" && target ? "button" : "div";
      const box = add(dc, tag, "", "ehx-module-pill");
      if (tag === "button") {
        box.type = "button";
        box.style.textAlign = "left";
        box.onclick = () => navigate(target);
      }
      add(box, "strong", label);
      add(box, "small", val, "muted");
    };
    dcItem(
      t("Priorytet optymalizacji", "Optimization priority"),
      `${data.preferences?.preset || "balanced"} · ${data.comfort_profile?.mode || "occupied"}`,
      "health-center",
    );
    dcItem(
      t("Baza decyzji", "Decision store"),
      `${data.decision_summary?.total ?? hist.length} · ${t("harmonogram adaptacyjny", "adaptive scheduler")}`,
      "energy-savings-verification",
    );
    dcItem(
      t("Diagnostyka predykcyjna", "Predictive diagnostics"),
      t("Otwórz anomalie i urządzenia", "Open anomalies & devices"),
      "predictive-maintenance",
    );
  }

  draw();
}
