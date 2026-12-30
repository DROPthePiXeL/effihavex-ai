// A local price comparison. No changes to the forecast, preferences or devices.
const HOUR = 3600000;

function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (className) el.className = className;
  return el;
}

function completeDay(forecast, zone) {
  const rows = forecast?.hourly;
  if (!Array.isArray(rows) || rows.length < 23 || rows.length > 25 || !zone) return null;
  // Real UTC adjacency preserves both autumn starts and skips the spring gap.
  const stamps = rows.map(row => Date.parse(row?.start));
  if (!rows.every((row, i) => Number.isFinite(row?.import_rate) && row.import_rate >= 0 &&
      Number.isFinite(stamps[i]) && stamps[i] === stamps[0] + i * HOUR)) return null;
  stamps.push(stamps.at(-1) + HOUR);
  try {
    const date = new Intl.DateTimeFormat("sv-SE", { timeZone: zone });
    const opts = { timeZone: zone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
    const clock = new Intl.DateTimeFormat("en-GB", opts);
    const local = stamps.map(ms => clock.format(ms));
    if (local[0] !== "00:00" || local.at(-1) !== "00:00" ||
        !rows.every((_, i) => date.format(stamps[i]) === forecast.target_date) ||
        date.format(stamps.at(-1)) === forecast.target_date) return null;
    const withOffset = new Intl.DateTimeFormat("en-GB", { ...opts, timeZoneName: "shortOffset" });
    return local.map((label, i) => {
      if (i === rows.length) return "24:00";
      return local.indexOf(label) !== local.lastIndexOf(label) && i > 0
        ? withOffset.format(stamps[i]) : label;
    });
  } catch {
    return null;
  }
}

export function renderPlanner({ data, lang, go }) {
  const root = document.getElementById("shift-planner");
  const tr = (pl, en) => lang === "pl" ? pl : en;
  const form = node("form", "", "card pilot-form");
  form.id = "shift-plan";
  root.replaceChildren(form);
  form.append(node("h3", tr("Ile kosztowałby cykl jutro?", "What would a cycle cost tomorrow?")));
  const note = (pl, en) => form.append(node("p", tr(pl, en), "muted"));
  if (data.availability?.state === "stale") {
    return note("Dane są nieaktualne. Odśwież odczyty.", "The readings are stale. Refresh them first.");
  }
  if (data.availability?.state !== "fresh" || data.selection_issues?.import) {
    note("Sprawdź licznik poboru z sieci.", "Check the grid import meter.");
    const button = node("button", tr("Przejdź do źródeł", "Open sources"), "btn-secondary");
    button.type = "button";
    button.onclick = () => go("sources");
    form.append(button);
    return;
  }
  const bill = data.monthly_bill;
  if (bill?.confirmed !== true || !/^[A-Z]{3}$/.test(bill.currency)) {
    return note("Potwierdź stawki i walutę w formularzu poniżej.", "Confirm the rates and currency below.");
  }
  const forecast = data.tomorrow_forecast;
  const labels = completeDay(forecast, data.time_zone);
  if (!labels) {
    return note("Brakuje pełnej prognozy ze stawkami na jutro. Sprawdź historię licznika.",
                "Tomorrow’s hourly forecast or prices are incomplete. Check the meter history.");
  }

  const rows = forecast.hourly;
  const flat = rows.every(row => row.import_rate === rows[0].import_rate);
  const money = new Intl.NumberFormat(lang === "pl" ? "pl-PL" : "en-GB", {
    style: "currency", currency: bill.currency, currencyDisplay: "code",
  });
  note("Symulacja zakłada równomierny pobór z sieci przez cały cykl. Porównuje tylko koszt zmienny. Nie uruchamia urządzeń ani nie potwierdza oszczędności.",
       "Simulation only. Energy is drawn evenly from the grid over the cycle. This compares variable costs only, without starting devices or verifying savings.");
  if (flat) note("Cena przez całą dobę jest stała. Godzina startu nie zmieni kosztu.",
                 "The price is constant all day. Start time makes no difference.");
  const fields = node("div", "", "pilot-fields");
  const field = (tag, id, label) => {
    const wrapper = node("label", label);
    const input = node(tag);
    input.id = id;
    input.required = true;
    wrapper.append(input);
    fields.append(wrapper);
    return input;
  };
  const energy = field("input", "shift-energy", tr("Energia cyklu (kWh)", "Cycle energy (kWh)"));
  energy.inputMode = "decimal";
  const duration = field("select", "shift-duration", tr("Czas pracy", "Duration"));
  rows.forEach((_, i) => duration.add(new Option(`${i + 1} h`, String(i + 1))));
  const start = field("select", "shift-start", tr("Start", "Start") + " · " + forecast.target_date);
  const actions = node("div", "", "pilot-actions");
  const submit = node("button", tr("Porównaj koszty", "Compare costs"), "btn-primary");
  submit.id = "shift-compare";
  submit.type = "submit";
  actions.append(submit);
  const result = node("div", "", "pilot-form");
  result.id = "shift-result";
  result.setAttribute("aria-live", "polite");
  form.append(fields, actions, result);

  const starts = () => {
    const old = start.value;
    start.replaceChildren();
    for (let i = 0; i + Number(duration.value) <= rows.length; i++) {
      start.add(new Option(labels[i], rows[i].start, false, old === rows[i].start));
    }
  };
  starts();
  duration.onchange = starts;
  form.oninput = () => result.replaceChildren();
  form.onsubmit = event => {
    event.preventDefault();
    const raw = energy.value.trim().replace(",", ".");
    const kwh = Number(raw);
    const hours = Number(duration.value);
    if (!/^(?:\d+\.?\d*|\.\d+)$/.test(raw) || !Number.isFinite(kwh) || kwh <= 0 ||
        !rows.every(row => Number.isFinite(row.import_rate * kwh))) {
      result.textContent = tr("Wpisz dodatnią ilość energii w kWh.", "Enter a positive amount in kWh.");
      return;
    }
    // Compare the amounts the reader sees, in the chosen currency's minor units.
    const scale = 10 ** money.resolvedOptions().maximumFractionDigits;
    const costs = Array.from(start.options, (_, i) => {
      const rate = rows.slice(i, i + hours).reduce((total, row) => total + row.import_rate, 0) / hours;
      return Math.round(rate * kwh * scale);
    });
    if (!costs.every(Number.isSafeInteger)) {
      result.textContent = tr("Wartość poza zakresem obliczeń.", "Value outside the calculation range.");
      return;
    }
    const chosen = start.selectedIndex;
    const best = costs.indexOf(Math.min(...costs));
    const windowCost = i => `${labels[i]} – ${labels[i + hours]} · ${money.format(costs[i] / scale)}`;
    result.replaceChildren(node("p", tr("Wybrany cykl", "Selected cycle") + " · " + windowCost(chosen)));
    if (flat) return;
    if (costs[chosen] === costs[best]) {
      result.append(node("strong", tr("Wybrany koszt jest najniższy.", "Your chosen cost is already the lowest.")));
    } else {
      result.append(node("strong", tr("Najniższy koszt", "Lowest cost") + " · " + windowCost(best)),
        node("p", tr("Różnica w symulacji", "Simulated difference") + " · " + money.format((costs[chosen] - costs[best]) / scale)));
    }
  };
}
