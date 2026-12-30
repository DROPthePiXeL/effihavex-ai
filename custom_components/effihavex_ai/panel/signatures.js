export async function mount({root, call, lang, zone, signal}) {
  const t = (pl, en) => lang === "pl" ? pl : en;
  const number = new Intl.NumberFormat(lang, {maximumFractionDigits: 4});
  const fmt = n => number.format(n);
  const statuses = {
    disabled: t("Obserwacja wyłączona.", "Observation disabled."),
    unavailable: t("Wybrany licznik jest niedostępny.", "Selected meter unavailable."),
    waiting: t("Zbieranie próbek od chwili wyboru licznika.", "Collecting samples since meter selection."),
    insufficient_resolution: t("Zmiany są rejestrowane zbyt rzadko.", "Changes are recorded too infrequently."),
    no_pattern: t("Brak powtarzalnego cyklu.", "No repeated cycle yet."),
    ready: t("Wykryto podobne zmiany poboru.", "Similar power steps observed."),
  };
  function add(parent, tag, text="", cls="") {
    const n = document.createElement(tag);
    n.className = cls;
    n.textContent = text;
    parent.append(n);
    return n;
  }
  let busy = false;
  async function send(action, fields, status) {
    if (busy) return;
    busy = true;
    status.textContent = t("Odczyt…", "Reading…");
    try {
      const next = await call("signatures/" + action, fields);
      if (signal?.aborted) return;
      draw(next);
    }
    catch { status.textContent = t("Sprawdź dane i odśwież widok.", "Check the inputs and refresh."); }
    finally { busy = false; }
  }
  function draw(data) {
    root.replaceChildren();
    const card = add(root, "section", "", "card compact");
    add(card, "h2", t("Powtarzalne zmiany mocy", "Repeated power changes"));
    add(card, "p", t("Wybierz licznik całkowitego poboru. Od tej chwili integracja przechowa w pamięci 1800 ostatnich zmian. Wyłączenie usuwa próbki i etykiety.",
      "Select a total consumption meter to retain the latest 1,800 power changes in memory. Disabling clears samples and labels."));
    const row = add(card, "div", "", "feature-grid");
    const meter = add(add(row, "label", t("Czujnik mocy", "Power sensor")), "select");
    meter.id = "signature-meter";
    meter.add(new Option(t("Wyłącz obserwację", "Disable observation"), ""));
    for (const s of data.sources) meter.add(new Option(s.name + " · " + s.entity_id, s.entity_id));
    if (data.source && !data.sources.some(s => s.entity_id === data.source)) meter.add(new Option(data.source, data.source));
    meter.value = data.source;
    const save = add(row, "button", t("Zapisz wybór", "Save selection"), "primary");
    const notice = add(card, "strong", statuses[data.status]);
    notice.setAttribute("role", "status");
    save.onclick = () => send("configure", {revision:data.revision,source:meter.value}, notice);
    const info = [t("Próbki ", "Samples ") + data.samples, t("Przerwy ", "Gaps ") + data.gaps];
    if (data.cadence_seconds != null) info.push(t("Typowy odstęp ", "Typical spacing ") + fmt(data.cadence_seconds) + " s");
    if (data.last_sample) info.push(new Date(data.last_sample).toLocaleString(lang, {timeZone: zone}));
    add(card, "p", info.join(" · "));
    add(card, "p", t("Odśwież widok, aby sprawdzić wynik. Potrzebne są co najmniej dwa podobne cykle i odstępy do 60 s. Układ o zmiennej mocy może pozostać nierozpoznany. Nazwę potwierdzasz samodzielnie.",
      "Refresh to check results. At least two similar cycles and samples within 60 s are needed. Variable loads may go undetected. Only you can confirm a name."), "muted");
    for (const m of data.signatures) {
      const item = add(root, "section", "", "card compact");
      add(item, "h3", (m.label || t("Nieopisany wzorzec", "Unnamed pattern")) + " · " + fmt(m.power_kw) + " kW");
      add(item, "p", t("Cykle ", "Cycles ") + m.events + t(" · Szacunek ", " · Estimated ") + fmt(m.estimated_kwh) + " kWh");
      add(item, "p", m.confidence === "moderate" ? t("Umiarkowana pewność", "Moderate confidence") : t("Niska pewność", "Low confidence"), "muted");
      const edit = add(item, "div", "", "feature-grid");
      const label = add(add(edit, "label", t("Nazwa urządzenia", "Device label")), "input");
      label.maxLength = 64;
      label.value = m.label || "";
      const action = add(edit, "button", t("Potwierdź nazwę", "Confirm label"));
      const status = add(item, "span");
      status.setAttribute("role", "status");
      action.onclick = () => send("confirm", {revision:data.revision,key:m.key,label:label.value}, status);
    }
  }
  const initial = await call("signatures/dashboard");
  if (signal?.aborted) return;
  draw(initial);
}
