// Dedicated Notification Center (Alpha.9, Package A2 — separated from Topology Studio).
export async function mount({ root, call, signal, lang, navigate }) {
  if (signal?.aborted) return;
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };

  let severity = "all";
  let category = "all";
  let unreadOnly = false;
  let data = null;
  let notice = "";

  async function load(op = "sync", extra = {}) {
    try {
      data = await call("building/notifications", {
        payload: { op, severity, category, unread_only: unreadOnly, ...extra },
      });
    } catch {
      data = null;
      notice = t("Centrum powiadomień jest chwilowo niedostępne.", "Notification center is temporarily unavailable.");
    }
    if (!signal?.aborted) draw();
  }

  function draw() {
    root.replaceChildren();
    const top = add(root, "section", "", "card compact");
    const head = add(top, "div", "", "section-head");
    add(head, "h2", t("Centrum powiadomień i zdarzeń", "Notification & Event Center"));
    const unread = data?.unread_count ?? 0;
    add(head, "span", t(`Nieprzeczytane: ${unread}`, `Unread: ${unread}`), unread > 0 ? "ehx-badge" : "ehx-badge");

    const bar = add(top, "div", "", "fp-toolbar");
    const sevSel = add(bar, "select");
    sevSel.id = "notif-filter-severity";
    for (const [v, pl, en] of [
      ["all", "Wszystkie poziomy", "All severities"],
      ["critical", "Krytyczne", "Critical"],
      ["warning", "Ostrzeżenia", "Warning"],
      ["info", "Informacyjne", "Info"],
    ]) sevSel.add(new Option(t(pl, en), v));
    sevSel.value = severity;
    sevSel.onchange = () => { severity = sevSel.value; load("list"); };

    const catSel = add(bar, "select");
    catSel.id = "notif-filter-category";
    for (const [v, pl, en] of [
      ["all", "Wszystkie kategorie", "All categories"],
      ["system_warning", "Ostrzeżenia systemowe", "System warnings"],
      ["sensor_failure", "Błędy czujników", "Sensor failures"],
      ["equipment_anomaly", "Anomalie urządzeń", "Equipment anomalies"],
      ["ai_recommendation", "Rekomendacje AI", "AI recommendations"],
      ["config_conflict", "Konflikty konfiguracji", "Config conflicts"],
      ["missing_prerequisite", "Brakujące wymagania", "Missing prerequisites"],
      ["optimization_event", "Zdarzenia optymalizacji", "Optimization events"],
    ]) catSel.add(new Option(t(pl, en), v));
    catSel.value = category;
    catSel.onchange = () => { category = catSel.value; load("list"); };

    const uLbl = add(bar, "label", "", "toggle");
    const uChk = add(uLbl, "input");
    uChk.type = "checkbox";
    uChk.checked = unreadOnly;
    uChk.onchange = () => { unreadOnly = uChk.checked; load("list"); };
    add(uLbl, "span", t("Tylko nieprzeczytane", "Unread only"));

    const syncBtn = add(bar, "button", t("Odśwież zdarzenia", "Sync events"));
    syncBtn.type = "button";
    syncBtn.onclick = () => load("sync");

    const ackAllBtn = add(bar, "button", t("Potwierdź wszystkie", "Acknowledge all"), "primary");
    ackAllBtn.type = "button";
    ackAllBtn.onclick = () => load("acknowledge_all");

    if (notice) add(top, "p", notice, "muted");

    const items = Array.isArray(data?.items) ? data.items : [];
    const listCard = add(root, "section", "", "card compact");
    if (!items.length) {
      add(listCard, "p", t(
        "Brak powiadomień spełniających wybrane filtry.",
        "No notifications match the selected filters.",
      ), "muted");
      return;
    }

    for (const item of items) {
      const box = add(listCard, "article", "", "ehx-kpi-card");
      box.dataset.severity = item.severity || "info";
      const rHead = add(box, "div", "", "section-head");
      add(rHead, "strong", lang === "pl" ? (item.title_pl || item.title_en) : (item.title_en || item.title_pl));
      const badges = add(rHead, "div", "", "ehx-chip-row");
      const sevBadge = add(badges, "span", String(item.severity || "info").toUpperCase(), "ehx-badge");
      sevBadge.dataset.tone = item.severity === "critical" ? "critical" : item.severity === "warning" ? "warn" : "ok";
      add(badges, "span", String(item.category || ""), "ehx-badge");
      if (item.acknowledged) add(badges, "span", t("Potwierdzone", "Acknowledged"), "ehx-badge");

      add(box, "p", lang === "pl" ? (item.message_pl || "") : (item.message_en || ""), "muted");
      const meta = add(box, "div", "", "ehx-chip-row");
      add(meta, "small", String(item.created_at || "").slice(0, 19).replace("T", " "), "muted");
      if (item.device_id) add(meta, "small", `· ${item.device_id}`, "muted");

      const acts = add(box, "div", "", "ehx-chip-row");
      const readBtn = add(acts, "button", item.read ? t("Oznacz jako nieprzeczytane", "Mark unread") : t("Oznacz jako przeczytane", "Mark read"));
      readBtn.type = "button";
      readBtn.onclick = () => load("mark_read", { notif_id: item.notif_id, read: !item.read });
      if (!item.acknowledged) {
        const ackBtn = add(acts, "button", t("Potwierdź", "Acknowledge"), "primary");
        ackBtn.type = "button";
        ackBtn.onclick = () => load("acknowledge", { notif_id: item.notif_id });
      }
      if (item.target_view && typeof navigate === "function") {
        const goBtn = add(acts, "button", t("Otwórz moduł", "Open module"));
        goBtn.type = "button";
        goBtn.onclick = () => navigate(item.target_view);
      }
    }
  }

  await load("sync");
}
