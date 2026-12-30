// Predictive Diagnostics, Device Intelligence & Interactive Global Relationship Graph (Alpha.9, Package D1).
import { relationshipCanvas } from "./charts.js";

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
  let graph = null;
  try {
    [data, graph] = await Promise.all([
      call("building/predictive_diagnostics", { payload: {} }),
      call("building/relationship_graph_full"),
    ]);
  } catch {
    root.textContent = t("Diagnostyka predykcyjna jest chwilowo niedostępna.", "Predictive diagnostics temporarily unavailable.");
    return;
  }
  if (signal?.aborted) return;
  const showGraph = relationshipCanvas(signal);

  let domainFilter = "all";
  let selectedId = null;
  let selectedEdgeId = null;
  let zoom = 1.0;

  function draw() {
    root.replaceChildren();
    const top = add(root, "section", "", "card compact");
    add(top, "h2", t("Konserwacja predykcyjna i inteligencja urządzeń", "Predictive Maintenance & Device Intelligence"));
    add(top, "p", t(
      "Lekkie reguły anomalii oraz wyuczone charakterystyki urządzeń z jawnym pochodzeniem parametrów. Pomiary zagregowane nie identyfikują jednoznacznie pojedynczych urządzeń.",
      "Lightweight anomaly rules and learned device characteristics with explicit provenance. Aggregate measurements never uniquely identify individual appliances.",
    ), "muted");

    const anomalies = Array.isArray(data.findings) ? data.findings : (Array.isArray(data.anomalies) ? data.anomalies : []);
    const aCard = add(root, "section", "", "card compact");
    add(aCard, "h3", `${t("Wykryte anomalie", "Detected anomalies")} (${anomalies.length})`);
    if (!anomalies.length) {
      add(aCard, "p", t("Brak aktywnych anomalii lub zbyt mało historii pomiarowej.", "No active anomalies or insufficient measurement history."), "muted");
    } else {
      for (const a of anomalies) {
        const det = add(aCard, "details", "", "ehx-explain-box");
        const aid = a.anomaly_id || a.rule_id || "anomaly";
        add(det, "summary", `[${a.severity}] ${aid} · ${a.domain} (${Math.round((a.confidence || 0) * 100)}%)`);
        add(det, "p", String(a.evidence || ""), "muted");
        const steps = Array.isArray(a.diagnostic_steps) ? a.diagnostic_steps.join("; ") : (a.suggested_check || "—");
        add(det, "p", `${t("Zalecana kontrola", "Suggested check")}: ${steps}`);
      }
    }

    const profiles = Array.isArray(data.device_intelligence?.profiles)
      ? data.device_intelligence.profiles
      : (Array.isArray(data.device_profiles) ? data.device_profiles : []);
    const dCard = add(root, "section", "", "card compact");
    add(dCard, "h3", `${t("Inteligencja urządzeń", "Device intelligence")} (${profiles.length})`);
    if (!profiles.length) {
      add(dCard, "p", t("Brak skonfigurowanych urządzeń.", "No configured devices."), "muted");
    } else {
      for (const p of profiles) {
        const box = add(dCard, "div", "", "ehx-kpi-card");
        add(box, "strong", p.name || p.device_id);
        add(box, "small", `${p.category || ""} · ${p.cold_start ? t("Zimny start", "Cold start") : t("Aktywny", "Active")}`, "muted");
        add(box, "small", `${t("Próbki", "Samples")}: ${p.sample_count ?? 0}`, "muted");
      }
    }

    if (graph) {
      const gCard = add(root, "section", "", "card compact ehx-expert-only");
      const gHead = add(gCard, "div", "", "section-head");
      add(gHead, "h3", t("Globalny graf zależności (korelacja ≠ przyczynowość)", "Global Relationship Graph (correlation ≠ causation)"));
      add(gHead, "span", `${(graph.nodes || []).length} ${t("węzłów", "nodes")} · ${(graph.edges || []).length} ${t("krawędzi", "edges")}`, "ehx-badge");
      add(gCard, "p", String(graph.disclaimer || "Correlation does not imply causation."), "muted");

      const bar = add(gCard, "div", "", "fp-toolbar");
      const dSel = add(bar, "select");
      dSel.add(new Option(t("Wszystkie domeny", "All domains"), "all"));
      for (const d of ["electricity", "thermal", "water", "gas", "ventilation", "comfort"]) dSel.add(new Option(d, d));
      dSel.value = domainFilter;
      dSel.onchange = () => { domainFilter = dSel.value; draw(); };
      const zIn = add(bar, "button", "+"); zIn.type = "button"; zIn.onclick = () => { zoom = Math.min(2.0, zoom + 0.2); draw(); };
      const zOut = add(bar, "button", "−"); zOut.type = "button"; zOut.onclick = () => { zoom = Math.max(0.6, zoom - 0.2); draw(); };

      const wrap = add(gCard, "div", "", "ehx-rel-canvas");
      showGraph(wrap, {
        nodes: graph.nodes || [], edges: graph.edges || [], filterDomain: domainFilter,
        selectedId, selectedEdgeId, zoom, lang,
        onSelect: (n) => { selectedId = n.id; selectedEdgeId = null; draw(); },
        onSelectEdge: (e) => { selectedEdgeId = e.edge_id || e.rel_id; selectedId = null; draw(); },
      });
      if (selectedId || selectedEdgeId) {
        add(gCard, "small", selectedId
          ? `${t("Wybrany węzeł", "Selected node")}: ${selectedId}`
          : `${t("Wybrana krawędź", "Selected edge")}: ${selectedEdgeId} (${t("dowód jawny, nie automatycznie przyczynowy", "explicit evidence, not auto-causal")})`, "muted");
      }
    }
  }
  draw();
}
