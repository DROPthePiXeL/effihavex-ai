// The maximums are local preferences. Report observations only after a worker completed.
function node(tag, cls, ...children) {
  const element = document.createElement(tag);
  element.className = cls;
  element.append(...children.filter(c => c != null));
  return element;
}

export function renderResources({data, prefs, lang, save}) {
  const t = (pl, en) => lang === "pl" ? pl : en;
  const root = document.getElementById("resource-controls");
  const cap = prefs.resource_capacity;
  const usage = data.worker;
  root.replaceChildren();
  if (!cap) {
    root.append(node("p", "muted", t("Odśwież ustawienia dodatku.", "Refresh add-on settings.")));
    return;
  }
  const limits = prefs.resources || cap.defaults;
  const live = Boolean(cap.isolated && usage?.isolated);
  const number = value => value.toLocaleString(lang, {maximumFractionDigits: 1});
  const header = node("div", "budget-head",
    node("h3", "", t("Limity obliczeń", "Analysis limits")),
    node("span", "desk-tag", live ? t("Aktywne · Linux", "Active · Linux")
      : cap.isolated ? t("Oczekiwanie na wynik", "Waiting for a run") : t("Tryb testowy", "Test environment")));
  const form = node("form", "card pilot-form budget-form", header);
  form.id = "resource-form";
  const grid = node("div", "budget-grid");
  const note = message => node("p", "budget-note", message);
  form.append(note(cap.isolated
    ? t("Limity dotyczą procesu analizy. Panel i baza danych mogą zużywać dodatkowe zasoby.",
        "Limits apply to the analysis worker. The panel and database can use additional resources.")
    : t("Poza procesem obliczeniowym w HAOS można zapisać ustawienia. Limity nie są tu egzekwowane.",
        "Outside the HAOS worker you can store settings. Limits are not enforced here.")), grid);
  const inputs = {};
  function slider(key, title, unit, subtitle, actual) {
    const [min, max] = cap.ranges[key];
    const input = node("input", "");
    input.id = "limit-" + key;
    input.type = "range";
    input.min = min;
    input.max = max;
    input.step = 1;
    input.value = limits[key];
    const value = node("input", "budget-value");
    value.id = "number-" + key;
    value.type = "number";
    value.min = min;
    value.max = max;
    value.required = true;
    value.value = input.value;
    value.setAttribute("aria-label", title + " " + unit);
    inputs[key] = value;
    input.oninput = () => { value.value = input.value; };
    value.oninput = () => { if (value.validity.valid) input.value = value.value; };
    const label = node("label", "", title);
    label.htmlFor = input.id;
    const field = node("div", "budget-field",
      node("div", "budget-head", label, node("span", "budget-entry", value, unit)),
      input, node("div", "budget-range", node("span", "", min + unit), node("span", "", max + unit)),
      note(subtitle), node("strong", "budget-observed", actual));
    grid.append(field);
  }
  const pending = t("Brak pomiaru z ostatniego cyklu", "No reading for the previous cycle");
  slider("cpu_pct", "CPU", "%",
    t("Średni udział jednego rdzenia. Krótkie skoki są możliwe.", "Average share of one core. Short bursts are possible."),
    live && usage.cpu_avg_pct != null ? t("Ostatni cykl · ", "Last run · ") + number(usage.cpu_avg_pct) + "%" : pending);
  slider("ram_mib", "RAM", " MiB",
    t("Limit pamięci wirtualnej. Po przekroczeniu obliczenia mogą się zatrzymać.",
      "Virtual memory ceiling. Analysis may stop if this is exceeded."),
    live ? t("Szczyt RAM · ", "Peak resident memory · ") + number(usage.peak_rss_mib) + " MiB" : pending);
  slider("gpu_pct", "GPU", "%",
    t("Możesz zapisać pułap. Aktualny silnik wykonuje obliczenia wyłącznie na CPU.",
      "You can store a ceiling. The current engine computes on the CPU only."),
    t("Dostępny budżet GPU · 0%", "Effective GPU budget · 0%"));
  const facts = [];
  if (cap.logical_cpus) facts.push(t("Procesory logiczne · ", "Logical CPUs · ") + cap.logical_cpus);
  if (cap.memory_mib) facts.push(t("Wykryta pamięć · ", "Detected memory · ") + cap.memory_mib + " MiB");
  if (live) facts.push(t("Czas analizy · ", "Analysis time · ") + number(usage.elapsed_ms / 1000) + " s",
    t("W tym przerwy CPU · ", "Including CPU waits · ") + usage.wait_ms + " ms",
    t("Limit procesu · ", "Process limit · ") + usage.ram_limit_mib + " MiB");
  if (facts.length) form.append(note(facts.join("   ·   ")));
  const submit = node("button", "btn-primary", t("Zastosuj limity", "Apply limits"));
  const reset = node("button", "btn-secondary", t("Przywróć domyślne", "Restore defaults"));
  submit.id = "resource-save";
  reset.id = "resource-reset";
  reset.type = "button";
  reset.disabled = !prefs.resources;
  const warning = node("p", "budget-warning");
  warning.setAttribute("role", "status");
  const error = data.worker_error || (!live && prefs.worker_error);
  if (error === "memory_limit" || error === "worker_stopped") {
    warning.textContent = t("Proces analizy zatrzymał się. Sprawdź limit RAM lub przywróć ustawienia domyślne.",
      "Analysis stopped. Check the RAM ceiling or restore defaults.");
  } else if (error === "worker_timeout") {
    warning.textContent = t("Analiza trwała zbyt długo. Sprawdź dostępność źródeł i budżet CPU.",
      "Analysis timed out. Check data sources and CPU budget.");
  } else if (error === "limits_unavailable") {
    warning.textContent = t("Nie udało się zastosować limitów. Obliczenia wstrzymano.",
      "Limits could not be applied. Analysis paused.");
  }
  form.append(node("div", "pilot-actions", submit, reset), warning);
  form.onsubmit = event => {
    event.preventDefault();
    save(Object.fromEntries(Object.entries(inputs).map(([k, v]) => [k, Number(v.value)])));
  };
  reset.onclick = () => save(null);
  root.append(form);
}
