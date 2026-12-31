// Single-meter next-day grid import forecast & immutable as-issued evaluation (zero network APIs).
export async function mount({ root, call, signal, lang, zone }) {
  if (signal?.aborted) return;
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "", id = "") => {
    const el = document.createElement(tag);
    if (text !== "") el.textContent = text;
    if (cls) el.className = cls;
    if (id) el.id = id;
    parent.append(el);
    return el;
  };
  const fmtTime = (value) => {
    if (!value || !Number.isFinite(Date.parse(value))) return "—";
    try {
      return new Date(value).toLocaleString(lang, { timeZone: zone || "UTC", dateStyle: "short", timeStyle: "short" });
    } catch {
      return String(value);
    }
  };
  const fmtVal = (v, unit = "kWh") => (v == null || v === "" ? "—" : `${v} ${unit}`);

  let state = null;
  let busy = false;
  let note = "";
  let isError = false;

  async function load() {
    try {
      const data = await call("observer/forecast_dashboard");
      if (signal?.aborted) return;
      state = data;
      note = "";
      isError = false;
    } catch {
      if (signal?.aborted) return;
      state = null;
      note = t("Nie udało się odczytać prognozy poboru z sieci.", "Could not load grid import forecast.");
      isError = true;
    }
    if (!signal?.aborted) draw();
  }

  async function generate() {
    if (busy || signal?.aborted) return;
    busy = true;
    note = t("Obliczanie i archiwizacja prognozy lokalnej…", "Computing and archiving local forecast…");
    isError = false;
    draw();
    try {
      const fields = state?.observer_revision ? { revision: state.observer_revision } : {};
      const data = await call("observer/forecast_generate", fields);
      if (signal?.aborted) return;
      state = data;
      note = data?.latest?.status === "ready"
        ? t("Prognoza została zapisana jako niezmienny rekord.", "Forecast saved as an immutable archive record.")
        : t("Brak wystarczającej liczby pełnych dób do prognozy.", "Insufficient complete days for a forecast.");
      isError = data?.latest?.status !== "ready";
    } catch {
      if (signal?.aborted) return;
      note = t("Nie udało się wygenerować prognozy. Sprawdź źródło i spróbuj ponownie.", "Could not generate forecast. Check the source and retry.");
      isError = true;
    } finally {
      busy = false;
      if (!signal?.aborted) draw();
    }
  }

  function renderMetricsTable(parent, title, evaluation) {
    const box = add(parent, "div", "", "ehx-kpi-card");
    add(box, "h4", title);
    const kindNote = evaluation?.as_issued
      ? t("Wydane prognozy porównane z zamkniętymi dniami (nie są nadpisywane).", "Issued forecasts scored against closed days (never overwritten).")
      : t("Rekonstrukcja wsteczna (walk-forward) — NIE jest to wynik prognoz wydanych na żywo.", "Retrospective walk-forward reconstruction — NOT live as-issued forecasts.");
    add(box, "p", kindNote, "muted");
    const table = add(box, "table");
    const head = add(add(table, "thead"), "tr");
    for (const h of [t("Metoda", "Method"), t("Dni", "Days"), "MAE (kWh)", t("Bias (kWh)", "Bias (kWh)"), "WAPE (%)"]) {
      add(head, "th", h);
    }
    const tbody = add(table, "tbody");
    const rows = [
      [t("Model lokalny", "Local model"), evaluation?.model],
      [t("Ostatnia pełna doba", "Last complete day"), evaluation?.baseline_last_day],
      [t("Ten sam dzień tygodnia", "Same weekday"), evaluation?.baseline_same_weekday],
    ];
    for (const [label, stats] of rows) {
      const tr = add(tbody, "tr");
      add(tr, "td", label);
      add(tr, "td", String(stats?.compared_days ?? 0));
      add(tr, "td", stats?.mae_kwh ?? "—");
      add(tr, "td", stats?.bias_kwh ?? "—");
      add(
        tr,
        "td",
        stats?.wape_pct != null
          ? `${stats.wape_pct}%`
          : stats?.wape_unavailable_reason === "zero_actual_denominator"
            ? t("brak (suma = 0)", "n/a (sum = 0)")
            : "—",
      );
    }
  }

  function draw() {
    root.replaceChildren();
    const card = add(root, "section", "", "card compact", "import-forecast-card");
    const head = add(card, "div", "", "section-head");
    add(head, "h3", t("Prognoza poboru z sieci · pojedynczy licznik (L0)", "Grid import forecast · single meter (L0)"));
    const btn = add(head, "button", t("Oblicz prognozę na jutro", "Generate tomorrow’s forecast"), "primary", "import-forecast-generate");
    btn.type = "button";
    btn.disabled = busy || !state || state.status === "unavailable";
    btn.onclick = generate;

    add(card, "p", t(
      "Cel: wyłącznie pobór energii z sieci (kWh). Nie oznacza zużycia całego domu, gdy brakuje pomiarów PV, magazynu lub podliczników.",
      "Target: grid import only (kWh). Does not equal whole-home consumption when PV, battery or submeters are unknown.",
    ), "muted");

    if (note) add(card, "p", note, isError ? "feedback error" : "action-note");
    if (!state) return;

    if (state.status === "unavailable") {
      const reasons = {
        paused: t("Obserwacja wstrzymana. Wznów ją w widoku Monitorowanie.", "Observation paused. Resume it in Monitoring."),
        meter_required: t("Najpierw przypisz licznik poboru z sieci w widoku Monitorowanie.", "Bind a grid import meter in Monitoring first."),
        import_meter_required: t("Wybrane źródło nie jest licznikiem poboru z sieci (kWh).", "Selected source is not a grid import energy meter."),
        observer_disabled: t("Włącz tryb monitorowania w opcjach integracji HA.", "Enable monitoring mode in HA integration options."),
      };
      add(card, "p", reasons[state.reason] || t("Prognoza niedostępna dla bieżącego źródła.", "Forecast unavailable for the current source."), "action-note");
      return;
    }

    const latest = state.latest;
    if (!latest) {
      add(card, "p", t(
        "Brak zapisanej prognozy. Kliknij „Oblicz prognozę na jutro”, aby wykonać pierwszą lokalną analizę.",
        "No archived forecast yet. Click “Generate tomorrow’s forecast” to run the first local analysis.",
      ), "action-note");
    } else if (latest.status === "insufficient_history") {
      add(card, "p", t(
        `Zbyt krótka historia: ${latest.input_days_used}/${latest.required_days} pełnych dób (pominięto: ${latest.input_days_skipped}). Nie podstawiamy zer ani domyślnego zużycia.`,
        `Insufficient history: ${latest.input_days_used}/${latest.required_days} complete days (skipped: ${latest.input_days_skipped}). No zeros or defaults are substituted.`,
      ), "action-note");
    } else {
      const grid = add(card, "div", "", "ehx-grid-cards");
      for (const [label, value] of [
        [t("Prognoza (dzień docelowy)", "Forecast (target day)"), `${latest.target_date} · ${fmtVal(latest.predicted_kwh)}`],
        [t("Pochodzenie obliczenia", "Executor / origin"), latest.origin === "worker_pc" ? t("Worker PC", "PC Worker") : t("Lokalnie (Core)", "Local (Core)")],
        [t("Wystawiono / odcięcie", "Issued / cutoff"), `${fmtTime(latest.issued_at)} / ${fmtTime(latest.data_cutoff)}`],
        [t("Użyte / pominięte doby", "Used / skipped days"), `${latest.input_days_used} / ${latest.input_days_skipped}`],
        [t("Baza: ostatnia pełna doba", "Baseline: last complete day"), fmtVal(latest.baselines?.last_qualified_day)],
        [t("Baza: ten sam dzień tygodnia", "Baseline: same weekday"), fmtVal(latest.baselines?.same_weekday)],
      ]) {
        const tile = add(grid, "div", "", "ehx-kpi-card");
        add(tile, "span", label, "muted");
        add(tile, "strong", value);
      }
      if (Array.isArray(latest.hourly_profile_kwh) && latest.hourly_profile_kwh.length === 24) {
        const det = add(card, "details", "", "ehx-details-box");
        add(det, "summary", t("Profil godzinowy (24 h · dane godzinowe obecne)", "Hourly profile (24 h · hourly data present)"));
        const tbl = add(det, "table");
        const h = add(add(tbl, "thead"), "tr");
        add(h, "th", t("Godzina", "Hour"));
        add(h, "th", "kWh");
        add(h, "th", t("Próbki (dni)", "Samples (days)"));
        const tb = add(tbl, "tbody");
        for (const slot of latest.hourly_profile_kwh) {
          const tr = add(tb, "tr");
          add(tr, "td", `${String(slot.hour).padStart(2, "0")}:00`);
          add(tr, "td", slot.predicted_kwh);
          add(tr, "td", String(slot.sample_days));
        }
      } else {
        add(card, "p", t(
          "Profil godzinowy niedostępny: brak wystarczającej liczby pełnych dób z rozkładem godzinowym. Nie dzielimy sumy dobowej sztucznie.",
          "Hourly profile unavailable: insufficient complete days with hourly data. Daily totals are never split artificially.",
        ), "muted");
      }
    }

    const evalGrid = add(card, "div", "", "ehx-grid-cards");
    renderMetricsTable(evalGrid, t("Jakość wydanych prognoz (as-issued)", "As-issued forecast accuracy"), state.as_issued_accuracy);
    renderMetricsTable(evalGrid, t("Rekonstrukcja wsteczna (retrospective)", "Retrospective reconstruction"), state.retrospective_accuracy);
  }

  await load();
}
