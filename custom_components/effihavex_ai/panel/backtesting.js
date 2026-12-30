// Explicit, observer-only 30-day Recorder replay and next-local-day forecast.
export async function mount({ root, call, signal, lang }) {
  if (signal?.aborted) return;
  const t = (pl, en) => lang === "pl" ? pl : en;
  const number = new Intl.NumberFormat(lang === "pl" ? "pl" : "en", { maximumFractionDigits: 4 });
  const fmt = (v) => Number.isFinite(v) ? number.format(v) : "—";
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    el.textContent = text;
    parent.append(el);
    return el;
  };
  const table = (parent, headers, rows) => {
    const tbl = add(add(parent, "div", "", "table-scroll"), "table", "", "monitoring-table");
    const tr = add(add(tbl, "thead"), "tr");
    for (const header of headers) add(tr, "th", header).scope = "col";
    const body = add(tbl, "tbody");
    for (const cells of rows) {
      const row = add(body, "tr");
      for (const cell of cells) add(row, "td", cell);
    }
    return tbl;
  };

  root.replaceChildren();
  const top = add(root, "section", "", "card compact");
  add(top, "h2", t("Prognoza na jutro i test historyczny", "Tomorrow’s forecast and historical replay"));
  add(top, "p", t(
    "Odczytaj 30 zamkniętych dni z Recordera dla źródła zatwierdzonego w trybie obserwacji. Porównamy średnią z trzech dni z ostatnim pełnym dniem. Pominiemy bieżący, niepełny dzień.",
    "Read 30 complete local days from Recorder for the approved observer source. Compare a three-day mean with the last complete day. The current, incomplete day is excluded.",
  ));
  const actions = add(top, "div", "", "ehx-chip-row");
  const run = add(actions, "button", t("Odczytaj 30 dni i oblicz", "Read 30 days and calculate"), "primary");
  run.id = "bt-run";
  run.type = "button";
  const status = add(top, "p", "", "muted");
  status.setAttribute("role", "status");
  const output = add(root, "div");

  function draw(data) {
    if (data.status === "unavailable") {
      status.textContent = t(
        "Włącz obserwację i zatwierdź jedno źródło w widoku głównym.",
        "Enable observation and confirm one source on the overview.",
      );
      return;
    }
    const card = add(output, "section", "", "card compact");
    card.id = "bt-results";
    const title = data.forecast?.target_date;
    const measure = t("Wartość", "Value") + " (" + data.unit + ")";
    status.textContent = t("Pełne dni z historii stanów", "Complete raw history days") + " " +
      (data.complete_raw_days ?? "—") + " / 30";
    const grid = add(card, "div", "", "ehx-grid-cards");
    const kpi = (k, v) => {
      const c = add(grid, "div", "", "ehx-kpi-card");
      add(c, "span", k, "muted");
      return add(c, "strong", v);
    };
    if (title) {
      kpi(t("Prognoza · ", "Forecast · ") + title,
        fmt(data.forecast.value) + " " + data.unit).id = "bt-forecast";
      kpi(t("Prognoza bazowa", "Baseline"), fmt(data.forecast.baseline) + " " + data.unit);
      kpi(t("Dane do końca dnia", "Trained through"), data.forecast.trained_through);
    } else {
      add(card, "p", t(
        "Prognoza wymaga trzech ostatnich pełnych dni z historią stanów. Sprawdź pokrycie i dostępność Recordera.",
        "Forecasting requires complete raw history for the latest three days. Check coverage and Recorder availability.",
      ));
    }
    kpi(t("Dni ocenione", "Days evaluated"), data.sample_count + " / " + data.eligible_origins);
    kpi(t("Pokrycie testu", "Test coverage"), fmt(100 * data.coverage) + "%");
    add(card, "p", t(
      "Test odtwarza prognozy na kolejny dzień. Każda korzysta wyłącznie z trzech pełnych dni poprzedzających dzień obliczenia. Pomijamy luki oraz dni dostępne tylko w statystykach. Wyniki nie potwierdzają skuteczności prognoz wydanych w przeszłości.",
      "Each reconstructed next-day forecast uses the three complete days before its calculation day. Gaps and statistics-only days are excluded. This does not measure forecasts actually issued in the past.",
    ), "muted");
    if (!data.sample_count) {
      add(card, "p", t(
        "Brak porównywalnych okien. Poczekaj na pięć pełnych dni i sprawdź ponownie.",
        "No comparable windows. Wait for five complete days and check again.",
      ));
      return;
    }
    add(card, "h3", t("Porównanie modeli", "Model comparison") + " (" + data.unit + ")");
    table(card, [t("Model", "Model"), "MAE", "RMSE", t("Błąd średni", "Bias")],
      data.benchmark_comparison.map((row) => [
        row.strategy === "mean_3" ? t("Średnia z 3 dni", "Three-day mean") : t("Ostatni dzień", "Last day"),
        fmt(row.mae), fmt(row.rmse), fmt(row.bias),
      ]));
    const details = add(card, "details", "", "ehx-explain-box");
    add(details, "summary", t("Dane użyte do oceny", "Evaluation evidence"));
    const s = data.series;
    table(details, [
      t("Oceniany dzień", "Target day"), t("Dane do", "Trained through"), measure,
      t("Prognoza", "Prediction"), t("Baza", "Baseline"),
    ], s.labels.map((day, i) => [
      day, s.trained_through[i], fmt(s.actuals[i]), fmt(s.predictions[i]), fmt(s.baseline[i]),
    ]));
    const download = add(card, "button", t("Eksportuj wyniki JSON", "Export scores as JSON"));
    download.type = "button";
    download.onclick = () => {
      const { series, ...summary } = data;
      const blob = new Blob([JSON.stringify(summary, null, 2)], { type: "application/json" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = "effihavex-backtest.json";
      link.click();
      URL.revokeObjectURL(link.href);
    };
  }

  run.onclick = async () => {
    run.disabled = true;
    output.replaceChildren();
    status.textContent = t("Wczytywanie danych…", "Reading history…");
    try {
      const result = await call("building/backtest_faults", { payload: { period_days: 30 } });
      if (!signal?.aborted) draw(result);
    } catch {
      if (!signal?.aborted) status.textContent = t(
        "Sprawdź zatwierdzone źródło i dostępność historii, potem spróbuj ponownie.",
        "Check the approved source and history availability, then retry.",
      );
    } finally {
      if (!signal?.aborted) run.disabled = false;
    }
  };
}
