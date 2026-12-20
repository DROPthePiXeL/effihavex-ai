// Opt-in review of a hypothetical flexible-load run. No HA service calls.
export async function mount({ root, lang, call, zone, signal, dashboard }) {
  const t = (pl, en) => lang === "pl" ? pl : en;
  const stamp = new Intl.DateTimeFormat(lang, { timeZone: zone, day: "numeric", month: "short", hour: "2-digit",
    minute: "2-digit", timeZoneName: "shortOffset" });
  const date = value => stamp.format(new Date(value));
  const number = new Intl.NumberFormat(lang, { maximumFractionDigits: 4 });
  const fmt = (v, unit) => v == null ? "—" : number.format(v) + " " + unit;
  function add(parent, tag, text = "", cls = "") {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = cls;
    parent.append(node);
    return node;
  }
  const first = await call("shadow/dashboard");
  root.replaceChildren();
  const top = add(root, "section", "", "card compact");
  add(top, "h2", t("Porównaj plan z pomiarem", "Compare a plan with metered operation"));
  add(top, "p", t("Zapisz najtańszy wariant dla jednego urządzenia. Po zakończeniu całego okresu porównaj go z pomiarem z osobnego czujnika urządzenia. Pobór bazowy musi wykluczać ten odbiornik.",
    "Record the least-cost option for one device. After the whole window ends, compare it with a dedicated device meter. Base load must exclude this device."));
  add(top, "p", t("Zapis lokalny bez wysyłania poleceń. Koszty i różnice są szacunkami.", "Local record only. No commands. Costs and differences are estimates."), "muted");
  const form = add(top, "form", "", "feature-grid");
  const sensor = add(add(form, "label", t("Czujnik urządzenia", "Device meter")), "select");
  sensor.id = "shadow-meter";
  sensor.add(new Option(t("Wybierz czujnik", "Select sensor"), ""));
  sensor.required = true;
  for (const s of first.sources) sensor.add(new Option(s.name + " · " + s.entity_id + " · " + s.unit, s.entity_id));
  function field(label, value, min, max, step) {
    return Object.assign(add(add(form, "label", label), "input"), { type: "number", value, min, max, step, required: true });
  }
  const power = field(t("Moc (kW)", "Power (kW)"), 1, 0.001, 10000, 0.001);
  const duration = field(t("Czas pracy (h)", "Duration (h)"), 1, 1, 12, 1);
  const horizon = field(t("Okres oceny (h)", "Review period (h)"), 4, 1, 24, 1);
  const record = add(form, "button", t("Zapisz propozycję", "Record proposal"), "primary");
  record.id = "shadow-record";
  const notice = add(top, "p");
  notice.setAttribute("role", "status");
  const history = add(root, "div", "", "body");
  history.id = "shadow-history";
  const messages = {
    stopped: t("Rekomendacje wstrzymane.", "Recommendations suspended."),
    mode_unavailable: t("Sprawdź tryb pracy integracji.", "Check the integration mode."),
    tariff_profile: t("Zapisz aktywną taryfę.", "Save an active tariff."),
    forecast_sources: t("Wybierz oba źródła w Prognozach.", "Choose both sources in Forecasts."),
    forecast_history: t("Brak historii dla prognozy.", "Insufficient forecast history."),
    no_valid_start: t("Brak terminu z pełną wyceną.", "No fully priced start."),
    stale_configuration: t("Dane zmieniły się. Odśwież widok.", "Inputs changed. Refresh the view."),
    not_due: t("Okres oceny jeszcze trwa.", "The review period is still active."),
    invalid_configuration: t("Sprawdź czujnik, moc i zakres godzin.", "Check the meter, power and hours."),
  };
  let busy = false;
  async function send(action, fields) {
    if (busy || signal.aborted) return;
    busy = true;
    const buttons = [...root.querySelectorAll("button:not(:disabled)")];
    buttons.forEach(b => b.disabled = true);
    notice.textContent = t("Odczyt danych…", "Reading data…");
    try {
      const result = await call("shadow/" + action, fields);
      draw(result);
    } catch (error) {
      notice.textContent = messages[error.code] || t("Dane niedostępne. Odśwież widok.", "Unavailable. Refresh the view.");
      if (error.code !== "stopped") buttons.forEach(b => b.disabled = false);
    } finally { busy = false; }
  }
  form.onsubmit = event => {
    event.preventDefault();
    if (duration.valueAsNumber > horizon.valueAsNumber) { notice.textContent = messages.invalid_configuration; return; }
    send("record", { device_entity_id: sensor.value, power_kw: String(power.valueAsNumber),
      duration_hours: duration.valueAsNumber, horizon_hours: horizon.valueAsNumber });
  };
  function draw(data) {
    history.replaceChildren();
    const stopped = data.stopped || dashboard.stopped;
    record.disabled = stopped || !data.sources.length;
    notice.textContent = stopped ? messages.stopped : !data.sources.length
      ? t("Brak dostępnych czujników mocy.", "No power meters available.") : "";
    if (!data.records.length) add(history, "p", t("Brak zapisanych propozycji.", "No recorded proposals."), "muted");
    for (const item of data.records) {
      const card = add(history, "article", "", "card compact");
      add(card, "h3", item.device_entity_id + " · " + fmt(item.power_kw, "kW"));
      add(card, "strong", date(item.start) + " – " + date(item.end));
      add(card, "p", item.profile_name + " · " + t("Planowany koszt ", "Expected cost ") + fmt(item.expected_cost, item.currency)
        + " · " + t("Wycenione terminy ", "Priced starts ") + item.valid_count);
      add(card, "p", t("Okres pomiarów ", "Metering period ") + date(item.window_start) + " – " + date(item.window_end), "muted");
      const o = item.outcome;
      if (o) {
        const grid = add(card, "div", "", "feature-grid");
        for (const [label, unit, a, b] of [
          [t("Zużycie", "Consumption"), "kWh", o.actual_kwh, o.proposed_kwh],
          [t("Koszt", "Cost"), item.currency, o.actual_cost, o.proposed_cost],
          [t("Szczyt importu", "Import peak"), "kW", o.actual_peak_kw, o.proposed_peak_kw],
          [t("Nadwyżka PV", "Surplus PV"), "kWh", o.actual_pv_kwh, o.proposed_pv_kwh],
        ]) {
          const box = add(grid, "div");
          add(box, "strong", label);
          add(box, "p", t("Wg pomiarów ", "Based on meters ") + fmt(a, unit));
          add(box, "p", t("Wg planu ", "Planned ") + fmt(b, unit));
        }
        add(card, "strong", o.benefit == null
          ? t("Różne zużycie energii. Brak porównywalnych oszczędności.", "Energy differs. Savings cannot be compared.")
          : t("Szacowana korzyść ", "Estimated benefit ") + fmt(o.benefit, item.currency));
        add(card, "p", t("Średni błąd bezwzględny prognozy PV / poboru ", "Forecast MAE for PV / load ")
          + fmt(o.pv_mae_kw, "kW") + " / " + fmt(o.base_mae_kw, "kW"), "muted");
      } else {
        const due = Date.now() >= Date.parse(item.window_end);
        add(card, "p", item.reason === "measurement_gap" ? t("Braki w pomiarach.", "Incomplete metering.")
          : item.reason === "price_gap" ? t("Brak cen.", "Missing prices.")
          : due ? t("Gotowe do oceny.", "Ready for review.") : messages.not_due);
        const evaluate = add(card, "button", t("Oceń wynik", "Evaluate outcome"));
        evaluate.disabled = stopped || !due;
        evaluate.onclick = () => send("evaluate", { record_id: item.id });
      }
    }
  }
  draw(first);
}
