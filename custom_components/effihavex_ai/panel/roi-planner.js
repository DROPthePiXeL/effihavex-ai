// Investment & ROI Planner (SCR-E02, P09 — REQ-FIN-01)
import { renderCashflowCurveSvg, renderTornadoSvg } from "./charts.js";

export async function mount({ root, call, signal, lang }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let data = null;
  const params = { initial_capex: 14500, annual_gross_savings: 2180, horizon_years: 15, discount_rate: 0.05, currency: "EUR", include_monte_carlo: true };
  async function load() {
    try {
      data = await call("building/cashflow", { payload: params });
    } catch {
      data = null;
    }
    if (!signal?.aborted) draw();
  }
  function draw() {
    root.replaceChildren();
    const top = add(root, "section", "", "card compact");
    add(top, "h2", t("Planer inwestycji i ROI", "Investment & ROI Planner"));
    add(top, "p", t(
      "Silnik przepływów pieniężnych z uwzględnieniem dyskontowania, IRR, krzywej skumulowanej, analizy wrażliwości Tornado i symulacji Monte Carlo. Wartości przykładowe mają charakter ilustracyjny.",
      "Versioned cash-flow solver with NPV, IRR, cumulative curve, Tornado sensitivity, and deterministic Monte Carlo. Example inputs are illustrative only.",
    ), "muted");

    const grid = add(top, "div", "", "feature-grid");
    const num = (lbl, key, step = "1") => {
      const l = add(grid, "label", lbl);
      const i = add(l, "input");
      i.type = "number"; i.step = step; i.value = params[key];
      i.onchange = () => { params[key] = Number(i.value); };
    };
    num(t("CapEx", "CapEx"), "initial_capex", "100");
    num(t("Roczne oszczędności netto", "Annual net savings"), "annual_gross_savings", "50");
    num(t("Horyzont (lata)", "Horizon (years)"), "horizon_years", "1");
    num(t("Stopa dyskontowa", "Discount rate"), "discount_rate", "0.01");
    const curLbl = add(grid, "label", t("Waluta", "Currency"));
    const curSel = add(curLbl, "select");
    for (const cur of ["EUR", "PLN", "USD", "GBP"]) curSel.add(new Option(cur, cur));
    curSel.value = params.currency;
    curSel.onchange = () => { params.currency = curSel.value; };
    const btn = add(top, "button", t("Przelicz ROI", "Calculate ROI"), "primary");
    btn.type = "button";
    btn.onclick = load;

    if (!data) return;
    const kpis = add(top, "div", "", "ehx-grid-cards");
    const kpi = (label, value, prov) => {
      const c = add(kpis, "div", "", "ehx-kpi-card");
      c.dataset.provenance = prov;
      add(c, "span", label, "muted");
      add(c, "strong", value);
    };
    kpi("NPV", `${data.npv} ${data.currency}`, "calculated");
    kpi("IRR", data.irr_pct != null ? `${data.irr_pct}%` : String(data.irr_status), "calculated");
    kpi(t("Prosty zwrot", "Simple payback"), data.simple_payback_years != null ? `${data.simple_payback_years} y` : "—", "estimated");
    kpi(t("Zdyskontowany zwrot", "Discounted payback"), data.discounted_payback_years != null ? `${data.discounted_payback_years} y` : t("Brak", "None"), "estimated");

    const c1 = add(root, "section", "", "card compact");
    add(c1, "h3", t("Skumulowany zdyskontowany przepływ pieniężny", "Cumulative Discounted Cash Flow"));
    c1.append(renderCashflowCurveSvg({ cumulative: data.cumulative_discounted_cashflow || [], currency: data.currency, lang }));

    const c2 = add(root, "section", "", "card compact");
    add(c2, "h3", t("Analiza wrażliwości (Tornado)", "Sensitivity Analysis (Tornado)"));
    c2.append(renderTornadoSvg({ tornado: data.tornado || [], currency: data.currency, lang }));
    if (data.monte_carlo) {
      add(c2, "p", `Monte Carlo (n=${data.monte_carlo.iterations}, seed=${data.monte_carlo.seed}): P10=${data.monte_carlo.p10_npv} · P50=${data.monte_carlo.p50_npv} · P90=${data.monte_carlo.p90_npv} ${data.currency} (${t("symulowane", "simulated")})`, "muted");
    }
  }
  await load();
}
