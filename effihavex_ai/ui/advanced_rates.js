// A local simulation, kept separate from the tariff used by the bill estimator.
let session;
const node = (tag, cls, ...children) => {
  const el = document.createElement(tag);
  el.className = cls;
  el.append(...children.filter(c => c != null));
  return el;
};
const text = s => node("p", "ar-note", s);
const row = (...items) => node("div", "ar-row", ...items);
const pane = (...items) => node("div", "ar-stack", ...items);
const label = (name, control) => node("label", "ar-label", name, control);
const zone = i => ({ name: String(i + 1), rate: "", weekdays: "", weekends: "" });
const number = value => String(value ?? "").trim().replace(",", ".");
const source = () => ({ type: "ha", entity_id: "", unit: "kWh", text: "" });

function button(key, title, action) {
  const btn = node("button", "btn-secondary", title);
  btn.type = "button";
  btn.id = "advanced-" + key;
  btn.onclick = action;
  return btn;
}

function draft(profile, data, usesExport) {
  return {
    plan: profile?.plan || "G13",
    currency: profile?.currency || data.tariff_comparison?.currency || data.currency_hint || "",
    fixed_charge: profile?.fixed_charge ?? "",
    G13: profile?.plan === "G13" ? profile.zones : [0, 1, 2].map(zone),
    custom: profile?.plan === "custom" ? profile.zones : [0, 1].map(zone),
    special_dates: (profile?.special_dates || []).join(", "),
    import_addon: profile?.import_addon ?? "",
    import_prices: { ...source(), ...profile?.import_prices },
    export_mode: profile?.export_mode || (usesExport ? "fixed" : "none"),
    export_rate: profile?.export_rate ?? "",
    export_prices: { ...source(), ...profile?.export_prices },
    useDeposit: !!profile?.deposit,
    opening_credit: profile?.deposit?.opening_credit ?? "",
    coefficient: profile?.deposit?.coefficient ?? "",
  };
}

export function renderAdvancedRates(context) {
  const { lang, save } = context;
  const data = context.data || {};
  const prefs = context.prefs || {};
  const host = document.getElementById("advanced-rates");
  if (!host) return;
  const t = (pl, en) => lang === "pl" ? pl : en;
  const cmp = data.tariff_comparison || {};
  const saved = prefs.advanced_rates;
  const usesExport = !!(prefs.meters || data.primary_sources)?.export;
  const key = JSON.stringify([data.mode || prefs.mode, saved, usesExport]);
  if (key !== session?.key) {
    session = { key, open: false, values: draft(saved ? JSON.parse(JSON.stringify(saved)) : null, data, usesExport) };
  }
  const s = session;
  const v = s.values;
  const plans = { G13: "G13", custom: t("Własne strefy", "Custom zones"), dynamic: t("Ceny godzinowe", "Hourly pricing") };
  const num = n => Number.isFinite(n) ? n.toLocaleString(lang === "pl" ? "pl-PL" : "en-GB",
    { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—";
  const issues = {
    entity_unavailable: t("Cena strefy jest niedostępna. Sprawdź walutę, jednostkę i aktualność encji.",
      "Zone price unavailable. Check the entity's currency, unit and freshness."),
    price_unit: t("Sprawdź walutę, jednostkę ceny energii i dostępność średniej godzinowej w HA.",
      "Check the currency, energy price unit and hourly mean support in HA."),
    price_unavailable: t("Brak historii czujnika ceny w HA.", "No HA price sensor history available."),
    price_gap: t("Ceny nie obejmują wszystkich godzin. Uzupełnij brakujące dane.", "Hourly prices are incomplete. Fill the missing readings."),
    stale: t("Dane są nieaktualne. Odśwież pomiary.", "Stale data. Refresh readings."),
    missing_export_rate: t("Wybierz sposób wyceny eksportu.", "Choose an export pricing method."),
    missing_export_meter: t("Wybierz licznik eksportu albo wyłącz wycenę eksportu.", "Choose an export meter or turn off export pricing."),
    unresolved_export: t("Sprawdź przypisanie eksportu.", "Check the export meter selection."),
    incomplete_data: t("Brakuje pełnych odczytów za miesiąc.", "The month's readings are incomplete."),
  };

  function report(panel, result) {
    const money = n => Number.isFinite(n) ? num(n) + " " + result.currency : "—";
    const problem = data.availability?.state === "stale" ? "stale" : result.issue;
    const box = pane(node("strong", "", [plans[result.plan], cmp.month, data.time_zone].filter(Boolean).join(" · ")));
    if (problem) box.append(node("p", "ar-warn",
      [result.unavailable_zone, issues[problem] || issues.incomplete_data].filter(Boolean).join(" · ")));
    if (result.has_current_prices) box.append(text(t(
      "Dla każdej strefy powiązanej z HA zastosowano jedną bieżącą cenę do całego miesiąca. To symulacja bez historii tych cen.",
      "Each HA-linked zone uses a single current price for the whole month. This simulation excludes price history for those zones.")));
    for (const [channel, c] of Object.entries(result.coverage || {})) {
      box.append(text([channel === "import_prices" ? t("Ceny zakupu", "Import prices") : "RCE",
        c.type.toUpperCase(), c.hours + "/" + cmp.expected_hours + " h",
        c.first_missing && t("Pierwsza luka ", "First gap ") + c.first_missing].filter(Boolean).join(" · ")));
    }
    if (!problem && Number.isFinite(result.total)) {
      const metrics = node("div", "ar-metrics");
      const metric = (name, value) => {
        if (Number.isFinite(value)) metrics.append(pane(text(name), node("strong", "", money(value))));
      };
      metric(t("Koszt symulowany", "Simulated total"), result.total);
      metric(t("Zakup energii", "Energy purchased"), result.import_cost);
      if (result.plan === "dynamic") metric(t("Dopłata zmienna", "Variable surcharge"), result.addon_cost);
      metric(t("Opłata stała", "Fixed fee"), result.fixed);
      metric(t("Wartość eksportu", "Export value"), result.export_value);
      metric(t("Wpływ do depozytu", "Deposit earned"), result.credited_to_deposit);
      metric(t("Odliczono od kosztu", "Credit applied"), result.credit);
      metric(t("Saldo końcowe", "Closing credit"), result.closing_credit);
      box.append(metrics);
      if (result.zones?.length) box.append(text(result.zones.map(z => z.name + " · " + num(z.kwh) + " kWh · " +
        money(z.cost)).join("   /   ")));
      const diff = result.difference_vs_active;
      if (Number.isFinite(diff)) box.append(text(
        t("Różnica względem aktywnej taryfy wycenionej według bieżących stawek", "Difference from the active tariff at current prices")
        + " · " + (diff > 0 ? "+" : "") + money(diff)));
      if (result.closing_credit != null) box.append(text(t(
        "Saldo końcowe nie obniża tego kosztu po raz drugi. Saldo początkowe pochodzi z ustawień scenariusza.",
        "Closing credit is carried separately. Opening credit comes from the scenario settings.")));
    }
    panel.append(box);
  }

  const panel = node("section", "card ar-stack", node("h3", "", t("Symulator taryf i eksportu", "Tariff and export simulator")),
    text(t("Poprzedni miesiąc · G13, własny kalendarz, ceny dynamiczne, RCE i depozyt. Symulacja nie zmienia aktywnej taryfy.",
      "Previous month · G13, custom calendar, dynamic prices, RCE and deposit. Your active tariff stays unchanged.")));
  if (saved && cmp.scenario) report(panel, cmp.scenario);
  const details = node("details", "ar-details", node("summary", "",
    saved ? t("Edytuj scenariusz", "Edit scenario") : t("Utwórz scenariusz", "Create scenario")));
  details.open = s.open;
  details.ontoggle = () => { if (details.isConnected) s.open = details.open; };
  const form = node("form", "ar-stack");
  const feedback = node("div", "ar-warn");
  feedback.setAttribute("role", "alert");
  function redraw(focus) {
    s.open = true;
    renderAdvancedRates(context);
    document.getElementById("advanced-" + focus)?.focus();
  }
  function input(id, title, obj, prop, kind = "decimal") {
    const el = node(kind === "csv" ? "textarea" : "input", "");
    el.id = "advanced-" + id;
    el.value = obj[prop];
    el.required = kind !== "optional";
    el.maxLength = kind === "csv" ? 52000 : kind === "decimal" ? 19 : 256;
    el.autocomplete = "off";
    if (kind === "decimal") {
      el.inputMode = "decimal";
      el.pattern = "[0-9]{1,9}([.,][0-9]{1,9})?";
    }
    el.oninput = () => { obj[prop] = el.value; };
    return label(title, el);
  }
  function pick(id, title, obj, prop, options) {
    const el = node("select", "");
    el.id = "advanced-" + id;
    for (const [k, name] of Object.entries(options)) el.add(new Option(name, k));
    el.value = obj[prop];
    el.onchange = () => { obj[prop] = el.value; redraw(id); };
    return label(title, el);
  }
  function priceSource(key, title) {
    const stream = v[key];
    const block = pane(pick(key + "-type", title, stream, "type",
      { ha: t("Historia HA · średnia godzinowa", "HA history · hourly mean"), csv: t("Wklej CSV", "Paste CSV") }));
    if (stream.type === "ha") {
      const field = input(key + "-entity", t("Identyfikator czujnika ceny", "Price sensor ID"), stream, "entity_id", "text");
      const picker = node("datalist", "");
      picker.id = "advanced-" + key + "-options";
      for (const price of data.price_entities || []) {
        if (price.kind === "rate" && price.entity_id.startsWith("sensor.")) {
          picker.append(new Option([price.name, price.unit].filter(Boolean).join(" · "), price.entity_id));
        }
      }
      field.lastChild.setAttribute("list", picker.id);
      field.lastChild.placeholder = "sensor.…";
      field.lastChild.pattern = "sensor\\.[a-z0-9_]{1,240}";
      block.append(field, picker, text(t("Wymagana pełna seria średnich godzinowych w walucie za kWh lub MWh. Bieżąca cena nie uzupełnia luk.",
        "Requires a complete history of hourly means in currency per kWh or MWh. No gap filling from the current quote.")));
    } else {
      block.append(pick(key + "-unit", t("Cena za", "Price per"), stream, "unit", { kWh: "kWh", MWh: "MWh" }),
        input(key + "-csv", t("Początek godziny i cena", "Hour start and price"), stream, "text", "csv"),
        text(t("Jeden wiersz na godzinę. Format ISO 8601 ze strefą i ceną po średniku. Uwzględnij zmianę czasu. Wymień serię po zmianie miesiąca.",
          "One line per hour. ISO 8601 with offset, semicolon and price. Include DST changes. Replace the series for each new month.")),
        node("code", "", (cmp.month || "YYYY-MM") + "-01T00:00:00Z;…"));
    }
    form.append(block);
  }

  const currency = input("currency", t("Waluta", "Currency"), v, "currency", "text");
  currency.lastChild.pattern = "[A-Za-z]{3}";
  currency.lastChild.maxLength = 3;
  const validQuote = p => p && p.kind === "rate" && p.currency === v.currency.toUpperCase() &&
    p.state === "fresh" && (!p.unit || p.unit === p.currency + "/kWh") &&
    Number.isFinite(p.value) && p.value >= 0 && p.value <= 100 && !data.availability?.reason;
  function zonePrice(z, id) {
    const linked = typeof z.rate === "object";
    const mode = node("select", "");
    mode.id = "advanced-" + id + "-source";
    mode.add(new Option(t("Ręcznie", "Manual"), "manual"));
    mode.add(new Option(t("Bieżąca cena z HA", "Current HA quote"), "entity"));
    mode.value = linked ? "entity" : "manual";
    mode.onchange = () => {
      z.rate = mode.value === "entity" ? { entity_id: "" } : "";
      redraw(id + "-rate");
    };
    const group = [label(t("Źródło ceny", "Price source"), mode)];
    if (!linked) return [...group, input(id + "-rate", t("Cena za kWh", "Price per kWh"), z, "rate")];
    const picker = node("select", "");
    picker.id = "advanced-" + id + "-rate";
    picker.required = true;
    const detail = node("span", "ar-note");
    detail.id = picker.id + "-detail";
    picker.setAttribute("aria-describedby", detail.id);
    const update = () => {
      picker.replaceChildren(new Option(t("Wybierz cenę", "Choose price"), ""));
      for (const p of data.price_entities || []) {
        if (p.kind !== "rate" || p.currency !== v.currency.toUpperCase()) continue;
        const opt = new Option([p.name || p.entity_id, p.unit].filter(Boolean).join(" · "), p.entity_id);
        opt.disabled = !validQuote(p);
        picker.add(opt);
      }
      const eid = z.rate.entity_id;
      if (eid && !Array.from(picker.options).some(opt => opt.value === eid)) {
        const opt = new Option(eid, eid);
        opt.disabled = true;
        picker.add(opt);
      }
      picker.value = eid;
      const p = (data.price_entities || []).find(item => item.entity_id === eid);
      const amount = validQuote(p) && p.value.toLocaleString(lang === "pl" ? "pl-PL" : "en-GB", { maximumFractionDigits: 9 });
      detail.textContent = eid ? eid + " · " + (amount ? amount + " " + p.currency + "/kWh" : issues.entity_unavailable)
        : t("Jedna bieżąca cena na całą strefę.", "One current price across this zone.");
    };
    picker.onchange = () => { z.rate.entity_id = picker.value; update(); };
    currency.lastChild.addEventListener("input", update);
    update();
    return [...group, node("div", "ar-label", label(t("Encja ceny", "Price entity"), picker), detail)];
  }
  form.append(row(pick("plan", t("Sposób wyceny", "Pricing model"), v, "plan", plans), currency,
    input("fixed", t("Opłata miesięczna", "Monthly fee"), v, "fixed_charge")));
  if (v.plan === "dynamic") {
    priceSource("import_prices", t("Ceny zakupu", "Import prices"));
    form.append(input("addon", t("Dopłata do zakupu za kWh", "Import surcharge per kWh"), v, "import_addon"));
  } else {
    const zones = v[v.plan];
    form.append(text(t("Wpisz własne godziny i ceny dla analizowanego miesiąca. Zakres 8-12 obejmuje godziny od 08:00 do 12:00 bez godziny 12. Oddziel zakresy przecinkiem, rozdziel je o północy. Pokryj 0-24 bez nakładania. Puste pole pomija strefę tego dnia.",
      "Use your schedule and prices for the month. A range of 8-12 starts at 08:00 and ends before 12:00. Separate ranges with commas and split at midnight. Cover 0-24 without overlaps. Leave unused ranges blank.")));
    for (const [i, z] of zones.entries()) {
      const id = "zone-" + i;
      const name = input(id + "-name", t("Nazwa strefy", "Zone name"), z, "name", "text");
      name.lastChild.maxLength = 48;
      const block = node("fieldset", "ar-zone", node("legend", "", t("Strefa ", "Zone ") + (i + 1)),
        row(name, ...zonePrice(z, id),
          input(id + "-weekdays", t("Pon.–pt.", "Mon–Fri"), z, "weekdays", "optional"),
          input(id + "-weekends", t("Sob.–niedz.", "Sat–Sun"), z, "weekends", "optional")));
      if (v.plan === "custom" && zones.length > 1) block.append(button(id + "-drop", t("Usuń strefę", "Remove zone"),
        () => { zones.splice(i, 1); redraw("plan"); }));
      form.append(block);
    }
    const calendarActions = row(button("copy", t("Skopiuj godziny robocze na weekend", "Copy weekdays to weekend"), () => {
      for (const z of zones) z.weekends = z.weekdays;
      redraw("zone-0-weekends");
    }));
    if (v.plan === "custom" && zones.length < 8) calendarActions.append(button("new-zone", t("Dodaj strefę", "Add zone"),
      () => { zones.push(zone(zones.length)); redraw("zone-" + (zones.length - 1) + "-name"); }));
    form.append(calendarActions, input("dates", t("Dodatkowe dni z cenami weekendowymi · RRRR-MM-DD po przecinku",
      "Extra weekend-rate dates · comma-separated YYYY-MM-DD"), v, "special_dates", "optional"));
  }
  form.append(pick("export-mode", t("Eksport energii", "Energy export"), v, "export_mode", {
    none: t("Bez licznika eksportu", "No export meter"),
    fixed: t("Stała cena", "Fixed price"), rce: t("RCE · cena godzinowa", "RCE · hourly market price"),
  }));
  if (v.export_mode === "fixed") form.append(input("export-rate", t("Cena eksportu za kWh", "Export rate per kWh"), v, "export_rate"));
  if (v.export_mode === "rce") priceSource("export_prices", t("Źródło RCE", "RCE source"));
  if (v.export_mode !== "none") {
    const check = node("input", "");
    check.id = "advanced-deposit";
    check.type = "checkbox";
    check.checked = v.useDeposit;
    check.onchange = () => { v.useDeposit = check.checked; redraw("deposit"); };
    form.append(node("label", "ar-check", check, t("Net-billing · symuluj depozyt", "Net billing · simulate a deposit")));
    if (v.useDeposit) {
      form.append(row(input("opening", t("Saldo początkowe", "Opening credit"), v, "opening_credit"),
        input("coefficient", t("Mnożnik wartości eksportu", "Export credit multiplier"), v, "coefficient")),
        text(t("W symulacji saldo zwiększa się o dodatnie wartości eksportu pomnożone przez podany współczynnik. Depozyt pokrywa najwyżej koszt zakupu energii, bez dopłaty i opłaty stałej. Saldo nie wygasa ani nie przenosi się automatycznie.",
          "This monthly pool adds positive export values multiplied by your coefficient. Credit covers only energy purchases, excluding surcharges and fixed fees. No expiry or automatic rollover.")));
    } else form.append(text(t("Pełna wartość eksportu obniża koszt. Ujemna cena eksportu zwiększa koszt.",
      "Export value is deducted in full. Negative export prices increase costs.")));
  }
  form.append(text(t("Symulacja uwzględnia tylko podane składniki. Sprawdź umowę, podatki i zasady rozliczenia u sprzedawcy.",
    "Only entered components are simulated. Check your contract, taxes and settlement terms with the supplier.")));

  async function persist(value) {
    if (host.inert) return;
    host.inert = true;
    try {
      if (await save(value)) {
        host.querySelector("details").open = false;
        host.scrollIntoView({ block: "nearest" });
      } else {
        const warning = host.querySelector(".ar-feedback");
        warning.textContent = t("Sprawdź nazwy, zakresy, kwoty i format danych godzinowych.", "Check names, ranges, amounts and hourly data format.");
      }
    } finally { host.inert = false; }
  }
  const submit = node("button", "btn-primary", t("Zapisz i oblicz", "Save and calculate"));
  submit.id = "advanced-save";
  submit.type = "submit";
  const actions = row(submit);
  if (saved) actions.append(button("clear", t("Usuń scenariusz", "Remove scenario"), () => {
    actions.replaceChildren(text(t("Usunąć zapisany scenariusz i jego dane?", "Remove this scenario and its data?")),
      button("clear-confirm", t("Usuń", "Remove"), () => persist(null)),
      button("cancel", t("Anuluj", "Cancel"), () => redraw("clear")));
  }));
  feedback.classList.add("ar-feedback");
  form.append(actions, feedback);
  form.onsubmit = event => {
    event.preventDefault();
    const data = { plan: v.plan, currency: v.currency.toUpperCase(), fixed_charge: number(v.fixed_charge), export_mode: v.export_mode };
    const series = spec => spec.type === "ha" ? { type: "ha", entity_id: spec.entity_id.trim() }
      : { type: "csv", text: spec.text.trim(), unit: spec.unit };
    if (v.plan === "dynamic") {
      data.import_addon = number(v.import_addon);
      data.import_prices = series(v.import_prices);
    } else {
      data.zones = v[v.plan].map(z => ({ ...z, name: z.name.trim(),
        rate: typeof z.rate === "object" ? z.rate : number(z.rate) }));
      for (const z of data.zones) {
        if (typeof z.rate === "object" && !validQuote((context.data?.price_entities || [])
          .find(p => p.entity_id === z.rate.entity_id))) {
          feedback.textContent = z.name + " · " + issues.entity_unavailable;
          return;
        }
      }
      data.special_dates = v.special_dates.split(",").map(d => d.trim()).filter(Boolean);
      for (const field of ["weekdays", "weekends"]) {
        const hours = Array(24).fill(0);
        for (const z of data.zones) {
          if (!z[field].trim()) continue;
          for (const part of z[field].split(",")) {
            const m = /^(\d{1,2})\s*[-–]\s*(\d{1,2})$/.exec(part.trim());
            if (!m || +m[1] >= +m[2] || +m[2] > 24) {
              feedback.textContent = t("Sprawdź przedziały w strefie ", "Check ranges for zone ") + z.name;
              return;
            }
            for (let h = +m[1]; h < +m[2]; h++) hours[h]++;
          }
        }
        const invalid = hours.findIndex(n => n !== 1);
        if (invalid >= 0) {
          feedback.textContent = (field === "weekdays" ? t("Pon.–pt.", "Mon–Fri") : t("Weekend", "Weekend")) +
            " · " + invalid + ":00 · " + (hours[invalid] ? t("nakładanie stref", "overlap") : t("brak strefy", "gap"));
          return;
        }
      }
    }
    if (v.export_mode === "fixed") data.export_rate = number(v.export_rate);
    if (v.export_mode === "rce") data.export_prices = series(v.export_prices);
    if (v.export_mode !== "none" && v.useDeposit) {
      data.deposit = { opening_credit: number(v.opening_credit), coefficient: number(v.coefficient) };
    }
    persist(data);
  };
  details.append(form);
  panel.append(details);
  host.replaceChildren(panel);
}
