// Drafts belong to one installation mode and one saved set of profiles.
// Only the server's comparison of persisted profiles feeds the ranking.
const plans = ["flat", "G11", "G12", "G12w"];
const fields = ["flat_import_rate", "off_peak_import_rate", "flat_export_rate", "monthly_fixed_charge"];
let editor;

function node(tag, cls, ...children) {
  const el = document.createElement(tag);
  el.className = cls;
  el.append(...children.filter(c => c != null));
  return el;
}

const note = text => node("p", "rates-note", text);
const line = (...items) => node("div", "rates-line", ...items);
const badge = text => node("span", "rates-badge", text);
const label = (name, control) => node("label", "rates-label", name, control);

function button(id, text, click, cls = "btn-secondary") {
  const el = node("button", cls, text);
  el.type = "button";
  el.id = id;
  el.onclick = click;
  return el;
}

function select(id, entries, value) {
  const el = node("select", "");
  el.id = id;
  for (const [key, name, disabled] of entries) {
    const option = new Option(name, key);
    option.disabled = Boolean(disabled);
    el.add(option);
  }
  el.value = value;
  return el;
}

function newDraft(saved) {
  const draft = { activate: false };
  for (const key of fields) {
    const value = saved?.[key];
    draft[key] = value?.entity_id
      ? { source: "entity", entity: value.entity_id, manual: "" }
      : { source: "manual", entity: "", manual: String(value ?? "") };
  }
  return draft;
}

export function renderRates({ data, prefs, lang, go, save }) {
  data = data || {};
  prefs = prefs || {};
  const form = document.getElementById("tariff-form");
  if (!form) return;
  const t = (pl, en) => lang === "pl" ? pl : en;
  const locale = lang === "pl" ? "pl-PL" : "en-GB";
  const fmt = (n, digits = 2) => Number.isFinite(n)
    ? n.toLocaleString(locale, { minimumFractionDigits: digits === 2 ? 2 : 0, maximumFractionDigits: digits })
    : "—";
  const planName = plan => plan === "flat" ? t("Stała", "Flat") : plan;
  const saved = { ...prefs.tariffs };
  const comparison = data.tariff_comparison || {};
  const active = prefs.tariff?.tariff_plan || comparison.active;
  if (prefs.tariff?.tariff_plan) saved[active] = prefs.tariff;
  const storedPlans = plans.filter(p => saved[p]);
  const otherPlans = plans.filter(p => !saved[p]);
  const currency = saved[active]?.tariff_currency || saved[storedPlans[0]]?.tariff_currency;
  const usesExport = Boolean((prefs.meters ?? data.primary_sources)?.export);
  const entities = data.price_entities || [];
  const initial = storedPlans.length === 0 ? prefs.addon_config : null;
  const initialPlan = initial?.tariff_plan || "flat";
  const key = JSON.stringify([data.mode || prefs.mode, active, saved, usesExport]);
  if (editor?.key !== key) {
    editor = {
      key, selected: saved[active] ? active : storedPlans[0] || initialPlan,
      currency: currency || initial?.tariff_currency || data.currency_hint || "",
      drafts: Object.fromEntries(plans.map(p => [p, newDraft(saved[p] || (p === initialPlan ? initial : null))])),
    };
  }
  const state = editor;
  const issues = {
    entity_unavailable: t("Sprawdź odczyt ceny w HA.", "Check the HA price reading."),
    missing_export_rate: t("Uzupełnij cenę eksportu.", "Enter the export rate."),
    incomplete_data: t("Brakuje pełnych danych z miesiąca.", "The month's readings are incomplete."),
    stale: t("Odśwież nieaktualne dane.", "Refresh stale data."),
    unresolved_export: t("Sprawdź przypisanie eksportu.", "Check the export meter selection."),
    unavailable: t("Brak odczytu", "Reading unavailable"),
    invalid: t("Nieprawidłowa cena lub jednostka", "Invalid price or unit"),
  };
  const isStale = data.availability?.state === "stale";
  const caption = t("Profil aktywny", "Active profile");
  const heading = t("Porównanie taryf", "Tariff comparison");
  const editorTitle = t("Profile cenowe", "Price profiles");
  const rows = comparison.rows || [];
  const money = n => Number.isFinite(n) ? fmt(n) + " " + (comparison.currency || currency || "") : "—";
  const complete = r => r && !r.issue && Number.isFinite(r.total);
  const allValid = storedPlans.length >= 2 && !isStale &&
    storedPlans.every(p => complete(rows.find(r => r.plan === p)));
  const best = allValid && comparison.best;
  const tied = allValid && comparison.tied;
  const month = /^\d{4}-(0[1-9]|1[0-2])$/.test(comparison.month)
    ? new Date(comparison.month + "-01T00:00:00Z").toLocaleDateString(locale, {
      month: "long", year: "numeric", timeZone: "UTC",
    }) : "";
  const conclusion = () => {
    if (storedPlans.length < 2) return t("Zapisz dwie taryfy, aby porównać koszty.", "Save two tariffs to compare costs.");
    if (isStale) return issues.stale;
    if (tied) return t("Remis na pierwszym miejscu.", "Tied for the lowest cost.") +
      (comparison.saving > 0 ? t(" Różnica względem aktywnej taryfy ", " Difference from the active tariff ") +
        money(comparison.saving) : "");
    if (!best) return t("Porównanie wymaga kompletnych pomiarów i cen.", "Complete readings and prices are needed.");
    if (best === active) return planName(active) + t(" ma najniższy koszt w symulacji.", " has the lowest simulated cost.");
    const gap = comparison.saving > 0 ? t(" · mniej o ", " · lower by ") + money(comparison.saving) : "";
    return t("Najniższy koszt w symulacji", "Lowest simulated cost") + " · " + planName(best) + gap;
  };

  function choose(plan) {
    state.selected = plan;
    drawForm();
    document.getElementById("tariff_plan").focus();
    form.scrollIntoView({ block: "nearest" });
  }

  function comparisonView() {
    const teaser = document.getElementById("tariff-summary");
    const root = document.getElementById("tariff-ranking");
    const period = [t("Symulacja", "Simulation"), month].filter(Boolean).join(" · ");
    const explanation = t(
      "Zużycie z poprzedniego miesiąca wycenione po obecnych stawkach. Porównanie pomija historyczne zmiany cen.",
      "Last month's usage at current rates. This comparison excludes historical price changes.");
    if (teaser) {
      teaser.classList.toggle("comparison-ready", storedPlans.length >= 2);
      teaser.replaceChildren(node("section", "card rates-panel rates-teaser",
        line(node("h3", "", heading), badge(period)),
        node("strong", "", conclusion()), storedPlans.length >= 2 ? note(explanation) : null,
        button("open-tariffs", t("Przejdź do kosztów", "View costs"), () => go("costs"))));
    }
    if (!root) return;
    const panel = node("section", "card rates-panel", line(node("h3", "", heading), badge(period)),
      node("strong", "", conclusion()), note(explanation));
    const meta = [];
    if (Number.isFinite(comparison.expected_hours)) {
      meta.push(t("Pokrycie", "Coverage") + " " + (comparison.covered_hours ?? "—") + "/" + comparison.expected_hours + " h");
    }
    if (Number.isFinite(comparison.import_kwh)) meta.push(t("Pobór", "Import") + " " + fmt(comparison.import_kwh) + " kWh");
    if (Number.isFinite(comparison.export_kwh)) meta.push(t("Eksport", "Export") + " " + fmt(comparison.export_kwh) + " kWh");
    if (meta.length) panel.append(node("div", "rates-meta", ...meta.map(text => node("span", "", text))));
    const sorted = rows.filter(r => saved[r.plan]).sort((a, b) => {
      if (complete(a) && complete(b)) return a.total - b.total;
      return Number(complete(b)) - Number(complete(a));
    });
    const max = Math.max(0, ...sorted.filter(complete).map(r => r.total));
    const bars = !isStale && max > 0 && sorted.every(r => !complete(r) || r.total >= 0);
    for (const r of sorted) {
      const tags = line(node("strong", "", planName(r.plan)));
      if (active === r.plan) tags.append(badge(caption));
      if (!tied && best === r.plan) tags.append(node("span", "rates-badge rates-best", t("Najniższy koszt", "Lowest cost")));
      if (r.has_entities) tags.append(badge(t("Ceny z HA", "HA prices")));
      const edit = button("edit-rate-" + r.plan, t("Edytuj", "Edit"), () => choose(r.plan), "rates-link");
      edit.dataset.plan = r.plan;
      edit.setAttribute("aria-label", edit.textContent + " " + planName(r.plan));
      const info = node("div", "rates-info", tags);
      if (complete(r) && !isStale) {
        if (bars) {
          const bar = node("span", "rates-track");
          bar.setAttribute("aria-hidden", "true");
          const fill = node("span", r.plan === best && !tied ? "rates-low" : "");
          fill.style.width = (100 * r.total / max) + "%";
          bar.append(fill);
          info.append(bar);
        }
        const parts = [[t("Pobór", "Import"), r.import_cost], [t("Opłata", "Fee"), r.fixed],
          [t("Uznanie za eksport", "Export credit"), r.credit]]
          .filter(([, value]) => Number.isFinite(value)).map(([key, value]) => key + " " + money(value));
        if (parts.length) info.append(note(parts.join(" · ")));
        if (r.plan.startsWith("G12") && Number.isFinite(r.peak_kwh) && Number.isFinite(r.off_peak_kwh)) {
          info.append(note(t("Szczyt ", "Peak ") + fmt(r.peak_kwh) + t(" kWh · poza szczytem ", " kWh · off-peak ") +
            fmt(r.off_peak_kwh) + " kWh"));
        }
      } else {
        info.append(node("p", "rates-warning", issues[isStale ? "stale" : r.issue] || issues.incomplete_data));
      }
      panel.append(node("div", "rates-result", info, node("div", "rates-value",
        node("strong", "", complete(r) && !isStale ? money(r.total) : "—"), edit)));
    }
    if (otherPlans.length) panel.append(line(note(t("Niezapisane profile", "Unsaved profiles")),
      ...otherPlans.map(p => button("new-rate-" + p, "+ " + planName(p), () => choose(p), "rates-link"))));
    panel.append(note(t("Co miesiąc pojawi się tu nowe porównanie. Różnica to szacunek, bez zmiany taryfy.",
      "A new comparison appears each month. The difference is an estimate. Your tariff stays unchanged.")));
    const history = (data.tariff_history || []).filter(item => item.month < comparison.month).slice(0, 12);
    if (history.length) {
      const archive = node("details", "rates-history",
        node("summary", "", t("Archiwum symulacji", "Simulation archive") + " · " + history.length),
        note(t("Pierwsze pełne porównanie każdego miesiąca ze stawkami z chwili obliczeń.",
          "The first complete comparison for each month, using rates at calculation time.")));
      for (const item of history) {
        const info = node("div", "rates-info",
          line(node("strong", "", item.month), badge(caption + " · " + planName(item.active)),
            item.tied ? badge(t("Remis", "Tie")) : item.best ?
              badge(t("Najniższy koszt", "Lowest cost") + " · " + planName(item.best)) : null),
          note(item.rows.map(r => planName(r.plan) + " " + fmt(r.total) + " " + item.currency).join(" · ")),
          note([item.import_entity, item.generated_at?.slice(0, 10)].filter(Boolean).join(" · ")));
        archive.append(node("div", "rates-result", info, item.saving > 0 ?
          node("strong", "rates-value", t("Różnica ", "Difference ") + fmt(item.saving) + " " + item.currency) : null));
      }
      panel.append(archive);
    }
    root.replaceChildren(panel);
  }

  function drawForm() {
    const plan = state.selected;
    const draft = state.drafts[plan];
    const zoned = plan === "G12" || plan === "G12w";
    const alternative = !!active && plan !== active;
    const savedProfile = saved[plan];
    const planSelect = select("tariff_plan", plans.map(p => [p, planName(p) + (p === active ?
      t(" · aktywna", " · active") : saved[p] ? t(" · zapisana", " · saved") : "")]), plan);
    planSelect.onchange = () => choose(planSelect.value);
    const code = node("input", "");
    code.id = "tariff_currency";
    code.autocomplete = "off";
    code.maxLength = 3;
    code.value = currency && (alternative || storedPlans.length > 1) ? currency : state.currency;
    code.readOnly = !!currency && (alternative || storedPlans.length > 1);
    code.required = true;
    const currencyCode = () => code.value.trim().toUpperCase();
    const currencyReady = () => /^[A-Z]{3}$/.test(currencyCode());
    const show = fields.filter(f => (f !== "off_peak_import_rate" || zoned) && (f !== "flat_export_rate" || usesExport));
    const area = node("div", "rates-grid");
    const names = {
      flat_import_rate: zoned ? t("Pobór w szczycie", "Peak import") : t("Pobór z sieci", "Grid import"),
      off_peak_import_rate: t("Pobór poza szczytem", "Off-peak import"),
      flat_export_rate: t("Cena eksportu", "Export rate"),
      monthly_fixed_charge: t("Opłata stała", "Fixed charge"),
    };
    const schedule = !zoned ? t("Jedna stawka poboru przez całą dobę.", "One import rate all day.") :
      t("Poza szczytem od 22:00 do 06:00 i od 13:00 do 15:00 czasu lokalnego.",
        "Off-peak from 22:00 to 06:00 and 13:00 to 15:00 local time.") +
      (plan === "G12w" ? t(" Także przez całe weekendy i polskie święta.", " Also all day on weekends and Polish holidays.") : "");
    const feedback = node("div", "rates-feedback");
    feedback.setAttribute("role", "alert");
    const warn = (message, el) => {
      feedback.textContent = message;
      el?.focus();
    };
    const maxAmount = key => key === "monthly_fixed_charge" ? 10000 : 100;
    const problem = (e, key) => {
      if (!e) return issues.unavailable;
      if (e.kind !== (key === "monthly_fixed_charge" ? "fee" : "rate") || e.currency !== currencyCode()) return issues.invalid;
      if ((isStale && data.availability.reason) || e.state === "stale") return issues.stale;
      if (e.state !== "fresh") return issues[e.state] || issues.unavailable;
      return Number.isFinite(e.value) && e.value >= 0 && e.value <= maxAmount(key) ? "" : issues.invalid;
    };
    function renderField(key) {
      const entry = draft[key];
      const fee = key === "monthly_fixed_charge";
      const unit = (currencyReady() ? currencyCode() : t("waluta", "currency")) + (fee ? t("/mies.", "/month") : "/kWh");
      const block = node("fieldset", "rates-field", node("legend", "", names[key] + " · " + unit));
      const source = select("source-" + key, [["manual", t("Ręcznie", "Manual")], ["entity", t("Encja HA", "HA entity")]], entry.source);
      source.setAttribute("aria-label", names[key] + " · " + t("Źródło ceny", "Price source"));
      source.onchange = () => {
        entry.source = source.value;
        block.replaceWith(renderField(key));
        document.getElementById(key).focus();
      };
      let value;
      const detail = note("");
      detail.id = "price-detail-" + key;
      if (entry.source === "manual") {
        value = node("input", "");
        value.id = key;
        value.inputMode = "decimal";
        value.autocomplete = "off";
        value.value = entry.manual;
        value.oninput = () => { entry.manual = value.value; };
      } else {
        const options = [["", t("Wybierz czujnik", "Select sensor")]];
        for (const e of entities) {
          if (e.entity_id !== entry.entity && (e.kind !== (fee ? "fee" : "rate") || e.currency !== currencyCode())) continue;
          const reason = problem(e, key);
          options.push([e.entity_id, [e.name !== e.entity_id && e.name, e.entity_id, e.unit, reason].filter(Boolean).join(" · "),
            !!reason && savedProfile?.[key]?.entity_id !== e.entity_id]);
        }
        if (entry.entity && !options.some(([id]) => id === entry.entity)) {
          options.push([entry.entity, entry.entity + " · " + issues.unavailable, true]);
        }
        value = select(key, options, entry.entity);
        const describe = () => {
          const e = entities.find(item => item.entity_id === entry.entity);
          const reason = entry.entity ? problem(e, key) : "";
          const when = e?.observed_at && new Date(e.observed_at);
          const stamp = when && Number.isFinite(when.getTime()) ? when.toLocaleString(locale, {
            dateStyle: "short", timeStyle: "short", timeZone: data.time_zone || "UTC",
          }) : "";
          detail.className = reason ? "rates-warning" : "rates-note";
          detail.textContent = [entry.entity, reason, !reason && e ? fmt(e.value, 6) + " " + e.unit : null,
            e?.source_unit && e.source_unit !== e.unit && t("Jednostka źródłowa ", "Source unit ") + e.source_unit,
            stamp, !entry.entity && options.length === 1 && t("Brak pasujących czujników.", "No matching sensors.")]
            .filter(Boolean).join(" · ");
        };
        value.onchange = () => { entry.entity = value.value; describe(); };
        describe();
      }
      value.required = true;
      value.setAttribute("aria-label", names[key] + " · " + unit);
      value.setAttribute("aria-describedby", detail.id);
      block.append(node("div", "rates-pair", source, value), detail);
      return block;
    }
    const renderFields = () => area.replaceChildren(...show.map(renderField));
    code.oninput = () => { state.currency = code.value; renderFields(); };
    renderFields();
    const activation = node("input", "");
    activation.type = "checkbox";
    activation.id = "make_active";
    activation.checked = draft.activate;
    activation.onchange = () => { draft.activate = activation.checked; };
    const headingRow = line(node("h3", "", editorTitle), badge(active ?
      caption + " · " + planName(active) : t("Pierwszy profil stanie się aktywny", "Your first profile becomes active")));
    const top = node("div", "rates-top", label(t("Edytowany profil", "Editing profile"), planSelect),
      label(t("Waluta", "Currency"), code));
    const saveButton = button("save-tariff", alternative ? t("Zapisz profil", "Save profile") :
      t("Zapisz aktywną taryfę", "Save active tariff"), null, "btn-primary");
    saveButton.type = "submit";
    const actions = node("div", "pilot-actions", saveButton);
    const confirm = node("div", "rates-confirm");

    async function persist(payload) {
      if (form.inert) return;
      form.inert = true;
      form.setAttribute("aria-busy", "true");
      let success = false;
      try { success = await save(payload); }
      finally {
        form.inert = false;
        form.removeAttribute("aria-busy");
        const status = form.querySelector(".rates-feedback");
        status.classList.toggle("rates-success", !!success);
        status.textContent = success ? (payload?.tariff_plan ?
          t("Zapisano profil lokalnie.", "Profile saved locally.") : t("Usunięto profil.", "Profile removed.")) :
          t("Nie zapisano zmian. Sprawdź ceny i odśwież dane.", "Changes were not saved. Check prices and refresh.");
      }
    }
    function requestDelete(all) {
      confirm.replaceChildren(note(all ? t("Usunąć wszystkie zapisane taryfy i wstrzymać wycenę?",
        "Clear all saved tariffs and stop cost estimates?") : t("Usunąć ten profil?", "Remove this profile?")),
        button("confirm-tariff-delete", t("Tak, usuń", "Yes, remove"), () => persist(all ? null : { remove: plan })),
        button("cancel-tariff-delete", t("Anuluj", "Cancel"), () => { confirm.replaceChildren(); saveButton.focus(); }));
      document.getElementById("confirm-tariff-delete").focus();
    }
    if (savedProfile) {
      const remove = button("remove-tariff", t("Usuń profil", "Delete profile"), () => requestDelete(false));
      remove.disabled = plan === active && storedPlans.length > 1;
      actions.append(remove);
    }
    if (storedPlans.length) actions.append(button("reset-tariff", t("Wyczyść wszystkie", "Clear all"),
      () => requestDelete(true), "rates-link"));
    form.replaceChildren(headingRow, top, note(schedule), area,
      note(t("W HA wybierz cenę za kWh lub MWh i opłatę w wybranej walucie lub w tej walucie za miesiąc. Każda strefa ma jedną bieżącą stawkę. Wycena nie uwzględnia dynamicznych cen godzinowych.",
        "Use an HA price per kWh or MWh and fees in the selected currency or currency per month. Each zone uses one current price. Dynamic hourly pricing is unsupported.")));
    if (code.readOnly) form.append(note(t("Wszystkie porównywane taryfy mają wspólną walutę.",
      "All compared profiles share one currency.")));
    if (alternative) form.append(node("label", "rates-activate", activation, t("Ustaw jako aktywną po zapisaniu", "Activate on save")));
    else if (storedPlans.length > 1) form.append(note(t("Aby usunąć ten profil, aktywuj najpierw inny.",
      "Activate a different profile before deleting this one.")));
    form.append(actions, confirm, feedback);
    form.noValidate = true;
    form.onsubmit = event => {
      event.preventDefault();
      feedback.classList.remove("rates-success");
      confirm.replaceChildren();
      if (!currencyReady()) return warn(t("Wpisz trzyliterowy kod waluty.", "Enter a three-letter currency code."), code);
      const payload = { tariff_plan: plan, tariff_currency: currencyCode(), make_active: !alternative || activation.checked };
      for (const key of fields) {
        const input = document.getElementById(key);
        if (!show.includes(key)) { payload[key] = null; continue; }
        const entry = draft[key];
        if (entry.source === "entity") {
          const price = entities.find(e => e.entity_id === entry.entity);
          const reason = problem(price, key);
          const unchanged = entry.entity && savedProfile?.[key]?.entity_id === entry.entity &&
            savedProfile.tariff_currency === currencyCode();
          if (reason && (!unchanged || reason === issues.invalid)) return warn(names[key] + " · " + reason, input);
          payload[key] = { entity_id: entry.entity };
        } else {
          const text = input.value.trim().replace(",", ".");
          const limit = maxAmount(key);
          if (!/^\d{1,5}(?:\.\d{1,6})?$/.test(text) || Number(text) > limit) return warn(names[key] + " · " +
            t("Podaj liczbę od 0 do " + limit + " z maksymalnie 6 miejscami po przecinku.",
              "Use a value from 0 to " + limit + " with up to 6 decimal places."), input);
          payload[key] = text;
        }
      }
      persist(payload);
    };
  }
  drawForm();
  comparisonView();
}
