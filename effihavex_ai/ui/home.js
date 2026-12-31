// Local draft only. The add-on owns persistence, source validation and revisions.
let session;

const paths = {
  house: "M3 10 12 3l9 7v11h-7v-7h-4v7H3z",
  room: "M4 21V4h16v17M1 21h22M8 4v17m8-9h1",
  meter: "M3 19a10 10 0 1 1 18 0H3Zm9-5 5-6M5 11h1m6-6v1m6 5h1",
  bill: "M5 3h14v18l-3-2-4 2-4-2-3 2zM9 8h6M9 12h4",
  link: "M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-2 2m3 4a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l2-2",
  check: "m5 12 4 4L19 6",
};

function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}

function el(tag, cls, ...children) {
  const node = document.createElement(tag);
  node.className = cls;
  node.append(...children.filter(c => c != null));
  return node;
}

const hint = text => el("p", "hm-note", text);
const row = (...items) => el("div", "hm-row", ...items);
const stack = (...items) => el("div", "hm-stack", ...items);
const field = (label, input) => el("label", "hm-field", label, input);
const title = (symbol, text) => el("h3", "hm-title", icon(symbol), text);

function button(id, text, action, cls = "btn-secondary") {
  const btn = el("button", cls, text);
  btn.type = "button";
  btn.id = "home-" + id;
  btn.onclick = action;
  return btn;
}

function input(id, value, max, change) {
  const control = el("input", "");
  control.id = "home-" + id;
  control.value = value;
  control.maxLength = max;
  control.oninput = () => change(control.value);
  return control;
}

function select(id, entries, value, change) {
  const control = el("select", "");
  control.id = "home-" + id;
  for (const [key, text, disabled] of entries) {
    const option = new Option(text, key);
    option.disabled = Boolean(disabled);
    control.add(option);
  }
  control.value = value;
  control.onchange = () => change(control.value);
  return control;
}

function freshSession(mode, home) {
  return {
    mode, original: JSON.stringify(home), step: home ? 2 : 0,
    draft: home ? JSON.parse(JSON.stringify(home)) : { name: "", rooms: [], bindings: [] },
    roomInput: "", roomIndex: -1, edit: null, index: -1,
  };
}

export function renderHome(context) {
  const host = document.getElementById("home-workspace");
  if (!host) return;
  const { lang, go, save } = context;
  const data = context.data || {};
  const prefs = context.prefs || {};
  const mode = data.mode || prefs.mode || (data.is_demo ? "demo" : "supervisor");
  const stored = prefs.home ?? null;
  if (session?.recheck && data.home?.ac_boundary_confirmed) session = null;
  if (!session || session.mode !== mode || session.original !== JSON.stringify(stored)) {
    session = freshSession(mode, stored);
  }
  if (stored?.ac_boundary_confirmed && data.home?.ac_boundary_confirmed === false && !session.recheck) {
    session.draft.ac_boundary_confirmed = false;
    session.recheck = true;
  }
  const s = session;
  const home = s.draft;
  const t = (pl, en) => lang === "pl" ? pl : en;
  const labels = {
    home_load: t("Zużycie całego domu", "Whole-home consumption"),
    pv: t("Produkcja fotowoltaiki", "Solar generation"),
    battery_charge: t("Ładowanie magazynu", "Battery charging"),
    battery_discharge: t("Rozładowanie magazynu", "Battery discharging"),
    device: t("Zużycie urządzenia", "Device consumption"),
  };
  const kinds = {
    other: t("Inne", "Other"), appliance: t("AGD", "Appliance"), lighting: t("Oświetlenie", "Lighting"),
    heating: t("Ogrzewanie", "Heating"), cooling: t("Chłodzenie", "Cooling"),
    heat_pump: t("Pompa ciepła", "Heat pump"), water_heater: t("Podgrzewacz wody", "Water heater"),
    ev: t("Ładowarka pojazdu", "EV charger"),
  };
  const status = {
    role_conflict: t("Sprzeczne role", "Conflicting roles"),
    unknown_unit: t("Nieznana jednostka", "Unknown unit"),
    incompatible_statistic: t("Niezgodny typ pomiaru", "Incompatible statistic"),
    duplicate: t("Duplikat", "Duplicate"), unavailable: t("Brak danych", "Unavailable"),
    selection_missing: t("Brak źródła", "Missing source"), invalid: t("Błędne dane", "Invalid data"),
    fresh: t("Aktualny pomiar", "Fresh reading"), stale: t("Nieaktualne dane", "Stale reading"),
    unchecked: t("Do sprawdzenia", "Unchecked"),
  };
  const candidates = data.home_candidates || [];
  const byId = new Map(candidates.map(c => [c.entity_id, c]));
  const meters = prefs.meters || data.primary_sources || {};
  const steps = [t("Dom i pokoje", "Home & rooms"), t("Urządzenia", "Devices"), t("Podsumowanie", "Review")];
  const remove = t("Usuń", "Remove");
  const cancel = t("Anuluj", "Cancel");
  const edit = t("Edytuj", "Edit");
  const isDirty = () => s.recheck || s.original !== JSON.stringify(home);

  function draw(focus) {
    renderHome(context);
    if (focus) document.getElementById("home-" + focus)?.focus();
  }

  const message = el("div", "hm-message");
  message.setAttribute("role", "alert");
  message.tabIndex = -1;
  function warn(text, control) {
    message.textContent = text;
    (control || message).focus();
    return false;
  }

  function applyRoom() {
    const name = s.roomInput.trim();
    const control = document.getElementById("home-room-name");
    if (!name) return warn(t("Wpisz nazwę pokoju.", "Enter a room name."), control);
    if (home.rooms.some((r, i) => i !== s.roomIndex && r.toLowerCase() === name.toLowerCase())) {
      return warn(t("Pokój o tej nazwie już istnieje.", "This room name is already in use."), control);
    }
    if (s.roomIndex >= 0) {
      const old = home.rooms[s.roomIndex];
      for (const b of home.bindings) if (b.room === old) b.room = name;
      home.rooms[s.roomIndex] = name;
    } else {
      if (home.rooms.length >= 32) return warn(t("Limit to 32 pokoje.", "Limit of 32 rooms reached."));
      home.rooms.push(name);
    }
    s.roomInput = "";
    s.roomIndex = -1;
    return true;
  }

  function roomsPanel() {
    const name = input("name", home.name, 80, v => { home.name = v; });
    name.required = true;
    const roomName = input("room-name", s.roomInput, 64, v => { s.roomInput = v; });
    const add = button("add-room", s.roomIndex < 0 ? t("Dodaj pokój", "Add room") : t("Zmień nazwę", "Rename"),
      () => { if (applyRoom()) draw("room-name"); });
    roomName.onkeydown = e => {
      if (e.key === "Enter") { e.preventDefault(); add.click(); }
    };
    const controls = row(field(t("Nazwa pokoju", "Room name"), roomName), add);
    if (s.roomIndex >= 0) controls.append(button("cancel-room", cancel, () => {
      s.roomInput = ""; s.roomIndex = -1; draw("room-name");
    }));
    const panel = stack(title("house", t("Jak nazwać ten dom?", "What should we call this home?")),
      field(t("Nazwa domu", "Home name"), name),
      title("room", t("Pokoje i strefy", "Rooms and areas")),
      hint(t("To krok opcjonalny. Pokoje pomagają uporządkować pomiary urządzeń.",
        "Optional. Use rooms to organise device readings.")), controls);
    home.rooms.forEach((room, i) => {
      const change = button("rename-" + i, edit, () => {
        s.roomInput = room; s.roomIndex = i; draw("room-name");
      }, "hm-text");
      const drop = button("remove-room-" + i, remove, () => {
        for (const b of home.bindings) if (b.room === room) b.room = "";
        home.rooms.splice(i, 1);
        if (s.roomIndex === i) { s.roomIndex = -1; s.roomInput = ""; }
        else if (s.roomIndex > i) s.roomIndex--;
        draw("room-name");
      }, "hm-text");
      change.setAttribute("aria-label", edit + " · " + room);
      drop.setAttribute("aria-label", remove + " · " + room);
      const count = home.bindings.filter(b => b.room === room).length;
      panel.append(el("div", "hm-line", stack(el("strong", "", room),
        count ? hint(t("Przypisane pomiary", "Linked readings") + " · " + count) : null), change, drop));
    });
    if (home.bindings.some(b => b.room)) panel.append(hint(t(
      "Po usunięciu pokoju jego urządzenia pozostaną bez przypisania.",
      "Removing a room leaves its devices unassigned.")));
    return panel;
  }

  function choices(candidate) {
    if (!candidate || candidate.issue || candidate.duplicate_of) return [];
    if ([meters.import, meters.export].includes(candidate.entity_id)) return [];
    const others = home.bindings.filter((_, i) => i !== s.index);
    if (others.some(b => b.entity_id === candidate.entity_id)) return [];
    return (candidate.roles || []).filter(role => Object.hasOwn(labels, role) &&
      (role === "device" || role === "pv" || !others.some(b => b.role === role)));
  }

  function applyBinding() {
    const b = s.edit;
    if (!choices(byId.get(b.entity_id)).includes(b.role)) {
      return warn(t("Wybierz dostępny pomiar i jego rolę.", "Choose an available reading and role."));
    }
    b.name = b.name.trim();
    if (b.role === "device" && !b.name) {
      return warn(t("Podaj nazwę urządzenia.", "Enter a device name."), document.getElementById("home-binding-name"));
    }
    if (s.index >= 0) home.bindings[s.index] = b;
    else home.bindings.push(b);
    home.ac_boundary_confirmed = false;
    s.edit = null;
    s.index = -1;
    return true;
  }

  function bindingRows(panel, editable) {
    home.bindings.forEach((b, i) => {
      const c = byId.get(b.entity_id);
      const reading = data.home?.bindings?.find(r => r.entity_id === b.entity_id && r.role === b.role);
      const issue = reading?.issue || c?.issue || (!c && "selection_missing");
      const state = issue || reading?.state || c?.state || "unchecked";
      const info = stack(el("strong", "", b.name || labels[b.role]),
        hint([b.room, b.role === "device" ? kinds[b.kind] : labels[b.role]].filter(Boolean).join(" · ")),
        el("span", "hm-id", b.entity_id),
        el("span", state === "fresh" ? "hm-ok" : "hm-muted",
          [c?.unit || reading?.unit, status[state] || status.unchecked].filter(Boolean).join(" · ")));
      const line = el("div", "hm-line", info);
      if (editable) {
        const change = button("edit-binding-" + i, edit, () => {
          s.edit = { ...b }; s.index = i; draw("entity");
        }, "hm-text");
        const drop = button("remove-binding-" + i, remove, () => {
          home.bindings.splice(i, 1); home.ac_boundary_confirmed = false; draw("entity");
        }, "hm-text");
        for (const action of [change, drop]) {
          action.disabled = !!s.edit;
          action.setAttribute("aria-label", action.textContent + " · " + b.entity_id);
        }
        line.append(change, drop);
      }
      panel.append(line);
    });
  }

  function bindingsPanel() {
    const panel = stack(title("link", t("Połącz pomiary z domem", "Link readings to this home")),
      hint(t("Wybierz liczniki energii z Home Assistant. Możesz pominąć ten krok i pozostać przy pomiarze z sieci.",
        "Choose energy meters from Home Assistant. You can skip this step and use just the grid meter.")));
    const b = s.edit;
    const options = [[ "", t("Wybierz pomiar", "Choose a reading") ]];
    for (const c of candidates) {
      if (!c.roles?.some(role => Object.hasOwn(labels, role)) && !c.issue) continue;
      const note = c.issue || (c.duplicate_of && "duplicate");
      options.push([c.entity_id,
        [c.name !== c.entity_id && c.name, c.entity_id, c.unit, note && status[note]].filter(Boolean).join(" · "),
        !choices(c).length]);
    }
    if (b && !options.some(([id]) => id === b.entity_id)) options.push([b.entity_id, b.entity_id, true]);
    const entity = select("entity", options, b?.entity_id || "", id => {
      const c = byId.get(id);
      const roles = choices(c);
      s.edit = {
        entity_id: id, name: b?.name || (c?.name || "").slice(0, 80),
        role: roles.includes(b?.role) ? b.role : roles.length === 1 ? roles[0] : "",
        room: b?.room || "", kind: b?.kind || "other",
      };
      if (s.edit.role !== "device") s.edit.kind = "other";
      draw("role");
    });
    if (home.bindings.length >= 64 && s.index < 0) {
      panel.append(hint(t("Osiągnięto limit 64 pomiarów.", "Limit of 64 readings reached.")));
    } else if (options.length === 1 && !b) {
      panel.append(hint(t("Brak dodatkowych liczników energii. Sprawdź źródła i odśwież dane.",
        "No additional energy meters found. Check sources and refresh.")));
    } else {
      panel.append(field(t("Licznik energii", "Energy meter"), entity));
    }
    if (b) {
      const c = byId.get(b.entity_id);
      const roles = choices(c);
      const origin = {
        ha_entity_registry: t("Rejestr encji HA", "HA entity registry"),
        ha_energy_panel: t("Panel Energia HA", "HA Energy dashboard"),
        ha_label: t("Etykieta HA", "HA label"),
      };
      panel.append(hint([origin[c?.provenance], c?.unit, status[c?.issue || c?.state] || status.unchecked]
        .filter(Boolean).join(" · ")));
      const role = select("role", [["", t("Wybierz rolę", "Choose a role")], ...roles.map(r => [r, labels[r]])],
        roles.includes(b.role) ? b.role : "", value => {
          b.role = value;
          if (value !== "device") b.kind = "other";
          draw("binding-name");
        });
      const name = input("binding-name", b.name, 80, v => { b.name = v; });
      name.required = b.role === "device";
      panel.append(row(field(t("Co mierzy licznik?", "What does this meter measure?"), role),
        field(name.required ? t("Nazwa urządzenia", "Device name") : t("Nazwa opcjonalna", "Optional name"), name)));
      const extra = row();
      if (b.role === "device") extra.append(field(t("Rodzaj", "Type"),
        select("kind", Object.entries(kinds), b.kind, v => { b.kind = v; })));
      if (home.rooms.length) extra.append(field(t("Pokój", "Room"),
        select("room", [["", t("Bez przypisania", "Unassigned")], ...home.rooms.map(r => [r, r])],
          b.room, v => { b.room = v; })));
      if (extra.childElementCount) panel.append(extra);
      panel.append(row(button("add-binding", s.index < 0 ? t("Dodaj pomiar", "Add reading") : t("Zastosuj", "Apply"),
        () => { if (applyBinding()) draw("entity"); }), button("cancel-binding", cancel, () => {
          s.edit = null; s.index = -1; draw("entity");
        }, "hm-text")));
    }
    if (home.bindings.filter(item => item.role === "pv").length > 1) panel.append(hint(t(
      "Aby zobaczyć produkcję w Przeglądzie, pozostaw przypisany jeden licznik PV. Nie sumujemy kilku instalacji.",
      "Keep a single PV meter linked to see production on the dashboard. Multiple feeds are not added together.")));
    bindingRows(panel, true);
    return panel;
  }

  function reviewPanel() {
    const panel = stack(title("house", home.name),
      hint(t("Pokoje", "Rooms") + " · " + (home.rooms.join(", ") || t("Bez podziału", "Not grouped"))),
      title("link", t("Przypisane pomiary", "Linked readings") + " · " + home.bindings.length));
    bindingRows(panel, false);
    const confirmation = el("input", "");
    confirmation.type = "checkbox";
    confirmation.id = "home-ac-confirmed";
    confirmation.checked = home.ac_boundary_confirmed === true;
    confirmation.onchange = () => {
      home.ac_boundary_confirmed = confirmation.checked;
      draw("ac-confirmed");
    };
    panel.append(el("label", "hm-boundary", confirmation, el("span", "", t(
      "Potwierdzam, że liczniki obejmują całą instalację po stronie AC, w tym wszystkie źródła i magazyny. Pomiar domu nie obejmuje ładowania magazynu.",
      "The meters cover the whole AC installation, including all sources and storage. Home consumption excludes storage charging."))));
    if (stored?.ac_boundary_confirmed && data.home?.ac_boundary_confirmed === false) {
      panel.append(hint(t("Zmieniły się liczniki. Sprawdź powiązania i potwierdź bilans ponownie.",
        "The meters have changed. Check the assignments and confirm the boundary again.")));
    }
    if (!home.bindings.some(b => b.role === "home_load")) panel.append(hint(t(
      "Pobór z sieci nie określa zużycia całego domu. Aby je zobaczyć, przypisz oddzielny licznik zużycia.",
      "Grid import alone cannot establish whole-home consumption. Link a separate consumption meter to see it.")));
    if (stored) {
      const reset = row(button("reset", t("Wyczyść profil", "Reset profile"), () => {
        reset.replaceChildren(hint(t("Usunąć pokoje i przypisania? Liczniki sieci i taryfa pozostaną zapisane.",
          "Remove rooms and links? Your grid meters and tariff will stay saved.")),
          button("reset-confirm", t("Usuń profil", "Remove profile"), () => persist(null)),
          button("cancel-reset", cancel, () => draw("reset"), "hm-text"));
        document.getElementById("home-reset-confirm").focus();
      }, "hm-text"));
      panel.append(reset);
    }
    return panel;
  }

  function move(target) {
    if (s.step === 0 && target > 0) {
      home.name = home.name.trim();
      if (!home.name) return warn(t("Wpisz nazwę domu.", "Enter a home name."), document.getElementById("home-name"));
      if ((s.roomInput.trim() || s.roomIndex >= 0) && !applyRoom()) return;
    }
    if (s.step === 1 && s.edit && !applyBinding()) return;
    s.step = target;
    draw("step-" + (target + 1));
  }

  async function persist(value) {
    if (s.pending) return;
    s.pending = true;
    host.inert = true;
    host.setAttribute("aria-busy", "true");
    let ok = false;
    try { ok = await save(value); }
    finally {
      s.pending = false;
      host.inert = false;
      host.removeAttribute("aria-busy");
      const feedback = el("div", ok ? "banner banner-ok" : "banner banner-err",
        ok ? (value ? t("Zapisano profil lokalnie.", "Profile saved locally.") : t("Usunięto profil.", "Profile removed."))
          : t("Nie zapisano profilu. Sprawdź przypisania i spróbuj ponownie.", "Could not save. Check the linked readings and retry."));
      feedback.setAttribute("role", "status");
      host.querySelector(".hm-feedback")?.remove();
      feedback.classList.add("hm-feedback");
      host.prepend(feedback);
      feedback.scrollIntoView({ block: "nearest" });
    }
  }

  const nav = el("nav", "hm-steps");
  nav.setAttribute("aria-label", t("Etapy konfiguracji", "Setup steps"));
  steps.forEach((label, i) => {
    const step = button("step-" + (i + 1), label, () => move(i), "hm-step");
    step.prepend(el("span", "", i < s.step ? icon("check") : String(i + 1)));
    if (i === s.step) step.setAttribute("aria-current", "step");
    nav.append(step);
  });
  const actions = el("div", "hm-actions");
  if (s.step) actions.append(button("back", t("Wstecz", "Back"), () => move(s.step - 1)));
  if (s.step < 2) actions.append(button("next", t("Dalej", "Next"), () => move(s.step + 1), "btn-primary"));
  else if (isDirty()) actions.append(button("save", t("Zapisz profil", "Save profile"), () => persist(home), "btn-primary"));
  else actions.append(button("overview", t("Otwórz przegląd", "Open overview"), () => go("overview"), "btn-primary"));

  const profile = el("section", "card hm-stack", nav, [roomsPanel, bindingsPanel, reviewPanel][s.step](), message, actions);
  const tariff = prefs.tariff || prefs.addon_config;
  const confirmed = prefs.tariff || data.monthly_bill?.confirmed;
  const aside = el("aside", "hm-stack",
    el("section", "card hm-stack", title("meter", t("Połączenie z siecią", "Grid connection")),
      hint(prefs.meters ? t("Wybrane liczniki", "Selected meters") : t("Wykryte liczniki", "Detected meters")),
      el("strong", "hm-id", meters.import || t("Wybierz licznik poboru", "Choose an import meter")),
      meters.export ? hint(t("Eksport", "Export") + " · " + meters.export) : null,
      hint(status[data.availability?.state] || status.unavailable),
      button("meters", t("Wybierz liczniki", "Choose meters"), () => go("sources"))),
    el("section", "card hm-stack", title("bill", t("Taryfa", "Tariff")),
      hint(confirmed ? [tariff?.tariff_plan === "flat" ? t("Stała", "Flat") : tariff?.tariff_plan,
        tariff?.tariff_currency].filter(Boolean).join(" · ") : t("Do potwierdzenia", "Awaiting confirmation")),
      button("tariff", t("Sprawdź stawki", "Review rates"), () => go("costs"))),
    hint(t("Profil jest lokalny. Przypisania służą wyłącznie do odczytu i nie zmieniają ustawień Home Assistant.",
      "This local profile only links readings. It leaves Home Assistant settings unchanged.")));
  host.replaceChildren(el("div", "hm-layout", profile, aside));
}
