// The laboratory model selection never changes the operational forecasts or controls.
export async function mount({ root, call, signal, lang, zone, view }) {
  const t = (pl, en) => lang === "pl" ? pl : en;
  const clock = new Intl.DateTimeFormat(lang, {
    timeZone: zone, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZoneName: "shortOffset",
  });
  const date = value => clock.format(new Date(value));
  const numeric = new Intl.NumberFormat(lang, { maximumSignificantDigits: 4 });
  const fmt = (n, unit = "") => n == null ? "—" : numeric.format(n) + (unit ? " " + unit : "");
  const models = {
    profile: t("Profil dobowy", "Daily profile"), persistence: t("Ostatni pomiar", "Persistence"),
    ewma: "EWMA", linear: t("Regresja liniowa", "Linear regression"),
  };
  const modes = {
    auto: t("Automatyczny", "Automatic"), pinned: t("Przypięty", "Pinned"),
    challenger: t("Kandydat", "Challenger"), disabled: t("Wyłączony", "Disabled"),
  };
  function add(parent, tag, text = "", cls = "") {
    const node = document.createElement(tag);
    node.className = cls;
    node.textContent = text;
    parent.append(node);
    return node;
  }
  function select(parent, text, options, value, id) {
    const node = add(add(parent, "label", text), "select");
    node.id = id;
    for (const [val, label] of Object.entries(options)) node.add(new Option(label, val));
    node.value = value;
    return node;
  }
  const first = await call("learning/dashboard");
  if (signal.aborted) return;
  let data = first;
  root.replaceChildren();
  const top = add(root, "section", "", "card compact");
  add(top, "h2", t("Lokalne laboratorium modeli i prognoz", "Local model & forecast laboratory"));
  add(top, "p", t("Eksperyment na bieżącym zapisie historii Recorder. Adaptery taryfowe (np. PSE RCE) to deterministyczne źródła danych, nie modele AI. Wybór modelu dotyczy tylko laboratorium.",
    "Retrospective experiment on Recorder history. Tariff providers (e.g., PSE RCE) are deterministic data adapters, not AI models. Selection applies only to the lab preview."));
  if (!data.roles.length) {
    add(top, "p", t("W Prognozach przypisz dostępny czujnik PV lub obciążenia bazowego.", "Map an available PV or base-load meter in Forecasts."));
    return;
  }
  const field = select(top, t("Źródło", "Source"), Object.fromEntries(data.roles.map(role =>
    [role, role === "pv" ? t("Produkcja PV", "PV production") : t("Obciążenie bazowe", "Base load")])), data.roles[0], "learning-role");
  const notice = add(top, "p", "", "muted");
  notice.setAttribute("role", "status");
  const body = add(root, "div", "", "body");
  const errors = {
    stale_configuration: t("Ustawienia zmieniły się. Odśwież widok.", "Settings changed. Refresh the view."),
    training_disabled: t("Porównanie blokuje tryb pracy lub budżet zasobów.", "Mode or resource budget blocks comparison."),
    recorder_unavailable: t("Brak dostępu do Recorder.", "Recorder unavailable."),
    insufficient_history: t("Potrzebne są 24 ostatnie pełne godziny i co najmniej trzy wcześniejsze pomiary dla każdej godziny doby.", "Needs 24 recent complete hours and at least three prior observations for each hour of the day."),
    stale_report: t("Uruchom nowe porównanie przed zmianą modelu.", "Run a fresh comparison before changing the model."),
    invalid_configuration: t("Model musi poprawić MAE o co najmniej 1% bez wzrostu RMSE.", "Requires at least 1% MAE improvement without higher RMSE."),
  };
  async function send(action, extra = {}) {
    const active = [...root.querySelectorAll("button:enabled, select:enabled")];
    active.forEach(el => el.disabled = true);
    notice.textContent = t("Przetwarzanie…", "Processing…");
    try {
      data = await call("learning/" + action, { role: field.value, revision: data.revision, ...extra });
      if (signal.aborted) return;
      draw();
      notice.textContent = t("Zapisano lokalnie.", "Saved locally.");
    } catch (error) {
      notice.textContent = errors[error.code] || t("Dane niedostępne. Odśwież widok.", "Unavailable. Refresh this view.");
    } finally { active.forEach(el => el.disabled = false); }
  }
  function draw() {
    const state = data.registry[field.value];
    const { champion, mode, report } = state;
    notice.textContent = "";
    body.replaceChildren();
    const summary = add(body, "section", "", "card compact");
    add(summary, "h3", modes[mode] + " · " + models[champion]);
    if (mode === "disabled") add(summary, "p", t("Uczenie wyłączone. Zachowano historię.", "Learning disabled. History retained."));
    else if (!data.eligible) add(summary, "p", errors.training_disabled);
    if (report && mode !== "disabled") {
      const current = report.scores.find(row => row.model === champion);
      if (Date.parse(report.preview_at) > Date.now()) {
        add(summary, "strong", t("Podgląd na ", "Preview for ") + date(report.preview_at) + " · " + fmt(current.preview_kw, "kW"));
      }
      add(summary, "p", t("Uczenie od ", "Trained from ") + date(report.training_start) + " · " + report.training_hours + " h");
      add(summary, "p", t("Okres oceny ", "Holdout ") + date(report.validation_start) + " – " + date(report.validation_end));
      add(summary, "p", "MAE " + fmt(current.mae_kw, "kW") + " · " + t("Zmiana średniej ", "Mean shift ") + fmt(report.drift_kw, "kW"));
      if (report.drift || report.degraded) add(summary, "strong", report.degraded
        ? t("Wzrost błędu wymaga sprawdzenia.", "Review increased error.") : t("Sprawdź zmianę profilu pomiarów.", "Review the shift in measurements."));
      add(summary, "p", t("Zbiór ", "Dataset ") + report.dataset_id.slice(0, 12) + " · " + date(report.as_of), "muted");
    } else if (!report) add(summary, "p", t("Brak porównania dla tego źródła.", "No comparison for this source."));
    if (view === "model-selection") {
      add(summary, "p", t("Automatyczny wybiera lepszy model po porównaniu. Przypięty zachowuje obecny wybór. W trybie kandydata możesz awansować model lub wrócić do poprzedniego, jeśli bieżący test potwierdza poprawę MAE o co najmniej 1% i brak pogorszenia RMSE.",
        "Automatic selects an improved model after comparison. Pinned retains the current choice. In Challenger mode promote or restore a model only after a fresh test shows at least 1% better MAE and no worse RMSE."));
      const fields = add(summary, "div", "", "feature-grid");
      const selection = select(fields, t("Tryb", "Mode"), modes, mode, "learning-mode");
      const candidate = select(fields, t("Kandydat", "Challenger"), models, state.challenger, "learning-candidate");
      const save = add(fields, "button", t("Zapisz wybór", "Save selection"), "primary");
      save.id = "learning-save";
      save.onclick = () => send("select", { mode: selection.value, challenger: candidate.value });
      if (mode === "challenger" && report) {
        const promote = add(summary, "button", t("Awansuj", "Promote") + " · " + models[state.challenger]);
        promote.onclick = () => send("promote");
        selection.onchange = candidate.onchange = () => { promote.disabled = true; };
      }
      if (state.previous) {
        const rollback = add(summary, "button", t("Przywróć poprzedni", "Restore previous") + " · " + models[state.previous]);
        rollback.id = "learning-rollback";
        rollback.onclick = () => send("rollback");
      }
      // WP10 Model Change Preview card (compares champion vs selected challenger honestly).
      if (report && Array.isArray(report.scores)) {
        const champRow = report.scores.find(row => row.model === champion);
        const challRow = report.scores.find(row => row.model === state.challenger);
        const preview = add(body, "section", "", "card compact");
        preview.id = "learning-change-preview";
        add(preview, "h3", t("Podgląd zmiany modelu", "Model change preview"));
        if (champRow && challRow) {
          const maeDelta = challRow.mae_kw - champRow.mae_kw;
          const pct = champRow.mae_kw > 0 ? (maeDelta / champRow.mae_kw) * 100 : 0;
          const grid = add(preview, "div", "", "ehx-grid-cards");
          for (const [lbl, val] of [
            [t("Dokładność MAE (kandydat vs obecny)", "MAE accuracy (challenger vs current)"),
              `${fmt(challRow.mae_kw, "kW")} (${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%)`],
            [t("RMSE (kandydat)", "RMSE (challenger)"), fmt(challRow.rmse_kw, "kW")],
            [t("Rozmiar JSON (pamięć)", "JSON size (memory)"), fmt(challRow.model_bytes, "B")],
            [t("Czas uczenia / predykcji", "Fit / inference time"), `${fmt(challRow.fit_ms, "ms")} / ${fmt(challRow.inference_ms, "ms")}`],
          ]) {
            const tile = add(grid, "div", "", "ehx-kpi-card");
            add(tile, "span", lbl, "muted");
            add(tile, "strong", val);
          }
          add(preview, "p", t(
            `Wpływ na ekonomię i komfort: szacowany na podstawie walidacji ${date(report.validation_start)} – ${date(report.validation_end)}. Wymaga poprawy MAE >= 1% bez pogorszenia RMSE.`,
            `Economy & comfort impact: evaluated on holdout ${date(report.validation_start)} – ${date(report.validation_end)}. Requires >= 1% MAE gain with no RMSE regression.`,
          ), "muted");
          const actions = add(preview, "div", "", "ehx-chip-row");
          const applyBtn = add(actions, "button", t("Zastosuj kandydata", "Apply challenger"), "primary");
          applyBtn.type = "button";
          applyBtn.disabled = mode !== "challenger" || champRow.model === challRow.model;
          applyBtn.onclick = () => send("promote");
          const rejectBtn = add(actions, "button", t("Odrzuć (zostaw obecny)", "Reject (keep current)"));
          rejectBtn.type = "button";
          rejectBtn.onclick = () => send("select", { mode: "pinned", challenger: state.challenger });
        }
      }
      return;
    }
    const run = add(summary, "button", t("Porównaj modele", "Compare models"), "primary");
    run.id = "learning-run";
    run.disabled = !data.eligible || mode === "disabled";
    run.onclick = () => send("benchmark");
    if (view === "model-benchmark" && report) {
      const scores = add(body, "div", "", "feature-grid");
      scores.id = "learning-scores";
      for (const row of report.scores) {
        const card = add(scores, "article", "", "card compact");
        add(card, "h3", models[row.model] + " · v" + row.version);
        add(card, "strong", "MAE " + fmt(row.mae_kw, "kW") + " · RMSE " + fmt(row.rmse_kw, "kW"));
        add(card, "p", t("Obciążenie błędem ", "Bias ") + fmt(row.bias_kw, "kW") + " · NRMSE " + fmt(row.nrmse));
        add(card, "p", t("Uczenie ", "Training ") + fmt(row.fit_ms, "ms") + " · " + t("Predykcja ", "Inference ") + fmt(row.inference_ms, "ms") + " · " + fmt(row.model_bytes, "B"));
      }
      add(body, "p", t("NRMSE wykorzystuje zakres pomiarów treningowych od 0,05 kW. Rozmiar dotyczy parametrów JSON. Szczytowego użycia pamięci nie zmierzono.", "NRMSE uses training range when at least 0.05 kW. Size covers JSON parameters. Peak memory was not measured."), "muted");
    } else if (state.history.length) {
      const card = add(body, "section", "", "card compact");
      add(card, "h3", t("Historia uczenia", "Training history"));
      for (const item of state.history) add(card, "p", date(item.as_of) + " · " + models[item.champion] + " · MAE " + fmt(item.mae_kw[item.champion], "kW"));
    }
  }
  field.onchange = draw;
  draw();
}
