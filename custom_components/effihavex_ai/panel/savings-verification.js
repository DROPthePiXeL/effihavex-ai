// Energy Savings Verification & Decision Centre view (read-only, WP13 Batches E & F).
import { renderComparisonBarsSvg } from "./charts.js";

export async function mount({ root, call, signal, lang }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };

  let savings = null;
  let hist = null;
  let coord = null;
  try {
    [savings, hist, coord] = await Promise.all([
      call("building/savings_verification", { payload: { data_coverage_ratio: 0 } }),
      call("building/decision_history", { limit: 15 }),
      call("building/coordinate", { payload: {} }),
    ]);
  } catch {
    root.textContent = t(
      "Weryfikacja oszczędności jest chwilowo niedostępna.",
      "Savings verification is temporarily unavailable.",
    );
    return;
  }
  if (signal?.aborted) return;

  root.replaceChildren();
  const top = add(root, "section", "", "card compact");
  add(top, "h2", t("Weryfikacja oszczędności i centrum decyzji", "Savings Verification & Decision Centre"));
  add(top, "p", t(
    "Oszczędności symulowane, prognozowane i szacowane zrealizowane są ściśle rozdzielone. Przy pokryciu danych poniżej 80% wynik oznaczamy jako nieweryfikowalny.",
    "Simulated, predicted, and estimated realized savings are strictly separated. Below 80% data coverage results are marked unverifiable.",
  ), "muted");

  const statusBadge = savings?.category || "unverifiable";
  add(top, "span", `${t("Status", "Status")}: ${statusBadge}`, "ehx-badge");
  if (savings?.note) add(top, "p", String(savings.note), "muted");

  // Interactive baseline verification calculator
  const calc = add(root, "section", "", "card compact");
  add(calc, "h3", t("Porównanie z bazą (z korektą pogodową HDD)", "Counterfactual baseline check (HDD weather-normalized)"));
  const grid = add(calc, "div", "", "feature-grid");
  const num = (label, val, step = "0.1") => {
    const l = add(grid, "label", label);
    const i = add(l, "input");
    i.type = "number"; i.step = step; i.value = val;
    return i;
  };
  const bKwh = num(t("Baza (kWh)", "Baseline (kWh)"), "420");
  const aKwh = num(t("Rzeczywiste (kWh)", "Actual (kWh)"), "360");
  const bHdd = num(t("HDD bazowe", "Baseline HDD"), "300", "1");
  const aHdd = num(t("HDD aktualne", "Actual HDD"), "300", "1");
  const cov = num(t("Pokrycie danych (0–1)", "Data coverage (0–1)"), "0.95", "0.05");
  const simLbl = add(grid, "label", t("Tryb symulacji", "Simulation mode"));
  const simChk = add(simLbl, "input");
  simChk.type = "checkbox";
  const out = add(calc, "div");
  const runBtn = add(calc, "button", t("Zweryfikuj", "Verify"), "primary");
  runBtn.type = "button";
  runBtn.onclick = async () => {
    try {
      const res = await call("building/savings_verification", {
        payload: {
          baseline_kwh: Number(bKwh.value),
          actual_kwh: Number(aKwh.value),
          baseline_hdd: Number(bHdd.value),
          actual_hdd: Number(aHdd.value),
          data_coverage_ratio: Number(cov.value),
          is_simulation: simChk.checked,
        },
      });
      if (signal?.aborted) return;
      out.replaceChildren();
      add(out, "span", `${res.category} · ${res.verified_realized ? t("Zweryfikowane", "Verified") : t("Nie zrealizowane", "Not realized")}`, "ehx-badge");
      if (res.note) add(out, "p", String(res.note), "muted");
      if (res.baseline_kwh_adjusted != null && res.actual_kwh != null) {
        out.append(renderComparisonBarsSvg({
          items: [
            { label: t("Baza (HDD)", "Baseline (HDD)"), value: Number(res.baseline_kwh_adjusted), provenance: "estimated" },
            { label: t("Rzeczywiste", "Actual"), value: Number(res.actual_kwh), provenance: "measured" },
          ],
          unit: "kWh",
          lang,
        }));
      }
    } catch {
      out.textContent = t("Błąd weryfikacji.", "Verification error.");
    }
  };

  // Coordinator summary + SQLite decision history
  const dc = add(root, "section", "", "card compact");
  add(dc, "h3", t("Koordynator i dziennik decyzji", "Coordinator & decision log"));
  add(dc, "p", t(
    `Magazyn decyzji: ${hist?.storage_backend || "—"} · Łącznie wpisów: ${hist?.summary?.total ?? 0}`,
    `Decision store: ${hist?.storage_backend || "—"} · Total entries: ${hist?.summary?.total ?? 0}`,
  ), "muted");
  const selected = Array.isArray(coord?.selected) ? coord.selected : [];
  if (selected.length) {
    for (const s of selected.slice(0, 5)) {
      add(dc, "p", `✓ ${s.domain}: ${s.action} (${t("wynik", "score")} ${s.normalized_score})`);
    }
  } else {
    add(dc, "p", t("Brak aktywnych skoordynowanych akcji.", "No active coordinated actions."), "muted");
  }
  const entries = Array.isArray(hist?.entries) ? hist.entries : [];
  if (entries.length) {
    for (const e of entries.slice(0, 8)) {
      const box = add(dc, "details", "", "ehx-explain-box");
      add(box, "summary", `${e.domain || "general"} · ${lang === "pl" ? (e.observation_pl || e.rec_id) : (e.observation_en || e.rec_id)}`);
      add(box, "p", `${lang === "pl" ? (e.proposed_change_pl || "") : (e.proposed_change_en || "")} · ${e.at || ""}`, "muted");
    }
  }
}
