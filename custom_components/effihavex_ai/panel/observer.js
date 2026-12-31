// Single-source commissioning. HA owns identity, authorization and aggregation.
// Display reported intervals without spreading a daily delta over missing hours.
const AC_ROLES = ["import", "generation", "discharge", "load", "export", "charge", "losses"];

// The signed residual comes from the same closed day as the seven branches.
// Check it independently and keep any rounding difference as a separate slot.
export function reconciledBranches(report) {
  if (report?.status !== "complete" || report.unit !== "kWh" || !Array.isArray(report.rows) ||
      report.rows.length !== AC_ROLES.length || !Number.isFinite(report.residual) || Math.abs(report.residual) > 0.001) return null;
  const sources = [], targets = [];
  for (const role of AC_ROLES) {
    const row = report.rows.find(r => r?.role === role);
    if (!row) return null;
    if (row.reason === "absent" && !["import", "load"].includes(role) && (row.value == null || row.value === 0)) continue;
    if (row.reason || row.coverage !== 1 || !Number.isFinite(row.value) || row.value < 0) return null;
    const group = ["import", "generation", "discharge"].includes(role) ? sources : targets;
    group.push({ role, value: row.value });
  }
  const sum = group => group.reduce((a, r) => a + r.value, 0);
  const input = sum(sources), output = sum(targets);
  if (!Number.isFinite(input + output) ||
      Math.abs(input - output - report.residual) > 8 * Number.EPSILON * Math.max(input, output)) return null;
  if (report.residual) (report.residual > 0 ? targets : sources).push({ role: "residual", value: Math.abs(report.residual) });
  return { sources, targets };
}

export function mount({ root, call, signal, lang, zone, view, viewLabel, loadCharts }) {
  if (signal.aborted) return;
  const t = (pl, en) => lang === "pl" ? pl : en;
  const unavailable = t("Brak danych", "Unavailable");
  const values = new Intl.NumberFormat(lang, { maximumSignificantDigits: 12 });
  const fmt = (v, unit) => Number.isFinite(v) ? values.format(v) + " " + unit : unavailable;
  const percent = (v) => Number.isFinite(v) ? values.format(v * 100) + "%" : unavailable;
  const instant = (v, timeZone = zone) => Number.isFinite(Date.parse(v)) ?
    new Date(v).toLocaleString(lang, { timeZone, dateStyle: "short", timeStyle: "short" }) : unavailable;
  const metrics = {
    import: t("Pobór z sieci", "Grid import"), export: t("Oddanie do sieci", "Grid export"),
    net: t("Bilans netto", "Net energy"), power: t("Moc chwilowa", "Instantaneous power"),
    temperature: t("Temperatura", "Temperature"),
  };
  const causes = {
    missing: t("Brak źródła. Sprawdź rejestr HA i potwierdź nowe przypisanie.", "Source missing. Check the HA registry and confirm a new binding."),
    unit_changed: t("Zmieniła się jednostka. Sprawdź czujnik i ponownie zapisz przypisanie.", "Unit changed. Check the sensor and confirm the binding again."),
    unavailable: t("Brak odczytu. Sprawdź stan czujnika w HA.", "Reading unavailable. Check sensor state in HA."),
    invalid: t("Błędna wartość. Sprawdź dane źródłowe w HA.", "Invalid value. Check the source in HA."),
    unconfirmed: t("Tożsamość niepotwierdzona. Sprawdź urządzenie i ponownie je przypisz.", "Unconfirmed identity. Check the device and bind it again."),
    paused: t("Obserwacja wstrzymana. Wznów ją, aby odczytać dane.", "Observation paused. Resume to read data."),
    recorder_unavailable: t("Recorder niedostępny. Sprawdź jego stan w HA.", "Recorder unavailable. Check its status in HA."),
    recorder_excluded: t("Recorder pomija tę encję. Wybierz rejestrowany czujnik.", "Recorder excludes this entity. Select a recorded sensor."),
    query_failed: t("Nie udało się odczytać historii. Sprawdź Recorder i ponów test.", "History query failed. Check Recorder and retry."),
    no_history: t("Brak próbek. Sprawdź historię encji i okres przechowywania w HA.", "No samples. Check HA history and retention."),
    missing_start: t("Brak odczytu początkowego. Sprawdź zapis o północy.", "No opening reading. Check the midnight record."),
    missing_end: t("Brak odczytu końcowego. Sprawdź zapis o następnej północy.", "No closing reading. Check the next midnight record."),
    sample_gap: t("Przerwa w próbkach. Sprawdź ciągłość historii w HA.", "Sample gap. Check continuity in HA history."),
    invalid_sample: t("Niepoprawna próbka. Sprawdź historię źródła w HA.", "Invalid sample. Inspect HA source history."),
    ambiguous_reset: t("Niewyjaśniony spadek licznika. Sprawdź reset lub wymianę urządzenia.", "Unexplained decrease. Check for a reset or replacement."),
    replacement: t("Możliwa wymiana licznika. Sprawdź ciągłość numeracji w HA.", "Possible meter replacement. Check counter continuity in HA."),
    incompatible_metadata: t("Niezgodne metadane. Sprawdź klasę i jednostki czujnika.", "Metadata mismatch. Check sensor class and units."),
    too_many_samples: t("Zbyt wiele próbek. Wybierz krótszy okres.", "Too many samples. Select a shorter period."),
    partial_coverage: t("Wynik częściowy. Sprawdź brakujące okresy w historii HA.", "Partial coverage. Check missing periods in HA history."),
    sparse_distribution: t("Zbyt mało próbek do rozkładu godzinowego. Porównaj stan licznika na granicach doby.", "Too few readings for an hourly profile. Compare the day’s boundary readings."),
  };
  const reason = key => Object.hasOwn(causes, key) ? causes[key] :
    t("Sprawdź dane źródła w HA i ponów test.", "Check the source data in HA and retry.");
  function add(parent, tag, text = "", cls = "", id = "") {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    if (id) node.id = "observer-" + id;
    parent.append(node);
    return node;
  }
  function button(parent, id, label, action, cls = "") {
    const b = add(parent, "button", label, cls, id);
    b.type = "button";
    b.onclick = action;
    return b;
  }
  let state = null, busy = false, draft = false, balanceDraft = false;
  root.hidden = false;
  const card = add(root, "section", "", "card observer");
  const header = add(card, "div", "", "section-head");
  const title = add(header, "h2", t("Obserwacja · tylko odczyt", "Observation · read only"));
  title.id = "observer-title";
  card.setAttribute("aria-labelledby", title.id);
  const pause = button(header, "pause", "", () => run("pause", { paused: !state.paused, revision: state.revision }));
  pause.hidden = true;
  const notice = add(card, "p", "", "action-note", "status");
  notice.setAttribute("role", "status");
  const body = add(card, "div", "", "body");
  const message = (text, error = false) => {
    notice.hidden = !text;
    notice.className = error ? "feedback error" : "action-note";
    notice.textContent = text;
  };

  function editor(box) {
    const form = add(box, "form");
    const fields = add(form, "div", "", "observer-fields");
    const select = (name, label) => {
      const field = add(add(fields, "label", label), "select", "", "", name);
      field.required = true;
      return field;
    };
    const source = select("source", t("1. Czujnik Home Assistant", "1. Home Assistant sensor"));
    const metric = select("metric", t("2. Wielkość i kierunek", "2. Quantity and direction"));
    const unit = select("unit", t("3. Jednostka źródła", "3. Source unit"));
    const preview = add(form, "p", "", "action-note", "preview");
    preview.setAttribute("aria-live", "polite");
    const replaceLabel = add(form, "label", "", "toggle");
    const replace = add(replaceLabel, "input", "", "", "replace");
    replace.type = "checkbox";
    add(replaceLabel, "span", t("Potwierdzam zastąpienie poprzedniego przypisania.", "I confirm replacement of the previous binding."));
    replaceLabel.hidden = !state.binding;
    replace.required = !!state.binding;
    const actions = add(form, "div", "", "actions");
    const save = add(actions, "button", t("Zapisz przypisanie", "Save binding"), "primary", "save");
    save.type = "submit";
    if (state.binding) button(actions, "cancel", t("Anuluj", "Cancel"), () => {
      draft = false;
      render();
    });
    source.add(new Option(t("Wybierz źródło", "Select source"), ""));
    for (const item of state.sources) {
      source.add(new Option([item.name, item.entity_id, item.unit].filter(Boolean).join(" · "), item.entity_id));
    }
    const selected = () => state.sources.find(item => item.entity_id === source.value);
    const validate = () => {
      const item = selected();
      save.disabled = !item || !Number.isFinite(item.value) || !item.metrics.includes(metric.value) || item.unit !== unit.value ||
        (replace.required && !replace.checked);
    };
    source.onchange = () => {
      const item = selected();
      draft = !!item || !!state.binding;
      replace.checked = false;
      metric.replaceChildren();
      unit.replaceChildren();
      metric.disabled = unit.disabled = !item;
      if (item) {
        if (item.metrics.length > 1) metric.add(new Option(t("Wskaż kierunek", "Select direction"), ""));
        for (const m of item.metrics) if (Object.hasOwn(metrics, m)) metric.add(new Option(metrics[m], m));
        unit.add(new Option(item.unit, item.unit));
        preview.textContent = t("Podgląd HA · ", "HA preview · ") + fmt(item.value, item.unit)
          + (!Number.isFinite(item.value) ? " · " + reason("unavailable")
            : item.metrics.length > 1 ? t(" · Potwierdź kierunek na podstawie dokumentacji czujnika.", " · Confirm the direction against the sensor documentation.") : "");
      } else {
        metric.add(new Option(t("Po wyborze czujnika", "Select sensor first"), ""));
        unit.add(new Option(t("Z Home Assistant", "From Home Assistant"), ""));
        preview.textContent = state.sources.length
          ? t("Wybierz jeden licznik energii, czujnik mocy lub temperatury. Historia pozostanie w HA.",
              "Select one energy meter, power or temperature sensor. History stays in HA.")
          : t("Brak zgodnych źródeł. Sprawdź klasę, jednostkę i rejestr czujników w HA.",
              "No compatible sources. Check sensor class, unit and registry in HA.");
      }
      validate();
    };
    metric.onchange = unit.onchange = () => { replace.checked = false; validate(); };
    replace.onchange = validate;
    source.onchange();
    form.onsubmit = event => {
      event.preventDefault();
      validate();
      if (!save.disabled) run("save", { entity_id: source.value, metric: metric.value,
        unit: unit.value, revision: state.revision, ...(state.binding ? { replace: true } : {}) });
    };
  }

  function balanceEditor() {
    const report = state.balance;
    const labels = {
      import: metrics.import, export: metrics.export, generation: t("Produkcja", "Generation"),
      discharge: t("Rozładowanie", "Discharge"), charge: t("Ładowanie", "Charge"),
      load: t("Odbiorniki", "End uses"), losses: t("Straty AC", "AC losses"), residual: t("Różnica", "Residual"),
    };
    const details = add(body, "details", "", "ehx-details-box", "balance");
    add(details, "summary", t("Bilans AC za wczoraj · opcjonalnie", "Yesterday’s AC balance · optional"));
    add(details, "p", t(
      "Przypisz oddzielne liczniki energii po stronie AC. Pomiń nieznane gałęzie. Brak gałęzi zaznacz tylko wtedy, gdy rzeczywiście jej nie ma.",
      "Use separate cumulative AC energy meters. Leave unknown branches unmapped. Mark a branch absent only when it does not exist."), "action-note");
    add(details, "p", labels.import + " · " + state.binding.entity_id);
    const form = add(details, "form");
    const fields = add(form, "div", "", "fields");
    const meters = state.sources.filter(s => s.metrics.includes("import") && s.entity_id !== state.binding.entity_id);
    const picks = {};
    for (const role of AC_ROLES.slice(1)) {
      const field = picks[role] = add(add(fields, "label", labels[role]), "select", "", "", "balance-" + role);
      field.add(new Option(t("Nieznane", "Unmapped"), ""));
      if (role !== "load") field.add(new Option(t("Gałąź nie występuje", "Branch absent"), "absent"));
      for (const item of meters) field.add(new Option(item.entity_id + " · " + item.unit, item.entity_id));
      const chosen = state.balance_sources?.[role];
      if (chosen) {
        field.value = chosen;
        if (field.selectedIndex < 0) {
          field.add(new Option(t("Sprawdź utracone źródło", "Review missing source"), "missing"));
          field.value = "missing";
        }
      }
    }
    const label = add(form, "label", "", "toggle");
    const confirm = add(label, "input", "", "", "balance-confirm");
    confirm.type = "checkbox";
    add(label, "span", t(
      "Potwierdzam wspólną granicę AC i rozłączne liczniki. Nie sumuję liczników z ich podlicznikami. Odbiorniki nie obejmują ładowania. Straty obejmują tylko stronę AC.",
      "I confirm a common AC boundary and non-overlapping meters. I never add parent meters and submeters. End uses exclude charging. Losses cover the AC side only."));
    const help = add(form, "p", "", "action-note");
    help.setAttribute("role", "status");
    const runBtn = add(form, "button", t("Zapisz i oblicz bilans", "Save and calculate balance"), "primary", "balance-run");
    runBtn.type = "submit";
    const validate = () => {
      const ids = Object.values(picks).map(s => s.value).filter(v => v && v !== "absent");
      const conflict = ids.includes("missing") || new Set(ids).size !== ids.length;
      help.textContent = conflict ? t("Wybierz dostępny licznik tylko raz.", "Use each available meter only once.")
        : !picks.load.value ? t("Pełny bilans wymaga pomiaru odbiorników.", "A complete balance requires an end-use reading.") : "";
      runBtn.disabled = conflict || !confirm.checked;
    };
    form.onchange = event => {
      if (event.target !== confirm) confirm.checked = false;
      balanceDraft = true;
      validate();
    };
    validate();
    form.onsubmit = event => {
      event.preventDefault();
      validate();
      if (runBtn.disabled) return;
      const sources = Object.fromEntries(Object.entries(picks).map(([role, field]) => [role, field.value]));
      run("balance", { revision: state.revision, confirmed: true, sources });
    };
    if (!Array.isArray(report?.rows)) return;
    const result = add(details, "section", "", "", "balance-result");
    const branches = reconciledBranches(report);
    const status = branches ? t("Uzgodniony", "Reconciled") : report.status === "incomplete"
      ? t("Niepełny · sprawdź przypisania i pokrycie", "Incomplete · check mappings and coverage")
      : t("Niespójny · sprawdź kierunki i zakres liczników", "Inconsistent · check meter directions and boundaries");
    add(result, "h3", report.date + " · " + status);
    add(result, "p", t("Różnica wpływów i rozchodów", "Inflow minus outflow") + " · " + fmt(report.residual, report.unit));
    add(result, "p", t("Import + produkcja + rozładowanie − odbiorniki − eksport − ładowanie − straty. Tolerancja ±0,001 kWh.",
      "Import + generation + discharge − end uses − export − charge − losses. Tolerance ±0.001 kWh."), "muted");
    const table = add(result, "table");
    const header = add(add(table, "thead"), "tr");
    for (const v of [t("Gałąź", "Branch"), report.unit, t("Pokrycie", "Coverage")]) add(header, "th", v);
    const rows = add(table, "tbody");
    for (const row of report.rows) {
      const tr = add(rows, "tr");
      add(tr, "td", labels[row.role]);
      add(tr, "td", row.reason === "absent" ? "—" : Number.isFinite(row.value) ? String(row.value) : "—");
      add(tr, "td", row.reason === "absent" ? t("Nie występuje", "Absent")
        : row.reason === "unmapped" ? t("Nie przypisano", "Unmapped")
        : [percent(row.coverage), row.reason && reason(row.reason)].filter(Boolean).join(" · "));
    }
    if (!branches || !branches.sources.some(item => item.value > 0)) return;
    const describe = ({ role, value }) => ({ label: labels[role], value });
    loadCharts().then(charts => {
      if (signal.aborted || !result.isConnected || !charts?.renderSankeySvg) return;
      result.append(charts.renderSankeySvg({ sources: branches.sources.map(describe),
        targets: branches.targets.map(describe), unit: report.unit, lang }));
    });
  }

  function drawChart(report, chart) {
    chart.tabIndex = -1;
    const days = report.days;
    const temp = report.metric === "temperature";
    const caption = temp ? t("Średnia z próbek", "Sample mean") : report.metric === "power"
      ? t("Energia z pomiaru mocy", "Energy from power") : metrics[report.metric];
    const top = add(chart, "div", "", "observer-summary");
    const selection = add(top, "div");
    const label = add(selection, "h3");
    const total = add(selection, "strong", "", "", "total");
    const coverage = add(top, "p", "", "muted", "coverage");
    const periodSummary = add(chart, "p", "", "action-note", "period-summary");
    periodSummary.hidden = true;
    const graph = add(chart, "div", "", "observer-plot");
    const boundary = add(chart, "section", "", "observer-boundary", "boundary");
    const explanation = add(chart, "p", "", "action-note");
    const evidence = add(chart, "details", "", "ehx-details-box", "evidence");
    add(evidence, "summary", t("Jak obliczono wynik?", "How was this calculated?"));
    const facts = add(evidence, "div");
    const allDays = days.length > 1;
    if (allDays) {
      graph.classList.add("month");
      const ps = report.period_summary;
      if (ps && typeof ps === "object") {
        const isMean = ps.aggregation === "mean";
        const ratio = `${ps.measured_days}/${ps.total_days}`;
        if (ps.label_kind === "unavailable" || ps.value == null) {
          periodSummary.textContent = t(
            `Brak wiarygodnych dni w okresie (${ratio} dni z wynikiem).`,
            `No reliable days in period (${ratio} days with a result).`,
          );
        } else if (ps.partial) {
          periodSummary.textContent = isMean
            ? t(
                `Średnia częściowa (${ratio} dni, ${ps.complete_days} pełnych): ${fmt(ps.value, ps.unit)} · ${ps.missing_days} dni bez wyniku (nie jest to pełny okres).`,
                `Partial mean (${ratio} days, ${ps.complete_days} complete): ${fmt(ps.value, ps.unit)} · ${ps.missing_days} missing days (not a complete period).`,
              )
            : t(
                `Suma częściowa (${ratio} dni, ${ps.complete_days} pełnych): ${fmt(ps.value, ps.unit)} · ${ps.missing_days} dni bez wyniku (nie jest to pełny okres).`,
                `Partial sum (${ratio} days, ${ps.complete_days} complete): ${fmt(ps.value, ps.unit)} · ${ps.missing_days} missing days (not a complete period).`,
              );
        } else {
          periodSummary.textContent = isMean
            ? t(`Średnia za okres (${ratio} pełnych dni): ${fmt(ps.value, ps.unit)}.`, `Period mean (${ratio} complete days): ${fmt(ps.value, ps.unit)}.`)
            : t(`Suma za okres (${ratio} pełnych dni): ${fmt(ps.value, ps.unit)}.`, `Period sum (${ratio} complete days): ${fmt(ps.value, ps.unit)}.`);
        }
        periodSummary.hidden = false;
      }
    }
    const title = day => [day.date, fmt(day.value, day.unit), percent(day.coverage)].join(" · ");
    const select = day => {
      label.textContent = [caption, day.date, day.coverage < 1 && day.value != null
        ? t("wynik częściowy", "partial result") : ""].filter(Boolean).join(" · ");
      total.textContent = fmt(day.value, day.unit);
      total.dataset.value = day.value == null ? "" : String(day.value);
      const measured = days.filter(d => d.value != null).length;
      coverage.textContent = [temp ? t("Godziny z próbką", "Hours with samples") : t("Pokrycie doby", "Day coverage"),
        percent(day.coverage), allDays ? t(`Dni z wynikiem ${measured}/${days.length}`, `Days with a result ${measured}/${days.length}`) : "",
        report.timezone].filter(Boolean).join(" · ");
      for (const point of graph.querySelectorAll("button")) point.setAttribute("aria-pressed", String(point.dataset.date === day.date));
      const issue = day.reason || (day.value == null ? report.reason || "no_history" : null);
      const sparse = day.quality_flags.includes("sparse_distribution");
      boundary.replaceChildren();
      const hasBalance = state.balance?.date === day.date;
      boundary.hidden = hasBalance || !["energy-flow", "export-center"].includes(view) || report.boundary !== "site" ||
        !["import", "export"].includes(report.metric) || day.unit !== "kWh" || !Number.isFinite(day.value) ||
        day.value < 0 || day.coverage !== 1 || !!day.reason;
      if (!boundary.hidden) {
        const incoming = report.metric === "import";
        const line = add(boundary, "div", "", "observer-crossing");
        const grid = t("Sieć", "Grid");
        const point = t("Granica pomiaru", "Meter boundary");
        add(line, "span", incoming ? grid : point);
        const crossing = add(line, "strong", fmt(day.value, day.unit));
        crossing.dataset.value = String(day.value);
        if (day.value > 0) crossing.append(" →");
        add(line, "span", incoming ? point : grid);
        const residual = incoming ? t("Import bez przypisania do odbiorników", "Import with no end-use allocation")
          : t("Eksport bez przypisania do źródeł", "Export with no source allocation");
        add(boundary, "p", residual + " · " + fmt(day.value, day.unit) + ". " + t(
          "Brak wspólnych danych o drugim kierunku, produkcji, zużyciu, zmianie stanu magazynu i stratach. Bilans domu pozostaje nieznany.",
          "No common readings for the opposite direction, generation, consumption, storage change and losses. Whole-site balance remains unknown."), "muted");
      }
      explanation.textContent = [issue && reason(issue), sparse && reason("sparse_distribution"),
        !hasBalance && boundary.hidden && day.value != null && !temp && report.metric !== "power" && t(
          "Jeden licznik. Bez pozostałych pomiarów nie można ustalić bilansu całego domu.",
          "One meter. A whole-home balance requires additional measurements.")].filter(Boolean).join(" ");
      explanation.hidden = !explanation.textContent;
      facts.replaceChildren();
      const info = add(facts, "dl", "", "diff");
      const field = (name, value) => {
        const row = add(info, "div");
        add(row, "dt", name);
        add(row, "dd", value || unavailable);
      };
      field(t("Wynik", "Result"), day.value == null ? null : String(day.value) + " " + day.unit);
      field(t("Przedział [od, do)", "Window [from, to)"), day.start + " – " + day.end);
      field(t("Odczyt historii", "History queried"), instant(report.queried_at, report.timezone));
      field(t("Granica pomiaru", "Measurement boundary"), report.boundary === "site" ? t("Dom", "Site") : t("Czujnik", "Sensor"));
      field(t("Źródło danych", "Data source"), day.source_type === "history" ? t("Historia HA", "HA history")
        : day.source_type === "statistics" ? t("Statystyki HA", "HA statistics") : null);
      field(t("Jednostki", "Units"), report.source_unit + " → " + report.unit);
      field(t("Pochodzenie", "Provenance"), day.provenance === "calculated" ? t("Obliczenie", "Calculated")
        : day.provenance === "estimated" ? t("Oszacowanie", "Estimated") : null);
      const methods = {
        counter_delta: t("Różnica wskazań licznika", "Counter delta"),
        hourly_counter_delta: t("Różnice godzinowe ze statystyk", "Hourly statistics deltas"),
        sample_mean: t("Średnia z próbek", "Sample mean"),
        hourly_mean: t("Średnie godzinowe ze statystyk", "Hourly statistics means"),
        left_hold_900s: t("Stała moc od początku przedziału, przerwy do 15 min", "Power held from interval start, gaps up to 15 min"),
      };
      field(t("Metoda", "Method"), methods[day.estimation_method]);
      field(t("Pokrycie historii surowej", "Raw history coverage"), percent(day.raw_coverage));
      field(t("Niepewność", "Uncertainty"), fmt(day.uncertainty, day.unit));
      if (day.quality_flags.length) field(t("Flagi jakości", "Quality flags"), day.quality_flags.join(" · "));
      if (!temp && report.metric !== "power" && day.value != null) add(facts, "p", t(
        "Kolejna północ wyznacza koniec doby. Wartości licznika nie są sumowane.",
        "The next midnight closes the day. Counter readings are never added together."));
      if (day.points.length) {
        const table = add(facts, "table");
        const header = add(add(table, "thead"), "tr");
        for (const h of [t("Od", "From"), t("Do", "To"), day.unit]) add(header, "th", h);
        const rows = add(table, "tbody");
        for (const point of day.points) {
          const tr = add(rows, "tr");
          for (const v of [point.start, point.end]) {
            const cell = add(tr, "td", instant(v, report.timezone));
            cell.title = v;
          }
          add(tr, "td", point.value == null ? "—" : values.format(point.value));
        }
      }
    };
    // A real zero is marked at the baseline. Missing intervals have no bar.
    const magnitudes = days.flatMap(d => Number.isFinite(d.value) ? [d.value] : []);
    const low = Math.min(0, ...magnitudes), high = Math.max(0, ...magnitudes);
    const scale = 100 / (high - low || 1);
    for (const day of days) {
      const col = button(graph, "", "", () => select(day));
      col.title = title(day);
      col.setAttribute("aria-label", title(day));
      col.dataset.date = day.date;
      col.dataset.value = day.value == null ? "" : String(day.value);
      if (!allDays && day.value != null && day.points.length > 1) {
        // Draw only the returned intervals, at their real UTC offsets. Never
        // imply an hourly profile when only two boundary deltas are known.
        const ranges = add(col, "span", "", "observer-intervals");
        const labels = day.points.map(point => point.value).filter(Number.isFinite);
        const minimum = Math.min(0, ...labels), maximum = Math.max(0, ...labels);
        const from = Date.parse(day.start), length = Date.parse(day.end) - from;
        const ratio = 100 / (maximum - minimum || 1);
        for (const point of day.points) {
          if (!Number.isFinite(point.value)) continue;
          const bar = add(ranges, "span", "", "observer-bar");
          bar.style.left = (100 * (Date.parse(point.start) - from) / length) + "%";
          bar.style.width = (100 * (Date.parse(point.end) - Date.parse(point.start)) / length) + "%";
          bar.style.bottom = ((Math.min(point.value, 0) - minimum) * ratio) + "%";
          bar.style.height = (Math.abs(point.value) * ratio) + "%";
          bar.title = [instant(point.start, report.timezone), instant(point.end, report.timezone), fmt(point.value, day.unit)].join(" · ");
          if (day.points.length <= 3 && Math.abs(point.value) * ratio > 35) bar.textContent = fmt(point.value, day.unit);
        }
      } else if (day.value != null) {
        const track = add(col, "span", "", "observer-track");
        const bar = add(track, "span", "", "observer-bar");
        bar.style.bottom = ((Math.min(day.value, 0) - low) * scale) + "%";
        bar.style.height = (Math.abs(day.value) * scale) + "%";
        if (day.coverage < 1) bar.dataset.partial = "true";
      } else {
        add(col, "span", "—", "observer-track");
      }
      add(col, "small", allDays ? day.date.slice(8) : title(day));
    }
    if (allDays) add(chart, "small", [days[0].date, days.at(-1).date, t("Wybierz dzień. Kreska oznacza brak wyniku.", "Select a day. A dash means unavailable.")].join(" · "), "muted");
    select(days.at(-1));
  }

  function render() {
    body.replaceChildren();
    balanceDraft = false;
    const { binding, history, paused } = state;
    if (!state.enabled) {
      pause.hidden = true;
      add(body, "p", t("Obserwacja rzeczywistych danych wymaga trybu monitorowania w opcjach integracji HA.",
        "To observe real measurements, select monitoring mode in HA integration options."));
      return;
    }
    pause.hidden = false;
    pause.textContent = paused ? t("Wznów obserwację", "Resume observation") : t("Wstrzymaj obserwację", "Pause observation");
    const status = add(body, "div", "", "observer-summary");
    const live = add(status, "div");
    add(live, "h3", "L0 · " + (paused ? t("Pauza", "Paused") : binding ? metrics[binding.metric] :
      t("Przypisz pierwszy czujnik", "Bind your first sensor")));
    if (paused) add(live, "p", causes.paused);
    if (binding) {
      add(live, "strong", paused || binding.issue ? unavailable : fmt(binding.value, binding.unit), "", "live");
      add(live, "p", binding.entity_id + " · " + binding.unit, "muted");
      if (!paused && binding.issue) add(live, "p", reason(binding.issue), "action-note");
      if (!paused) button(status, "edit", t("Zmień źródło", "Change source"), () => {
        draft = true;
        render();
        root.querySelector("#observer-source").focus();
      });
    }
    if (!paused && (!binding || draft)) editor(body);
    if (!paused && binding && !binding.issue && !draft) {
      if (binding.metric === "temperature") add(body, "p", t(
        "Historia temperatury jest niezależna od energii. Wykres energii wymaga licznika lub czujnika mocy.",
        "Temperature history is independent of energy. An energy chart requires a meter or power sensor."), "action-note");
      const controls = add(body, "div", "", "observer-actions");
      button(controls, "day", t("Sprawdź wczoraj", "Check yesterday"), () => run("history", { days: 1 }), "primary");
      button(controls, "week", t("7 dni", "7 days"), () => run("history", { days: 7 }));
      button(controls, "month", t("Jakość · 30 dni", "Quality · 30 days"), () => run("history", { days: 30 }));
      if (history && history.days.length) {
        const chart = add(body, "section", "", "", "chart");
        button(controls, "jump", t("Przejdź do wykresu", "Go to chart"), () => {
          chart.focus();
          chart.scrollIntoView({ block: "nearest" });
        });
        drawChart(history, chart);
      } else {
        add(body, "p", history?.reason ? reason(history.reason) : t(
          "Wybierz okres, aby sprawdzić historię zakończonych dób w strefie HA.",
          "Choose a period to check completed days in the HA time zone."), "muted");
      }
    }
    if (!paused && !draft && view === "energy-flow" && binding?.metric === "import" && !binding.issue) balanceEditor();
    const ready = add(body, "details", "", "ehx-details-box", "readiness");
    add(ready, "summary", t("Gotowość i diagnostyka", "Readiness and diagnostics") + " · EffiHavex " +
      (state.version || unavailable) + " · Core " + (state.core_version || unavailable));
    const list = add(ready, "dl", "", "diff");
    const item = (name, text) => {
      const row = add(list, "div");
      add(row, "dt", name);
      add(row, "dd", text);
    };
    item(t("Ostatni poprawny odczyt", "Last successful input"), instant(state.last_input));
    item(t("Historia", "History"), history?.days?.length
      ? [history.days.at(-1).date, percent(history.days.at(-1).coverage), history.unit].join(" · ")
      : t("Brak wyniku. Przypisz czujnik i sprawdź wczoraj.", "No report. Bind a source and check yesterday."));
    item(t("Zadania oczekujące", "Pending jobs"), String(state.pending ?? unavailable));
    item(t("Opcjonalny silnik", "Optional worker"), state.worker_trial_configured
      ? t("Próba ręczna w widoku „Zasoby i silnik obliczeń”. Obserwacja działa lokalnie.",
          "Manual trial under Resources & compute. Observation runs locally.") : state.worker === "disconnected"
      ? t("Odłączony. Obserwacja działa lokalnie.", "Disconnected. Observation runs locally.") : state.worker || unavailable);
    item(t("Dostępne moduły", "Available modules"), state.modules?.map(viewLabel).filter(Boolean).join(", ") || unavailable);
    item(t("Ostatni błąd", "Last error"), state.last_error ? reason(state.last_error) : t("Nie zgłoszono", "None reported"));
    button(body, "export", t("Pobierz raport L0 bez identyfikatorów", "Download redacted L0 report"), () => run("export"));
  }

  async function run(command, fields, quiet = false) {
    if (busy || signal.aborted || (quiet && (draft || balanceDraft || state?.paused))) return;
    busy = true;
    if (!quiet) {
      body.inert = true;
      pause.disabled = true;
      message(command === "history" ? t("Odczyt historii HA…", "Reading HA history…") : t("Ładowanie…", "Loading…"));
    }
    try {
      const result = await call(command, fields);
      if (signal.aborted) return;
      if (command === "export") {
        // A separate server-side allowlist owns the content. Never serialize the panel state.
        if (!result || typeof result !== "object") throw new Error("export");
        const shown = state.history?.days;
        const exported = result.history?.days;
        const shownSum = state.history?.period_summary;
        const exportedSum = result.history?.period_summary;
        const sameSummary = !shownSum && !exportedSum || (
          shownSum?.measured_days === exportedSum?.measured_days &&
          shownSum?.complete_days === exportedSum?.complete_days &&
          shownSum?.partial === exportedSum?.partial &&
          shownSum?.value === exportedSum?.value &&
          shownSum?.label_kind === exportedSum?.label_kind
        );
        if (!sameSummary || shown?.length !== exported?.length || shown?.some((day, i) =>
          ["date", "value", "unit", "coverage", "reason", "source_type"].some(k => day[k] !== exported[i][k]))) {
          message(t("Raport się zmienił. Odśwież widok i sprawdź okres przed pobraniem.",
            "The report changed. Refresh and check the period before downloading."), true);
          return;
        }
        const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }));
        const link = document.createElement("a");
        link.href = url;
        link.download = "effihavex-l0.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        message(t("Raport przygotowany. Sprawdź go przed udostępnieniem.", "Report prepared. Review before sharing."));
        return;
      }
      if (command === "history") {
        if (result.schema_version !== 1 || result.source_id !== state.binding?.source_id ||
            result.metric !== state.binding.metric || !Array.isArray(result.days)) throw new Error("history");
        state.history = result;
        state.balance = null;
        state.last_error = result.reason;
      } else {
        if (!Array.isArray(result?.sources) || typeof result.paused !== "boolean") throw new Error("dashboard");
        if (quiet && (draft || balanceDraft)) return;
        if (quiet && state && result.revision === state.revision && result.paused === state.paused &&
            result.binding && result.binding.entity_id === state.binding?.entity_id &&
            result.binding.source_id === state.binding?.source_id && !result.binding.issue && !state.binding.issue &&
            result.last_error === state.last_error && result.pending === state.pending && result.worker === state.worker &&
            result.worker_trial_configured === state.worker_trial_configured &&
            result.history?.end === state.history?.end && result.history?.queried_at === state.history?.queried_at &&
            result.balance?.date === state.balance?.date && result.balance?.status === state.balance?.status) {
          state = result;
          root.querySelector("#observer-live").textContent = fmt(result.binding.value, result.binding.unit);
          root.querySelector("#observer-readiness dd").textContent = instant(result.last_input);
          message("");
          return;
        }
        state = result;
        draft = false;
      }
      render();
      if (command === "balance") {
        const editor = root.querySelector("#observer-balance");
        if (editor) editor.open = true;
        root.querySelector("#observer-balance-result")?.scrollIntoView({ block: "nearest" });
      }
      message(command === "save" ? t("Przypisanie zapisane. Sprawdź historię.", "Binding saved. Check history.") : "");
    } catch (error) {
      if (signal.aborted) return;
      if (error?.code === "unauthorized" || command === "dashboard") {
        body.replaceChildren();
        pause.hidden = true;
        state = null;
      }
      message(error?.code === "unauthorized" ? t("Wymagany administrator HA.", "HA administrator required.")
        : command === "history" ? causes.query_failed
        : t("Nie udało się potwierdzić danych L0. Odśwież widok i sprawdź źródło.",
            "Could not verify L0 data. Refresh the view and check the source."), true);
    } finally {
      busy = false;
      body.inert = false;
      pause.disabled = false;
    }
  }
  return (quiet = false) => run("dashboard", {}, quiet);
}
