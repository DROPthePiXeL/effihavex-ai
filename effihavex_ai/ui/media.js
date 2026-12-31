// Local, independent subscriptions. Keep drafts while changing language or view.
const roles = ["water", "gas", "sewage", "other"];
let draftKey, draft;

function el(tag, cls, ...children) {
  const n = document.createElement(tag);
  n.className = cls;
  n.append(...children.filter(c => c != null));
  return n;
}
const box = (cls, ...children) => el("div", cls, ...children);
const hint = text => el("p", "md-hint", text);
const title = text => el("h3", "md-title", text);
function action(text, onclick) {
  const button = el("button", "btn-secondary", text);
  button.type = "button";
  button.onclick = onclick;
  return button;
}

export function renderMedia({ data, prefs, lang, go, save }) {
  const setup = document.getElementById("media-setup");
  const analysis = document.getElementById("media-analysis");
  if (!setup || !analysis) return;
  const t = (pl, en) => lang === "pl" ? pl : en;
  const locale = lang === "pl" ? "pl-PL" : "en-GB";
  const names = { water: t("Woda", "Water"), gas: t("Gaz", "Gas"),
    sewage: t("Ścieki", "Sewage"), other: t("Inne medium", "Other utility") };
  const choices = data.media_candidates || [];
  const readings = data.media?.utilities || {};
  const key = JSON.stringify([data.mode, prefs.media]);
  if (key !== draftKey) {
    draftKey = key;
    draft = Object.fromEntries(roles.map(role => [role, { enabled: !!prefs.media?.[role], ...prefs.media?.[role] }]));
  }
  const form = el("form", "card md-card");
  const feedback = box("md-feedback");
  feedback.setAttribute("role", "status");
  const settings = box("md-layout");
  const fields = {};
  form.append(box("md-head", title(t("Media w domu", "Household utilities")),
    action(t("Zobacz zużycie", "View consumption"), () => go("media"))),
    hint(t("Włącz wybrane media i przypisz osobne liczniki narastające. Stawki są opcjonalne. Zapis dotyczy tylko tej aplikacji.",
      "Enable the utilities you track and assign cumulative meters. Prices are optional. Settings are saved only in this app.")), settings);
  setup.replaceChildren(form);

  function control(role, key, label, type, field) {
    const n = el(type === "select" ? "select" : "input", "md-control");
    n.id = "media-" + key + "-" + role;
    const item = draft[role];
    if (type !== "select") n.type = type;
    if (type === "checkbox") {
      n.checked = Boolean(item[field]);
      n.onchange = () => { item[field] = n.checked; sync(); };
    } else {
      n.value = item[field] ?? "";
      n.oninput = () => { item[field] = n.value; };
    }
    return [n, el("label", type === "checkbox" ? "md-toggle" : "md-field",
      ...(type === "checkbox" ? [n, label] : [label, n]))];
  }

  function sync() {
    for (const role of roles) {
      const item = draft[role], field = fields[role];
      field.body.hidden = field.body.disabled = !item.enabled;
      if (field.derived) field.derived.disabled = !draft.water.enabled && !field.derived.checked;
      const derived = role === "sewage" && !!item.derived;
      field.meter.disabled = derived;
      field.meter.required = !derived;
      const choice = choices.find(c => c.entity_id === item.entity_id && c.roles.includes(role));
      const unit = derived ? "m³" : choice?.unit;
      field.note.textContent = derived
        ? t("Szacunek 1:1 z wody. Użyj tylko wtedy, gdy tak naliczana jest opłata za ścieki.",
          "Estimated from water volume at a 1:1 ratio. Use only if this matches your sewage billing.")
        : choice ? [choice.entity_id, choice.source_unit, choice.unit !== choice.source_unit ? "→ " + choice.unit : ""].join(" ")
          : t("Wybierz licznik z historią sum w HA. Nie używaj chwilowego przepływu.",
            "Select a meter with cumulative HA statistics. Instantaneous flow rates are unsupported.");
      field.rateLabel.textContent = unit
        ? t("Cena za ", "Price per ") + unit : t("Cena jednostkowa", "Unit price");
    }
  }

  for (const role of roles) {
    const item = draft[role];
    const [toggle, toggleLabel] = control(role, "enable", names[role], "checkbox", "enabled");
    const body = el("fieldset", "md-body");
    body.id = "media-fields-" + role;
    body.setAttribute("aria-label", names[role]);
    toggle.setAttribute("aria-controls", body.id);
    const panel = box("md-box", toggleLabel, body);
    settings.append(panel);
    let derived;
    if (role === "sewage") {
      const pair = control(role, "derived", t("Wylicz z wody", "Use water volume"), "checkbox", "derived");
      derived = pair[0];
      body.append(pair[1]);
    }
    if (role === "other") {
      const [name, field] = control(role, "name", t("Nazwa medium", "Utility name"), "text", "name");
      name.maxLength = 64;
      name.placeholder = t("np. ciepło sieciowe", "e.g. district heating");
      name.required = true;
      body.append(field);
    }
    const [meter, meterField] = control(role, "meter", t("Licznik", "Meter"), "select", "entity_id");
    meter.add(new Option(t("Wybierz źródło", "Choose source"), ""));
    for (const c of choices.filter(c => c.roles.includes(role) && !c.issue)) {
      meter.add(new Option([c.name, c.unit, c.entity_id].join(" · "), c.entity_id));
    }
    if (item.entity_id && !Array.from(meter.options).some(o => o.value === item.entity_id)) {
      const missing = new Option(t("Niedostępny", "Unavailable") + " · " + item.entity_id, item.entity_id);
      missing.disabled = true;
      meter.add(missing);
    }
    meter.value = item.entity_id || "";
    meter.onchange = () => { item.entity_id = meter.value; sync(); };
    const note = hint("");
    const rateLabel = el("span", "");
    const [rate, rateField] = control(role, "rate", rateLabel, "text", "rate");
    rate.inputMode = "decimal";
    rate.maxLength = 13;
    const [currency, currencyField] = control(role, "currency", t("Waluta", "Currency"), "text", "currency");
    currency.maxLength = 3;
    currency.placeholder = "ISO";
    body.append(meterField, note, box("md-pair", rateField, currencyField));
    fields[role] = { body, meter, note, rateLabel, derived };
  }
  sync();

  const submit = el("button", "btn-primary", t("Zapisz media", "Save utilities"));
  submit.id = "media-save";
  submit.type = "submit";
  const reset = action(t("Wyłącz wszystkie", "Disable all"), () => persist(null));
  reset.id = "media-reset";
  form.append(box("md-head", submit, reset), feedback);
  async function persist(value) {
    form.inert = true;
    if (value === null) draftKey = null;
    let ok = false;
    try { ok = await save(value); }
    finally {
      form.inert = false;
      const target = setup.querySelector(".md-feedback");
      if (target) target.textContent = ok
        ? t("Zapisano ustawienia mediów.", "Utility settings saved.")
        : t("Nie udało się zapisać ustawień. Sprawdź liczniki i odśwież dane.",
          "Could not save settings. Check the meters and refresh.");
    }
  }
  form.onsubmit = event => {
    event.preventDefault();
    const config = {}, used = new Set();
    for (const role of roles) {
      const row = draft[role];
      if (!row.enabled) continue;
      const derived = role === "sewage" && !!row.derived;
      const candidate = choices.find(c => c.entity_id === row.entity_id && c.roles.includes(role) && !c.issue);
      if (derived ? !draft.water.enabled : !candidate || used.has(row.entity_id)) {
        feedback.textContent = t("Wybierz różne, dostępne liczniki. Wyliczenie ścieków wymaga włączonej wody.",
          "Choose distinct, available meters. Water must be enabled to estimate sewage.");
        return;
      }
      const rate = String(row.rate ?? "").trim().replace(",", ".");
      const currency = (row.currency || "").trim().toUpperCase();
      if ((rate || currency) && (!/^[0-9]{1,6}(\.[0-9]{1,6})?$/.test(rate) || !/^[A-Z]{3}$/.test(currency))) {
        feedback.textContent = t("Wpisz stawkę i trzyliterowy kod waluty lub pozostaw oba pola puste.",
          "Enter a rate and a three-letter currency code, or leave both empty.");
        return;
      }
      config[role] = {entity_id: derived ? null : row.entity_id, unit: derived ? "m³" : candidate.unit,
        derived, name: (row.name || "").trim(), rate: rate || null, currency: currency || null};
      if (!derived) used.add(row.entity_id);
    }
    persist(used.size ? config : null);
  };

  const edit = action(t("Przypisz liczniki", "Assign meters"), () => {
    go("home");
    setup.scrollIntoView({block: "start"});
    setup.querySelector("input")?.focus({preventScroll: true});
  });
  analysis.replaceChildren(box("md-head", title(t("Zużycie i koszty", "Consumption and costs")), edit));
  if (!Object.keys(readings).length || data.media?.stale) {
    analysis.append(hint(prefs.media && Object.keys(prefs.media).length
      ? t("Odśwież dane, aby sprawdzić zapisane liczniki.", "Refresh to check your saved meters.")
      : t("Włącz wybrane media w sekcji Mój dom.", "Enable utilities in My home.")));
    return;
  }
  const fmt = new Intl.NumberFormat(locale, {maximumFractionDigits: 4});
  const money = new Intl.NumberFormat(locale, {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const states = { fresh: t("Aktualne", "Fresh"), stale: t("Nieaktualne", "Stale"),
    invalid: t("Sprawdź jednostkę i rolę", "Verify unit and role"), unavailable: t("Brak danych", "Unavailable") };
  const periods = { today: t("Dziś", "Today"), yesterday: t("Wczoraj", "Yesterday"),
    week: t("7 pełnych dni", "7 full days"), month: t("Od początku miesiąca", "Month to date") };
  const layout = box("md-layout");
  analysis.append(hint(t("Pełne godziny według czasu domu. Koszt obejmuje tylko zużycie po wpisanej stawce.",
    "Closed hours in the home’s time zone. Costs cover only consumption at the configured rate.")), layout);
  for (const role of roles) {
    const item = readings[role];
    if (!item) continue;
    const card = box("card md-card", box("md-head", title(item.name || names[role]), el("span",
      item.state === "fresh" ? "md-ok" : "md-warning", states[item.state])));
    layout.append(card);
    const amount = v => Number.isFinite(v) ? fmt.format(v) + " " + item.unit : "—";
    const basis = item.provenance === "estimated"
      ? t("Szacunek 1:1 z wody", "Water-based estimate (1:1)") : t("Pomiar", "Measured");
    card.append(hint([basis, item.entity_id, item.last_measurement ? new Date(item.last_measurement)
      .toLocaleString(locale, {timeZone: data.time_zone, dateStyle: "short", timeStyle: "short"}) : null]
      .filter(Boolean).join(" · ")));
    if (item.issue) {
      card.append(hint(item.issue === "unaligned"
        ? t("Godziny odczytu nie pokrywają się z dobą lokalną.", "Readings do not align with local midnight.")
        : t("Sprawdź dostępność i zgodność licznika w HA.", "Check availability and meter compatibility in HA.")));
      continue;
    }
    for (const [id, text] of Object.entries(periods)) {
      const row = item.periods[id];
      const cost = Number.isFinite(row.cost) ? money.format(row.cost) + " " + item.currency : "";
      card.append(box("md-amount", box("", text, hint(row.valid_hours + "/" + row.hours + " h")),
        box("", el("strong", "", amount(row.value)), hint(cost))));
    }
    if (item.periods.month.value == null) card.append(hint(t("Niepełny okres. Braków nie zastępujemy zerem.",
      "Incomplete period. Missing readings are not counted as zero.")));
    const days = item.daily.slice(-14);
    const max = Math.max(0.000001, ...days.map(d => d.value ?? 0));
    const chart = box("md-bars"), readout = hint("");
    readout.setAttribute("aria-live", "polite");
    days.forEach((day, i) => {
      const text = day.date + " · " + amount(day.value) + " · " + day.valid_hours + "/" + day.hours + " h";
      const btn = action("", () => {
        [...chart.children].forEach(b => b.setAttribute("aria-pressed", String(b === btn)));
        readout.textContent = text;
      });
      btn.className = day.value == null ? "md-bar md-gap" : "md-bar";
      btn.title = text;
      btn.setAttribute("aria-label", text);
      btn.style.setProperty("--md-bar", ((day.value || 0) * 100 / max) + "%");
      chart.append(btn);
      if (i === days.length - 1) {
        btn.setAttribute("aria-pressed", "true");
        readout.textContent = text;
      }
    });
    card.append(el("strong", "md-small", t("Ostatnie 14 dni", "Last 14 days")), chart, readout);
    const profile = item.profile.filter(p => p.value != null).sort((a, b) => b.value - a.value);
    if (profile.length === 24 && profile[0].value > profile[23].value) {
      const p = profile[0];
      card.append(hint(t("Najwyższa mediana godzinowa", "Highest hourly median") + " · " +
        String(p.hour).padStart(2, "0") + ":00 · " + amount(p.value) + " · " + p.count + t(" próbek", " samples")));
    }
  }
}
