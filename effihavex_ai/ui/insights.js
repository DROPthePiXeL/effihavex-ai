// Read-only household diagnostics. Only display data from the selected snapshot.
function node(tag, cls, ...children) {
  const out = document.createElement(tag);
  out.className = cls;
  out.append(...children.filter(item => item != null));
  return out;
}
const box = (cls, ...children) => node("div", cls, ...children);
const note = text => node("p", "ix-note", text);
const label = text => node("span", "ix-tag", text);
const heading = text => node("h3", "ix-title", text);
const value = text => node("strong", "ix-value", text);
function action(text, fn, cls = "ix-link") {
  const btn = node("button", cls, text);
  btn.type = "button";
  btn.onclick = fn;
  return btn;
}

export function renderInsights({ data, lang, go }) {
  const root = document.getElementById("energy-insights");
  const preview = document.getElementById("insight-summary");
  if (!root || !preview) return;
  const pl = lang === "pl";
  const t = (a, b) => pl ? a : b;
  const loc = pl ? "pl-PL" : "en-GB";
  const link = (text, view) => action(text + " →", () => go(view));
  const detail = text => action(text + " →", () => go("insights"), "ix-teaser");
  const insights = data?.insights;
  const stale = data?.availability?.state === "stale";
  root.replaceChildren();
  preview.replaceChildren();
  if (!insights || stale) {
    const text = stale ? t("Odczyt jest nieaktualny. Odśwież dane.", "Readings are stale. Refresh the data.")
      : t("Do analizy potrzebne są odczyty licznika.", "Meter readings are needed for analysis.");
    preview.append(detail(text));
    root.append(box("card ix-card", note(text), link(t("Sprawdź źródła", "Check sources"), "sources")));
    return;
  }
  const { balance: b, comparison: c, shift } = insights;
  const nf = new Intl.NumberFormat(loc, { maximumFractionDigits: 3 });
  const fmt = number => Number.isFinite(number) ? nf.format(number) : "—";
  const kwh = number => Number.isFinite(number) ? fmt(number) + " kWh" : "—";
  const signed = number => (number > 0 ? "+" : "") + kwh(number);
  const clock = new Intl.DateTimeFormat(loc, {
    timeZone: data.time_zone, hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  const time = stamp => clock.format(new Date(stamp));
  const shortDate = new Intl.DateTimeFormat(loc, { timeZone: data.time_zone, day: "numeric", month: "short" });
  const at = stamp => shortDate.format(new Date(stamp)) + " · " + time(stamp);
  const flagged = c.focus && c.focus.signal !== "typical";
  const message = flagged
    ? t("Pobór z sieci", "Grid import") + " · " + at(c.focus.start) + " · " + signed(c.focus.delta_kwh) + t(" względem mediany", " vs median")
    : shift.status === "window"
      ? t("Jutro niższa stawka", "Lower rate tomorrow") + " · " + time(shift.start) + "–" + time(shift.end)
      : b.status === "imbalance"
        ? t("Sprawdź rozbieżności w bilansie energii", "Check your energy balance discrepancies")
        : t("Bilans, zmiany poboru i ceny na jutro", "Balance, import changes and tomorrow’s prices");
  preview.append(detail(message));

  const chart = box("card ix-card");
  chart.append(box("ix-row", heading(t("Pobór z sieci", "Grid import")),
    label(t("Ostatnie 24 godziny", "Last 24 hours"))));
  if (c.focus) {
    const ref = c.focus;
    chart.append(box("ix-row", value(signed(ref.delta_kwh)),
      label(at(ref.start) + " · " + t("względem mediany", "vs median"))));
    chart.append(note(ref.signal === "high"
      ? t("Nietypowo wysoki pobór. Sprawdź, co pracowało o tej godzinie i czy zmieniła się produkcja własna.",
        "Unusually high import. Check which devices ran at this hour and whether local generation changed.")
      : ref.signal === "low"
        ? t("Nietypowo niski pobór. Porównaj pracę urządzeń i dostępność pomiaru. Spadek importu nie dowodzi oszczędności.",
          "Unusually low import. Check device activity and meter availability. Lower import alone does not prove savings.")
        : t("W porównywalnych godzinach nie wykryto dużych odchyleń.",
          "No large deviations in the hours with sufficient history.")));
  } else {
    chart.append(note(t("Potrzebne są co najmniej trzy wcześniejsze pomiary z tej samej godziny i dnia tygodnia.",
      "At least three previous readings for the same weekday and hour are needed.")));
  }
  if (c.slots.some(([a]) => a != null)) {
    const max = Math.max(0.001, ...c.slots.flat().filter(Number.isFinite));
    const plot = box("ix-plot");
    const readout = box("ix-readout");
    readout.setAttribute("aria-live", "polite");
    const first = Date.parse(c.start);
    const stamp = i => first + i * 3600000;
    let active = c.focus ? (Date.parse(c.focus.start) - first) / 3600000 : 23;
    function choose(i) {
      active = i;
      [...plot.children].forEach((item, index) => {
        item.tabIndex = i === index ? 0 : -1;
        item.setAttribute("aria-pressed", String(i === index));
      });
      readout.textContent = plot.children[i].title;
    }
    c.slots.forEach(([actual, base], i) => {
      const title = at(stamp(i)) + " · " + t("pomiar ", "actual ") + kwh(actual) +
        " · " + t("mediana ", "median ") + kwh(base);
      const button = action("", () => choose(i), "ix-bar");
      button.title = title;
      button.setAttribute("aria-label", title);
      if (actual == null) button.classList.add("ix-gap");
      else button.style.setProperty("--ix-height", (100 * actual / max) + "%");
      if (base != null) {
        const tick = node("i", "ix-tick");
        tick.style.bottom = (100 * base / max) + "%";
        button.append(tick);
      }
      button.onkeydown = event => {
        if (!["ArrowRight", "ArrowLeft"].includes(event.key)) return;
        event.preventDefault();
        choose(Math.max(0, Math.min(23, active + (event.key === "ArrowRight" ? 1 : -1))));
        plot.children[active].focus();
      };
      plot.append(button);
    });
    choose(active);
    chart.append(box("ix-legend", node("span", "ix-actual", t("Pomiar", "Measured")),
      node("span", "ix-typical", t("Mediana", "Median")),
      t("Porównano ", "Compared ") + c.hours + "/24 h"), plot,
      box("ix-axis", ...[0, 6, 12, 18, 23].map(i => node("span", "", time(stamp(i))))), readout);
  }
  const method = node("details", "ix-method", node("summary", "", t("Jak wykrywamy odchylenia?", "How are deviations flagged?")),
    note(t("Porównujemy tę samą godzinę lokalną i dzień tygodnia w siedmiu poprzednich tygodniach. Próg to największa z wartości 0,25 kWh, 50% mediany i trzykrotności odpornej miary rozrzutu (1,4826 × MAD). Pokazujemy największe odchylenie ponad próg lub ostatnią porównywalną godzinę.",
      "We compare the same local hour and weekday in the previous seven weeks. The threshold is the largest of 0.25 kWh, 50% of the median and three times the robust spread (1.4826 × MAD). We show the largest flagged difference or the most recent comparable hour.")));
  if (c.focus) method.append(note(t("Liczba porównań ", "Reference hours ") + c.focus.samples +
    " · " + t("próg ", "threshold ") + kwh(c.focus.threshold_kwh)));
  chart.append(box("ix-row", method, link(t("Licznik i jakość danych", "Meter and data quality"), "sources")));

  const names = {
    import: t("Pobór z sieci", "Grid import"), export: t("Oddanie do sieci", "Grid export"),
    pv: t("Produkcja PV", "PV generation"), home: t("Odbiorniki domu", "Home demand"),
    battery_charge: t("Ładowanie", "Charge"), battery_discharge: t("Rozładowanie", "Discharge"),
  };
  const balance = box("card ix-card", box("ix-row", heading(t("Bilans AC", "AC balance")), label(b.date)));
  for (const [title, keys] of [[t("Dopływ", "Inflow"), ["import", "pv", "battery_discharge"]],
    [t("Odpływ", "Outflow"), ["home", "export", "battery_charge"]]]) {
    const group = box("ix-group", label(title));
    for (const key of keys.filter(k => b.required.includes(k))) {
      group.append(box("ix-row", names[key], node("b", "", kwh(b.totals[key]))));
    }
    balance.append(group);
  }
  const messages = {
    incomplete: t("Do pełnego bilansu potrzebne są pomiary", "Complete the balance with readings for") +
      " · " + b.missing.map(k => names[k]).join(", "),
    storage_incomplete: t("Wskaż oddzielne liczniki ładowania i rozładowania po stronie AC.",
      "Assign separate AC charge and discharge meters."),
    unconfirmed: t("Potwierdź, że liczniki obejmują całą instalację po stronie AC.",
      "Confirm that the meters cover all flows on the AC side."),
    unaligned: t("Godziny pomiaru nie pokrywają się z granicami doby.", "Meter hours do not align with local midnight."),
    gaps: t("Brak wspólnych odczytów. Sprawdź ciągłość historii.", "Some readings do not overlap. Check history coverage."),
    imbalance: t("Rozbieżność. Sprawdź kierunki przepływów i synchronizację liczników.", "Mismatch. Check meter directions and clock alignment."),
  };
  if (b.status !== "balanced") balance.append(note(messages[b.status]));
  if (b.first_issue) balance.append(label(t("Pierwsza rozbieżność lub luka", "First mismatch or gap") + " · " + time(b.first_issue)));
  balance.append(note(t("Wspólne godziny", "Matched hours") + " · " + b.paired_hours + "/" + b.hours));
  if (b.residual_kwh != null) {
    balance.append(box("ix-row", t("Dopływ − odpływ", "Inflow − outflow"), value(signed(b.residual_kwh))),
      note(t("Suma bezwzględnych różnic godzinowych", "Sum of absolute hourly discrepancies") + " · " + kwh(b.abs_residual_kwh)),
      note(t("Próg godzinowy to 0,01 kWh lub 1% większego strumienia, zależnie od tego, co większe. Sprawdzamy też źródło eksportu.",
        "Hourly tolerance is 0.01 kWh or 1% of the larger flow, whichever is greater. We also check whether generation and discharge cover exports.")));
  }
  if (b.storage_net_kwh != null) balance.append(note(t("Ładowanie minus rozładowanie po stronie AC", "AC charge minus discharge") +
    " · " + signed(b.storage_net_kwh) + ". " + t("To nie jest zmiana stanu naładowania.", "Storage losses are unknown.")));
  if (b.pv_direct_kwh != null || b.pv_direct_range_kwh) {
    balance.append(heading(t("PV bezpośrednio w domu", "PV used directly at home")));
    if (b.pv_direct_range_kwh) {
      balance.append(value(b.pv_direct_range_kwh.map(fmt).join("–") + " kWh"),
        note(t("Możliwy zakres. Przepływy magazynu nie wskazują pochodzenia energii.",
          "Possible range. Storage flows do not identify the source of the energy.")));
    } else {
      balance.append(value(kwh(b.pv_direct_kwh) + " · " + fmt(b.pv_direct_pct) + "%"),
        note(t("Obliczony udział produkcji zużyty bezpośrednio przez odbiorniki, bez ładowania magazynu.",
          "Calculated share of generation used by loads, excluding battery charging.")));
    }
  }
  if (b.pv_night_estimated) balance.append(note(t("Historia PV zawiera szacowane zera nocne.",
    "PV history includes estimated overnight zeros.")));
  const inspectSources = b.status === "gaps" || b.missing.some(key => ["import", "export"].includes(key));
  balance.append(inspectSources ? link(t("Sprawdź odczyty", "Check readings"), "sources")
    : link(t("Sprawdź model domu", "Review home model"), "home"));

  const price = rate => fmt(rate) + " " + shift.currency + "/kWh";
  const plan = box("card ix-card", box("ix-row", heading(t("Ceny jutro", "Tomorrow’s prices")), label(t("Tylko odczyt", "Read only"))));
  if (shift.status === "window") {
    plan.append(label(t("Niższa cena zakupu", "Lower import price")),
      value(time(shift.start) + "–" + time(shift.end)), note(price(shift.low_rate) + " · " + shift.date),
      note(t("Największy prognozowany pobór poza najtańszą strefą", "Highest predicted import outside the cheapest band") +
        " · " + time(shift.from_start) + " · " + kwh(shift.from_kwh) + " · " + price(shift.from_rate)),
      node("p", "ix-tip", t("Jeśli możesz przesunąć pracę urządzenia, porównaj te godziny. Różnica ceny zakupu wynosi ",
        "If a load is flexible, compare these times. The import rate difference is ") + price(shift.rate_difference) + "."),
      note(t("Efekt zależy od faktycznego poboru z sieci. Nie doliczamy oszczędności do rachunku.",
        "The effect depends on actual imports. No savings are applied to the bill.")));
    if (shift.reduced_confidence) plan.append(note(t("Braki w historii obniżają pewność prognozy.",
      "Gaps in history reduce forecast confidence.")));
  } else if (shift.status === "flat") {
    plan.append(value(price(shift.low_rate)), note(t("Stała cena przez całą dobę. Sama zmiana godziny nie obniży stawki.",
      "Flat rate all day. Moving a load will not change its unit price.")));
  } else {
    const reason = {
      unconfirmed: t("Potwierdź stawki, aby porównać koszt poboru w różnych godzinach.", "Confirm your rates to compare import prices by hour."),
      unavailable: t("Wskaż aktualny licznik poboru z sieci.", "Select a current grid import meter."),
      no_forecast: t("Poczekaj na pełną prognozę godzinową.", "Wait for a complete hourly forecast."),
      no_higher_import: t("Prognoza nie przewiduje poboru poza najtańszą strefą.", "No imports are forecast outside the cheapest band."),
    };
    plan.append(note(reason[shift.status]));
  }
  plan.append(shift.status === "unavailable" ? link(t("Wybierz licznik", "Select meter"), "sources")
    : shift.status === "no_forecast" ? link(t("Sprawdź prognozę", "Check forecast"), "forecasts")
    : link(t("Taryfa i koszty", "Tariff and costs"), "costs"));
  root.append(chart, box("ix-grid", balance, plan));
}
