// Dedicated Installation Topology Studio & Typed Ports Editor (Alpha.9, Package D2).
import { relationshipCanvas } from "./charts.js";

const PORT_DOMAINS = ["electricity", "thermal", "water", "gas", "ventilation", "logical"];

export async function mount({ root, call, signal, lang }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let graph = null;
  let versions = null;
  let domainFilter = "all";
  let selectedId = null;
  let selectedEdgeId = null;
  let statusMsg = "";
  let zoom = 1.0;

  try {
    [graph, versions] = await Promise.all([
      call("building/relationships"),
      call("building/config_versions", { payload: { op: "list" } }),
    ]);
  } catch {
    root.textContent = t("Studio topologii jest chwilowo niedostępne.", "Topology studio is temporarily unavailable.");
    return;
  }
  if (signal?.aborted) return;
  const showGraph = relationshipCanvas(signal);

  function draw() {
    root.replaceChildren();
    const top = add(root, "section", "", "card compact");
    const head = add(top, "div", "", "section-head");
    add(head, "h2", t("Studio topologii instalacji i portów typowanych", "Installation Topology Studio & Typed Ports"));
    add(head, "span", t(
      `${(graph.nodes || []).length} węzłów · ${(graph.edges || []).length} połączeń`,
      `${(graph.nodes || []).length} nodes · ${(graph.edges || []).length} links`,
    ), "ehx-badge");
    add(top, "p", t(
      "Każde połączenie podlega walidacji kompatybilności portów (woda pitna rozdzielona od obiegu CO, DC od AC).",
      "Every link enforces typed port compatibility (potable vs heating loop isolation, DC vs AC).",
    ), "muted");

    const bar = add(top, "div", "", "fp-toolbar");
    const dSel = add(bar, "select");
    dSel.id = "topo-domain-filter";
    dSel.add(new Option(t("Wszystkie domeny", "All domains"), "all"));
    for (const d of PORT_DOMAINS) dSel.add(new Option(d, d));
    dSel.value = domainFilter;
    dSel.onchange = () => { domainFilter = dSel.value; draw(); };
    const zIn = add(bar, "button", "+"); zIn.type = "button"; zIn.onclick = () => { zoom = Math.min(2.0, zoom + 0.2); draw(); };
    const zOut = add(bar, "button", "−"); zOut.type = "button"; zOut.onclick = () => { zoom = Math.max(0.6, zoom - 0.2); draw(); };

    const wrap = add(top, "div", "", "ehx-rel-canvas");
    showGraph(wrap, {
      nodes: graph.nodes || [],
      edges: graph.edges || [],
      filterDomain: domainFilter,
      selectedId, selectedEdgeId, zoom, lang,
      onSelect: (n) => { selectedId = n.id; selectedEdgeId = null; draw(); },
      onSelectEdge: (e) => { selectedEdgeId = e.rel_id || e.edge_id; selectedId = null; draw(); },
    });

    if (selectedId || selectedEdgeId) {
      const info = add(top, "div", "", "ehx-explain-box");
      if (selectedId) {
        const n = (graph.nodes || []).find((x) => x.id === selectedId);
        add(info, "strong", `${n?.label || selectedId} (${n?.kind || "node"})`);
        add(info, "small", ` · entity_count=${n?.entity_count ?? 0}`, "muted");
      } else {
        const e = (graph.edges || []).find((x) => (x.rel_id || x.edge_id) === selectedEdgeId);
        add(info, "strong", `${e?.source_id || e?.source} → ${e?.target_id || e?.target}`);
        add(info, "small", ` · ${e?.medium || e?.domain || "link"} · ${e?.evidence || "configured"}`, "muted");
      }
    }

    const vCard = add(root, "section", "", "card compact");
    add(vCard, "h3", t("Cykl życia wersji topologii (draft → validate → publish)", "Topology revision lifecycle (draft → validate → publish)"));
    const status = add(vCard, "p", statusMsg || t(
      `Zapisane rewizje: ${(versions?.versions || []).length}`,
      `Stored revisions: ${(versions?.versions || []).length}`,
    ), "muted");
    const row = add(vCard, "div", "", "ehx-chip-row");
    const draftBtn = add(row, "button", t("Utwórz szkic (draft)", "Create draft"), "primary");
    draftBtn.type = "button";
    draftBtn.onclick = async () => {
      const res = await call("building/config_versions", { payload: { op: "draft" } }).catch(() => null);
      if (!signal?.aborted && res?.version) {
        statusMsg = `Draft: ${res.version.version_id} (${res.version.lifecycle_state})`;
        draw();
      }
    };
    const valBtn = add(row, "button", t("Waliduj porty i model", "Validate ports & model"));
    valBtn.type = "button";
    valBtn.onclick = async () => {
      const res = await call("building/config_versions", { payload: { op: "validate_snapshot" } }).catch(() => null);
      if (!signal?.aborted && res) {
        statusMsg = res.valid
          ? t("Model poprawny — brak konfliktów portów.", "Model valid — zero port conflicts.")
          : `${t("Błędy walidacji", "Validation errors")}: ${(res.errors || []).join(", ")}`;
        draw();
      }
    };
  }
  draw();
}
