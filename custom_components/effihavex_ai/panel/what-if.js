// Historical cost comparisons. Assumptions stay in the current view.
export async function mount({ root, call, signal, lang }) {
  const t = (pl, en) => lang === "pl" ? pl : en;
  const number = new Intl.NumberFormat(lang, { maximumFractionDigits: 4 });
  const fmt = (v, unit) => v == null ? "—" : number.format(v) + " " + unit;
  const add = (parent, tag, text = "", cls = "", props = {}) => {
    const node = Object.assign(document.createElement(tag), { textContent: text, className: cls }, props);
    parent.append(node);
    return node;
  };
  const first = await call("what_if/dashboard");
  if (signal.aborted) return;
  root.replaceChildren();
  const active = first.profiles.find(p => p.id === first.active_profile);
  const form = add(root, "form", "", "body");
  const intro = add(form, "section", "", "card compact");
  add(intro, "h2", t("Jak zmieni się koszt energii?", "How would energy costs change?"));
  add(intro, "p", t("Porównaj do czterech wariantów z godzinowymi pomiarami z Rejestratora HA. Obliczenia nie zmieniają konfiguracji i nie wysyłają poleceń.",
    "Compare up to four scenarios using hourly HA Recorder measurements. No configuration changes or device commands."));
  if (!first.base_load || !active) {
    add(intro, "p", t("Wybierz pobór bazowy w Prognozach i zapisz aktywną taryfę.", "Choose a base load in Forecasts and save an active tariff."));
    return;
  }
  add(intro, "p", [first.base_load, first.pv || t("Brak PV", "No PV"), active.name].join(" · "), "muted");
  const days = add(add(intro, "label", t("Pełne dni UTC", "Complete UTC days")), "select");
  for (const n of [1, 7, 14]) days.add(new Option(t("Ostatnie dni", "Recent days") + " · " + n, String(n)));
  days.add(new Option(t("Poprzedni rok kalendarzowy", "Previous calendar year"), "0"));
  let confirm, reference;
  if (!first.pv) {
    confirm = add(add(intro, "label", t("Potwierdzam brak PV w budynku", "I confirm the building has no PV"), "toggle"),
      "input", "", "", { type: "checkbox", required: true });
    reference = add(add(intro, "label", t("Nowa PV • 24 moce godzinowe od 00 UTC (kW), rozdziel spacjami. Puste pole oznacza brak PV.",
      "New PV • 24 hourly powers starting at 00 UTC (kW), separated by spaces. Leave blank for no PV.")),
      "input", "", "", { maxLength: 300 });
    add(intro, "p", t("Profil powtarza się codziennie, bez zmian sezonowych.", "This profile repeats daily without seasonal adjustment."), "muted");
  }
  const guide = add(intro, "details");
  add(guide, "summary", t("Założenia i ograniczenia", "Assumptions and limitations"));
  for (const [pl, en] of [
    ["Koszt obejmuje energię według zapisanych stawek ręcznych i kalendarza. Bieżące ceny z encji nie zastępują cen historycznych. Pomijamy opłaty stałe i opłaty za moc.",
      "Energy only, priced with saved manual rates and calendars. Current entity prices cannot replace past prices. Excludes fixed and demand charges."],
    ["Pobór bazowy musi być oddzielony od PV i magazynu. Wariant bazowy jest bez magazynu. Warianty z magazynem porównuj według pojemności całkowitej. Ładowanie tylko nadwyżką PV od stanu pustego. Brak wyceny energii pozostałej na końcu.",
      "Base load must exclude PV and storage flows. The reference has no storage. Compare batteries by total capacity. They start empty, charge from surplus PV only and receive no credit for remaining energy."],
    ["Przesunięcie obraca cały profil poboru w ramach doby UTC. Zmiana ogrzewania oznacza stałą różnicę poboru elektrycznego. Ładowanie auta powtarza się co dobę.",
      "Shifting rotates the entire base load within each UTC day. Heating changes are constant electric load differences. EV charging repeats daily."],
    ["Wyniki są szacunkowe. Prosty zwrot to nakład podzielony przez dodatnią różnicę roczną. Zakładamy powtarzalność roku bez dyskonta, zmian cen i degradacji.",
      "Estimates only. Simple payback divides investment by positive annual savings, assuming a repeating year with no discounting, price changes or degradation."],
  ]) add(guide, "p", t(pl, en), "muted");

  const cards = add(form, "div", "", "body");
  const actions = add(form, "div", "", "actions");
  const plus = add(actions, "button", t("Dodaj wariant", "Add scenario"), "", { type: "button", id: "what-if-add" });
  const run = add(actions, "button", t("Porównaj koszty", "Compare costs"), "primary", { type: "submit", id: "what-if-run" });
  const notice = add(form, "p", "", "muted", { role: "status" });
  const results = add(root, "div", "", "body", { id: "what-if-results" });
  const scenarios = new Map();
  let stamp = 0, serial = 0, busy = false;
  function changed() {
    stamp++;
    notice.textContent = "";
    results.replaceChildren();
    plus.disabled = scenarios.size >= 4;
    for (const card of scenarios.keys()) card.querySelector("button").disabled = scenarios.size === 1;
  }
  function variant() {
    if (scenarios.size >= 4) return;
    const card = add(cards, "section", "", "card compact");
    const title = t("Wariant ", "Scenario ") + ++serial;
    const head = add(card, "div", "", "section-head");
    add(head, "h3", title);
    const remove = add(head, "button", t("Usuń", "Remove"), "", { type: "button" });
    remove.onclick = () => { scenarios.delete(card); card.remove(); changed(); };
    const grid = add(card, "div", "", "feature-grid");
    const name = add(add(grid, "label", t("Nazwa", "Name")), "input", "", "", { required: true, maxLength: 64, value: title });
    const profile = add(add(grid, "label", t("Taryfa", "Tariff")), "select");
    for (const p of first.profiles) if (p.currency === active.currency) profile.add(new Option(p.name, p.id));
    profile.value = active.id;
    function numeric(group, label, value = 0, min = 0, max = 10000, step = 0.0001) {
      return add(add(group, "label", label), "input", "", "", { type: "number", value, min, max, step, required: true });
    }
    const scale = numeric(grid, t("Mnożnik mocy PV", "PV multiplier"), 1, 0, 100);
    const inverter = numeric(grid, t("Falownik (kW, 0 bez limitu)", "Inverter (kW, 0 unlimited)"));
    const capacity = numeric(grid, t("Magazyn (kWh)", "Battery (kWh)"), 0, 0, 100000);
    const power = numeric(grid, t("Moc magazynu (kW)", "Battery power (kW)"));
    const efficiency = numeric(grid, t("Sprawność w jedną stronę (%)", "One-way efficiency (%)"), 95, 1, 100);
    const investment = numeric(grid, t("Nakład", "Investment") + " (" + active.currency + ")", 0, 0, 1000000000);
    const details = add(card, "details");
    add(details, "summary", t("Auto, ogrzewanie i przesunięcie poboru", "EV, heating and load shift"));
    const more = add(details, "div", "", "feature-grid");
    const ev = numeric(more, t("Ładowarka (kW)", "EV charger (kW)"));
    const start = numeric(more, t("Start (godzina UTC)", "Start hour (UTC)"), 0, 0, 23, 1);
    const hours = numeric(more, t("Czas dziennie (h)", "Hours per day"), 1, 1, 24, 1);
    const heating = numeric(more, t("Zmiana ogrzewania (±kW)", "Heating change (±kW)"), 0, -10000);
    const shift = numeric(more, t("Przesunięcie (±h)", "Load shift (±h)"), 0, -23, 23, 1);
    scenarios.set(card, () => ({
      name: name.value.trim(), profile_id: profile.value, pv_scale: scale.value, inverter_kw: inverter.value,
      capacity_kwh: capacity.value, battery_kw: power.value, efficiency_pct: efficiency.value,
      ev_kw: ev.value, ev_start: start.valueAsNumber, ev_hours: hours.valueAsNumber,
      heat_delta_kw: heating.value, shift_hours: shift.valueAsNumber, investment: investment.value,
    }));
    changed();
  }
  plus.onclick = variant;
  variant();
  form.addEventListener("input", changed);
  function show(data) {
    add(results, "h2", t("Szacunki dla okresu", "Period estimates"));
    add(results, "p", data.start.slice(0, 10) + " → " + data.end.slice(0, 10) + t(" (do 00:00 UTC)", " (until 00:00 UTC)"), "muted");
    const deck = add(results, "div", "", "feature-grid");
    data.results.forEach((s, i) => {
      const row = add(deck, "article", "", "card compact");
      add(row, "h3", i ? s.name : t("Punkt odniesienia", "Reference"));
      add(row, "p", s.profile || s.name, "muted");
      add(row, "strong", fmt(s.cost, data.currency));
      if (i) add(row, "p", t("Oszczędność ", "Saving ") + fmt(s.difference, data.currency));
      const list = add(row, "dl", "", "tariff-estimate-details");
      for (const [label, value, unit] of [
        [t("Pobór", "Load"), s.load_kwh], ["PV", s.pv_kwh], ["Import", s.import_kwh], [t("Eksport", "Export"), s.export_kwh],
        [t("Autokonsumpcja", "Self-consumption"), s.self_consumption_pct, "%"],
        [t("Samowystarczalność", "Self-sufficiency"), s.self_sufficiency_pct, "%"],
        [t("Ograniczenie PV", "Clipped PV"), s.clipped_kwh], [t("Straty", "Storage losses"), s.loss_kwh],
        [t("Pozostało w magazynie", "Final storage"), s.stored_kwh],
        ...(i && data.annual ? [[t("Prosty zwrot", "Simple payback"), s.payback_years, t("lat", "years")]] : []),
      ]) {
        const pair = add(list, "div");
        add(pair, "dt", label);
        add(pair, "dd", fmt(value, unit || "kWh"));
      }
    });
    if (!data.annual) add(results, "p", t("Roczne koszty i zwrot wymagają pełnego roku pomiarów.", "Annual cost and payback require a full year of readings."), "muted");
  }
  const errors = {
    history_gap: t("Brakuje pełnych pomiarów godzinowych. Wybierz krótszy okres.", "Incomplete hourly measurements. Try a shorter period."),
    price_gap: t("Zapisz ręczne stawki dla wszystkich godzin poboru i oddawania energii.", "Save manual rates for all hours with imports and exports."),
    forecast_sources: t("Sprawdź czujniki mocy w Prognozach.", "Check power sensors in Forecasts."),
    mode_unavailable: t("Wymagany tryb Monitor lub Doradca.", "Monitor or Advisory mode required."),
    negative_load: t("Zmiana ogrzewania obniża pobór poniżej zera.", "Heating adjustment makes consumption negative."),
    stale_configuration: t("Dane zmieniły się. Odśwież widok.", "Inputs changed. Refresh the view."),
    deadline: t("Przekroczono czas obliczeń. Skróć okres lub ogranicz liczbę wariantów.", "Time limit exceeded. Use a shorter period or fewer scenarios."),
    invalid_configuration: t("Sprawdź nazwy, moc i pojemność magazynu oraz profil PV.", "Check scenario names, battery power, capacity and PV profile."),
    busy: t("Trwa inne porównanie.", "Another comparison is running."),
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (busy || signal.aborted) return;
    const token = stamp;
    const settings = { days: days.valueAsNumber || Number(days.value), without_pv: Boolean(confirm?.checked),
      reference_pv: reference?.value.trim() ? reference.value.trim().replaceAll(",", ".").split(/\s+/) : [],
      scenarios: [...scenarios.values()].map(read => read()) };
    results.replaceChildren();
    notice.textContent = t("Odczyt historii i obliczanie kosztów…", "Reading history and calculating costs…");
    run.disabled = busy = true;
    try {
      const data = await call("what_if/compare", { revision: first.revision, settings });
      if (signal.aborted || token !== stamp) return;
      notice.textContent = "";
      show(data);
    } catch (error) {
      if (!signal.aborted && token === stamp) notice.textContent = errors[error.code] || t("Sprawdź Rejestrator HA i taryfy.", "Check HA Recorder and tariffs.");
    } finally {
      run.disabled = busy = false;
    }
  };
}
