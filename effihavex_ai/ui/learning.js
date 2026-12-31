// All model fits and temporal validation run locally in the add-on.
function node(tag, name, text) {
  const el = document.createElement(tag);
  if (name) el.className = name;
  if (text) el.textContent = text;
  return el;
}

function action(label, onClick) {
  const button = node("button", "btn-secondary", label);
  button.type = "button";
  button.onclick = onClick;
  return button;
}

export function renderLearning({ data, prefs, lang, go, save }) {
  const t = (pl, en) => lang === "pl" ? pl : en;
  const note = text => node("p", "muted", text);
  const kwh = n => Number.isFinite(n) ? n.toLocaleString(lang, { maximumFractionDigits: 3 }) + " kWh" : "—";
  const purpose = {
    grid: t("Pobór z sieci jutro", "Grid import tomorrow"),
    pv: t("Produkcja PV jutro", "PV generation tomorrow"),
    home: t("Zużycie domu jutro", "Home demand tomorrow"),
    anomaly: t("Odchylenie poboru z sieci wczoraj", "Yesterday’s grid import deviation"),
  };
  const names = {
    auto: t("Automatycznie według błędu", "Automatic by error"),
    weekly: t("Tydzień wcześniej", "Week earlier"),
    adaptive: t("Trend i dzień tygodnia", "Trend and weekday"),
  };
  const cfg = document.getElementById("learning-config");
  const dest = document.getElementById("learning-result");
  const report = data.learning;
  const form = node("form", "card pilot-form learn-card");
  cfg.replaceChildren(form);
  const fields = node("div", "pilot-fields");
  const choices = {};
  for (const [key, title] of Object.entries(purpose)) {
    const label = node("label", "", title);
    const select = node("select");
    select.id = "learn-" + key;
    for (const [value, display] of Object.entries(names)) select.add(new Option(display, value));
    select.value = prefs.learning?.[key] || report?.config?.[key] || "auto";
    choices[key] = select;
    label.append(select);
    fields.append(label);
  }
  const open = target => {
    go(target);
    (target === "settings" ? cfg : dest).scrollIntoView({ block: "start" });
  };
  const submit = node("button", "btn-primary", t("Zapisz wybór", "Save choices"));
  submit.id = "learn-save";
  submit.type = "submit";
  const reset = action(t("Przywróć wybór automatyczny", "Reset to automatic"), () => save(null));
  reset.id = "learn-reset";
  const actions = node("div", "pilot-actions");
  actions.append(submit, reset, action(t("Porównaj wyniki", "Compare results"), () => open("insights")));
  form.append(node("h3", "", t("Lokalne modele porównawcze", "Local comparison models")),
    note(t("Ustaw metodę osobno dla każdego zadania. Wybór zmienia wyniki porównania w sekcji Bilans i wskazówki. Prognoza główna, rachunek i sterowanie pozostają bez zmian.",
      "Choose a separate method for each task. This changes the comparison in Balance and insights. The main forecast, bill and control permissions stay unchanged.")),
    fields, actions);
  form.onsubmit = event => {
    event.preventDefault();
    save(Object.fromEntries(Object.entries(choices).map(([key, select]) => [key, select.value])));
  };

  const box = node("article", "card learn-card");
  dest.replaceChildren(box);
  const head = node("div", "learn-heading");
  head.append(node("h3", "", t("Która metoda lepiej pasuje do domu?", "Which method fits your home better?")),
    action(t("Wybierz modele", "Choose models"), () => open("settings")));
  box.append(head);
  if (!report || (data.availability?.state === "stale" && !data.tomorrow_forecast?.status)) {
    box.append(note(t("Odśwież dane, aby uzyskać aktualne porównanie.", "Refresh for a current comparison.")));
    return;
  }
  box.append(note(t(
    "Test historyczny na tych samych dniach. Mniejszy średni błąd bezwzględny oznacza dokładniejsze oszacowanie. Wyniki służą do porównania i nie zmieniają rachunku.",
    "Both methods are backtested on the same days. A smaller mean absolute error means a closer estimate. This comparison does not change your bill."
  )));
  const grid = node("div", "learn-grid");
  box.append(grid);
  for (const [key, title] of Object.entries(purpose)) {
    const result = report.analyses[key];
    const card = node("section", "learn-case");
    card.id = "learn-case-" + key;
    grid.append(card);
    card.append(node("strong", "", title), note(result.target_date));
    if (["missing_source", "invalid", "stale"].includes(result.status)) {
      card.append(note(result.status === "stale" ? t("Odczyty są nieaktualne.", "Readings are stale.")
        : t("Brak jednoznacznego licznika.", "No unambiguous meter.")),
      action(t("Sprawdź przypisanie", "Check meter"), () => go(key === "grid" || key === "anomaly" ? "sources" : "home")));
      continue;
    }
    if (result.selected) {
      const prefix = key === "anomaly" ? t("Oczekiwano ", "Expected ") : "";
      card.append(node("strong", "learn-value", prefix + kwh(result.prediction_kwh)),
        note(t("Zastosowano · ", "Applied · ") + names[result.selected]));
    } else {
      card.append(note(t("Za mało danych dla wybranej metody.", "Too little history for this method.")));
    }
    if (key === "anomaly") {
      if (result.actual_kwh == null) card.append(note(t("Brak pełnego pomiaru za wczoraj.", "Yesterday’s reading is incomplete.")));
      else if (result.deviation_kwh != null) {
        const signed = (result.deviation_kwh > 0 ? "+" : "") + kwh(result.deviation_kwh);
        card.append(node("span", "", t("Pomiar ", "Measured ") + kwh(result.actual_kwh) + " · Δ " + signed));
        if (result.outside_usual != null) {
          card.append(note(t("Próg błędu P90 · ", "P90 error threshold · ") +
            kwh(result.methods[result.selected].p90_error_kwh)));
          if (result.outside_usual) card.append(node("strong", "learn-review",
            t("Nietypowa różnica. Sprawdź godziny poboru i kompletność danych.",
              "Unusual difference. Check hourly imports and data coverage.")));
        }
      }
    }
    if (result.pv_night_estimated) {
      card.append(note(t("Historia PV zawiera szacowane nocne postoje.",
        "PV history includes inferred nighttime shutdowns.")));
    }
    const recommendedEstimate = result.recommended && result.selected !== result.recommended
      ? " · " + kwh(result.methods[result.recommended].prediction_kwh) : "";
    const recommendation = result.recommended
      ? t("Zalecana metoda · ", "Suggested method · ") + names[result.recommended] + recommendedEstimate
      : t("Za mało wspólnych dni do rekomendacji.", "Too few paired days for a recommendation.");
    card.append(node("div", "learn-recommend", recommendation));
    if (result.holdout_days) {
      card.append(note(t("Średni błąd bezwzględny · ", "Mean absolute error · ") + result.holdout_days + t(" dni", " days")));
      for (const method of ["weekly", "adaptive"]) {
        const line = node("div", "learn-score");
        const missing = result.methods[method].prediction_kwh == null ? t(" (brak prognozy)", " (unavailable)") : "";
        line.append(node("span", "", names[method] + missing), node("b", "", kwh(result.methods[method].mae_kwh)));
        card.append(line);
      }
      card.append(node("small", "expert-only", result.holdout_start + " – " + result.holdout_end));
    }
    if (result.entity_id) card.append(node("small", "expert-only", result.entity_id));
  }
  const details = node("details", "learn-info");
  details.append(node("summary", "", t("Jak działa lokalne uczenie?", "How does local learning work?")),
    note(t(
      "Model dopasowuje trend liniowy i typowy pobór lub produkcję dla dni tygodnia. Wymaga 14 pełnych dni z ostatnich 28, w tym dwóch takich samych dni tygodnia jak dzień prognozy. Metoda tygodniowa korzysta z odczytu sprzed 7 dni. Obie uwzględniają zmianę czasu.",
      "The model fits a linear trend and weekday effects using at least 14 complete days out of 28, including two matching weekdays. The weekly reference uses readings from seven days earlier. Both account for clock changes."
    )), note(t(
      "Dla każdej prognozy wykorzystujemy tylko dane zamknięte przed dniem wydania. Wybór automatyczny wymaga 7 wspólnych dni testowych z 14. Przy remisie wybieramy metodę tygodniową. Próg P90 to 90. percentyl błędów bezwzględnych. Przekroczenie nie wyjaśnia przyczyny.",
      "Each forecast uses only days completed before its issue day. Automatic selection needs 7 paired test days out of 14. Ties favour the weekly reference. P90 is the 90th percentile of absolute errors. Exceeding it does not identify a cause."
    )));
  box.append(details);
}
