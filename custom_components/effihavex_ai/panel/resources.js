// Resources & Compute view with interactive Tier B Worker Probe, multi-day preview & capability matrix (Alpha.12).
import { renderGaugeSvg } from "./charts.js";
import { labelProfile, labelWorkerStatus } from "./i18n.js";

export async function mount({ root, call, signal, lang }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let worker = null;
  let diag = null;
  let trial = null;
  let trialPending = false;
  let trialMessage = "";
  let probeMsg = "";
  let previewData = null;
  let multiDays = 7;
  let multiConsent = false;
  let forecastConsent = false;
  try {
    [worker, diag, trial] = await Promise.all([
      call("intelligence/worker_status").catch(() => null),
      call("development/diagnostics").catch(() => null),
      call("worker_trial/status").catch(() => null),
    ]);
  } catch {
    // Render honest unknown telemetry state.
  }
  if (signal?.aborted) return;

  async function runProbe() {
    probeMsg = t("Sprawdzanie połączenia z workerem…", "Probing worker connection…");
    draw();
    try {
      worker = await call("intelligence/worker_status", { probe: true });
      if (signal?.aborted) return;
      probeMsg = t(`Wynik diagnostyki: ${labelWorkerStatus(worker?.status || "unknown", lang)}.`, `Probe result: ${labelWorkerStatus(worker?.status || "unknown", lang)}.`);
    } catch {
      probeMsg = t("Worker nie odpowiada lub nie jest skonfigurowany.", "Worker unreachable or not configured.");
    }
    if (!signal?.aborted) draw();
  }

  async function loadPreview(scope) {
    if (trialPending || signal?.aborted) return;
    trialPending = true;
    trialMessage = t("Przygotowanie lokalnego podglądu danych (bez kontaktu z PC)…", "Preparing local data preview (no PC contact)…");
    draw();
    try {
      previewData = await call("worker_trial/preview", { scope, days: multiDays });
      if (signal?.aborted) return;
      multiConsent = false;
      forecastConsent = false;
      trialMessage = previewData.fallback_hint === "worker_lacks_remote_import_forecast"
        ? t("Starszy worker (r2) nie ogłasza funkcji prognozy importu. Użyj prognozy lokalnej lub zaktualizuj workera PC.",
            "Older worker (r2) does not advertise remote_import_forecast. Use local forecast or upgrade PC worker.")
        : t("Podgląd gotowy. Zaznacz osobną zgodę przed wysłaniem danych.", "Preview ready. Confirm separate consent before sending.");
    } catch {
      trialMessage = t("Brak kwalifikowanych danych historycznych do podglądu.", "Insufficient qualified history for preview.");
    } finally {
      trialPending = false;
      if (!signal?.aborted) draw();
    }
  }

  async function runTrial(op, extra = {}) {
    if (trialPending || signal?.aborted) return;
    trialPending = true;
    trialMessage = t("Trwa próba…", "Trial in progress…");
    draw();
    try {
      const report = await call("worker_trial/" + op, { revision: trial.revision, confirm: true, ...extra });
      if (signal?.aborted) return;
      if (op === "probe" && report.state === "ready") {
        trialMessage = t("Połączenie potwierdzone", "Connection verified") +
          " · " + (report.engine_version || "—") + " · " + report.elapsed_ms + " ms";
      } else if (op === "run" && report.state === "succeeded") {
        trialMessage = t("Wynik zgodny z Recorderem", "Result matches Recorder") +
          " · " + report.date + " · " + report.mean + " " + report.unit +
          " · n = " + report.count + " · " + report.elapsed_ms + " ms";
      } else if (op === "run_multi_day" && report.state === "succeeded") {
        trialMessage = t("Statystyka wielodniowa z workera PC", "Multi-day summary from PC worker") +
          ` · ${report.used_days}/${report.days_requested} ` + t("dni", "days") +
          ` (pominięto: ${report.skipped_days}) · średnia ${report.mean} ${report.unit} · ${report.elapsed_ms} ms`;
      } else if (op === "run_forecast" && report.state === "succeeded") {
        trialMessage = t("Prognoza z workera PC zapisana", "PC worker forecast archived") +
          ` · ${report.target_date} · ${report.predicted_kwh} ${report.unit} · ${report.elapsed_ms} ms`;
      } else throw new Error("unverified");
    } catch (error) {
      trialMessage = error?.code === "capability_unsupported"
        ? t("Worker nie obsługuje tej funkcji (np. starszy r2). Dane nie zostały wysłane — użyj obliczenia lokalnego lub zaktualizuj workera.",
            "Worker lacks this capability (e.g., older r2). No data was sent — use local calculation or upgrade worker.")
        : error?.code === "history_required"
          ? t("Brak wymaganych zamkniętych dób. Sprawdź historię licznika.", "Required complete days missing. Check meter history.")
          : t("Próba niepotwierdzona. Sprawdź ustawienia i dostępność workera, a potem odśwież widok.", "Trial unverified. Check worker settings and availability, then refresh.");
    } finally {
      // Always reset consents after run, error, or cancellation.
      multiConsent = false;
      forecastConsent = false;
      if (!signal?.aborted) {
        const status = await call("worker_trial/status").catch(() => null);
        if (status) trial = status;
      }
      trialPending = false;
      if (!signal?.aborted) draw();
    }
  }

  function drawTrial(parent) {
    const card = add(parent, "div", "", "ehx-kpi-card");
    card.id = "worker-trial";
    add(card, "h3", t("Jednorazowa próba workera · L0", "One-time worker trial · L0"));
    add(card, "small", [
      t("Konfiguracja", "Config") + ": " + (trial.configured ? t("skonfigurowany", "configured") : t("brak", "none")),
      t("Ostatni kontakt", "Last contact") + ": " + (trial.last_contact_at ? new Date(trial.last_contact_at).toLocaleString(lang) : "—"),
      t("Wykonawca ostatniego zadania", "Last executor") + ": " + (trial.last_executor === "worker_pc" ? t("Worker PC", "PC Worker") : "—"),
      t("Wersja", "Engine") + ": " + (trial.last_engine_version || "—"),
    ].join(" · "), "muted");
    const reason = {
      not_configured: t("Włącz próbę w opcjach integracji i podaj dane workera. Odczyty lokalne działają bez niego.", "Enable the trial in integration options and configure the worker. Local readings work without it."),
      paused: t("Próba wstrzymana. Sprawdź stan obserwacji i blokadę bezpieczeństwa.", "Trial paused. Check observer and safety status."),
      pressure: t("Ograniczone zasoby. Wróć po spadku obciążenia.", "Resources limited. Return when load decreases."),
      meter_required: t("W konfiguratorze zatwierdź dostępny licznik poboru energii.", "Confirm an available energy import meter in setup."),
    }[trial.reason];
    if (reason) add(card, "span", reason);
    if (trialMessage) add(card, "output", trialMessage, "feedback").id = "worker-trial-result";
    const journalRows = trial.journal?.length ? trial.journal : null;
    if (journalRows || trial.events?.length) {
      const journal = add(card, "details");
      journal.id = "worker-trial-journal";
      add(journal, "summary", t("Trwały dziennik prób i odmów (SQLite)", "Persistent journal of trials & refusals (SQLite)"));
      const list = add(journal, "ol");
      const outcomes = {
        ready: t("połączono", "connected"), succeeded: t("wynik zgodny", "verified"),
        history_required: t("brak pełnej doby", "day incomplete"),
        capability_unsupported: t("brak funkcji w workerze", "capability unsupported"),
        worker_failed: t("brak potwierdzenia", "unverified"), cancelled: t("anulowano", "cancelled"),
      };
      if (journalRows) {
        for (const event of journalRows) {
          const kind = event.kind === "refusal" ? t("Odmowa", "Refusal") : t("Obliczenie workera", "Worker computation");
          const op = event.details?.operation || event.details?.scope || "";
          add(list, "li", [new Date(event.at).toLocaleString(lang), kind, op, outcomes[event.outcome] || event.outcome].filter(Boolean).join(" · "));
        }
      } else {
        for (const event of trial.events) {
          const action = event.operation === "probe" ? t("Połączenie", "Connection") : t("Dane dobowe", "Daily data");
          add(list, "li", [new Date(event.at).toLocaleString(lang), action, outcomes[event.outcome]].join(" · "));
        }
      }
    }
    if (!trial.can_probe) return;
    add(card, "small", (trial.remote ? t("Sieć lokalna · mTLS", "Private LAN · mTLS") : t("Lokalny adres zwrotny", "Loopback")) +
      t(" · Test połączenia nie wysyła pomiarów.", " · Connection check sends no readings."));
    const probe = add(card, "button", t("Sprawdź połączenie", "Check connection"));
    probe.id = "worker-trial-probe";
    probe.type = "button";
    probe.disabled = trialPending;
    probe.onclick = () => runTrial("probe");
    if (trial.ready) {
      const label = add(card, "label", "", "toggle");
      const confirm = add(label, "input");
      confirm.id = "worker-trial-consent";
      confirm.type = "checkbox";
      confirm.disabled = trialPending;
      add(label, "span", t(
        "Zgadzam się wysłać workerowi jeden wynik za wczoraj w kWh. Bez nazwy licznika, surowych odczytów i sterowania.",
        "Send one import total for yesterday in kWh. No meter name, raw readings or control.",
      ));
      const run = add(card, "button", t("Wyślij i zweryfikuj wynik", "Send and verify result"), "primary");
      run.type = "button";
      run.id = "worker-trial-run";
      run.disabled = true;
      confirm.onchange = () => { run.disabled = !confirm.checked || trialPending; };
      run.onclick = () => { if (confirm.checked) runTrial("run"); };

      const multiBox = add(card, "details", "", "ehx-details-box");
      add(multiBox, "summary", t("Analiza wielodniowa i prognoza na PC (odrębne zgody)", "Multi-day analysis & PC forecast (separate consents)"));
      const rangeSel = add(multiBox, "select");
      rangeSel.add(new Option(t("7 zakończonych dni", "7 closed days"), "7"));
      rangeSel.add(new Option(t("30 zakończonych dni", "30 closed days"), "30"));
      rangeSel.value = String(multiDays);
      rangeSel.onchange = () => { multiDays = Number(rangeSel.value); previewData = null; multiConsent = false; forecastConsent = false; };
      const previewRow = add(multiBox, "div", "", "actions");
      const pMulti = add(previewRow, "button", t("Podgląd statystyki wielodniowej", "Preview multi-day summary"));
      pMulti.type = "button";
      pMulti.id = "worker-trial-preview-multi";
      pMulti.disabled = trialPending;
      pMulti.onclick = () => loadPreview("multi_day");
      const pFc = add(previewRow, "button", t("Podgląd prognozy importu (r3)", "Preview import forecast (r3)"));
      pFc.type = "button";
      pFc.id = "worker-trial-preview-forecast";
      pFc.disabled = trialPending;
      pFc.onclick = () => loadPreview("remote_forecast");

      if (previewData) {
        add(multiBox, "p", t(
          `Zakres: ${previewData.date_range ? previewData.date_range.join(" – ") : "—"} · Typ: ${previewData.data_type} · Użyte doby: ${previewData.used_days} · Pominięte: ${previewData.skipped_days} · Ciągły szereg: ${previewData.contiguous ? "tak" : "nie (z lukami)"}`,
          `Range: ${previewData.date_range ? previewData.date_range.join(" – ") : "—"} · Type: ${previewData.data_type} · Used: ${previewData.used_days} · Skipped: ${previewData.skipped_days} · Contiguous: ${previewData.contiguous ? "yes" : "no (gapped)"}`,
        ), "action-note");
        if (previewData.scope === "multi_day") {
          const ml = add(multiBox, "label", "", "toggle");
          const mc = add(ml, "input");
          mc.type = "checkbox";
          mc.id = "worker-trial-multi-consent";
          mc.checked = multiConsent;
          add(ml, "span", t("Zgadzam się wysłać podglądane liczby dobowe (bez nazw encji) do statystyki w workerze PC.", "Send previewed daily numbers (no entity IDs) for summary on PC worker."));
          const runM = add(multiBox, "button", t("Wykonaj statystykę na PC", "Run summary on PC"), "primary");
          runM.type = "button";
          runM.disabled = !multiConsent || trialPending || previewData.used_days < 1;
          mc.onchange = () => { multiConsent = mc.checked; runM.disabled = !multiConsent || trialPending || previewData.used_days < 1; };
          runM.onclick = () => runTrial("run_multi_day", { scope_confirm: "multi_day", days: previewData.days_requested });
        } else {
          const fl = add(multiBox, "label", "", "toggle");
          const fc = add(fl, "input");
          fc.type = "checkbox";
          fc.id = "worker-trial-forecast-consent";
          fc.checked = forecastConsent;
          add(fl, "span", t("Zgadzam się wysłać zminimalizowany szereg dobowy w celu obliczenia prognozy na jutro przez workera PC.", "Send minimized daily series to compute tomorrow’s forecast on PC worker."));
          const runF = add(multiBox, "button", t("Oblicz prognozę na PC", "Compute forecast on PC"), "primary");
          runF.type = "button";
          runF.disabled = !forecastConsent || trialPending || previewData.used_days < 3;
          fc.onchange = () => { forecastConsent = fc.checked; runF.disabled = !forecastConsent || trialPending || previewData.used_days < 3; };
          runF.onclick = () => runTrial("run_forecast", { scope_confirm: "remote_forecast", days: previewData.days_requested });
        }
      }
    }
  }

  function draw() {
    root.replaceChildren();
    const top = add(root, "section", "", "card compact");
    const head = add(top, "div", "", "section-head");
    add(head, "h2", t("Zasoby i silnik obliczeń", "Resources & compute"));
    if (trial?.enabled) drawTrial(top);
    else {
      const probeBtn = add(head, "button", t("Sprawdź połączenie", "Test worker connection"), "primary");
      probeBtn.type = "button";
      probeBtn.onclick = runProbe;
    }
    if (probeMsg) add(top, "p", probeMsg, "feedback");

    add(top, "p", t(
      "Obciążenie hosta obejmuje wszystkie procesy. Brak pomiaru oznaczono znakiem „—”.",
      "Host load includes all processes. Missing readings are shown as “—”.",
    ), "muted");

    const gauges = add(top, "div", "", "ehx-gauge-grid");
    const res = diag?.resources || {};
    const cpu = typeof res.pressure?.cpu_percent === "number" ? res.pressure.cpu_percent : null;
    const mem = typeof res.pressure?.memory_percent === "number" ? res.pressure.memory_percent : null;
    const pressure = res.reduced === true || (cpu != null && cpu > 80) || (mem != null && mem > 85);
    const profileLabel = typeof res.profile === "string" && res.profile ? labelProfile(res.profile, lang) : "—";
    const ramTargetMb = typeof res.ram_target_mb === "number" ? `${res.ram_target_mb} MB` : "—";
    const threads = typeof res.compute_threads === "number" ? String(res.compute_threads) : "—";
    gauges.append(
      renderGaugeSvg({ label: "CPU", value: cpu, max: 100, unit: "%", state: cpu == null ? "neutral" : cpu > 80 ? "critical" : cpu > 60 ? "warning" : "ok" }),
      renderGaugeSvg({ label: "RAM", value: mem, max: 100, unit: "%", state: mem == null ? "neutral" : mem > 85 ? "critical" : mem > 70 ? "warning" : "ok" }),
      renderGaugeSvg({
        label: t("Budżet RAM", "RAM budget"),
        value: typeof res.ram_target_mb === "number" ? res.ram_target_mb : null,
        max: Math.max(1024, typeof res.ram_target_mb === "number" ? res.ram_target_mb * 2 : 1024),
        unit: "MB",
        state: pressure ? "warning" : "ok",
      }),
    );

    const budgetCard = add(top, "div", "", "ehx-grid-cards");
    for (const [lbl, val] of [
      [t("Aktywny profil", "Active profile"), profileLabel],
      [t("Limit RAM / wątki", "RAM target / threads"), `${ramTargetMb} / ${threads}`],
      [t("Stan obciążenia", "Pressure state"), pressure ? t("Ograniczony", "Throttled") : cpu == null || mem == null ? "—" : t("Nominalny", "Nominal")],
    ]) {
      const tile = add(budgetCard, "div", "", "ehx-kpi-card");
      add(tile, "span", lbl, "muted");
      add(tile, "strong", val);
    }

    const matrixCard = add(root, "section", "", "card compact");
    add(matrixCard, "h3", t("Backendy obliczeniowe i wymagania", "Compute backends & requirements"));
    const grid = add(matrixCard, "div", "", "ehx-grid-cards");

    const tierA = add(grid, "div", "", "ehx-kpi-card");
    add(tierA, "strong", t("Tier A (lokalny rdzeń Python)", "Tier A (local Python core)"));
    add(tierA, "span", t("Aktywny bez workera", "Active without worker"), "ehx-badge");
    add(tierA, "small", t(
      "Monitoring, wykrywanie, model budynku, taryfy, prognozy bazowe, rekomendacje doradcze i walidacja bezpieczeństwa.",
      "Monitoring, discovery, building model, tariffs, baseline forecasts, advisory recommendations, and safety checks.",
    ), "muted");

    if (trial?.enabled) {
      const note = add(grid, "div", "", "ehx-kpi-card");
      add(note, "strong", t("Worker · tylko na żądanie", "Worker · on demand only"));
      add(note, "span", t("Automatyczne zadania workera są wyłączone w trybie obserwacji.", "Automatic worker jobs are disabled in observer mode."));
      return;
    }
    const tierB = add(grid, "div", "", "ehx-kpi-card");
    const ws = worker?.status || "not_configured";
    add(tierB, "strong", t("Tier B (opcjonalny worker)", "Tier B (optional worker)"));
    add(tierB, "span", labelWorkerStatus(ws, lang), "ehx-badge");
    const wDetails = [];
    if (worker?.engine_version) wDetails.push(`v${worker.engine_version}`);
    if (Array.isArray(worker?.capabilities) && worker.capabilities.length) {
      wDetails.push(t(`Możliwości: ${worker.capabilities.join(", ")}`, `Capabilities: ${worker.capabilities.join(", ")}`));
    }
    if (typeof worker?.requests_ok === "number" || typeof worker?.requests_failed === "number") {
      wDetails.push(`OK: ${worker.requests_ok ?? 0} · Błędy: ${worker.requests_failed ?? 0}`);
    }
    if (worker?.last_error) wDetails.push(`${t("Ostatni błąd", "Last error")}: ${worker.last_error}`);
    if (wDetails.length) add(tierB, "small", wDetails.join(" · "), "muted");
    add(tierB, "small", ws === "connected"
      ? t("Połączony przez mTLS / token.", "Connected via mTLS / token.")
      : ws === "not_configured"
        ? t("Brak adresu i tokenu w Ustawienia → Integracje → EffiHavex AI → Konfiguruj. Aplikacja działa lokalnie bez workera.", "Missing URL/token in Settings → Integrations → EffiHavex AI → Configure. App continues locally without worker.")
        : t("Worker niedostępny — sprawdź kontener/usługę, certyfikaty mTLS i token.", "Worker unavailable — check container/service, mTLS certs, and token."), "muted");

    const host = add(grid, "div", "", "ehx-kpi-card");
    add(host, "strong", t("Współdzielenie z Frigate", "Frigate coexistence"));
    add(host, "span", pressure ? t("Ograniczono zadania opcjonalne", "Optional tasks deferred") : t("Zapas wydajności", "Headroom available"), "ehx-badge");
  }

  draw();
}
