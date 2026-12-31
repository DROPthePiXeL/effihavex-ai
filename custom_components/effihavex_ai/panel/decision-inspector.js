// Deep AI Decision Inspector (Alpha.9, Package E1).
export async function mount({ root, call, signal, lang, navigate }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let data = null;
  let proposalsData = null;
  try {
    [data, proposalsData] = await Promise.all([
      call("building/decision_history", { limit: 30 }).catch(() => null),
      call("proposals/list").catch(() => null),
    ]);
  } catch {
    return;
  }
  if (signal?.aborted) return;

  const items = Array.isArray(data?.items) ? data.items : [];
  const journalEntries = Array.isArray(proposalsData?.journal) ? proposalsData.journal : [];
  let selectedIdx = 0;

  const kindLabel = (k) => ({
    proposal: t("Propozycja", "Proposal"),
    human_decision: t("Decyzja człowieka", "Human decision"),
    worker_computation: t("Obliczenie workera", "Worker computation"),
    refusal: t("Odmowa", "Refusal"),
    verified_observation: t("Potwierdzona obserwacja", "Verified observation"),
  }[k] || String(k));

  function drawPersistentJournal() {
    const jCard = add(root, "section", "", "card compact");
    const jHead = add(jCard, "div", "", "section-head");
    add(jHead, "h3", t("Trwały dziennik decyzji i propozycji (SQLite)", "Persistent decision & proposal journal (SQLite)"));
    add(jHead, "span", t("efekt niezweryfikowany — brak sterowania fizycznego", "effect unverified — no physical actuation"), "ehx-badge");
    if (!journalEntries.length) {
      add(jCard, "p", t(
        "Brak wpisów w trwałym dzienniku SQLite decision_journal.",
        "No entries in persistent SQLite decision_journal yet.",
      ), "muted");
      return;
    }
    const list = add(jCard, "ol");
    for (const entry of journalEntries.slice(0, 30)) {
      const ts = entry.at && Number.isFinite(Date.parse(entry.at)) ? new Date(entry.at).toLocaleString(lang) : String(entry.at || "—");
      add(list, "li", [
        ts,
        kindLabel(entry.kind),
        String(entry.origin || "—"),
        String(entry.outcome || "—"),
        entry.revision ? `rev:${String(entry.revision).slice(0, 12)}` : "",
      ].filter(Boolean).join(" · "));
    }
  }

  function draw() {
    root.replaceChildren();
    const card = add(root, "section", "", "card compact");
    const head = add(card, "div", "", "section-head");
    add(head, "h3", t("Inspektor decyzji AI (ścieżka wnioskowania)", "AI Decision Inspector (reasoning path)"));
    add(head, "span", "execution_eligible=false · physical_control_supported=false", "ehx-badge");

    if (!items.length) {
      add(card, "p", t(
        "Brak zapisanych decyzji w bazie SQLite building_decisions. Decyzje pojawią się po ewaluacji scenariuszy lub harmonogramu.",
        "No decisions recorded in SQLite building_decisions yet. Decisions appear after evaluating scenarios or schedules.",
      ), "muted");
      drawPersistentJournal();
      return;
    }

    const bar = add(card, "div", "", "fp-toolbar");
    const sel = add(bar, "select");
    sel.id = "di-select";
    items.forEach((it, idx) => sel.add(new Option(`${String(it.time || "").slice(0, 19)} · ${it.domain || "—"} · ${it.rec_id || idx}`, String(idx))));
    sel.value = String(selectedIdx);
    sel.onchange = () => { selectedIdx = Number(sel.value); draw(); };

    const rec = items[selectedIdx] || items[0];
    // Graphical 5-stage decision pipeline
    const pipe = add(card, "div", "", "ehx-readiness-grid");
    const stage = (title, detail, tone = "") => {
      const b = add(pipe, "div", "", "ehx-module-pill");
      if (tone) b.dataset.status = tone;
      add(b, "strong", title);
      add(b, "small", detail, "muted");
    };
    stage(t("1. Wyzwalacz", "1. Trigger"), String(rec.trigger || rec.domain || "adaptive_eval"), "ready");
    stage(t("2. Dane i świeżość", "2. Inputs & freshness"), rec.data_freshness_s != null ? `${rec.data_freshness_s} s` : t("Brak znacznika", "Unspecified"), rec.data_freshness_s != null ? "ready" : "partial");
    stage(t("3. Model / prognoza", "3. Model / forecast"), String(rec.model_version || "rule_coordinator_v1"), "ready");
    stage(t("4. Kandydaci / odrzucone", "4. Candidates / rejected"), `${(rec.candidates || []).length} / ${(rec.rejected_alternatives || []).length}`, "ready");
    stage(t("5. Bramka bezpieczeństwa", "5. Safety Gateway"), "read_only / L0", "missing_data");

    const grid = add(card, "div", "", "two-column");
    const left = add(grid, "div", "", "ehx-kpi-card");
    add(left, "strong", t("Podsumowanie i uzasadnienie", "Summary & rationale"));
    add(left, "p", String(rec.observation_pl && lang === "pl" ? rec.observation_pl : (rec.observation_en || rec.reason || "—")), "muted");
    add(left, "small", `${t("Cel", "Objective")}: ${rec.objective_function || "weighted_multi_objective"}`, "muted");
    add(left, "small", `${t("Niepewność", "Uncertainty")}: ${rec.uncertainty ?? t("Nie oszacowano", "Not estimated")}`, "muted");
    add(left, "small", `${t("Wynik rzeczywisty", "Actual outcome")}: ${rec.actual_outcome || t("Oczekuje na pomiar", "Pending measurement")}`, "muted");

    const right = add(grid, "div", "", "ehx-kpi-card");
    add(right, "strong", t("Odrzucone alternatywy i ograniczenia", "Rejected alternatives & constraints"));
    const rej = Array.isArray(rec.rejected_alternatives) ? rec.rejected_alternatives : [];
    if (rej.length) {
      for (const r of rej.slice(0, 6)) add(right, "small", `× ${r.action_id || r.name || "option"}: ${r.reason || "constraint"}`, "muted");
    } else {
      add(right, "small", t("Brak zapisanych odrzuconych wariantów.", "No rejected alternatives logged."), "muted");
    }

    if (typeof navigate === "function") {
      const links = add(card, "div", "", "ehx-chip-row");
      for (const [vid, pl, en] of [
        ["forecasts", "Otwórz prognozy", "Open forecasts"],
        ["safety-shadow", "Bramka bezpieczeństwa", "Safety Gateway"],
        ["energy-savings-verification", "Weryfikacja oszczędności", "Savings verification"],
      ]) {
        const b = add(links, "button", t(pl, en));
        b.type = "button";
        b.onclick = () => navigate(vid);
      }
    }
    drawPersistentJournal();
  }
  draw();
}
