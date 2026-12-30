// Resources & Compute view with interactive Tier B Worker Probe & capability matrix (WP11).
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

  async function runTrial(op) {
    if (trialPending || signal?.aborted) return;
    trialPending = true;
    trialMessage = t("Trwa próba…", "Trial in progress…");
    draw();
    try {
      const report = await call("worker_trial/" + op, { revision: trial.revision, confirm: true });
      if (signal?.aborted) return;
      if (op === "probe" && report.state === "ready") {
        trialMessage = t("Połączenie potwierdzone", "Connection verified") +
          " · " + (report.engine_version || "—") + " · " + report.elapsed_ms + " ms";
      } else if (op === "run" && report.state === "succeeded") {
        trialMessage = t("Wynik zgodny z Recorderem", "Result matches Recorder") +
          " · " + report.date + " · " + report.mean + " " + report.unit +
          " · n = " + report.count + " · " + report.elapsed_ms + " ms";
      } else throw new Error("unverified");
    } catch (error) {
      trialMessage = error?.code === "history_required"
        ? t("Brak pełnej doby. Sprawdź wczorajsze odczyty licznika w historii.", "No complete day. Check yesterday’s meter readings in history.")
        : t("Próba niepotwierdzona. Sprawdź ustawienia i dostępność workera, a potem odśwież widok.", "Trial unverified. Check worker settings and availability, then refresh.");
    } finally {
      trialPending = false;
      if (!signal?.aborted) draw();
    }
  }

  function drawTrial(parent) {
    const card = add(parent, "div", "", "ehx-kpi-card");
    card.id = "worker-trial";
    add(card, "h3", t("Jednorazowa próba workera · L0", "One-time worker trial · L0"));
    const reason = {
      not_configured: t("Włącz próbę w opcjach integracji i podaj dane workera. Odczyty lokalne działają bez niego.", "Enable the trial in integration options and configure the worker. Local readings work without it."),
      paused: t("Próba wstrzymana. Sprawdź stan obserwacji i blokadę bezpieczeństwa.", "Trial paused. Check observer and safety status."),
      pressure: t("Ograniczone zasoby. Wróć po spadku obciążenia.", "Resources limited. Return when load decreases."),
      meter_required: t("W konfiguratorze zatwierdź dostępny licznik poboru energii.", "Confirm an available energy import meter in setup."),
    }[trial.reason];
    if (reason) add(card, "span", reason);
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
    }
    if (trialMessage) add(card, "output", trialMessage, "feedback").id = "worker-trial-result";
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
