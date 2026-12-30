// Read-only Compatibility Catalog strictly separated from installed building devices (WP11).
import { labelCategory } from "./i18n.js";

export async function mount({ root, call, signal, lang }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let data = null;
  let building = null;
  let showLabFixtures = false;
  try {
    [data, building] = await Promise.all([
      call("intelligence/device_profiles", { include_lab_fixtures: false }),
      call("building/get_model").catch(() => null),
    ]);
  } catch {
    root.textContent = t("Katalog zgodności jest chwilowo niedostępny.", "Compatibility catalog temporarily unavailable.");
    return;
  }
  if (signal?.aborted) return;

  const statusLabels = {
    schema_compatible: t("Zgodność schematu", "Schema compatible"),
    fixture_tested: t("Testowany na wzorcu", "Fixture tested"),
    simulated: t("Symulowany", "Simulated"),
    hardware_verified: t("Zweryfikowany sprzętowo", "Hardware verified"),
    planned: t("Planowany", "Planned"),
  };

  async function toggleLab() {
    showLabFixtures = !showLabFixtures;
    data = await call("intelligence/device_profiles", { include_lab_fixtures: showLabFixtures });
    if (!signal?.aborted) draw();
  }

  function draw() {
    root.replaceChildren();
    const top = add(root, "section", "", "card compact");
    add(top, "h2", t("Zgodność urządzeń (tylko odczyt)", "Device compatibility (read-only)"));
    add(top, "p", t(
      `Obsługiwany profil producenta NIE oznacza, że urządzenie jest zainstalowane w Twoim budynku. Zweryfikowane fizycznie: ${Number(data?.hardware_verified_count ?? 0)}.`,
      `A supported vendor profile does NOT mean that device is installed in your building. Physically hardware-verified: ${Number(data?.hardware_verified_count ?? 0)}.`,
    ), "muted");

    // 1. Confirmed devices actually in this building.
    const confirmed = (building?.model?.devices || []).filter((d) => d.confirmed && d.enabled);
    const instCard = add(root, "section", "", "card compact");
    add(instCard, "h3", t(`Zainstalowane i potwierdzone w budynku (${confirmed.length})`, `Installed & confirmed in building (${confirmed.length})`));
    if (confirmed.length) {
      const ul = add(instCard, "ul", "", "issue-list");
      for (const d of confirmed) add(ul, "li", `${d.name} · ${labelCategory(d.category, lang)}`);
    } else {
      add(instCard, "p", t("Brak potwierdzonych urządzeń w tym budynku. Uruchom Kreator konfiguracji.", "No confirmed devices in this building yet. Run the Setup Wizard."), "muted");
    }

    // 2. Unconfirmed hints from HA discovery.
    const hints = Array.isArray(data?.detected_hints) ? data.detected_hints : [];
    if (hints.length) {
      const hintCard = add(root, "section", "", "card compact");
      add(hintCard, "h3", t("Niepotwierdzone dopasowania z Home Assistant", "Unconfirmed matches from Home Assistant"));
      const list = add(hintCard, "ul", "", "issue-list");
      for (const h of hints) {
        add(list, "li", `${h.vendor} ${h.model} · ${statusLabels[h.compatibility] || h.compatibility} · ${(h.entity_ids || []).length} ${t("encji", "entities")} (${t("niepotwierdzone", "unconfirmed")})`);
      }
    }

    // 3. Supported compatibility catalog (declarative templates only).
    const profiles = Array.isArray(data?.profiles) ? data.profiles : [];
    const catCard = add(root, "section", "", "card compact");
    add(catCard, "h3", t("Katalog szablonów kompatybilności (nie są instalacjami)", "Compatibility template catalog (not installed devices)"));
    const grid = add(catCard, "div", "", "feature-grid");
    for (const p of profiles) {
      const box = add(grid, "article", "", "card compact");
      add(box, "h3", `${p.vendor} · ${p.model}`);
      add(box, "p", `${labelCategory(p.category, lang)} · ${statusLabels[p.compatibility] || p.compatibility}`, "muted");
      const limits = [];
      if (p.dc_max_kw != null) limits.push(`DC ${p.dc_max_kw} kW`);
      if (p.ac_max_kw != null) limits.push(`AC ${p.ac_max_kw} kW`);
      if (p.battery_capacity_kwh != null) limits.push(`${p.battery_capacity_kwh} kWh`);
      if (p.nominal_voltage_v != null) limits.push(`${p.nominal_voltage_v} V`);
      if (limits.length) add(box, "strong", limits.join(" · "));
    }

    // 4. Opt-in isolated Lab Reference Scenarios (never shown by default).
    const labCard = add(root, "section", "", "card compact");
    const labBtn = add(labCard, "button", showLabFixtures
      ? t("Ukryj scenariusze laboratoryjne", "Hide lab reference scenarios")
      : t("Pokaż scenariusze laboratoryjne (nie dot. budynku)", "Show lab reference scenarios (not this building)"));
    labBtn.type = "button";
    labBtn.onclick = toggleLab;
    if (showLabFixtures) {
      const refs = Array.isArray(data?.reference_installations) ? data.reference_installations : [];
      add(labCard, "p", t("Izolowane wzorce testowe — nie są używane w obliczeniach dla Twojego budynku.", "Isolated test fixtures — never used in calculations for your building."), "ehx-demo-banner");
      const list = add(labCard, "ul", "", "issue-list");
      for (const r of refs) {
        const batTxt = r.battery_kwh != null ? `${r.battery_kwh} kWh` : t("brak", "none");
        add(list, "li", `${r.name || r.id} · PV DC ${r.pv_dc_kwp} kWp · AC ${r.inverter_ac_kw} kW · ${t("Bateria", "Battery")}: ${batTxt}`);
      }
    }
  }

  draw();
}
