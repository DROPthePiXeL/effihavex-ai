// The weather feed and the three energy boundaries are independent.
function item(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text) el.textContent = text;
  return el;
}

const conditions = {
  sunny: "Słonecznie", cloudy: "Pochmurno", partlycloudy: "Częściowe zachmurzenie",
  "clear-night": "Bezchmurna noc", fog: "Mgła", hail: "Grad", lightning: "Burza",
  "lightning-rainy": "Burza z deszczem", pouring: "Ulewa", rainy: "Deszcz",
  snowy: "Śnieg", "snowy-rainy": "Śnieg z deszczem", windy: "Wiatr",
  "windy-variant": "Wiatr i chmury", exceptional: "Nietypowe warunki",
};

export function renderOutlook({ data, prefs, lang, go, save }) {
  const root = document.getElementById("energy-outlook");
  const tr = (pl, en) => lang === "pl" ? pl : en;
  const note = text => item("p", "muted", text);
  const num = n => n.toLocaleString(lang, { maximumFractionDigits: 2 });
  const value = n => Number.isFinite(n) ? num(n) + " kWh" : "—";
  const stale = data.availability?.state === "stale" &&
    (data.availability?.reason || !data.tomorrow_forecast?.status);
  const outlook = stale ? null : data.outlook;
  const weather = outlook?.weather || {};
  const selected = prefs.weather_entity ?? weather.entity_id;
  const card = item("article", "card outlook-card");
  root.replaceChildren(card);
  card.append(item("h3", "", [tr("Energia i pogoda na jutro", "Tomorrow’s energy and weather"),
    outlook?.target_date].filter(Boolean).join(" · ")));
  if (stale) {
    card.append(note(tr("Odśwież dane, aby zobaczyć aktualne prognozy.", "Refresh to see current forecasts.")));
    return;
  }

  const clock = new Intl.DateTimeFormat(lang, {
    timeZone: data.time_zone || "UTC", hour: "2-digit", minute: "2-digit",
    hourCycle: "h23", timeZoneName: "shortOffset",
  });
  const time = iso => clock.format(new Date(iso));
  const describe = row => {
    const parts = [];
    if (row.condition) parts.push(tr(conditions[row.condition] || "", row.condition === "partlycloudy"
      ? "partly cloudy" : row.condition.replaceAll("-", " ")));
    if (Number.isFinite(row.temperature)) {
      const from = Number.isFinite(row.low) && row.low !== row.temperature ? num(row.low) + " … " : "";
      parts.push(from + num(row.temperature) + " " + row.unit);
    }
    if (Number.isFinite(row.cloud_coverage)) {
      parts.push(tr("Chmury ", "Cloud cover ") + num(row.cloud_coverage) + "%");
    } else if (Number.isFinite(row.cloud_min)) {
      const low = row.cloud_min === row.cloud_max ? "" : num(row.cloud_min) + "–";
      parts.push(tr("Chmury ", "Cloud cover ") + low + num(row.cloud_max) + "%");
    }
    return parts.filter(Boolean).join(" · ");
  };
  const form = item("form", "pilot-form outlook-weather");
  const fields = item("div", "pilot-fields");
  const label = item("label", "", tr("Pogoda z Home Assistant", "Home Assistant weather"));
  const select = item("select");
  select.id = "weather-entity";
  select.add(new Option(tr("Bez źródła pogody", "No weather source"), ""));
  for (const opt of weather.options || []) {
    const text = opt.name === opt.entity_id ? opt.name : opt.name + " · " + opt.entity_id;
    select.add(new Option(text, opt.entity_id));
  }
  if (selected && ![...select.options].some(o => o.value === selected)) {
    select.add(new Option(selected + tr(" · niedostępne", " · unavailable"), selected));
  }
  select.value = selected || "";
  const apply = item("button", "btn-secondary", tr("Zapisz źródło", "Save source"));
  apply.id = "weather-save";
  apply.type = "submit";
  form.onsubmit = event => {
    event.preventDefault();
    save(select.value || null);
  };
  label.append(select);
  fields.append(label);
  form.append(fields, apply);
  if (selected || weather.options?.length) {
    card.append(form);
  } else {
    card.append(note(tr("Brak encji pogody w HA. Prognozy energii korzystają z historii liczników.",
                       "No HA weather entity found. Energy profiles use meter history.")));
  }
  if (selected) {
    const box = item("div", "outlook-conditions");
    const now = weather.current;
    const future = weather.tomorrow;
    const missing = weather.state === "stale" ? tr("Nieaktualne", "Stale") : tr("Brak odczytu", "No reading");
    box.append(item("span", "", [tr("Teraz", "Now"), now ? describe(now) : missing,
      weather.observed_at && time(weather.observed_at)].filter(Boolean).join(" · ")));
    const coverage = future?.kind === "hourly" ? future.hours + "/" + future.expected_hours + " h" : "";
    box.append(item("span", "", [tr("Jutro", "Tomorrow"), future ? describe(future) :
      tr("Brak prognozy pogody z HA", "No HA weather forecast"), coverage].filter(Boolean).join(" · ")));
    card.append(box);
  }
  if (!outlook) return;

  const grid = item("div", "outlook-meters");
  for (const [key, name] of [
    ["grid", tr("Pobór z sieci", "Grid import")],
    ["pv", tr("Produkcja PV", "PV generation")],
    ["home", tr("Zużycie domu", "Home demand")],
  ]) {
    const result = outlook[key];
    const panel = item("section", "outlook-meter");
    panel.id = "outlook-" + key;
    panel.append(item("div", "kpi-label", name), item("strong", "", value(result.total_kwh)));
    if (result.peak) {
      panel.append(note([tr("Szczyt", "Peak"), time(result.peak.start), value(result.peak.kwh)].join(" · ")));
      if (result.peak.weather) panel.append(note(describe(result.peak.weather)));
    }
    if (result.reason === "history") {
      panel.append(note(tr("Niepełna historia", "Incomplete history") +
        " · " + result.covered_hours + "/" + outlook.hours + tr(" h prognozy", " h forecast")));
    } else if (result.reason) {
      const action = item("button", "desk-link", result.reason === "stale"
        ? tr("Sprawdź nieaktualny licznik", "Check stale meter")
        : key === "home" ? tr("Wskaż osobny licznik domu", "Choose a dedicated home meter")
          : tr("Sprawdź przypisanie", "Check meter mapping"));
      action.type = "button";
      action.onclick = () => go(key === "grid" ? "sources" : "home");
      panel.append(action);
    }
    if (result.night_hours) panel.append(note(tr("Wnioskowany postój nocny", "Inferred night sleep") +
      " · " + result.night_hours + " h"));
    if (result.entity_id) panel.append(item("small", "expert-only", result.entity_id));
    grid.append(panel);
  }
  card.append(grid);
  const method = tr(
    `PV i dom korzystają z mediany dla tej samej godziny z co najmniej ${outlook.min_samples} dni w ostatnich ${outlook.lookback_days} dniach. Pogoda przy szczycie pochodzi z prognozy HA i nie zmienia obliczeń.`,
    `PV and home use the median for the same hour on at least ${outlook.min_samples} of the past ${outlook.lookback_days} days. Peak weather comes from HA and does not adjust energy estimates.`
  );
  card.append(note(method));
}
