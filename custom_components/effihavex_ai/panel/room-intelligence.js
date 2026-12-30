// Room Intelligence view (Alpha.8, Batch H2 — real geometry or explicit schematic fallback).
import { renderForecastBandSvg } from "./charts.js";

export async function mountRoomIntelligence({ root, call, signal, lang, roomId = "room_salon" }) {
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };
  let data = null;
  try {
    data = await call("building/room_intelligence", { payload: { room_id: roomId } });
  } catch {
    root.textContent = t("Dane pokoju są chwilowo niedostępne.", "Room intelligence temporarily unavailable.");
    return;
  }
  if (signal?.aborted) return;

  root.replaceChildren();
  const card = add(root, "section", "", "card compact");
  const head = add(card, "div", "", "section-head");
  add(head, "h3", `${t("Inteligencja pomieszczenia", "Room Intelligence")} — ${data.geometry?.name || data.room_id}`);
  add(head, "span", data.schematic_fallback
    ? t("Tryb schematyczny · brak geometrii", "Schematic mode · no geometry")
    : t("Geometria 2D powiązana", "2D geometry linked"), "ehx-badge");

  const m = data.metrics || {};
  const grid = add(card, "div", "", "ehx-grid-cards");
  const tile = (k, v, u = "") => {
    const c = add(grid, "div", "", "ehx-kpi-card");
    add(c, "span", k, "muted");
    add(c, "strong", v != null ? `${v}${u}` : t("Brak czujnika", "Unavailable"));
  };
  tile(t("Temperatura", "Temperature"), m.temp_c, " °C");
  tile(t("Wilgotność", "Humidity"), m.humidity_pct, " %");
  tile("CO₂", m.co2_ppm, " ppm");
  tile(t("Obecność", "Occupancy"), m.occupancy == null ? null : (m.occupancy ? t("Wykryta", "Occupied") : t("Brak", "Vacant")));

  if (Array.isArray(data.missing_sensors) && data.missing_sensors.length) {
    add(card, "p", `${t("Brakujące czujniki (nigdy nie zmyślamy wartości)", "Missing sensors (never fabricated)")}: ${data.missing_sensors.join(", ")}`, "muted");
  }
  add(card, "p", `${t("Autonomia pokoju", "Room autonomy")}: ${String(data.autonomy_level || "l0").toUpperCase()} · physical_control_supported=false`, "muted");

  if (data.outdoor_temp_c != null) {
    add(card, "p", `${t("Temperatura zewnętrzna", "Outdoor")}: ${data.outdoor_temp_c} °C (ΔT ${data.outdoor_delta_t_k ?? "—"} K)`, "muted");
  }
  const series = Array.isArray(data.history) && data.history.length
    ? data.history
    : (Array.isArray(data.forecast) && data.forecast.length ? data.forecast : null);
  if (series) {
    card.append(renderForecastBandSvg({ points: series, unit: "°C", lang }));
  } else {
    add(card, "p", t(
      "Brak danych historii/prognozy temperatury pokoju.",
      "Room temperature history/forecast unavailable.",
    ), "muted");
  }
}
