// Tariff-only flexible cycle comparison, user proposals & persistent decision journal.
// Zero direct network transports. All user text rendered via textContent only.
export async function mount({ root, call, signal, lang, zone, navigate }) {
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
  const reqId = (prefix) => {
    const bytes = new Uint8Array(6);
    crypto.getRandomValues(bytes);
    return `${prefix}-${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`;
  };

  let comparison = null;
  let state = { proposals: [], journal: [] };
  let message = "";
  let isError = false;
  let busy = false;
  const formState = {
    name: t("Cykl elastyczny", "Flexible cycle"),
    note: "",
    mode: "constant",
    power_kw: "2",
    duration_hours: "2",
    profile_kwh: "2, 2",
    horizon_hours: "24",
    earliest_offset_hours: "0",
    latest_end_offset_hours: "24",
    reference_start_offset: "0",
    power_limit_kw: "",
  };

  async function refresh() {
    try {
      const res = await call("proposals/list");
      if (signal?.aborted) return;
      state = res || { proposals: [], journal: [] };
    } catch {
      if (signal?.aborted) return;
      message = t("Nie udało się odczytać propozycji i dziennika decyzji.", "Could not load proposals and decision journal.");
      isError = true;
    }
    if (!signal?.aborted) draw();
  }

  function buildParams() {
    const base = {
      name: formState.name.trim() || t("Cykl", "Cycle"),
      horizon_hours: Number.parseInt(formState.horizon_hours, 10) || 24,
      earliest_offset_hours: Number.parseInt(formState.earliest_offset_hours, 10) || 0,
      latest_end_offset_hours: formState.latest_end_offset_hours === "" ? null : Number.parseInt(formState.latest_end_offset_hours, 10),
      reference_start_offset: formState.reference_start_offset === "" ? null : Number.parseInt(formState.reference_start_offset, 10),
      power_limit_kw: formState.power_limit_kw.trim() || null,
    };
    if (formState.mode === "profile") {
      base.profile_kwh = formState.profile_kwh.split(/[;,\s]+/).map((s) => s.trim()).filter(Boolean);
    } else {
      base.power_kw = formState.power_kw.trim();
      base.duration_hours = Number.parseInt(formState.duration_hours, 10);
    }
    return base;
  }

  async function runCompare() {
    if (busy || signal?.aborted) return;
    busy = true;
    message = t("Porównywanie dozwolonych godzin wg taryfy…", "Comparing feasible hours against tariff…");
    isError = false;
    draw();
    try {
      const res = await call("timeline/compare_tariff_cycle", buildParams());
      if (signal?.aborted) return;
      comparison = res;
      message = res?.status === "unavailable"
        ? t("Brak kompletnych stawek taryfowych dla wybranych okien. Sprawdź ustawienia taryfy.", "No complete tariff windows available. Check tariff settings.")
        : t("Porównanie gotowe (założenie: pobór wyłącznie z sieci).", "Comparison ready (assumption: grid import only).");
      isError = res?.status === "unavailable";
    } catch (err) {
      if (signal?.aborted) return;
      message = err?.message || t("Sprawdź parametry cyklu oraz aktywną taryfę.", "Check cycle parameters and active tariff.");
      isError = true;
    } finally {
      busy = false;
      if (!signal?.aborted) draw();
    }
  }

  async function saveDraftAndCalc() {
    if (busy || signal?.aborted) return;
    busy = true;
    message = t("Zapisywanie szkicu i przeliczanie propozycji…", "Saving draft and calculating proposal…");
    isError = false;
    draw();
    try {
      const params = buildParams();
      const draft = await call("proposals/save_draft", {
        title: params.name,
        note: formState.note,
        parameters: params,
      });
      if (signal?.aborted) return;
      const calc = await call("proposals/calculate", { proposal_id: draft.proposal_id });
      if (signal?.aborted) return;
      comparison = calc.comparison;
      message = t("Propozycja została zapisana i przeliczona. Akceptacja zapisuje wyłącznie decyzję w EffiHavex (bez sterowania sprzętem).",
        "Proposal saved and calculated. Accepting records a decision inside EffiHavex only (no physical actuation).");
      isError = false;
      await refresh();
    } catch (err) {
      if (signal?.aborted) return;
      message = err?.message || t("Nie udało się zapisać propozycji.", "Could not save proposal.");
      isError = true;
    } finally {
      busy = false;
      if (!signal?.aborted) draw();
    }
  }

  async function recalculate(proposalId) {
    if (busy || signal?.aborted) return;
    busy = true;
    draw();
    try {
      await call("proposals/calculate", { proposal_id: proposalId });
      message = t("Przeliczono propozycję na aktualnych danych.", "Proposal recalculated with current data.");
      isError = false;
    } catch {
      message = t("Nie udało się przeliczyć propozycji.", "Could not recalculate proposal.");
      isError = true;
    } finally {
      busy = false;
      if (!signal?.aborted) await refresh();
    }
  }

  async function decide(proposalId, decision, requestId) {
    if (busy || signal?.aborted) return;
    busy = true;
    draw();
    try {
      const res = await call("proposals/decide", {
        proposal_id: proposalId,
        decision,
        request_id: requestId,
        reason_note: "",
      });
      if (signal?.aborted) return;
      message = res.inserted
        ? t("Decyzja zapisana w trwałym dzienniku. Żadne urządzenie nie zostało uruchomione.", "Decision saved to persistent journal. No device was actuated.")
        : t("Ta decyzja została już zapisana (zabezpieczenie przed podwójnym kliknięciem).", "Decision already recorded (duplicate click prevented).");
      isError = false;
    } catch (err) {
      if (signal?.aborted) return;
      message = err?.code === "stale_configuration"
        ? t("Propozycja jest nieaktualna. Przelicz ją ponownie przed decyzją.", "Proposal is stale. Recalculate it before deciding.")
        : t("Nie udało się zapisać decyzji.", "Could not record decision.");
      isError = true;
    } finally {
      busy = false;
      if (!signal?.aborted) await refresh();
    }
  }

  const statusLabel = (s) => ({
    draft: t("Szkic", "Draft"),
    calculated: t("Gotowa do decyzji", "Ready for decision"),
    stale: t("Nieaktualna · przelicz ponownie", "Stale · recalculate"),
    accepted_to_plan: t("Przyjęta do własnego planu", "Accepted to plan"),
    rejected: t("Odrzucona", "Rejected"),
    deferred: t("Odłożona", "Deferred"),
    keep_current: t("Pozostawiono obecny plan", "Kept current plan"),
  }[s] || String(s));

  const kindLabel = (k) => ({
    proposal: t("Propozycja", "Proposal"),
    human_decision: t("Decyzja człowieka", "Human decision"),
    worker_computation: t("Obliczenie workera", "Worker computation"),
    refusal: t("Odmowa", "Refusal"),
    verified_observation: t("Potwierdzona obserwacja", "Verified observation"),
  }[k] || String(k));

  function draw() {
    root.replaceChildren();
    const card = add(root, "section", "", "card compact", "tariff-cycle-card");
    const head = add(card, "div", "", "section-head");
    add(head, "h3", t("Porównaj godziny pracy (tylko taryfa) i własne propozycje", "Compare operating hours (tariff only) & proposals"));
    if (typeof navigate === "function") {
      const goTariff = add(head, "button", t("Ustawienia taryf", "Tariff settings"));
      goTariff.type = "button";
      goTariff.onclick = () => navigate("tariffs");
    }
    add(card, "p", t(
      "Działa także z jednym licznikiem bez PV i obciążenia bazowego. Zakłada pobór całej energii cyklu z sieci; opłata stała abonamentowa nie jest doliczana. Fizyczne sterowanie urządzeniami jest zablokowane.",
      "Works with a single meter and no PV/base-load sensors. Assumes entire cycle energy is imported from the grid; monthly fixed fee is excluded. Physical device actuation is locked.",
    ), "muted");

    if (message) add(card, "p", message, isError ? "feedback error" : "action-note");

    const fields = add(card, "div", "", "fields");
    const input = (label, key, type = "text") => {
      const wrap = add(fields, "label", label);
      const el = add(wrap, "input");
      el.type = type;
      el.value = formState[key];
      el.id = `cycle-field-${key}`;
      el.oninput = () => { formState[key] = el.value; };
      return el;
    };
    input(t("Nazwa cyklu", "Cycle name"), "name");
    const modeWrap = add(fields, "label", t("Opis obciążenia", "Load definition"));
    const modeSel = add(modeWrap, "select");
    modeSel.add(new Option(t("Stała moc i czas", "Constant power & duration"), "constant"));
    modeSel.add(new Option(t("Profil godzinowy kWh", "Hourly kWh profile"), "profile"));
    modeSel.value = formState.mode;
    modeSel.onchange = () => { formState.mode = modeSel.value; draw(); };
    if (formState.mode === "profile") {
      input(t("Energia co godzinę (kWh, po przecinku)", "Hourly energy (kWh, comma-separated)"), "profile_kwh");
    } else {
      input(t("Moc (kW)", "Power (kW)"), "power_kw");
      input(t("Czas trwania (h, 1–12)", "Duration (h, 1–12)"), "duration_hours", "number");
    }
    input(t("Najwcześniejszy start (za h)", "Earliest start (offset h)"), "earliest_offset_hours", "number");
    input(t("Termin zakończenia (za h)", "Deadline end (offset h)"), "latest_end_offset_hours", "number");
    input(t("Punkt odniesienia (start za h)", "Reference start (offset h)"), "reference_start_offset", "number");
    input(t("Opcjonalny limit mocy (kW)", "Optional power limit (kW)"), "power_limit_kw");

    const noteWrap = add(card, "label", t("Twój opis / pomysł (tylko notatka opisowa, nie jest wykonywana)", "Your note / idea (descriptive text only, never executed)"));
    const noteEl = add(noteWrap, "textarea");
    noteEl.rows = 2;
    noteEl.maxLength = 500;
    noteEl.id = "cycle-field-note";
    noteEl.value = formState.note;
    noteEl.oninput = () => { formState.note = noteEl.value; };

    const actions = add(card, "div", "", "actions");
    const cmpBtn = add(actions, "button", t("Porównaj godziny pracy", "Compare hours"), "primary", "cycle-compare-btn");
    cmpBtn.type = "button";
    cmpBtn.disabled = busy;
    cmpBtn.onclick = runCompare;
    const saveBtn = add(actions, "button", t("Zapisz jako propozycję i przelicz", "Save as proposal & calculate"), "", "cycle-save-proposal-btn");
    saveBtn.type = "button";
    saveBtn.disabled = busy;
    saveBtn.onclick = saveDraftAndCalc;

    if (comparison) {
      const box = add(card, "div", "", "ehx-kpi-card", "cycle-comparison-result");
      const benefitNote = comparison.benefit_status === "no_tariff_benefit"
        ? t("Stała stawka — przesunięcie nie przynosi korzyści taryfowej.", "Flat rate — shifting yields no tariff benefit.")
        : comparison.benefit_status === "reference_unavailable"
          ? t("Koszt punktu odniesienia jest nieznany — nie publikujemy kwoty oszczędności.", "Reference window cost is unknown — savings delta is withheld.")
          : comparison.cost_delta != null
            ? t(`Szacowana różnica względem odniesienia: ${comparison.cost_delta} ${comparison.currency || ""}`, `Estimated delta vs reference: ${comparison.cost_delta} ${comparison.currency || ""}`)
            : t("Brak kompletnych okien taryfowych.", "No complete tariff windows.");
      add(box, "strong", `${comparison.cycle_name} · ${comparison.total_kwh ?? "—"} kWh · ${benefitNote}`);
      add(box, "small", `${t("Założenie", "Assumption")}: ${t("pobór z sieci (bez opłaty stałej)", "grid import only (fixed fee excluded)")} · ${t("Ważne do", "Valid until")}: ${fmtTime(comparison.expires_at)}`, "muted");
      if (Array.isArray(comparison.candidates) && comparison.candidates.length) {
        const tbl = add(box, "table");
        const hr = add(add(tbl, "thead"), "tr");
        for (const h of [t("Start", "Start"), t("Koniec", "End"), t("Koszt", "Cost"), t("Status / przyczyna", "Status / reason")]) {
          add(hr, "th", h);
        }
        const tb = add(tbl, "tbody");
        for (const [idx, c] of comparison.candidates.slice(0, 12).entries()) {
          const tr = add(tb, "tr");
          add(tr, "td", fmtTime(c.start) + (c.crosses_midnight ? t(" (północ)", " (midnight)") : ""));
          add(tr, "td", fmtTime(c.end));
          add(tr, "td", c.cost != null ? `${c.cost} ${comparison.currency || ""}` : "—");
          const tags = [];
          if (idx === comparison.best_index) tags.push(t("najtańsze okno", "lowest cost"));
          if (idx === comparison.reference_index) tags.push(t("odniesienie", "reference"));
          if (c.reason) tags.push(String(c.reason));
          add(tr, "td", tags.join(" · ") || "—");
        }
      }
    }

    const propCard = add(root, "section", "", "card compact", "user-proposals-list");
    add(propCard, "h3", t("Zapisane propozycje i wyjaśnienia", "Saved proposals & explanations"));
    if (!state.proposals?.length) {
      add(propCard, "p", t("Brak zapisanych propozycji.", "No saved proposals yet."), "muted");
    } else {
      for (const p of state.proposals) {
        const tile = add(propCard, "div", "", "ehx-kpi-card");
        add(tile, "strong", `${p.title} · ${statusLabel(p.status)}`);
        if (p.note) add(tile, "p", p.note, "muted");
        const exp = p.explanation;
        if (exp) {
          const dl = add(tile, "dl", "", "diff");
          const row = (k, v) => {
            const d = add(dl, "div");
            add(d, "dt", k);
            add(d, "dd", v || "—");
          };
          row(t("Co", "What"), exp.what);
          row(t("Kiedy", "When"), exp.when ? `${fmtTime(exp.when.start)} – ${fmtTime(exp.when.end)}` : "—");
          row(t("Dlaczego", "Why"), exp.why);
          row(t("Względem czego", "Compared to"), exp.compared_to ? `${fmtTime(exp.compared_to.start)} (${exp.compared_to.cost ?? "—"} ${exp.currency || ""})` : "—");
          row(t("Szacowana różnica", "Estimated delta"), exp.estimated_delta != null ? `${exp.estimated_delta} ${exp.currency || ""}` : t("nieznana", "unknown"));
          row(t("Ograniczenia", "Constraints"), t("Wyłącznie pobór z sieci; opłata stała wykluczona; efekt niezweryfikowany", "Grid import only; fixed fee excluded; effect unverified"));
          row(t("Ważne do", "Valid until"), fmtTime(exp.valid_until));
        }
        const act = add(tile, "div", "", "actions");
        if (p.status === "stale" || p.status === "draft") {
          const rBtn = add(act, "button", t("Przelicz ponownie", "Recalculate"), "primary");
          rBtn.type = "button";
          rBtn.disabled = busy;
          rBtn.onclick = () => recalculate(p.proposal_id);
        }
        if (p.status === "calculated") {
          for (const [dec, lbl, cls] of [
            ["accepted_to_plan", t("Przyjmij do własnego planu", "Accept to plan"), "primary"],
            ["keep_current", t("Pozostaw obecny plan", "Keep current plan"), ""],
            ["deferred", t("Odłóż", "Defer"), ""],
            ["rejected", t("Odrzuć", "Reject"), ""],
          ]) {
            const b = add(act, "button", lbl, cls);
            b.type = "button";
            b.disabled = busy;
            const clickId = reqId(dec.slice(0, 4));
            b.onclick = () => decide(p.proposal_id, dec, clickId);
          }
        }
      }
    }

    const journalCard = add(root, "section", "", "card compact", "persistent-decision-journal");
    add(journalCard, "h3", t("Trwały dziennik decyzji (SQLite)", "Persistent decision journal (SQLite)"));
    if (!state.journal?.length) {
      add(journalCard, "p", t("Dziennik jest pusty.", "Journal is empty."), "muted");
    } else {
      const list = add(journalCard, "ol");
      for (const entry of state.journal.slice(0, 20)) {
        add(list, "li", `${fmtTime(entry.at)} · ${kindLabel(entry.kind)} · ${entry.outcome} · ${entry.origin}`);
      }
    }
  }

  await refresh();
}
