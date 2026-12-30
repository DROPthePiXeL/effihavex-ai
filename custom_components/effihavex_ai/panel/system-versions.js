// Interactive Update Manager & Config Revision Lifecycle (Alpha.9, Package A3).
export async function mount({ root, call, signal, lang }) {
  if (signal?.aborted) return;
  const t = (pl, en) => (lang === "pl" ? pl : en);
  const add = (parent, tag, text = "", cls = "") => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text !== "") el.textContent = text;
    parent.append(el);
    return el;
  };

  let data = null;
  let notice = "";
  let confirmAction = false;

  async function send(op = "list", extra = {}) {
    try {
      const res = await call("building/config_versions", { payload: { op, ...extra } });
      if (signal?.aborted) return;
      if (op === "list") data = res;
      else {
        notice = op === "prepare_backup"
          ? t(`Kopia/integralność DB: ${res.backup?.integrity_ok ? "OK" : "Sprawdź"} (schemat v${res.backup?.schema_version ?? "?"})`,
              `DB backup/integrity: ${res.backup?.integrity_ok ? "OK" : "Check"} (schema v${res.backup?.schema_version ?? "?"})`)
          : op === "validate_snapshot"
            ? (res.valid ? t("Model poprawny — zero błędów.", "Model valid — zero errors.") : t(`Błędy: ${(res.errors || []).join(", ")}`, `Errors: ${(res.errors || []).join(", ")}`))
            : t(`Wykonano operację: ${op}`, `Completed operation: ${op}`);
        data = await call("building/config_versions", { payload: { op: "list" } });
      }
    } catch {
      notice = t("Operacja niedostępna lub nieudana.", "Operation unavailable or failed.");
    }
    if (!signal?.aborted) draw();
  }

  function draw() {
    root.replaceChildren();
    const top = add(root, "section", "", "card compact");
    add(top, "h2", t("Menedżer aktualizacji i wersji konfiguracji", "Update Manager & Configuration Revisions"));
    add(top, "p", t(
      "Aktualizacje nigdy nie są wykonywane automatycznie bez jawnego zatwierdzenia administratora. physical_control_supported=false.",
      "Updates are never performed automatically without explicit administrator confirmation. physical_control_supported=false.",
    ), "muted");

    const inst = data?.installed || {};
    const grid = add(top, "div", "", "ehx-grid-cards");
    const kpi = (k, v) => { const c = add(grid, "div", "", "ehx-kpi-card"); add(c, "span", k, "muted"); add(c, "strong", v); };
    const unknown = t("Brak danych", "Unavailable");
    kpi(t("Produkt / Staging", "Product / Staging"), [inst.product, inst.staging].filter(Boolean).join(" · ") || unknown);
    kpi(t("Worker", "Worker"), String(inst.worker || unknown));
    kpi(t("Schemat SQLite", "SQLite schema"), inst.sqlite_schema == null ? unknown : `v${inst.sqlite_schema}`);
    kpi(
      t("Dostępna aktualizacja", "Available update"),
      data?.update_source_configured
        ? String(data?.available_update?.version || t("Brak nowszej", "Up to date"))
        : t("Źródło nieskonfigurowane", "No source configured"),
    );

    const bar = add(top, "div", "", "fp-toolbar");
    const draftBtn = add(bar, "button", t("Utwórz szkic (draft)", "Create draft"), "primary");
    draftBtn.type = "button";
    draftBtn.onclick = () => send("draft");
    const valBtn = add(bar, "button", t("Waliduj model", "Validate snapshot"));
    valBtn.type = "button";
    valBtn.onclick = () => send("validate_snapshot");
    const bkpBtn = add(bar, "button", t("Sprawdź integralność i kopię", "Verify DB & prepare backup"));
    bkpBtn.type = "button";
    bkpBtn.onclick = () => send("prepare_backup");
    const cLbl = add(bar, "label", "", "toggle");
    const cChk = add(cLbl, "input");
    cChk.type = "checkbox";
    cChk.checked = confirmAction;
    cChk.onchange = () => { confirmAction = cChk.checked; draw(); };
    add(cLbl, "span", t("Zatwierdzam zmianę rewizji", "Confirm revision change"));

    if (notice) add(top, "p", notice, "feedback");

    const compat = Array.isArray(data?.compatibility_checks) ? data.compatibility_checks : [];
    if (compat.length) {
      const cCard = add(root, "section", "", "card compact");
      add(cCard, "h3", t("Kontrole zgodności", "Compatibility checks"));
      for (const c of compat) {
        add(cCard, "p", `[${c.status}] ${c.check}: ${c.detail}`, "muted");
      }
    }

    const rCard = add(root, "section", "", "card compact");
    add(rCard, "h3", t("Historia rewizji (draft → validated → approved → published → rolled_back)", "Revision history (draft → validated → approved → published → rolled_back)"));
    const list = Array.isArray(data?.versions) ? data.versions : [];
    if (!list.length) {
      add(rCard, "p", t("Brak zapisanych rewizji — utwórz pierwszy szkic powyżej.", "No revisions stored yet — create the first draft above."), "muted");
    } else {
      for (const v of list) {
        const row = add(rCard, "div", "", "ehx-kpi-card");
        add(row, "strong", `${v.version_id} · ${v.lifecycle_state}`);
        add(row, "small", `${v.created_at || ""} · hash ${(v.revision_hash || "").slice(0, 12)}`, "muted");
        const acts = add(row, "div", "", "ehx-chip-row");
        if (v.lifecycle_state === "draft") {
          const b = add(acts, "button", t("Waliduj", "Validate"));
          b.type = "button";
          b.onclick = () => send("validate", { version_id: v.version_id });
        }
        if (v.lifecycle_state === "validated") {
          const b = add(acts, "button", t("Zatwierdź", "Approve"));
          b.type = "button";
          b.disabled = !confirmAction;
          b.onclick = () => send("approve", { version_id: v.version_id });
        }
        if (v.lifecycle_state === "approved") {
          const b = add(acts, "button", t("Opublikuj", "Publish"), "primary");
          b.type = "button";
          b.disabled = !confirmAction;
          b.onclick = () => send("publish", { version_id: v.version_id });
        }
        if (v.lifecycle_state === "published") {
          const b = add(acts, "button", t("Wycofaj (rollback)", "Rollback"));
          b.type = "button";
          b.disabled = !confirmAction;
          b.onclick = () => send("rollback", { version_id: v.version_id });
        }
      }
    }

    const notes = add(root, "section", "", "card compact");
    add(notes, "h3", t("Procedura wycofania (rollback) i informacje o wydaniu", "Rollback instructions & release notes"));
    add(notes, "p", String(data?.rollback_instructions || t(
      "Zatrzymaj Home Assistant, przywróć poprzedni katalog custom_components/effihavex_ai oraz kopię bazy SQLite, a następnie uruchom HA ponownie.",
      "Stop Home Assistant, restore the previous custom_components/effihavex_ai folder and SQLite backup, then restart HA.",
    )), "muted");
  }

  await send("list");
}
