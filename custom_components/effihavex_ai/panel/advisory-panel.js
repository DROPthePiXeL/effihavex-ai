const COMMAND = "effihavex_ai/advisory/";
const TARIFF_COMMAND = "effihavex_ai/tariff/";
const FORECAST_COMMAND = "effihavex_ai/forecast/";
const TIMELINE_COMMAND = "effihavex_ai/timeline/compare";
const PLAN_COMMAND = "effihavex_ai/timeline/plan";
const PLAN_WEIGHTS = ["cost", "pv", "independence", "peak", "comfort"];
const PLAN_OBJECTIVES = [...PLAN_WEIGHTS, "battery", "balanced"];
const PLAN_LIMIT = 8;
const DEVELOPMENT_COMMAND = "effihavex_ai/development/diagnostics";
const ELEMENT_PREFIX = "effihavex-advisory-panel";
const SETTING_LABELS = {
  enabled: "enabled", strategy: "strategy", grid_source_type: "gridSourceType",
  grid_entity_id: "gridSource", grid_positive_import: "gridPolarity",
  grid_import_entity_id: "gridImportSource", grid_export_entity_id: "gridExportSource",
  flexible_load_kw: "loadPower", margin_kw: "margin", max_age_seconds: "age", battery_power_entity_id: "batteryPowerSource",
  battery_positive_discharge: "batteryPolarity", battery_soc_entity_id: "batterySocSource", battery_capacity_kwh: "batteryCapacity",
  min_soc: "minSoc", max_soc: "maxSoc", max_charge_kw: "maxCharge", max_discharge_kw: "maxDischarge",
  charge_efficiency: "chargeEfficiency", discharge_efficiency: "efficiency",
};
const DISPOSITIONS = ["manual_applied", "dismissed"];
const VIEW_GROUPS = {
  monitor: { icon: "mdi:monitor-dashboard", views: ["overview", "energy-flow", "forecasts", "data-quality", "meter-intelligence"] },
  optimization: { icon: "mdi:chart-timeline-variant", views: [
    "optimize", "strategy-studio", "tariffs", "battery-health", "thermal-intelligence", "decision-history",
  ] },
  intelligence: { icon: "mdi:brain", views: [
    "digital-twin", "ai-learning", "model-selection", "model-benchmark", "device-signatures", "predictive-maintenance",
  ] },
  laboratory: { icon: "mdi:flask-outline", views: [
    "what-if", "backtesting", "simulation-lab", "block-studio", "energy-savings-verification",
  ] },
  management: { icon: "mdi:cog-outline", views: [
    "device-management", "setup-wizard", "device-compatibility", "safety-shadow", "resources-compute", "health-center",
    "notification-center", "topology-studio", "update-manager", "export-center", "diagnostics", "system",
  ] },
};
const VIEWS = Object.fromEntries(Object.entries(VIEW_GROUPS).flatMap(([group, { views }]) => views.map((view) => [view, group])));
const DATA_VIEWS = new Set(["overview", "energy-flow", "data-quality", "optimize", "strategy-studio", "decision-history"]);
const OBSERVER_VIEWS = new Set(["overview", "energy-flow", "data-quality", "device-management", "setup-wizard", "diagnostics", "export-center"]);
const LAZY_VIEWS = Object.freeze({
  "what-if": "what-if.js",
  "ai-learning": "learning.js",
  "model-selection": "learning.js",
  "model-benchmark": "learning.js",
  "device-signatures": "signatures.js",
  "block-studio": "blocks.js",
  "safety-shadow": "shadow.js",
  "setup-wizard": "wizard.js",
  "battery-health": "battery-health.js",
  "meter-intelligence": "meter-intelligence.js",
  "thermal-intelligence": "thermal-intelligence.js",
  "device-compatibility": "device-compatibility.js",
  "device-management": "relationships.js",
  "digital-twin": "digital-twin-hub.js",
  "resources-compute": "resources.js",
  "health-center": "health-center.js",
  "predictive-maintenance": "predictive-maintenance.js",
  "energy-savings-verification": "savings-verification.js",
  "backtesting": "backtesting.js",
  "simulation-lab": "roi-planner.js",
  "notification-center": "notification-center.js",
  "topology-studio": "topology-studio.js",
  "update-manager": "system-versions.js",
  "export-center": "export-center.js",
});
const WORKING_VIEWS = new Set([...DATA_VIEWS, ...Object.keys(LAZY_VIEWS), "forecasts", "tariffs", "diagnostics", "system"]);
const FORECAST_TARGETS = { pv: "forecastPV", base_load: "forecastBaseLoad" };
const FORECAST_SETTINGS = { pv_entity_id: "pv", base_load_entity_id: "base_load" };
const FORECAST_STATUSES = new Set(["not_configured", "source_unavailable", "insufficient_history", "recorder_unavailable",
  "query_failed", "ready", "partial"]);
const FORECAST_METHODS = new Set(["weekly_profile", "daily_profile", "persistence", "solar_night_mask"]);
const FORECAST_PAGE_SIZE = 6;
const FORECAST_LOOKBACK_HOURS = 336;
const FORECAST_HORIZON_HOURS = 24;
const FORECAST_REVISION = /^[a-f0-9]{64}$/;
const SENSOR_ID = /^sensor\.[a-z0-9_]{1,250}$/;
const HOUR_MS = 3_600_000;
const TIMELINE_BLOCKERS = new Set(["stopped", "mode_unavailable", "forecast_sources", "forecast_history", "tariff_profile"]);
const TIMELINE_GAPS = new Set(["forecast_gap", "import_price_gap", "export_price_gap", "tariff_gap"]);
const MONITORING_ROLES = { grid_power: "kW", grid_import: "kW", grid_export: "kW", battery_power: "kW", soc: "%" };
const MONITORING_STATUSES = new Set(["ready", "missing", "stale", "invalid", "unavailable", "not_configured"]);
const SOURCE_ROLES = {
  grid_entity_id: ["grid_power", "signed_power_candidate"],
  grid_import_entity_id: ["grid_import", "import_power_candidate"],
  grid_export_entity_id: ["grid_export", "export_power_candidate"],
  battery_power_entity_id: ["battery_power", "battery_power_candidate"],
  battery_soc_entity_id: ["battery_soc", "battery_soc_candidate"],
};
const ROUTE_PREFIX = "#ehx/";
const REQUEST_LIMIT = 40;
const REQUEST_COMMANDS = new Set([
  TIMELINE_COMMAND, PLAN_COMMAND, "effihavex_ai/timeline/compare_tariff_cycle",
  ...["dashboard", "discovery", "evaluate", "history", "preview", "configure", "record", "stop", "resume"].map((command) => COMMAND + command),
  ...["dashboard", "preview", "configure", "forecast"].map((command) => TARIFF_COMMAND + command), DEVELOPMENT_COMMAND,
  ...["dashboard", "configure", "generate"].map((command) => FORECAST_COMMAND + command),
  ...["dashboard", "record", "evaluate"].map((command) => "effihavex_ai/shadow/" + command),
  ...["dashboard", "save", "pause", "history", "balance", "export", "forecast_dashboard", "forecast_generate"].map((command) => "effihavex_ai/observer/" + command),
  ...["list", "save_draft", "calculate", "decide"].map((command) => "effihavex_ai/proposals/" + command),
  ...["dashboard", "select", "benchmark", "promote", "rollback"].map((command) => "effihavex_ai/learning/" + command),
  ...["dashboard", "compare"].map((command) => "effihavex_ai/what_if/" + command),
  ...["dashboard", "configure", "confirm"].map((command) => "effihavex_ai/signatures/" + command),
  ...["dashboard", "save", "delete", "validate"].map((command) => "effihavex_ai/blocks/" + command),
  ...["battery_health", "meter_intelligence", "thermal_intelligence", "device_profiles", "worker_status", "configure_telemetry"].map((command) => "effihavex_ai/intelligence/" + command),
  ...["dashboard", "discover", "get_model", "save_model", "relationships", "device_detail", "objectives", "control_policy", "dry_run", "what_if", "apply_discovery", "repair_preview", "repair_apply", "decision_history", "device_intelligence", "coordinate", "savings_verification", "predictive_diagnostics", "simulate_control", "config_versions", "cashflow", "backtest_faults", "automation_simulate", "multi_resource", "relationship_graph_full", "fixture_preview", "export_report", "floor_plan", "room_intelligence", "notifications"].map((command) => "effihavex_ai/building/" + command),
]);
const REPORT_STATUSES = new Set([
  "baseline", "functional", "complete", "stub", "unavailable",
  "pass", "fail", "not_run", "passed", "failed", "verified", "pending", "not_tested",
  "fast_gate_verified", "unit_tested", "integration_tested", "simulation_tested",
  "hardware_validation_pending", "hardware_validated", "production_qualified",
  "connected", "not_configured", "disabled", "degraded", "ready", "unknown",
  "circuit_open", "offline", "unconfigured",
]);
const ERROR_CODES = new Set([
  "unauthorized", "invalid_format", "invalid_settings", "invalid_configuration", "stale_configuration",
  "unavailable", "not_found", "storage_error", "setup_failed", "startup_error", "panel_failed",
]);
const REPORT_LIMIT = 128;
const DISPLAY_REPORT_ID = /^[a-z0-9][a-z0-9_.-]{0,80}$/i;
const BUILD_FIELDS = ["product", "integration", "engine", "api", "frontend", "id", "git_revision"];
const BUILD_LABELS = [
  "diagnosticProduct", "diagnosticIntegration", "diagnosticEngine", "diagnosticApi",
  "diagnosticFrontend", "diagnosticBuildId", "diagnosticGit",
];
const VERSION = /^v?\d+(?:\.\d+){1,3}(?:[-+._][a-z0-9.]+)?$/i;
const BUILD_ID = /^(?:dev-v?\d+(?:\.\d+){1,3}|(?:ehx-)?v?\d+(?:\.\d+){1,3}[-+._][a-f0-9]{7,64}|[a-f0-9]{7,64})$/i;
const PROFILE_CHOICES = new Set(["ultra_low", "low", "balanced", "performance", "extended", "adaptive", "custom", "auto", "unknown"]);
const THEMES = ["light", "ha", "dark", "contrast"];
const PANEL_URL = new URL(import.meta.url);
const ASSET_VERSION = PANEL_URL.searchParams.get("v") ?? "";
// Keep the tag in sync with advisory_panel.py. A custom-element registration
// survives changes to the panel configuration within the same HA browser tab.
const ELEMENT = /^[a-f0-9]{12}$/.test(ASSET_VERSION) ? `${ELEMENT_PREFIX}-${ASSET_VERSION}` : ELEMENT_PREFIX;
const THEME_STORAGE = "effihavex-ai:theme";
const UI_MODE_STORAGE = "effihavex-ai:ui-mode";
const UI_MODES = ["basic", "expert"];
const REFRESH_INTERVAL = 45_000;
const TARIFF_REFRESH_INTERVAL = 30_000;
const MAX_TARIFF_PROFILES = 8;
const MAX_TARIFF_WINDOWS = 24;
const TARIFF_FORECAST_PAGE_SIZE = 8;
const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6];
const PRICE_FIELDS = { import_price: "tariffImport", export_price: "tariffExport" };
const TARIFF_LABELS = {
  active_profile_id: "tariffActive", name: "tariffName", currency: "tariffCurrency", max_age_seconds: "tariffAge",
  calendar: "tariffCalendar",
  ...PRICE_FIELDS,
};

function assetUrl(name) {
  const asset = new URL(name, PANEL_URL);
  asset.search = PANEL_URL.search;
  return asset.href;
}

function safeIdentifier(value) {
  return typeof value === "string" && DISPLAY_REPORT_ID.test(value) ? value : null;
}

function reportStatus(value) {
  const key = typeof value === "string" ? value.toLowerCase().replace(/[ -]/g, "_") : "";
  return REPORT_STATUSES.has(key) ? key : null;
}

function developmentReport(data) {
  if (data?.schema_version !== 1 || data.non_actuating !== true || !Array.isArray(data.views)
      || !Array.isArray(data.modules)) throw new Error("invalid diagnostics response");
  const build = Object.fromEntries(BUILD_FIELDS.map((key) => {
    const raw = data.build?.[key];
    const value = typeof raw === "number" && Number.isSafeInteger(raw) ? String(raw) : raw;
    const pattern = ["git_revision", "frontend", "id"].includes(key) ? BUILD_ID : key === "api" ? /^\d{1,8}$/ : VERSION;
    return [key, typeof value === "string" && value.length <= 80 && pattern.test(value) ? value : null];
  }));
  const modules = data.modules.slice(0, REPORT_LIMIT).flatMap((record) => {
    const id = safeIdentifier(record?.id);
    if (!id) return [];
    return [{
      id,
      implementation_status: reportStatus(record.implementation_status),
      validation_status: reportStatus(record.validation_status),
      feature_level: typeof record.feature_level === "string" ? record.feature_level.slice(0, 120) : null,
    }];
  });
  const views = Object.fromEntries(data.views.slice(0, REPORT_LIMIT).filter((view) =>
    view && Object.hasOwn(VIEWS, view.id)).map((view) => [view.id, {
    available: view.available === true,
    reason: typeof view.reason === "string" ? view.reason.slice(0, 256) : null,
    limitations: data.modules.find((module) => module?.id === view.module_id)?.limitations,
  }]));
  const fast_gate = {
    status: reportStatus(data.fast_gate?.status),
    checks: (Array.isArray(data.fast_gate?.checks) ? data.fast_gate.checks.slice(0, REPORT_LIMIT) : [])
      .flatMap((check) => {
        const id = safeIdentifier(check?.id);
        return id ? [{ id, status: reportStatus(check.status) }] : [];
      }),
  };
  const queued = data.resources?.queued_tasks;
  const resources = {
    profile: PROFILE_CHOICES.has(data.resources?.profile) ? data.resources.profile : null,
    queued_tasks: Number.isSafeInteger(queued) && queued >= 0 ? queued : null,
  };
  const worker = { status: reportStatus(data.worker?.status) };
  const backend_errors = (Array.isArray(data.backend_errors) ? data.backend_errors.slice(0, REQUEST_LIMIT) : [])
    .map((item) => ERROR_CODES.has(item?.code) ? item.code : "unknown");
  return { schema_version: 1, non_actuating: true, build, modules, views, fast_gate, resources, worker, backend_errors };
}

const LANG = {
  pl: {
    overview: "Monitorowanie", optimize: "Optymalizacja", tariffs: "Taryfy", system: "Ustawienia", navigation: "Nawigacja EffiHavex",
    optimization: "Optymalizacja", intelligence: "Inteligencja", laboratory: "Laboratorium", management: "System",
    "energy-flow": "Przepływ energii", forecasts: "Prognozy", "data-quality": "Jakość danych", "meter-intelligence": "Analiza liczników",
    "strategy-studio": "Edytor strategii", "battery-health": "Stan akumulatora", "thermal-intelligence": "Analiza cieplna",
    "decision-history": "Historia decyzji", "digital-twin": "Cyfrowy bliźniak", "ai-learning": "AI i uczenie",
    "model-selection": "Wybór modelu", "model-benchmark": "Ocena modeli", "device-signatures": "Profile poboru urządzeń",
    "predictive-maintenance": "Prognozowanie usterek", "what-if": "Analiza wariantów", backtesting: "Testy historyczne",
    "simulation-lab": "Laboratorium symulacji", "block-studio": "Edytor bloków", "energy-savings-verification": "Weryfikacja oszczędności",
    "device-management": "Zarządzanie urządzeniami", "setup-wizard": "Konfiguracja krok po kroku",
    "device-compatibility": "Zgodność urządzeń", "safety-shadow": "Bezpieczeństwo i obserwacja", "resources-compute": "Zasoby i obliczenia",
    "health-center": "Stan systemu", "notification-center": "Powiadomienia", "topology-studio": "Topologia instalacji", "update-manager": "Aktualizacje",
    "export-center": "Eksport danych", diagnostics: "Diagnostyka",
    nonActuating: "Wersja deweloperska bez sterowania urządzeniami", viewUnavailable: "Funkcja niedostępna",
    viewUnavailableHelp: "Ten widok nie udostępnia jeszcze działania w tej wersji.",
    availabilityLoading: "Sprawdzanie dostępności funkcji…", diagnosticFailed: "Nie udało się odczytać diagnostyki.",
    diagnosticLoading: "Odczytywanie diagnostyki…", diagnosticBuild: "Informacje o kompilacji", diagnosticModules: "Status modułów",
    diagnosticRuntime: "Stan pracy", diagnosticGate: "Automatyczne sprawdzenia", diagnosticErrors: "Ostatnie błędy",
    diagnosticTiming: "Czasy odpowiedzi API", diagnosticCopy: "Kopiuj raport błędu", diagnosticExport: "Zapisz diagnostykę (JSON)",
    diagnosticCopied: "Skopiowano raport.", diagnosticCopyFallback: "Zaznaczony raport możesz skopiować ręcznie.",
    diagnosticNoErrors: "Brak zarejestrowanych błędów.", diagnosticNoMetrics: "Brak pomiarów.",
    diagnosticReport: "Raport do ręcznego skopiowania", diagnosticAction: "Żądanie", diagnosticElapsed: "Czas",
    diagnosticProduct: "Produkt", diagnosticIntegration: "Integracja", diagnosticEngine: "Silnik", diagnosticApi: "API",
    diagnosticFrontend: "Interfejs", diagnosticBuildId: "Identyfikator kompilacji", diagnosticGit: "Rewizja Git",
    diagnosticWorker: "Proces obliczeniowy", diagnosticProfile: "Profil zasobów", diagnosticQueue: "Zadania w kolejce",
    diagnosticModule: "Moduł", diagnosticImplementation: "Implementacja", diagnosticValidation: "Weryfikacja",
    tariffCurrent: "Bieżące stawki", tariffSettings: "Profil taryfy", tariffName: "Nazwa profilu", tariffCurrency: "Waluta (kod ISO)",
    tariffImport: "Cena zakupu energii", tariffExport: "Cena sprzedaży energii", tariffSource: "Źródło stawki",
    tariffManual: "Ręcznie", tariffEntity: "Encja Home Assistant", tariffRate: "Stawka za kWh",
    tariffPriceSensor: "Encja ze stawką", tariffAge: "Maks. wiek stawki (s)",
    tariffNoProfile: "Skonfiguruj profil taryfy, aby wyświetlić stawki.", tariffUnavailable: "Stawka niedostępna",
    tariffSave: "Zapisz profil", tariffSaved: "Zapisano profil taryfy.", tariffInvalid: "Sprawdź walutę, stawki i wybrane encje.",
    tariffConflict: "Profil zmienił się w Home Assistant. Odśwież go przed kolejnym zapisem.",
    tariffObserved: "Odczytano", tariffRevision: "Rewizja profilu",
    tariffCalendar: "Harmonogram stawek", tariffTimeZone: "Strefa czasowa",
    tariffWindow: "Okno taryfowe", tariffWindowName: "Nazwa okna", tariffWindowAdd: "Dodaj okno", tariffWindowRemove: "Usuń okno",
    tariffWindowDays: "Dni tygodnia", tariffWindowStart: "Godzina rozpoczęcia", tariffWindowEnd: "Godzina zakończenia",
    tariffWindowFrom: "Obowiązuje od", tariffWindowUntil: "Obowiązuje do (bez tego dnia)",
    tariffWindowBase: "Stawki podstawowe", tariffWindowActive: "Bieżące okno taryfowe",
    tariffWindowNext: "Następna zmiana harmonogramu",
    tariffWindowInvalid: "Sprawdź dni, przedział czasowy, daty i stawki okien.",
    tariffWindowHours: "Użyj formatu GG:MM. Koniec dnia zapisz jako 24:00, a okno przez północ podziel na dwa.",
    tariffWindowBaseRate: "Użyj stawki podstawowej", tariffWindowOrigin: "Stawka z harmonogramu",
    tariffWindowPending: "Oczekiwanie na stawkę po zmianie okna",
    tariffPreview: "Podgląd profilu i stawek", tariffPreviewAction: "Sprawdź i pokaż zmiany",
    tariffAdd: "Dodaj profil", tariffRemove: "Usuń profil", tariffEdit: "Edytowany profil",
    tariffActive: "Aktywny profil", tariffInactive: "Brak aktywnego profilu", tariffDraft: "Nowy profil",
    tariffReset: "Przywróć zapisane profile", tariffChooseEntity: "Wybierz encję", tariffUnconfigured: "Nieustawiona",
    tariffUnit: "Wybierz encję z ceną w tej samej walucie za kWh lub MWh.",
    tariffQuoteError: "Nie udało się odczytać taryf. Odśwież widok i spróbuj ponownie.",
    tariffSavedInvalid: "Zapisane ustawienia taryf są nieprawidłowe. Sprawdź je w profilu taryfy.",
    tariffEstimate: "Szacunkowy koszt energii",
    tariffEstimateHelp: "Przy stałej mocy z ostatniego odczytu i bieżących stawkach przez {minutes} min.",
    tariffCost: "Koszt poboru", tariffValue: "Wartość oddawania", tariffNet: "Koszt netto",
    tariffPlan: "Stawki z harmonogramu na 24 godziny", tariffPlanLoad: "Sprawdź przedziały", tariffPlanLoading: "Odczytywanie przedziałów…",
    tariffPlanFailed: "Nie udało się odczytać przedziałów cenowych.", tariffPlanPartial: "Brak stawek w części przedziałów.",
    tariffPlanNoProfile: "Wybierz zapisany profil taryfy.", tariffPlanNoPublication: "Brak czasu zapisania profilu. Zapisz profil ponownie.",
    tariffPlanFuture: "Zapis profilu ma datę w przyszłości.", tariffPlanEntity: "Brak potwierdzonego okresu obowiązywania ceny z encji.",
    tariffPlanNone: "Harmonogram nie zawiera stawek ręcznych w tym okresie.",
    tariffPlanUnset: "Stawka nieustawiona.", tariffPlanPrevious: "Poprzednie przedziały", tariffPlanNext: "Następne przedziały",
    tariff_missing: "Brak encji", tariff_unavailable: "Encja niedostępna", tariff_invalid_unit: "Nieobsługiwana jednostka",
    tariff_currency_mismatch: "Inna waluta niż w profilu", tariff_invalid_value: "Nieprawidłowa wartość",
    tariff_stale: "Odczyt jest zbyt stary", tariff_future: "Czas odczytu jest w przyszłości",
    tariff_not_configured: "Stawka nieustawiona",
    evaluate: "Oceń teraz", evaluating: "Ocenianie…", retry: "Ponów połączenie", refresh: "Odśwież",
    menu: "Menu Home Assistant", loading: "Ładowanie doradcy…", administrator: "Panel jest dostępny dla administratorów.",
    advisory: "Tryb doradczy", monitor: "Monitorowanie", simulation: "Symulacja", shadow: "Tryb obserwacji",
    recommendation: "Bieżąca propozycja", noDecision: "Brak oceny",
    start: "W ustawieniach wybierz źródła i włącz rekomendacje.", proposedPower: "Proponowana moc",
    evaluatedAt: "Oceniono", validUntil: "Ważna do", expired: "Propozycja wygasła", saved: "Zapisano ustawienia.",
    manual: "Zapisz ręczne wykonanie", dismiss: "Odrzuć propozycję",
    manualHelp: "Zapis dotyczy działania wykonanego przez Ciebie. Doradca nie steruje urządzeniami.",
    inputs: "Odczyty z ostatniej oceny", grid: "Sieć", gridBalance: "Bilans sieci", gridDerived: "Obliczony z poboru i oddawania",
    battery: "Akumulator", soc: "Naładowanie",
    importing: "Pobór z sieci", exporting: "Oddawanie do sieci", discharging: "Rozładowanie", charging: "Ładowanie",
    settings: "Źródła i limity", enabled: "Włącz rekomendacje", strategy: "Strategia",
    flexibleLoad: "Elastyczny odbiornik", batteryStrategy: "Magazyn energii", gridSource: "Czujnik mocy na przyłączu",
    gridSourceType: "Pomiar mocy na przyłączu", signed: "Jeden czujnik (moc ze znakiem)", split: "Osobny pomiar poboru i oddawania",
    gridImportSource: "Czujnik mocy pobieranej z sieci", gridExportSource: "Czujnik mocy oddawanej do sieci",
    splitHelp: "Wybierz dwa różne czujniki mocy. Każdy podaje zero albo wartość dodatnią.",
    gridPolarity: "Dodatnia moc oznacza pobór z sieci", loadPower: "Moc odbiornika (kW)", margin: "Margines mocy (kW)",
    age: "Maks. wiek pomiaru (s)", batteryPowerSource: "Czujnik mocy akumulatora", batterySocSource: "Czujnik naładowania",
    batteryPolarity: "Dodatnia moc oznacza rozładowanie", batteryCapacity: "Pojemność akumulatora (kWh)",
    minSoc: "Min. naładowanie (%)", maxSoc: "Maks. naładowanie (%)", maxCharge: "Maks. ładowanie (kW)",
    maxDischarge: "Maks. rozładowanie (kW)", chargeEfficiency: "Sprawność ładowania (ułamek)", efficiency: "Sprawność rozładowania (ułamek)",
    advancedSettings: "Ustawienia zaawansowane (dla ekspertów)",
    advancedSettingsHelp: "Domyślne wartości marginesu i świeżości pomiarów są bezpieczne dla większości instalacji. Elastyczny odbiornik jest właściwością urządzenia w modelu budynku.",
    resetDefaults: "Przywróć domyślne",
    preview: "Sprawdź i pokaż zmiany", apply: "Zastosuj ustawienia", discard: "Odrzuć podgląd", changeList: "Podgląd zmian",
    previewEffect: "Zmiany dotyczą rekomendacji i używanych odczytów.", noChanges: "Brak zmian.",
    stale_preview: "Podgląd stracił ważność. Sprawdź ustawienia ponownie.", yes: "Tak", no: "Nie",
    noSource: "Wybierz czujnik", missingSource: "Niedostępny czujnik",
    discoveryTitle: "Sugestie czujników", discoveryRefresh: "Odśwież sugestie", discoveryLoading: "Wyszukiwanie czujników…",
    discoveryFailed: "Nie udało się odczytać sugestii. Nadal możesz wybrać czujniki ręcznie.",
    discoveryEmpty: "Brak rozpoznanych kandydatów. Wybierz czujniki ręcznie.",
    discoveryHelp: "Sprawdź, co mierzy czujnik i w którym kierunku jest dodatni odczyt. Wybór wymaga podglądu i zapisania ustawień.",
    discoverySuggested: "Sugerowane czujniki", discoveryManual: "Pozostałe czujniki",
    discoveryLow: "Niska pewność", discoveryMedium: "Średnia pewność",
    signed_power_candidate: "Metadane sugerują pomiar mocy na przyłączu (W lub kW).",
    import_power_candidate: "Metadane sugerują pomiar poboru z sieci (W lub kW).",
    export_power_candidate: "Metadane sugerują pomiar oddawania do sieci (W lub kW).",
    battery_power_candidate: "Metadane sugerują pomiar mocy akumulatora (W lub kW).",
    battery_soc_candidate: "Metadane sugerują pomiar naładowania akumulatora (%).",
    sourceConflict: "Wybierz osobny czujnik dla każdej aktywnej roli.",
    duplicate_source: "Czujnik jest już przypisany do innej aktywnej roli.",
    invalid_direction: "Czujnik kierunkowy zwrócił ujemną moc.",
    history: "Dziennik decyzji", noHistory: "Brak wpisów w dzienniku.", fallbackReason: "Szczegóły oceny są niedostępne.",
    disabled: "Wyłączony", standby: "Bez zmian", unavailable: "Brak oceny", proposed: "Propozycja gotowa",
    evaluation: "Ocena", settings_changed: "Zmiana ustawień", manual_applied: "Zgłoszono ręczne wykonanie", dismissed: "Odrzucono propozycję",
    enable_flexible_load: "Włącz elastyczny odbiornik", charge_battery: "Naładuj akumulator", discharge_battery: "Rozładuj akumulator", stop_battery: "Zatrzymaj akumulator",
    policy_disabled: "Rekomendacje są wyłączone lub tryb doradczy jest nieaktywny.",
    missing_measurement: "Brakuje jednego z wymaganych odczytów.", invalid_measurement: "Jeden z wymaganych odczytów jest nieprawidłowy.",
    stale_measurement: "Jeden z odczytów jest starszy niż ustawiony limit.", future_measurement: "Jeden z odczytów pochodzi z przyszłości.",
    configuration_revision_mismatch: "Pomiary pochodzą z innej wersji ustawień.", incoherent_measurements: "Czasy odczytów są zbyt odległe.",
    insufficient_export: "Nadwyżka jest za mała względem mocy odbiornika i marginesu.", export_surplus: "Wykryto nadwyżkę ponad ustawiony margines.",
    import_deficit: "Pobór z sieci przekracza ustawiony margines.", within_guard_margin: "Przepływ mieści się w marginesie mocy.",
    soc_outside_bounds: "Naładowanie jest poza skonfigurowanym zakresem.", soc_limit_reached: "Osiągnięto granicę naładowania.",
    battery_at_target: "Akumulator pracuje już z docelową mocą.", battery_direction_change: "Akumulator musiałby zmienić kierunek pracy.",
    battery_power_limit: "Osiągnięto skonfigurowany limit mocy akumulatora.",
    invalid_settings: "Sprawdź źródła i limity, a następnie spróbuj ponownie.",
    setup: "Konfiguracja doradcy", setupHelp: "Wybierz sposób pomiaru, czujniki i limity przed włączeniem rekomendacji.",
    readiness: "Gotowość danych", ready: "Dane gotowe do oceny", blocked: "Ocena zablokowana", readinessUnknown: "Gotowość niedostępna",
    configuration_required: "Uzupełnij wymagane źródła i limity w ustawieniach.",
    grid_power: "Moc na przyłączu", grid_import: "Moc pobierana z sieci", grid_export: "Moc oddawana do sieci",
    battery_power: "Moc akumulatora", measured: "Pomiary z Home Assistant",
    recorderHistory: "Pokrycie historii w Recorder", checkRecorder: "Sprawdź historię", checkingRecorder: "Sprawdzanie historii…",
    recorderHelp: "Sprawdź dostępność średnich dla zapisanych czujników z ostatnich 168 zakończonych godzin UTC.",
    recorder_not_configured: "Zapisz źródła w ustawieniach, aby sprawdzić historię.",
    recorder_recorder_unavailable: "Recorder jest niedostępny.",
    recorder_query_failed: "Nie udało się odczytać statystyk z Recorder.",
    recorderHours: "godzin ze średnią", recorderChecked: "Liczba godzin ze średnią w badanym okresie",
    sourceUnavailable: "Brak ważnych pomiarów z ostatniej oceny.", safety: "Bezpieczeństwo",
    monitoringInputs: "Bieżące pomiary",
    monitoringGridMissing: "Brak ważnego odczytu mocy na przyłączu.",
    monitoringSplitMissing: "Brak pary zgodnych odczytów poboru i oddawania.",
    monitoringSignedDirection: "Wyznaczono ze znaku mocy na przyłączu",
    monitoringQuality: "Jakość bieżących danych", monitoringRole: "Rola czujnika", monitoringStatus: "Stan odczytu",
    monitoringObserved: "Czas odczytu", monitoringLegacy: "Ta wersja integracji nie udostępnia bieżącej jakości odczytów.",
    monitoring_ready: "Ważne odczyty", monitoring_partial: "Część odczytów dostępna", monitoring_unavailable: "Dane niedostępne",
    monitor_role_ready: "Ważny", monitor_role_missing: "Brak odczytu", monitor_role_stale: "Przeterminowany",
    monitor_role_invalid: "Nieprawidłowy", monitor_role_unavailable: "Niedostępny", monitor_role_not_configured: "Bez przypisanego czujnika",
    forecastSources: "Źródła prognoz", forecastPV: "Produkcja PV", forecastBaseLoad: "Obciążenie bazowe",
    forecastSourceHelp: "Wybierz czujniki mocy w W lub kW. Dla obciążenia bazowego wskaż osobny pomiar poboru odbiorników niezależnych od sterowania.",
    forecastSave: "Zapisz źródła", forecastSaved: "Zapisano źródła prognoz.",
    forecastNotConfigured: "Bez przypisanego czujnika", forecastChoose: "Wybierz i zapisz co najmniej jedno źródło prognozy.",
    forecastSaveFirst: "Zapisz zmienione źródła przed wygenerowaniem prognozy.",
    forecastLoading: "Odczytywanie źródeł prognoz…", forecastLoadError: "Nie udało się odczytać źródeł prognoz. Odśwież widok.",
    forecastSaveError: "Nie udało się zapisać źródeł. Sprawdź wybrane czujniki.",
    forecastStale: "Źródła prognoz zmieniły się w Home Assistant. Odśwież widok.",
    forecastTitle: "Prognoza na 24 godziny", forecastRun: "Wygeneruj prognozę", forecastRunning: "Analizowanie historii…",
    forecastError: "Nie udało się wygenerować prognozy.",
    forecastRecorder: "Średnie godzinowe z rejestratora Home Assistant",
    forecastIssued: "Czas wygenerowania", forecastCoverage: "Historia z 14 dni · {available} z {total} godzin",
    forecastLatest: "Koniec ostatniej godziny z pomiarem", forecastInterval: "Przedział",
    forecastPower: "Średnia prognozowana moc", forecastSamples: "Liczba pomiarów godzinowych · {count}",
    forecastPeak: "Szczyt prognozy", forecastGaps: "Przerwy na wykresie oznaczają brak prognozy.",
    forecastAccuracy: "Średni błąd bezwzględny {mae} · {hours} godz.",
    forecastUnavailable: "Brak prognozy", forecastPrevious: "Poprzednie godziny", forecastNext: "Następne godziny",
    forecastPage: "Przedziały {first}–{last} z {total}",
    forecast_status_not_configured: "Wybierz źródło dla tej prognozy.",
    forecast_status_source_unavailable: "Brak zgodnego czujnika lub statystyk w Recorder.",
    forecast_status_insufficient_history: "Za mało poprawnych danych historycznych do prognozy.",
    forecast_status_recorder_unavailable: "Recorder jest niedostępny.",
    forecast_status_query_failed: "Nie udało się odczytać historii.",
    forecast_status_ready: "Prognoza dostępna dla całego okresu.",
    forecast_status_partial: "Prognoza dostępna dla części okresu.",
    forecast_method_weekly_profile: "Profil tygodniowy", forecast_method_daily_profile: "Profil dobowy",
    forecast_method_persistence: "Ostatni odczyt godzinowy", forecast_method_solar_night_mask: "Maska nocy (brak słońca)",
    timelineTitle: "Kiedy włączyć odbiornik?", timelinePower: "Moc odbiornika (kW)", timelineDuration: "Czas pracy (h)",
    timelineHorizon: "Horyzont (h)", timelineCompare: "Porównaj godziny", timelinePending: "Porównywanie godzin…",
    timelineHelp: "Porównaj koszt pracy ze stałą mocą od kolejnych pełnych godzin. Obliczenia pomijają akumulator i inne sterowane odbiorniki. Program nie uruchomi urządzenia.",
    timelineSources: "Program przygotuje prognozy na podstawie zapisanych źródeł i uwzględni stawki wpisane ręcznie w aktywnej taryfie.",
    timelineCost: "Koszt pracy", timelineEnergy: "Źródła energii", timelineGrid: "Sieć", timelinePV: "PV",
    timelineCoverage: "Wycenione terminy · {count} z {total}", timelineBest: "Najtańszy z wycenionych terminów",
    timelineTie: "Przy równym koszcie pierwszeństwo ma wcześniejsza godzina.",
    timelineSaving: "Oszczędność względem pierwszego terminu ({start}) · {value}",
    timelineNoSaving: "Nie można obliczyć oszczędności, bo dla pierwszej godziny brakuje wyceny.",
    timelineEstimate: "Szacowany koszt obejmuje dodatkowy zakup energii z sieci i utracony przychód ze sprzedaży nadwyżki PV.",
    timelineTable: "Porównanie godzin startu", timelineMark: "Najtaniej", timelineExpires: "Wynik ważny do",
    timelineExpired: "Wynik wygasł. Porównaj godziny ponownie.", timelineIssued: "Prognoza z",
    timelineInvalidPower: "Podaj moc od 0,001 do 10 000 kW z dokładnością do trzech miejsc po przecinku.",
    timelineInvalidHours: "Podaj pełne godziny. Czas pracy wynosi od 1 do 12 h, a horyzont od czasu pracy do 24 h.",
    timelineStale: "Dane zmieniły się podczas obliczeń. Porównaj godziny ponownie.",
    timelineError: "Nie udało się porównać godzin. Spróbuj ponownie.",
    timeline_stopped: "Porównywanie godzin jest wstrzymane razem z rekomendacjami.",
    timeline_mode_unavailable: "Porównanie wymaga trybu monitorowania lub doradczego.",
    timeline_forecast_sources: "W Prognozach zapisz dwa źródła mocy dla produkcji PV i obciążenia bazowego.",
    timeline_forecast_history: "Brakuje prognozy PV lub obciążenia bazowego. Sprawdź dostępność historii w Prognozach.",
    timeline_tariff_profile: "W Taryfach zapisz aktywny profil z ręcznymi stawkami za energię.",
    timeline_no_valid_start: "Nie udało się wycenić żadnego terminu. Sprawdź przyczyny w tabeli.",
    timeline_forecast_gap: "Brak prognozy", timeline_import_price_gap: "Brak ceny zakupu",
    timeline_export_price_gap: "Brak ceny sprzedaży", timeline_tariff_gap: "Brak stawki w taryfie",
    planSimple: "Jeden odbiornik", planMany: "Plan wielu odbiorników", planGoal: "Cel", planResolution: "Krok (min)",
    planLoadCap: "Limit poboru budynku (kW)", planImport: "Limit importu (kW)", planExport: "Limit eksportu (kW)",
    planSite: "Ustawienia instalacji", planStart: "Początek planu", planFinish: "Koniec planu",
    planUnconfirmed: "Brak potwierdzenia spełnienia ograniczeń. Plan został ukryty.",
    planPriorityHelp: "Wyższy priorytet premiuje wcześniejsze zakończenie pracy w ocenie komfortu. Ograniczenia obowiązują dla każdego celu.",
    planCosts: "Koszt dodatkowy", planLoadError: "Sprawdź dane odbiornika",
    planGridHelp: "Limit poboru obejmuje obciążenie bazowe. Podaj limity w kW. Zero oznacza zakaz importu lub eksportu.",
    planHelp: "Wprowadź limity swojej instalacji i czas pracy każdego odbiornika. Plan jest szacunkiem. Program nie wyśle poleceń do urządzeń.",
    planTimes: "Podaj czasy w minutach od następnej pełnej godziny, zgodnie z wybranym krokiem. Przedział 0-120 oznacza pierwsze dwie godziny.",
    planWeights: "Wagi celów od 0 do 100", planAdd: "Dodaj odbiornik", planRemove: "Usuń odbiornik",
    planLoad: "Odbiornik", planName: "Nazwa", planRated: "Moc znamionowa (kW)", planPower: "Moc pracy (kW)",
    planDuration: "Czas pracy (min)", planEarliest: "Najwcześniejszy start (min)", planLatest: "Koniec najpóźniej (min)",
    planPriority: "Priorytet (10 najwyższy)", planEnergy: "Minimum energii w planie (kWh)",
    planMore: "Okna pracy i przerwy", planAllow: "Dozwolone okna", planForbid: "Wykluczone okna",
    planWindows: "Oddziel przedziały przecinkiem. Puste pole nie wprowadza ograniczeń.",
    planInterruptible: "Można przerywać pracę", planRun: "Minimum ciągłej pracy (min)", planDown: "Minimalna przerwa (min)",
    planCompare: "Porównaj strategie", planCalculating: "Wyszukiwanie harmonogramów…",
    planInvalid: "Sprawdź moce, limity, przedziały i zgodność czasów z krokiem obliczeń.",
    planReady: "Plan spełnia ograniczenia", planFallback: "Plan zastępczy spełnia ograniczenia. Może istnieć lepszy wynik.",
    planUnknown: "Nie znaleziono potwierdzonego planu.", planRuns: "Proponowane godziny pracy",
    planVariants: "Porównanie strategii", planEvaluated: "Sprawdzone warianty", planPeak: "Szczyt importu",
    planSaving: "Różnica kosztu względem najwcześniejszego planu", planCostHelp: "Porównujemy dodatkowy koszt pracy odbiorników. Model zakłada, że akumulator pozostaje bezczynny. Rzeczywista produkcja i pobór mogą odbiegać od prognoz.",
    goal_cost: "Najniższy koszt", goal_pv: "Autokonsumpcja PV", goal_independence: "Samowystarczalność",
    goal_peak: "Ograniczenie szczytu", goal_comfort: "Komfort i priorytety", goal_balanced: "Własne wagi",
    goal_battery: "Ochrona akumulatora", goal_earliest: "Najwcześniejszy plan",
    plan_deadline: "Upłynął czas obliczeń.", plan_search_limit: "Osiągnięto limit przeszukiwania.",
    plan_infeasible: "Brak rozwiązania dla tych ograniczeń.", plan_validation_failed: "Nie udało się potwierdzić zgodności planu.",
    safetyHelp: "Programowe zatrzymanie wstrzymuje rekomendacje. Urządzeniami sterujesz w Home Assistant.",
    advisoryOnly: "Wyłącznie rekomendacje", stopped: "Rekomendacje wstrzymane", stop: "Wstrzymaj rekomendacje", resume: "Wznów rekomendacje",
    stopHelp: "Wstrzymano publikowanie nowych rekomendacji.", resumed: "Wznowiono rekomendacje.",
    advisory_stopped: "Wstrzymano rekomendacje", advisory_resumed: "Wznowiono rekomendacje", advisory_resume_requested: "Zlecono wznowienie rekomendacji",
    not_configured: "Silnik obliczeń bez połączenia", version: "Wersja integracji",
    storage_error: "Dziennik lokalny jest niedostępny. Zalecenia są wstrzymane.",
    theme: "Motyw panelu", light: "EffiHavex jasny", ha: "Motyw Home Assistant", dark: "EffiHavex ciemny", contrast: "Wysoki kontrast",
    unauthorized: "Ta czynność wymaga uprawnień administratora.", requestError: "Home Assistant nie przyjął polecenia. Spróbuj ponownie.",
    explanationTitle: "Wyjaśnienie decyzji", explanationConstraints: "Zastosowane ograniczenia",
    explanationAlternatives: "Odrzucone alternatywy", explanationNote: "Ograniczenia modelu",
    polishHolidayToday: "Dzisiaj jest dzień ustawowo wolny w Polsce (wpływa na strefy pozaszczytowe).",
    modeBasic: "Podstawowy", modeExpert: "Ekspert",
    globalSearchPlaceholder: "Szukaj widoku lub funkcji…",
    notificationsLabel: "Powiadomienia", contextHelpLabel: "Pomoc",
    collapseSidebar: "Zwiń menu", expandSidebar: "Rozwiń menu",
    basicModeHint: "Tryb podstawowy upraszcza interfejs — krytyczne alerty i blokady bezpieczeństwa są zawsze widoczne.",
    noNotifications: "Brak aktywnych powiadomień.",
  },
  en: {
    overview: "Monitor", optimize: "Optimize", tariffs: "Tariffs", system: "Settings", navigation: "EffiHavex navigation",
    optimization: "Optimize", intelligence: "Intelligence", laboratory: "Laboratory", management: "System",
    "energy-flow": "Energy flow", forecasts: "Forecasts", "data-quality": "Data quality", "meter-intelligence": "Meter intelligence",
    "strategy-studio": "Strategy Studio", "battery-health": "Battery health", "thermal-intelligence": "Thermal intelligence",
    "decision-history": "Decision history", "digital-twin": "Digital twin", "ai-learning": "AI & learning",
    "model-selection": "Model selection", "model-benchmark": "Model benchmark", "device-signatures": "Device signatures",
    "predictive-maintenance": "Predictive maintenance", "what-if": "What If Lab", backtesting: "Backtesting",
    "simulation-lab": "Simulation Lab", "block-studio": "Block Studio", "energy-savings-verification": "Energy savings verification",
    "device-management": "Device management", "setup-wizard": "Setup wizard", "device-compatibility": "Device compatibility",
    "safety-shadow": "Safety & Shadow Mode", "resources-compute": "Resources & compute", "health-center": "Health Center",
    "notification-center": "Notification Center", "topology-studio": "Topology studio", "update-manager": "Update Manager", "export-center": "Export Center",
    diagnostics: "Diagnostics",
    nonActuating: "Non-actuating development build", viewUnavailable: "Feature unavailable",
    viewUnavailableHelp: "This view has no active functionality in this build.",
    availabilityLoading: "Checking capability availability…", diagnosticFailed: "Could not read diagnostics.",
    diagnosticLoading: "Reading diagnostics…", diagnosticBuild: "Build information", diagnosticModules: "Module status",
    diagnosticRuntime: "Runtime status", diagnosticGate: "Automated checks", diagnosticErrors: "Recent errors",
    diagnosticTiming: "API response times", diagnosticCopy: "Copy bug report", diagnosticExport: "Save diagnostics (JSON)",
    diagnosticCopied: "Report copied.", diagnosticCopyFallback: "Copy the selected report manually.",
    diagnosticNoErrors: "No errors recorded.", diagnosticNoMetrics: "No measurements yet.",
    diagnosticReport: "Report for manual copying", diagnosticAction: "Request", diagnosticElapsed: "Time",
    diagnosticProduct: "Product", diagnosticIntegration: "Integration", diagnosticEngine: "Engine", diagnosticApi: "API",
    diagnosticFrontend: "Frontend", diagnosticBuildId: "Build identifier", diagnosticGit: "Git revision",
    diagnosticWorker: "Compute worker", diagnosticProfile: "Resource profile", diagnosticQueue: "Queued tasks",
    diagnosticModule: "Module", diagnosticImplementation: "Implementation", diagnosticValidation: "Validation",
    tariffCurrent: "Current rates", tariffSettings: "Tariff profile", tariffName: "Profile name", tariffCurrency: "Currency (ISO code)",
    tariffImport: "Import price", tariffExport: "Export price", tariffSource: "Rate source",
    tariffManual: "Manual", tariffEntity: "Home Assistant entity", tariffRate: "Rate per kWh",
    tariffPriceSensor: "Price entity", tariffAge: "Maximum rate age (s)",
    tariffNoProfile: "Configure a tariff profile to view rates.", tariffUnavailable: "Rate unavailable",
    tariffSave: "Save profile", tariffSaved: "Tariff profile saved.", tariffInvalid: "Check the currency, rates and selected entities.",
    tariffConflict: "The profile changed in Home Assistant. Refresh it before saving again.",
    tariffObserved: "Reported at", tariffRevision: "Profile revision",
    tariffCalendar: "Rate schedule", tariffTimeZone: "Time zone",
    tariffWindow: "Tariff window", tariffWindowName: "Window name", tariffWindowAdd: "Add window", tariffWindowRemove: "Remove window",
    tariffWindowDays: "Days of the week", tariffWindowStart: "Start time", tariffWindowEnd: "End time",
    tariffWindowFrom: "Effective from", tariffWindowUntil: "Effective until (excluding this date)",
    tariffWindowBase: "Base rates", tariffWindowActive: "Current tariff window",
    tariffWindowNext: "Next scheduled change",
    tariffWindowInvalid: "Check the days, times, dates and rates in the schedule.",
    tariffWindowHours: "Use HH:MM and enter 24:00 for the end of the day. Split an overnight window in two.",
    tariffWindowBaseRate: "Use base price", tariffWindowOrigin: "Scheduled rate",
    tariffWindowPending: "Waiting for rates after the scheduled change",
    tariffPreview: "Review tariff profiles and rates", tariffPreviewAction: "Validate and preview changes",
    tariffAdd: "Add profile", tariffRemove: "Remove profile", tariffEdit: "Profile to edit",
    tariffActive: "Active profile", tariffInactive: "No active profile", tariffDraft: "New profile",
    tariffReset: "Restore saved profiles", tariffChooseEntity: "Choose an entity", tariffUnconfigured: "Not configured",
    tariffUnit: "Choose an entity with a price in the same currency per kWh or MWh.",
    tariffQuoteError: "Could not read tariffs. Refresh the view and try again.",
    tariffSavedInvalid: "The saved tariff settings are invalid. Review the tariff profile.",
    tariffEstimate: "Estimated energy cost",
    tariffEstimateHelp: "Assumes the last measured power and current rates hold for {minutes} min.",
    tariffCost: "Import cost", tariffValue: "Export value", tariffNet: "Net cost",
    tariffPlan: "Rates from the next 24 hours of the schedule", tariffPlanLoad: "Check price windows", tariffPlanLoading: "Reading price windows…",
    tariffPlanFailed: "Could not read the price windows.", tariffPlanPartial: "Some price windows have missing rates.",
    tariffPlanNoProfile: "Choose a saved tariff profile.", tariffPlanNoPublication: "The profile has no save timestamp. Save the profile again.",
    tariffPlanFuture: "The profile save timestamp is in the future.", tariffPlanEntity: "Entity price validity has not been verified.",
    tariffPlanNone: "The profile has no manually priced windows in this period.",
    tariffPlanUnset: "Rate is not configured.", tariffPlanPrevious: "Previous windows", tariffPlanNext: "Next windows",
    tariff_missing: "Entity missing", tariff_unavailable: "Entity unavailable", tariff_invalid_unit: "Unsupported unit",
    tariff_currency_mismatch: "Currency differs from the profile", tariff_invalid_value: "Invalid value",
    tariff_stale: "Reading is too old", tariff_future: "Reading is dated in the future",
    tariff_not_configured: "Rate is not configured",
    evaluate: "Evaluate now", evaluating: "Evaluating…", retry: "Reconnect", refresh: "Refresh",
    menu: "Home Assistant menu", loading: "Loading the advisor…", administrator: "This panel is available to administrators.",
    advisory: "Advisory", monitor: "Monitoring", simulation: "Simulation", shadow: "Shadow mode",
    recommendation: "Current recommendation", noDecision: "Waiting for an evaluation",
    start: "Open Settings to select your sources and enable recommendations.", proposedPower: "Proposed power",
    evaluatedAt: "Evaluated", validUntil: "Valid until", expired: "Recommendation expired", saved: "Settings saved.",
    manual: "Record manual action", dismiss: "Dismiss recommendation",
    manualHelp: "Record an action you took yourself. The advisor does not control devices.",
    inputs: "Readings from the last evaluation", grid: "Grid", gridBalance: "Net grid power", gridDerived: "Calculated from import and export",
    battery: "Battery", soc: "State of charge",
    importing: "Grid import", exporting: "Grid export", discharging: "Discharging", charging: "Charging",
    settings: "Sources and limits", enabled: "Enable recommendations", strategy: "Strategy",
    flexibleLoad: "Flexible load", batteryStrategy: "Battery storage", gridSource: "Grid power sensor",
    gridSourceType: "Grid power measurement", signed: "One sensor (signed power)", split: "Separate import and export readings",
    gridImportSource: "Grid import power sensor", gridExportSource: "Grid export power sensor",
    splitHelp: "Choose two different power sensors. Each reports zero or a positive value.",
    gridPolarity: "Positive power means grid import", loadPower: "Load power (kW)", margin: "Power margin (kW)",
    age: "Maximum reading age (s)", batteryPowerSource: "Battery power sensor", batterySocSource: "Battery state of charge sensor",
    batteryPolarity: "Positive power means battery discharge", batteryCapacity: "Battery capacity (kWh)",
    minSoc: "Minimum state of charge (%)", maxSoc: "Maximum state of charge (%)", maxCharge: "Maximum charge (kW)",
    maxDischarge: "Maximum discharge (kW)", chargeEfficiency: "Charge efficiency (fraction)", efficiency: "Discharge efficiency (fraction)",
    advancedSettings: "Advanced settings (expert)",
    advancedSettingsHelp: "Default margin and measurement freshness values are safe for most installations. Flexible load is a device capability in the building model.",
    resetDefaults: "Reset defaults",
    preview: "Validate and preview changes", apply: "Apply settings", discard: "Discard preview", changeList: "Proposed changes",
    previewEffect: "The changes affect recommendations and the readings used to produce them.", noChanges: "No changes.",
    stale_preview: "This preview is out of date. Preview your settings again.", yes: "Yes", no: "No",
    noSource: "Choose a sensor", missingSource: "Unavailable sensor",
    discoveryTitle: "Sensor suggestions", discoveryRefresh: "Refresh suggestions", discoveryLoading: "Finding sensors…",
    discoveryFailed: "Suggestions are unavailable. You can still select sensors manually.",
    discoveryEmpty: "No candidates were identified. Select sensors manually.",
    discoveryHelp: "Check what each sensor measures and which direction is positive. Preview and save your selections to apply them.",
    discoverySuggested: "Suggested sensors", discoveryManual: "Other sensors",
    discoveryLow: "Low confidence", discoveryMedium: "Medium confidence",
    signed_power_candidate: "Metadata suggests a grid connection power measurement (W or kW).",
    import_power_candidate: "Metadata suggests a grid import power measurement (W or kW).",
    export_power_candidate: "Metadata suggests a grid export power measurement (W or kW).",
    battery_power_candidate: "Metadata suggests a battery power measurement (W or kW).",
    battery_soc_candidate: "Metadata suggests a battery state of charge measurement (%).",
    sourceConflict: "Choose a separate sensor for each active role.",
    duplicate_source: "This sensor is already assigned to another active role.",
    invalid_direction: "The directional sensor reported negative power.",
    history: "Decision log", noHistory: "The log is empty.", fallbackReason: "Details for this evaluation are unavailable.",
    disabled: "Disabled", standby: "Hold", unavailable: "Waiting for readings", proposed: "Recommendation available",
    evaluation: "Evaluation", settings_changed: "Settings changed", manual_applied: "Manual action recorded", dismissed: "Recommendation dismissed",
    enable_flexible_load: "Turn on the flexible load", charge_battery: "Charge the battery", discharge_battery: "Discharge the battery", stop_battery: "Stop battery",
    policy_disabled: "Recommendations are disabled or advisory mode is inactive.",
    missing_measurement: "One of the required readings is missing.", invalid_measurement: "One of the required readings is invalid.",
    stale_measurement: "A reading is older than its configured limit.", future_measurement: "A reading is dated in the future.",
    configuration_revision_mismatch: "Readings belong to a different configuration revision.", incoherent_measurements: "Readings were taken too far apart.",
    insufficient_export: "Export is below the load power plus the configured margin.", export_surplus: "Export exceeds the configured margin.",
    import_deficit: "Grid import exceeds the configured margin.", within_guard_margin: "Power flow is inside the configured margin.",
    soc_outside_bounds: "State of charge is outside the configured range.", soc_limit_reached: "The state of charge limit was reached.",
    battery_at_target: "The battery is already operating at the target power.", battery_direction_change: "The battery would need to reverse direction.",
    battery_power_limit: "The configured battery power limit was reached.",
    invalid_settings: "Check the sources and limits, then try again.",
    setup: "Advisor setup", setupHelp: "Choose the measurement type, sensors and limits before enabling recommendations.",
    readiness: "Data readiness", ready: "Data ready for evaluation", blocked: "Evaluation blocked", readinessUnknown: "Readiness unavailable",
    configuration_required: "Set the required sources and limits in Settings.",
    grid_power: "Grid power", grid_import: "Grid import power", grid_export: "Grid export power",
    battery_power: "Battery power", measured: "Home Assistant measurements",
    recorderHistory: "Recorder history coverage", checkRecorder: "Check history", checkingRecorder: "Checking history…",
    recorderHelp: "Check hourly averages for the saved sensors over the last 168 completed UTC hours.",
    recorder_not_configured: "Save the sources in Settings to check history.",
    recorder_recorder_unavailable: "Recorder is unavailable.",
    recorder_query_failed: "Unable to read statistics from Recorder.",
    recorderHours: "hours with an average", recorderChecked: "Hours with an average in this period",
    sourceUnavailable: "There are no valid measurements from the last evaluation.", safety: "Safety",
    monitoringInputs: "Current measurements",
    monitoringGridMissing: "A valid grid connection reading is unavailable.",
    monitoringSplitMissing: "A matching pair of import and export readings is unavailable.",
    monitoringSignedDirection: "Derived from the sign of the grid reading",
    monitoringQuality: "Current data quality", monitoringRole: "Sensor role", monitoringStatus: "Reading status",
    monitoringObserved: "Observed at", monitoringLegacy: "This integration version does not provide current reading quality.",
    monitoring_ready: "Valid readings", monitoring_partial: "Partial readings", monitoring_unavailable: "Data unavailable",
    monitor_role_ready: "Valid", monitor_role_missing: "No reading", monitor_role_stale: "Expired",
    monitor_role_invalid: "Invalid", monitor_role_unavailable: "Unavailable", monitor_role_not_configured: "Sensor not configured",
    forecastSources: "Forecast sources", forecastPV: "PV generation", forecastBaseLoad: "Base load",
    forecastSourceHelp: "Select power sensors in W or kW. For base load, choose a separate meter for demand from uncontrolled devices.",
    forecastSave: "Save sources", forecastSaved: "Forecast sources saved.",
    forecastNotConfigured: "No sensor selected", forecastChoose: "Select and save at least one forecast source.",
    forecastSaveFirst: "Save your source changes before generating a forecast.",
    forecastLoading: "Loading forecast sources…", forecastLoadError: "Unable to load forecast sources. Refresh the view.",
    forecastSaveError: "Unable to save the sources. Check the selected sensors.",
    forecastStale: "Forecast sources changed in Home Assistant. Refresh the view.",
    forecastTitle: "24-hour forecast", forecastRun: "Generate forecast", forecastRunning: "Analyzing history…",
    forecastError: "Unable to generate a forecast.",
    forecastRecorder: "Hourly means from Home Assistant Recorder",
    forecastIssued: "Issued at", forecastCoverage: "14-day history · {available} of {total} hours",
    forecastLatest: "End of latest measured hour", forecastInterval: "Interval",
    forecastPower: "Forecast average power", forecastSamples: "Hourly measurements used · {count}",
    forecastPeak: "Forecast peak", forecastGaps: "Gaps in the chart indicate missing forecasts.",
    forecastAccuracy: "Mean absolute error {mae} · {hours} h",
    forecastUnavailable: "No forecast", forecastPrevious: "Previous hours", forecastNext: "Next hours",
    forecastPage: "Intervals {first}–{last} of {total}",
    forecast_status_not_configured: "Select a source for this forecast.",
    forecast_status_source_unavailable: "No compatible sensor or Recorder statistics.",
    forecast_status_insufficient_history: "Too little valid historical data to forecast.",
    forecast_status_recorder_unavailable: "Recorder is unavailable.",
    forecast_status_query_failed: "Unable to read the historical data.",
    forecast_status_ready: "Forecast available for the full horizon.",
    forecast_status_partial: "Forecast available for part of the horizon.",
    forecast_method_weekly_profile: "Weekly profile", forecast_method_daily_profile: "Daily profile",
    forecast_method_persistence: "Latest hourly reading", forecast_method_solar_night_mask: "Night mask (no daylight)",
    timelineTitle: "When should the load run?", timelinePower: "Load power (kW)", timelineDuration: "Duration (h)",
    timelineHorizon: "Horizon (h)", timelineCompare: "Compare start times", timelinePending: "Comparing start times…",
    timelineHelp: "Compare a fixed power draw starting on each upcoming hour. Estimates exclude battery operation and other flexible loads. This comparison does not start a device.",
    timelineSources: "The comparison uses your saved settings to prepare local forecasts and look up future manual rates.",
    timelineCost: "Running cost", timelineEnergy: "Energy sources", timelineGrid: "Grid", timelinePV: "PV",
    timelineCoverage: "Start times with a cost estimate · {count} of {total}", timelineBest: "Lowest cost among priced start times",
    timelineTie: "When costs are equal, the earliest start takes precedence.",
    timelineSaving: "Savings compared with the first start time ({start}) · {value}",
    timelineNoSaving: "Savings are unavailable because the first start time has no cost estimate.",
    timelineEstimate: "Estimated cost includes extra grid purchases and lost revenue from exporting less surplus PV.",
    timelineTable: "Start time comparison", timelineMark: "Lowest cost", timelineExpires: "Result valid until",
    timelineExpired: "The result expired. Compare start times again.", timelineIssued: "Forecast issued",
    timelineInvalidPower: "Enter 0.001 to 10,000 kW with up to three decimal places.",
    timelineInvalidHours: "Use whole hours. Set a duration of 1–12 h and a horizon from the duration up to 24 h.",
    timelineStale: "Inputs changed during calculation. Compare start times again.",
    timelineError: "Unable to compare start times. Please try again.",
    timeline_stopped: "Start time comparisons are suspended along with recommendations.",
    timeline_mode_unavailable: "Comparisons require monitoring or advisory mode.",
    timeline_forecast_sources: "In Forecasts, save two power sensors for PV generation and base load.",
    timeline_forecast_history: "A PV or base-load forecast is missing. Check history coverage in Forecasts.",
    timeline_tariff_profile: "Save an active profile with manual energy rates in Tariffs.",
    timeline_no_valid_start: "Every start time has missing data. See the table for details.",
    timeline_forecast_gap: "Missing forecast", timeline_import_price_gap: "Missing import rate",
    timeline_export_price_gap: "Missing export rate", timeline_tariff_gap: "Missing tariff rate",
    planSimple: "Single load", planMany: "Multi-load plan", planGoal: "Objective", planResolution: "Step (min)",
    planLoadCap: "Site demand limit (kW)", planImport: "Import limit (kW)", planExport: "Export limit (kW)",
    planSite: "Installation settings", planStart: "Plan start", planFinish: "End of plan",
    planUnconfirmed: "Constraints could not be verified. The schedule has been hidden.",
    planPriorityHelp: "Higher priority rewards earlier completion in the comfort score. Constraints apply to every objective.",
    planCosts: "Additional cost", planLoadError: "Check the load settings",
    planGridHelp: "Site demand includes the base load. Enter limits in kW. Zero prohibits imports or exports.",
    planHelp: "Enter installation limits and operating times for each load. The plan is an estimate. No device commands are sent.",
    planTimes: "Use minutes from the next full hour in multiples of the selected step. The interval 0-120 covers the first two hours.",
    planWeights: "Objective weights from 0 to 100", planAdd: "Add load", planRemove: "Remove load",
    planLoad: "Load", planName: "Name", planRated: "Rated power (kW)", planPower: "Operating power (kW)",
    planDuration: "Duration (min)", planEarliest: "Earliest start (min)", planLatest: "Latest finish (min)",
    planPriority: "Priority (10 highest)", planEnergy: "Minimum plan energy (kWh)",
    planMore: "Operating windows and breaks", planAllow: "Allowed windows", planForbid: "Excluded windows",
    planWindows: "Separate intervals with commas. Leave blank for no restrictions.",
    planInterruptible: "Allow interruptions", planRun: "Minimum run (min)", planDown: "Minimum break (min)",
    planCompare: "Compare strategies", planCalculating: "Searching for schedules…",
    planInvalid: "Check power, limits, window boundaries and alignment with the calculation step.",
    planReady: "Plan meets the constraints", planFallback: "Alternative plan meets the constraints. A better result may exist.",
    planUnknown: "No validated plan found.", planRuns: "Proposed operating times",
    planVariants: "Strategy comparison", planEvaluated: "Options checked", planPeak: "Peak import",
    planSaving: "Cost difference from the earliest plan", planCostHelp: "We compare additional load costs with the battery held idle. Actual generation and consumption may differ from forecasts.",
    goal_cost: "Lowest cost", goal_pv: "PV self-consumption", goal_independence: "Self-sufficiency",
    goal_peak: "Peak shaving", goal_comfort: "Comfort and priorities", goal_balanced: "Custom weights",
    goal_battery: "Battery preservation", goal_earliest: "Earliest plan",
    plan_deadline: "Calculation deadline reached.", plan_search_limit: "Search limit reached.",
    plan_infeasible: "No schedule meets these constraints.", plan_validation_failed: "Schedule validation failed.",
    safetyHelp: "The software stop suspends recommendations. You control devices through Home Assistant.",
    advisoryOnly: "Recommendations only", stopped: "Recommendations suspended", stop: "Suspend recommendations", resume: "Resume recommendations",
    stopHelp: "Publishing of new recommendations is suspended.", resumed: "Recommendations resumed.",
    advisory_stopped: "Recommendations suspended", advisory_resumed: "Recommendations resumed", advisory_resume_requested: "Resume requested",
    not_configured: "Compute engine unconfigured", version: "Integration version",
    storage_error: "The local log is unavailable. Recommendations are suspended.",
    theme: "Panel theme", light: "EffiHavex Light", ha: "Home Assistant theme", dark: "EffiHavex Dark", contrast: "High contrast",
    unauthorized: "This operation requires administrator access.", requestError: "Home Assistant did not accept the request. Try again.",
    explanationTitle: "Decision explanation", explanationConstraints: "Applied constraints",
    explanationAlternatives: "Rejected alternatives", explanationNote: "Model limitations",
    polishHolidayToday: "Today is a Polish public holiday (affects off-peak tariff zones).",
    modeBasic: "Basic", modeExpert: "Expert",
    globalSearchPlaceholder: "Search views or features…",
    notificationsLabel: "Notifications", contextHelpLabel: "Help",
    collapseSidebar: "Collapse sidebar", expandSidebar: "Expand sidebar",
    basicModeHint: "Basic mode simplifies technical controls — critical alerts and safety locks remain visible.",
    noNotifications: "No active notifications.",
  },
};

function validForecast(report, revision) {
  const issued = Date.parse(report?.issued_at);
  if (report?.schema_version !== 1 || report.configuration_revision !== revision || !Number.isFinite(issued)
      || report.source !== "recorder_hourly_mean" || report.lookback_hours !== FORECAST_LOOKBACK_HOURS
      || report.horizon_hours !== FORECAST_HORIZON_HOURS || !Array.isArray(report.targets)
      || report.targets.length !== Object.keys(FORECAST_TARGETS).length) return false;
  const roles = new Set();
  const first = (Math.floor(issued / HOUR_MS) + 1) * HOUR_MS;
  for (const target of report.targets) {
    if (!Object.hasOwn(FORECAST_TARGETS, target?.role) || roles.has(target.role)
        || !FORECAST_STATUSES.has(target.status) || !Array.isArray(target.points)
        || !Number.isInteger(target.history_hours) || target.history_hours < 0
        || target.history_hours > FORECAST_LOOKBACK_HOURS) return false;
    roles.add(target.role);
    if (!["ready", "partial"].includes(target.status)) {
      if (target.points.length) return false;
      continue;
    }
    if (target.points.length !== FORECAST_HORIZON_HOURS) return false;
    let known = 0;
    for (const [index, point] of target.points.entries()) {
      const start = first + index * HOUR_MS;
      if (Date.parse(point?.start) !== start || Date.parse(point.end) !== start + HOUR_MS) return false;
      if (point.kw === null && point.method === null && point.sample_count === 0) continue;
      if (!Number.isFinite(point.kw) || point.kw < 0 || !FORECAST_METHODS.has(point.method)
          || !Number.isInteger(point.sample_count)
          || (point.method === "solar_night_mask"
            ? point.sample_count < 0 || point.sample_count > target.history_hours
            : point.sample_count < 1 || point.sample_count > target.history_hours)
          || (target.role === "pv" && point.method === "persistence")) return false;
      known += 1;
    }
    if (!known || (target.status === "ready") !== (known === target.points.length)) return false;
  }
  return true;
}

function timelineFields(power, duration, horizon) {
  const kw = power.trim().replace(",", ".");
  if (!/^\d{1,5}(?:\.\d{1,3})?$/.test(kw) || Number(kw) <= 0 || Number(kw) > 10_000) {
    return { error: "timelineInvalidPower" };
  }
  const hours = [duration, horizon];
  if (!hours.every((value) => /^\d{1,2}$/.test(value) && Number(value) > 0)
      || Number(duration) > 12 || Number(horizon) > 24 || Number(duration) > Number(horizon)) {
    return { error: "timelineInvalidHours" };
  }
  return { power_kw: String(Number(kw)), duration_hours: Number(duration), horizon_hours: Number(horizon) };
}

function validTimeline(report, fields) {
  const decimal = (value) => typeof value === "string" && /^-?\d+(?:\.\d+)?$/.test(value) && Number.isFinite(Number(value));
  if (report?.schema_version !== 1 || !Array.isArray(report.candidates) || !decimal(report.power_kw)
      || Number(report.power_kw) !== Number(fields.power_kw) || report.duration_hours !== fields.duration_hours
      || report.horizon_hours !== fields.horizon_hours) return false;
  const { candidates, status, reason, valid_count: count, best_index: best, savings } = report;
  if (!candidates.length) return status === "unavailable" && TIMELINE_BLOCKERS.has(reason)
    && count === 0 && best === null && savings === null;
  const expiry = Date.parse(report.expires_at);
  const issued = Date.parse(report.issued_at);
  if (candidates.length !== fields.horizon_hours - fields.duration_hours + 1
      || typeof report.profile_name !== "string" || !/^[A-Z]{3}$/.test(report.currency)
      || !(issued <= Date.parse(report.as_of) && Date.parse(report.as_of) < expiry)
      || expiry !== (Math.floor(issued / HOUR_MS) + 1) * HOUR_MS) return false;
  let valid = 0;
  for (const [index, slot] of candidates.entries()) {
    const start = expiry + index * HOUR_MS;
    if (Date.parse(slot?.start) !== start || Date.parse(slot.end) !== start + fields.duration_hours * HOUR_MS) return false;
    if (TIMELINE_GAPS.has(slot.reason) && slot.cost === null && slot.grid_kwh === null && slot.pv_kwh === null) continue;
    if (slot.reason !== null || !decimal(slot.cost)
        || ![slot.grid_kwh, slot.pv_kwh].every((value) => decimal(value) && Number(value) >= 0)) return false;
    valid += 1;
  }
  if (valid !== count) return false;
  if (!valid) return status === "unavailable" && reason === "no_valid_start" && best === null && savings === null;
  return status === (valid === candidates.length ? "ready" : "partial") && reason === null
    && Number.isInteger(best) && candidates[best]?.reason === null
    && (candidates[0].reason ? savings === null : decimal(savings) && Number(savings) >= 0);
}

function planWindows(value, step, end) {
  if (!value.trim()) return [];
  const windows = value.split(",");
  if (windows.length > 24) throw new RangeError();
  return windows.map((pair) => {
    const match = pair.trim().match(/^(\d{1,4})\s*[-–]\s*(\d{1,4})$/);
    if (!match) throw new RangeError();
    const [a, b] = match.slice(1).map(Number);
    if (a % step || b % step || a >= b || b > end) throw new RangeError();
    return [a, b];
  });
}

function planFields(site, rows) {
  const integer = (raw, min, max, step = 1) => {
    const n = Number(raw);
    if (!/^\d{1,4}$/.test(raw) || n < min || n > max || n % step) throw new RangeError();
    return n;
  };
  const decimal = (raw, min = 0, max = 10_000) => {
    const value = raw.trim().replace(",", ".");
    if (!/^\d{1,6}(?:\.\d{1,3})?$/.test(value) || Number(value) < min || Number(value) > max) throw new RangeError();
    return String(Number(value));
  };
  let rowIndex = -1;
  try {
    const horizon = integer(site.horizon_hours, 1, 24), end = horizon * 60;
    const step = Number(site.step_minutes);
    if (![15, 30, 60].includes(step) || !PLAN_OBJECTIVES.includes(site.objective)
        || !rows.length || rows.length > PLAN_LIMIT) throw new RangeError();
    const weights = Object.fromEntries(PLAN_WEIGHTS.map((goal) => [goal,
      site.objective === "balanced" ? integer(site["weight_" + goal], 0, 100) : 1]));
    if (!Object.values(weights).some(Boolean)) throw new RangeError();
    const settings = { horizon_hours: horizon, step_minutes: step, objective: site.objective, weights,
      max_load_kw: decimal(site.max_load_kw, 0.001), import_limit_kw: decimal(site.import_limit_kw),
      export_limit_kw: decimal(site.export_limit_kw) };
    settings.loads = rows.map((row, i) => {
      rowIndex = i;
      const name = row.name.trim();
      const rated = decimal(row.rated_kw, 0.001);
      const duration = integer(row.duration_minutes, step, end, step);
      const earliest = integer(row.earliest_minute, 0, end - duration, step);
      const latest = integer(row.latest_minute || String(end), earliest + duration, end, step);
      if (!name || name.length > 80) throw new RangeError();
      return {
        id: "load_" + (i + 1), name, rated_kw: rated, power_kw: decimal(row.power_kw, 0.001, Number(rated)),
        duration_minutes: duration, earliest_minute: earliest, latest_minute: latest,
        allowed: planWindows(row.allowed, step, end), forbidden: planWindows(row.forbidden, step, end),
        priority: integer(row.priority, 1, 10), daily_kwh: decimal(row.daily_kwh, 0, 240_000),
        interruptible: row.interruptible,
        min_run_minutes: row.interruptible ? integer(row.min_run_minutes || String(step), step, duration, step) : duration,
        min_down_minutes: row.interruptible ? integer(row.min_down_minutes, 0, end, step) : 0,
      };
    });
    return { settings };
  } catch {
    return { error: "planInvalid", rowIndex };
  }
}

function validPlan(report, settings) {
  if (report?.schema_version !== 1) return false;
  const { plan } = report;
  if (plan === null) return TIMELINE_BLOCKERS.has(report.reason);
  const first = Date.parse(report.expires_at), issued = Date.parse(report.issued_at);
  if (plan?.schema_version !== 1 || plan.objective !== settings.objective || report.reason !== null
      || !(issued <= Date.parse(report.as_of) && Date.parse(report.as_of) < first)
      || first !== (Math.floor(issued / HOUR_MS) + 1) * HOUR_MS || !/^[A-Z]{3}$/.test(report.currency)
      || typeof report.profile_name !== "string" || !Array.isArray(plan.runs) || !Array.isArray(plan.alternatives)
      || !Number.isInteger(plan.evaluated) || plan.evaluated < 0) return false;
  const limited = ["deadline", "search_limit"].includes(plan.reason) || TIMELINE_GAPS.has(plan.reason);
  if (plan.status === "unavailable") return !plan.runs.length && !plan.validated
    && (limited || ["infeasible", "validation_failed"].includes(plan.reason));
  const amount = (v) => typeof v === "string" && /^-?\d+(?:\.\d+)?$/.test(v) && Number.isFinite(Number(v));
  const metrics = (item) => amount(item?.cost) && [item.grid_kwh, item.pv_kwh, item.peak_kw]
    .every((v) => amount(v) && Number(v) >= 0);
  if (plan.validated !== true || !metrics(plan) || !(plan.savings === null || amount(plan.savings))
      || !(plan.status === "ready" && plan.optimal === true && plan.reason === null
        || plan.status === "fallback" && plan.optimal === false && limited)
      || plan.runs.length > PLAN_LIMIT * 96 || !plan.alternatives.length || plan.alternatives.length > PLAN_OBJECTIVES.length + 1
      || !plan.alternatives.every((item) => metrics(item) && (item.objective === "earliest" || PLAN_OBJECTIVES.includes(item.objective)))) return false;
  const runs = new Map(settings.loads.map((load) => [load.id, []]));
  for (const run of plan.runs) {
    if (!runs.has(run?.id) || !amount(run.power_kw)) return false;
    runs.get(run.id).push(run);
  }
  // Reject malformed or unrelated results before displaying any proposed times.
  return settings.loads.every((load) => {
    let minutes = 0, previous = null;
    const blocks = runs.get(load.id).sort((a, b) => Date.parse(a.start) - Date.parse(b.start));
    if (!load.interruptible && blocks.length !== 1) return false;
    for (const block of blocks) {
      const start = (Date.parse(block.start) - first) / 60000, end = (Date.parse(block.end) - first) / 60000;
      if (!Number.isInteger(start) || !Number.isInteger(end) || start % settings.step_minutes || end % settings.step_minutes
          || start < load.earliest_minute || end > load.latest_minute || end - start < load.min_run_minutes
          || (previous !== null && start - previous < load.min_down_minutes) || Number(block.power_kw) !== Number(load.power_kw)) return false;
      minutes += end - start;
      previous = end;
    }
    return minutes === load.duration_minutes;
  });
}

class EffiHavexAdvisoryPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._language = "en";
    this._view = "overview";
    this._session = 0;
    this._forecastSession = 0;
    this._timelineSession = 0;
    this._tariffSession = 0;
    this._diagnosticSession = 0;
    this._discoverySession = 0;
    this._requests = [];
    this._restoreView = () => {
      const hash = window.location.hash;
      const route = hash.startsWith(ROUTE_PREFIX) ? hash.slice(ROUTE_PREFIX.length) : "overview";
      if (route !== this._view) this._setView(route);
    };
    this._refreshMeasurements = () => {
      if (!document.hidden && this._dashboard) this._renderMonitoring();
      if (!document.hidden) this._expireTimeline();
    };
    this._busy = false;
    this._theme = "light";
    this._uiMode = "expert";
    this._sidebarCollapsed = false;
    try {
      const theme = localStorage.getItem(THEME_STORAGE);
      if (THEMES.includes(theme)) this._theme = theme;
      const savedMode = localStorage.getItem(UI_MODE_STORAGE);
      if (UI_MODES.includes(savedMode)) this._uiMode = savedMode;
    } catch { /* Storage is optional for browser-local preferences. */ }
  }

  set hass(value) {
    const changed = !this._hass || this._hass.connection !== value.connection || this._hass.user?.id !== value.user?.id
      || this._hass.user?.is_admin !== value.user?.is_admin;
    const language = String(value.locale?.language ?? value.language ?? "en").toLowerCase().startsWith("pl") ? "pl" : "en";
    const localeChanged = language !== this._language;
    if (changed || localeChanged || value.config?.time_zone !== this._hass?.config?.time_zone) this._clearTimeline();
    this._hass = value;
    this._language = language;
    if (changed) {
      clearTimeout(this._monitoringTimer);
      this._session += 1;
      this._dashboard = null;
      this._preview = null;
      this._historyCoverage = null;
      this._busy = false;
      this._connected = false;
      this._clearTariffs();
      this._clearForecast();
      this._clearDevelopment();
      this._clearDiscovery();
    }
    if (!this.isConnected) return;
    if (changed || localeChanged || !this._element("content")) this._mount();
    if (changed) this._load();
  }

  connectedCallback() {
    window.addEventListener("hashchange", this._restoreView);
    window.addEventListener("popstate", this._restoreView);
    document.addEventListener("visibilitychange", this._refreshMeasurements);
    this._mount();
    this._restoreView();
    this._load();
    this._pollTimer = setInterval(() => {
      if (!document.hidden && DATA_VIEWS.has(this._view) && this._dashboard && this._connected) this._load(true);
      if (!document.hidden && this._connected) this._observer?.refresh?.(true);
    }, REFRESH_INTERVAL);
    this._tariffPollTimer = setInterval(() => {
      if (!document.hidden && this._view === "tariffs" && this._tariffDashboard) this._sendTariff("dashboard");
    }, TARIFF_REFRESH_INTERVAL);
  }

  disconnectedCallback() {
    this._disposeObserver();
    this._disposeFeature();
    window.removeEventListener("hashchange", this._restoreView);
    window.removeEventListener("popstate", this._restoreView);
    document.removeEventListener("visibilitychange", this._refreshMeasurements);
    this._session += 1;
    this._dashboard = null;
    this._preview = null;
    this._historyCoverage = null;
    this._busy = false;
    this._clearTariffs();
    this._clearForecast();
    this._clearTimeline();
    this._clearDevelopment();
    this._clearDiscovery();
    clearTimeout(this._expiryTimer);
    clearTimeout(this._monitoringTimer);
    clearTimeout(this._previewTimer);
    clearInterval(this._pollTimer);
    clearInterval(this._tariffPollTimer);
  }

  _element(id) { return this.shadowRoot.getElementById(id); }
  _text(id, value) { this._element(id).textContent = value; }
  _translation(key, fallback = "") {
    const strings = LANG[this._language];
    return Object.hasOwn(strings, key) ? strings[key] : fallback;
  }

  _mount() {
    this._disposeObserver();
    const t = (key) => this._translation(key);
    const sensor = (name, label) => `<div class="source-field">
      <label>${t(label)}<select name="${name}" aria-describedby="${name}-discovery"></select></label>
      <p class="muted" id="${name}-discovery" hidden></p>
    </div>`;
    const number = (name, label, range = 'min="0"', step = "any") =>
      `<label>${t(label)}<input name="${name}" type="number" ${range} step="${step}" required></label>`;
    const checkbox = (name, label) =>
      `<label class="toggle wide"><input name="${name}" type="checkbox">${t(label)}</label>`;
    const icon = (name) => `<ha-icon icon="${name}" aria-hidden="true"></ha-icon>`;
    const navigation = Object.entries(VIEW_GROUPS);
    const shortLabels = this._language === "pl" ? ["Dane", "Plany", "Analiza", "Testy", "System"]
      : ["Data", "Plans", "Insights", "Lab", "System"];
    const groupButton = ([name, group], i) => `<button type="button" data-group="${name}" aria-controls="section-${name}"
      aria-expanded="false" aria-label="${t(name)}">${icon(group.icon)}<span>${t(name)}</span><span class="short-label">${shortLabels[i]}</span></button>`;
    const viewButtons = ([name, group]) => `<div class="nav-views" id="section-${name}" hidden>${group.views.map((view) =>
      `<button type="button" data-view="${view}">${t(view)}</button>`).join("")}</div>`;
    const readiness = (id) => `<div class="compact"><p id="${id}-state"></p><ul class="issue-list" id="${id}-issues"></ul></div>`;
    const priceFields = ([role, label], prefix = "") => `<fieldset class="tariff-rate fields">
      <legend>${t(label)}</legend>
      <label>${t("tariffSource")}<select name="${prefix}${role}_mode">
        ${prefix ? `<option value="base">${t("tariffWindowBaseRate")}</option>` : ""}
        <option value="unconfigured">${t("tariffUnconfigured")}</option><option value="manual">${t("tariffManual")}</option>
        <option value="entity">${t("tariffEntity")}</option>
      </select></label>
      <label hidden>${t("tariffRate")}<input name="${prefix}${role}_value" type="text" inputmode="decimal" maxlength="48" required></label>
      <label hidden>${t("tariffPriceSensor")}<select name="${prefix}${role}_entity_id" required aria-describedby="tariff-unit"></select></label>
    </fieldset>`;
    const tariffQuote = (id) => `<div class="metrics" id="${id}" hidden>${Object.entries(PRICE_FIELDS).map(([role, label]) =>
      `<div class="metric tariff-rate-card"><p class="metric-label">${t(label)}</p>
        <strong id="${id}-${role}-value"></strong><small id="${id}-${role}-source"></small>
        <small id="${id}-${role}-status"></small><small id="${id}-${role}-time" hidden>${t("tariffObserved")}
          <time id="${id}-${role}-observed"></time></small></div>`).join("")}</div>`;
    const tariffPeriod = (id) => `<dl id="${id}" class="tariff-period-state compact" hidden>
      <div><dt>${t("tariffWindowActive")}</dt><dd id="${id}-active"></dd></div>
      <div id="${id}-change" hidden><dt>${t("tariffWindowNext")}</dt>
        <dd><time id="${id}-next"></time> <small id="${id}-zone"></small></dd></div>
    </dl>`;
    const calendarDate = (key, label) => `<label>${t(label)}<input name="rule_${key}" type="date"></label>`;
    const calendarTime = (key, label) => `<label>${t(label)}
      <input name="rule_${key}" type="text" maxlength="5" aria-describedby="tariff-window-hours" required>
    </label>`;
    this.shadowRoot.innerHTML = `
      <link rel="stylesheet" href="${assetUrl("tokens.css")}">
      <link rel="stylesheet" href="${assetUrl("panel.css")}">
      <div class="shell" id="shell" lang="${this._language}" data-theme="${this._theme}" data-ui-mode="${this._uiMode}" data-collapsed="${this._sidebarCollapsed}">
        <aside class="rail">
          <div>
            <div class="brand"><span class="brand-mark"><svg class="ehx-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z"/><path d="M13 10l-3 5h4l-2 4"/></svg></span><span class="brand-name">EffiHavex AI</span></div>
            <div class="mode-switch" role="group" aria-label="${t("modeBasic")} / ${t("modeExpert")}">
              <button type="button" id="mode-basic" aria-pressed="${this._uiMode === "basic"}">${t("modeBasic")}</button>
              <button type="button" id="mode-expert" aria-pressed="${this._uiMode === "expert"}">${t("modeExpert")}</button>
            </div>
            <nav class="nav" aria-label="${t("navigation")}">
              <select id="mobile-route" aria-label="${t("navigation")}"></select>
              <div class="nav-groups">${navigation.map(groupButton).join("")}</div>
              ${navigation.map(viewButtons).join("")}
            </nav>
          </div>
          <p class="development-banner" id="development-banner">${icon("mdi:shield-outline")}${t("nonActuating")}
            <span id="overview-build" hidden></span></p>
          <button type="button" class="sidebar-collapse-btn" id="sidebar-collapse" aria-expanded="${!this._sidebarCollapsed}"><svg class="ehx-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 18-6-6 6-6"/></svg><span>${this._sidebarCollapsed ? t("expandSidebar") : t("collapseSidebar")}</span></button>
        </aside>
        <main>
          <header>
            <div class="heading-group">
              <button type="button" class="menu" id="menu" aria-label="${t("menu")}"><svg class="ehx-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
              <div>
                <nav class="breadcrumb" id="breadcrumb" aria-label="Breadcrumb"></nav>
                <h1 id="page-title"></h1>
              </div>
            </div>
            <div class="header-tools">
              <div class="global-search-wrap">
                <input type="search" id="global-search" placeholder="${t("globalSearchPlaceholder")}" aria-label="${t("globalSearchPlaceholder")}">
                <div class="search-pop" id="global-search-results" role="listbox" hidden></div>
              </div>
              <button type="button" class="icon-btn" id="notif-btn" aria-label="${t("notificationsLabel")}" aria-expanded="false"><svg class="ehx-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg></button>
              <button type="button" class="icon-btn" id="help-btn" aria-label="${t("contextHelpLabel")}" aria-expanded="false"><svg class="ehx-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 0 1 5 .5c0 1.5-2.5 2-2.5 3.5"/><circle cx="12" cy="17" r=".5" fill="currentColor"/></svg></button>
              <button type="button" id="refresh" hidden>${t("refresh")}</button>
              <button type="button" class="primary" id="evaluate" hidden>${t("evaluate")}</button>
            </div>
          </header>
          <div class="header-pop" id="notif-pop" role="region" aria-label="${t("notificationsLabel")}" hidden></div>
          <p class="context-help" id="context-help" hidden></p>
          <div class="statusbar" id="statusbar" hidden>
            <span class="chip">${icon("mdi:information-outline")}<span id="mode"></span></span>
            <span class="chip" id="readiness-chip">${icon("mdi:database-outline")}<span id="readiness-label"></span></span>
            <span class="chip" id="worker-chip" hidden>${icon("mdi:server-outline")}<span id="worker-label"></span></span>
            <span class="chip" id="safety-chip">${icon("mdi:shield-outline")}<span id="safety-label"></span></span>
            <button type="button" class="critical" id="safety-toggle"></button>
          </div>
          <p id="notice" class="feedback" role="status" hidden></p>
          <div class="loader" id="loading"><span id="loading-text">${t("loading")}</span><button type="button" id="retry" hidden>${t("retry")}</button></div>
          <div id="content" hidden>
            <div id="observer-slot" hidden></div>
            <div class="body" id="view-overview">
              <div id="building-overview-slot"></div>
              <section id="overview-measurements" aria-labelledby="inputs-heading">
                <div class="section-head"><h2 id="inputs-heading">${t("inputs")}</h2>
                  <span class="measured" id="measured" hidden>${t("measured")}
                    <span id="legacy-reading-time">· <time id="reading-time"></time></span></span></div>
                <p class="muted" id="no-measurements">${t("sourceUnavailable")}</p>
                <div id="energy-flow-svg" class="compact" hidden></div>
                <div class="metrics" id="measurements" hidden>
                  <div class="metric" id="grid-metric"><p class="metric-label">${icon("mdi:transmission-tower")}<span id="grid-label"></span></p>
                    <strong id="grid"></strong><small id="grid-direction"></small>
                    <small class="metric-origin" id="grid-origin" hidden>${t("gridDerived")}</small>
                    <time class="metric-time" id="grid-observed" hidden></time></div>
                  <div class="metric" id="grid-import-metric" hidden><p class="metric-label">${icon("mdi:arrow-down-left")}${t("importing")}</p>
                    <strong id="grid-import"></strong><small class="metric-origin" id="grid-import-origin" hidden>${t("monitoringSignedDirection")}</small>
                    <time class="metric-time" id="grid-import-observed" hidden></time></div>
                  <div class="metric" id="grid-export-metric" hidden><p class="metric-label">${icon("mdi:arrow-up-right")}${t("exporting")}</p>
                    <strong id="grid-export"></strong><small class="metric-origin" id="grid-export-origin" hidden>${t("monitoringSignedDirection")}</small>
                    <time class="metric-time" id="grid-export-observed" hidden></time></div>
                  <div class="metric" id="battery-metric"><p class="metric-label">${icon("mdi:battery-charging-outline")}${t("battery")}</p>
                    <strong id="battery"></strong><small id="battery-direction"></small><time class="metric-time" id="battery-observed" hidden></time></div>
                  <div class="metric" id="soc-metric"><p class="metric-label">${icon("mdi:gauge")}${t("soc")}</p>
                    <strong id="soc"></strong><time class="metric-time" id="soc-observed" hidden></time></div>
                </div>
              </section>
              <section class="card compact" id="monitoring-quality" aria-labelledby="monitoring-heading" hidden>
                <div id="data-quality-slot" hidden></div>
                <h2 id="monitoring-heading">${t("monitoringQuality")}</h2>
                <p id="monitoring-state"></p>
                <div class="table-scroll" id="monitoring-role-list" tabindex="0" role="region" aria-labelledby="monitoring-heading" hidden>
                  <table class="monitoring-table">
                    <thead><tr><th scope="col">${t("monitoringRole")}</th><th scope="col">${t("monitoringStatus")}</th>
                      <th scope="col">${t("monitoringObserved")}</th><th scope="col">${t("validUntil")}</th></tr></thead>
                    <tbody id="monitoring-roles"></tbody>
                  </table>
                </div>
                <ul class="issue-list" id="monitoring-issues" hidden></ul>
              </section>
              <section class="card" id="overview-readiness" aria-labelledby="readiness-heading">
                <div class="section-head"><h2 id="readiness-heading">${t("readiness")}</h2></div>
                ${readiness("live")}
              </section>
              <section class="card" id="overview-recorder" aria-labelledby="recorder-heading">
                <div class="section-head">
                  <h2 id="recorder-heading">${t("recorderHistory")}</h2>
                  <button type="button" id="check-recorder">${t("checkRecorder")}</button>
                </div>
                <div class="compact"><p class="muted">${t("recorderHelp")}</p>
                  <p id="recorder-status" role="status" hidden></p>
                  <p id="recorder-range" class="muted" hidden><time id="recorder-start"></time> – <time id="recorder-end"></time> UTC</p>
                  <dl id="recorder-signals" class="diff" hidden></dl>
                </div>
              </section>
            </div>
            <div class="body" id="view-optimize" hidden>
              <section id="optimization-recommendation" aria-label="${t("recommendation")}">
                <div class="hero">
                  <div><p class="status" id="status">${t("advisory")}</p><h2 id="decision"></h2><p id="reason"></p>
                    <div class="hero-footer" id="evaluated" hidden>
                      <span class="deadline"><small>${t("evaluatedAt")}</small> <time id="created"></time></span>
                      <span class="deadline" id="validity"><small>${t("validUntil")}</small> <time id="valid-until"></time></span>
                    </div>
                  </div>
                  <div class="hero-power" id="proposed-power" hidden><small>${t("proposedPower")}</small><strong id="power"></strong></div>
                </div>
                <div id="review" hidden>
                  <div class="actions">
                    <button type="button" id="manual">${t("manual")}</button><button type="button" id="dismiss">${t("dismiss")}</button>
                  </div>
                  <p class="action-note">${t("manualHelp")}</p>
                </div>
                <div id="recommendation-explanation" class="card compact" hidden></div>
              </section>
              <section class="card" id="optimization-history" aria-labelledby="history-heading">
                <div id="decision-inspector-slot" hidden></div>
                <div class="section-head"><h2 id="history-heading">${t("history")}</h2></div>
                <p class="empty" id="empty">${t("noHistory")}</p><ul class="log" id="log"></ul>
              </section>
            </div>
            <div class="body" id="view-strategy-studio" hidden>
              <div id="plan-modes" role="group" aria-label="${t("strategy-studio")}">
                <button id="plan-simple" aria-pressed="true" aria-controls="plan-single">${t("planSimple")}</button>
                <button id="plan-many" aria-pressed="false" aria-controls="plan-advanced">${t("planMany")}</button>
              </div>
              <div id="plan-single" class="body">
              <section class="card compact" aria-labelledby="timeline-title">
                <h2 id="timeline-title">${t("timelineTitle")}</h2>
                <p id="timeline-help" class="muted">${t("timelineHelp")}</p>
                <form id="timeline-form" aria-describedby="timeline-help timeline-status" novalidate>
                  <label>${t("timelinePower")}<input type="text" id="timeline-power" inputmode="decimal" maxlength="9" value="1" required></label>
                  <label>${t("timelineDuration")}<input type="number" id="timeline-duration" min="1" max="12" value="1" required></label>
                  <label>${t("timelineHorizon")}<input type="number" id="timeline-horizon" min="1" max="24" value="24" required></label>
                  <button type="submit" class="primary" id="timeline-run" disabled>${t("timelineCompare")}</button>
                </form>
                <p class="muted">${t("timelineSources")} <a href="#ehx/forecasts">${t("forecasts")}</a> · <a href="#ehx/tariffs">${t("tariffs")}</a></p>
                <p role="status" id="timeline-status"></p>
              </section>
              <div id="timeline-report" class="body" hidden>
                <div id="timeline-chart-svg" class="compact" hidden></div>
                <section class="hero" id="timeline-winner" aria-labelledby="timeline-heading" hidden>
                  <div>
                    <p class="status" data-state="proposed">${t("timelineBest")}</p>
                    <h2 id="timeline-heading"></h2>
                    <p id="timeline-energy"></p>
                    <p id="timeline-savings"></p>
                  </div>
                  <div class="hero-power"><small>${t("timelineCost")}</small><strong id="timeline-cost"></strong></div>
                </section>
                <section class="card compact" aria-labelledby="timeline-table-heading">
                  <h2 id="timeline-table-heading">${t("timelineTable")}</h2>
                  <p class="muted" id="timeline-info"></p>
                  <p class="muted">${t("timelineEstimate")} ${t("timelineTie")}</p>
                  <div class="table-scroll">
                    <table class="monitoring-table" id="timeline-table" aria-labelledby="timeline-table-heading">
                      <thead><tr><th scope="col">${t("forecastInterval")}</th><th scope="col">${t("timelineEnergy")}</th>
                        <th scope="col">${t("timelineCost")}</th></tr></thead>
                      <tbody id="timeline-rows"></tbody>
                    </table>
                  </div>
                </section>
              </div>
              </div>
              <div id="cycle-proposals-slot" class="body" hidden></div>
              ${this._planForm(t)}
            </div>
            <div class="body" id="view-forecasts" hidden>
              <div id="import-forecast-slot" class="body" hidden></div>
              <section class="card compact" aria-labelledby="forecast-sources-title">
                <h2 id="forecast-sources-title">${t("forecastSources")}</h2>
                <p class="muted" id="forecast-help">${t("forecastSourceHelp")}</p>
                <form id="forecast-form">
                  <fieldset id="forecast-fields" class="fields" aria-describedby="forecast-help forecast-status" disabled>
                    ${Object.entries(FORECAST_SETTINGS).map(([field, role]) =>
                      `<label>${t(FORECAST_TARGETS[role])}<select name="${field}" id="forecast-${role}"></select></label>`
                    ).join("")}
                  </fieldset>
                  <div class="actions">
                    <button id="forecast-save" type="submit" disabled>${t("forecastSave")}</button>
                    <button id="forecast-run" class="primary" type="button" disabled>${t("forecastRun")}</button>
                  </div>
                </form>
                <p role="status" id="forecast-status" hidden></p>
              </section>
              <div id="forecast-report" class="body" hidden>
                <div class="compact">
                  <h2 id="forecast-title">${t("forecastTitle")}</h2>
                  <p class="muted">${t("forecastRecorder")} · ${t("forecastIssued")} <time id="forecast-issued"></time>
                    · <span id="forecast-zone"></span></p>
                </div>
                <div id="forecast-summaries"></div>
                <section id="forecast-details" class="card" hidden>
                  <div class="table-scroll">
                    <table class="monitoring-table forecast-table">
                      <caption>${t("forecastPower")}</caption>
                      <thead><tr id="forecast-columns"></tr></thead>
                      <tbody id="forecast-rows"></tbody>
                    </table>
                  </div>
                  <div class="actions">
                    <button type="button" id="forecast-previous">${t("forecastPrevious")}</button>
                    <span class="muted" id="forecast-page" aria-live="polite"></span>
                    <button type="button" id="forecast-next">${t("forecastNext")}</button>
                  </div>
                </section>
              </div>
            </div>
            <div class="tariff-layout" id="view-tariffs" hidden>
              <section class="card compact" aria-labelledby="tariff-current-heading">
                <h2 id="tariff-current-heading">${t("tariffCurrent")}</h2>
                <p id="tariff-context" class="muted" hidden></p>
                <p id="tariff-polish-banner" class="muted" hidden></p>
                <p id="tariff-wait" class="muted">${t("loading")}</p>
                ${tariffPeriod("tariff-schedule")}
                ${tariffQuote("tariff-quote")}
                <section id="tariff-estimate" class="tariff-estimate compact" aria-labelledby="tariff-estimate-heading" hidden>
                  <h3 id="tariff-estimate-heading">${t("tariffEstimate")}</h3>
                  <p class="muted" id="tariff-estimate-help"></p>
                  <dl class="tariff-estimate-details">
                    <div><dt>${t("tariffCost")}</dt><dd id="estimate-import"></dd></div>
                    <div><dt>${t("tariffValue")}</dt><dd id="estimate-export"></dd></div>
                    <div><dt>${t("tariffNet")}</dt><dd id="estimate-net"></dd></div>
                  </dl>
                </section>
                <section class="tariff-estimate compact" aria-labelledby="tariff-plan-heading">
                  <h3 id="tariff-plan-heading">${t("tariffPlan")}</h3>
                  <div class="actions"><button type="button" id="tariff-plan-load">${t("tariffPlanLoad")}</button></div>
                  <p id="tariff-plan-status" class="muted" role="status" hidden></p>
                  <ul id="tariff-plan-list" class="diagnostic-list" hidden></ul>
                  <div class="actions" id="tariff-plan-pages" hidden>
                    <button type="button" id="tariff-plan-previous">${t("tariffPlanPrevious")}</button>
                    <button type="button" id="tariff-plan-next">${t("tariffPlanNext")}</button>
                  </div>
                </section>
              </section>
              <section class="card" aria-labelledby="tariff-settings-heading">
                <h2 id="tariff-settings-heading">${t("tariffSettings")}</h2>
                <p id="tariff-notice" class="feedback" role="status" hidden></p>
                <form id="tariff-form">
                  <fieldset id="tariff-fields" class="tariff-fields" disabled>
                    <div class="fields" id="tariff-selectors" hidden>
                      <label>${t("tariffActive")}<select id="tariff-active"></select></label>
                      <label>${t("tariffEdit")}<select id="tariff-edit"></select></label>
                    </div>
                    <div id="tariff-editor" class="tariff-fields" hidden>
                      <div class="fields">
                        <label class="wide">${t("tariffName")}<input name="name" type="text" maxlength="64" required></label>
                        <label>${t("tariffCurrency")}<input name="currency" type="text" pattern="[A-Za-z]{3}" maxlength="3"
                          autocapitalize="characters" spellcheck="false" required></label>
                        ${number("max_age_seconds", "tariffAge", 'min="5" max="86400"', 1)}
                      </div>
                      <div class="fields">${Object.entries(PRICE_FIELDS).map((entry) => priceFields(entry)).join("")}</div>
                      <p class="muted" id="tariff-unit">${t("tariffUnit")}</p>
                      <section id="tariff-calendar-editor" class="tariff-calendar compact" aria-labelledby="tariff-calendar-heading">
                        <div class="tariff-calendar-header"><h3 id="tariff-calendar-heading">${t("tariffCalendar")}</h3>
                          <button type="button" id="tariff-window-add">${t("tariffWindowAdd")}</button></div>
                        <div id="tariff-calendar-rules" class="tariff-fields" hidden>
                          <div class="fields">
                            <label>${t("tariffTimeZone")}<input name="time_zone" type="text" maxlength="64" spellcheck="false" required></label>
                            <label>${t("tariffWindow")}<select id="tariff-window-select"></select></label>
                            <label class="wide">${t("tariffWindowName")}<input name="rule_name" type="text" maxlength="64" required></label>
                          </div>
                          <fieldset class="tariff-window-days"><legend>${t("tariffWindowDays")}</legend>
                            ${WEEKDAYS.map((day) => `<label class="toggle"><input type="checkbox" data-weekday="${day}"
                              aria-label="${this._tariffWeekday(day, "long")}">${this._tariffWeekday(day, "short")}</label>`).join("")}
                          </fieldset>
                          <div class="fields">
                            ${calendarTime("start", "tariffWindowStart")}${calendarTime("end", "tariffWindowEnd")}
                            ${calendarDate("effective_from", "tariffWindowFrom")}${calendarDate("effective_until", "tariffWindowUntil")}
                          </div>
                          <p id="tariff-window-hours" class="muted">${t("tariffWindowHours")}</p>
                          <div class="fields">${Object.entries(PRICE_FIELDS).map((entry) => priceFields(entry, "rule_")).join("")}</div>
                          <div class="actions"><button type="button" id="tariff-window-remove">${t("tariffWindowRemove")}</button></div>
                        </div>
                      </section>
                    </div>
                    <div class="actions">
                      <button type="button" id="tariff-add">${t("tariffAdd")}</button>
                      <button type="button" id="tariff-remove" hidden>${t("tariffRemove")}</button>
                      <button type="button" id="tariff-reset" hidden>${t("tariffReset")}</button>
                      <button type="submit" class="primary" id="tariff-review" disabled>${t("tariffPreviewAction")}</button>
                    </div>
                  </fieldset>
                </form>
                <section id="tariff-preview" class="preview-card compact" aria-labelledby="tariff-preview-heading" hidden>
                  <h3 id="tariff-preview-heading" tabindex="-1">${t("tariffPreview")}</h3>
                  <dl class="diff" id="tariff-diff"></dl>
                  ${tariffPeriod("tariff-draft-schedule")}
                  ${tariffQuote("tariff-draft-quote")}
                  <p class="muted">${t("validUntil")} <time id="tariff-preview-expiry"></time></p>
                  <div class="actions"><button type="button" class="primary" id="tariff-apply">${t("tariffSave")}</button>
                    <button type="button" id="tariff-discard">${t("discard")}</button></div>
                </section>
              </section>
            </div>
            <div class="two-column" id="view-system" hidden>
              <section class="card" aria-labelledby="settings-heading">
                <div class="section-head compact"><h2 id="settings-heading">${t("setup")}</h2><p class="muted">${t("setupHelp")}</p></div>
                <section class="source-discovery compact" aria-labelledby="discovery-heading">
                  <div class="source-discovery-head">
                    <h3 id="discovery-heading">${t("discoveryTitle")}</h3>
                    <button id="discovery-refresh" type="button" disabled>${t("discoveryRefresh")}</button>
                  </div>
                  <p class="muted">${t("discoveryHelp")}</p>
                  <p class="muted" id="discovery-status" role="status" hidden></p>
                </section>
                <form id="settings"><fieldset id="fields" disabled>
                  <div class="fields">
                    ${checkbox("enabled", "enabled")}
                    <label class="wide">${t("strategy")}<select name="strategy"><option value="flexible_load">${t("flexibleLoad")}</option><option value="battery">${t("batteryStrategy")}</option></select></label>
                    <label class="wide">${t("gridSourceType")}<select name="grid_source_type"><option value="signed">${t("signed")}</option><option value="split">${t("split")}</option></select></label>
                  </div>
                  <div class="fields" id="signed-grid-fields">
                    ${sensor("grid_entity_id", "gridSource")}${checkbox("grid_positive_import", "gridPolarity")}
                  </div>
                  <div class="fields" id="split-grid-fields" hidden>
                    ${sensor("grid_import_entity_id", "gridImportSource")}${sensor("grid_export_entity_id", "gridExportSource")}
                    <p class="muted grid-source-help">${t("splitHelp")}</p>
                  </div>
                  <details id="advanced-settings" class="ehx-details-box">
                    <summary>${t("advancedSettings")}</summary>
                    <p class="muted">${t("advancedSettingsHelp")}</p>
                    <div class="fields">
                      ${number("margin_kw", "margin", 'min="0" max="10000"')}${number("max_age_seconds", "age", 'min="5" max="600"', 1)}
                    </div>
                  </details>
                  <div class="fields" id="flexible-fields">${number("flexible_load_kw", "loadPower", 'min="0" max="10000"')}</div>
                  <div class="fields" id="battery-fields" hidden>
                    ${sensor("battery_power_entity_id", "batteryPowerSource")}${sensor("battery_soc_entity_id", "batterySocSource")}
                    ${checkbox("battery_positive_discharge", "batteryPolarity")}${number("battery_capacity_kwh", "batteryCapacity", 'min="0" max="100000"')}
                    ${number("min_soc", "minSoc", 'min="0" max="100"')}${number("max_soc", "maxSoc", 'min="0" max="100"')}
                    ${number("max_charge_kw", "maxCharge", 'min="0" max="10000"')}${number("max_discharge_kw", "maxDischarge", 'min="0" max="10000"')}
                    ${number("charge_efficiency", "chargeEfficiency", 'min="0" max="1"')}${number("discharge_efficiency", "efficiency", 'min="0" max="1"')}
                  </div>
                  <div class="feedback error" id="source-conflict" role="status" hidden>
                    <p>${t("sourceConflict")}</p>
                    <ul class="issue-list" id="source-conflict-roles"></ul>
                  </div>
                  <div class="actions"><button type="submit" class="primary" id="preview-submit">${t("preview")}</button></div>
                </fieldset></form>
                <section class="preview-card" id="preview" aria-labelledby="preview-title" hidden>
                  <h3 id="preview-title" tabindex="-1">${t("changeList")}</h3>
                  <p class="muted">${t("previewEffect")}</p>
                  <p class="empty" id="preview-empty">${t("noChanges")}</p><dl class="diff" id="diff"></dl>
                  ${readiness("preview")}
                  <p><small>${t("validUntil")}</small> <time id="preview-expiry"></time></p>
                  <div class="actions"><button type="button" class="primary" id="apply">${t("apply")}</button>
                    <button type="button" id="discard">${t("discard")}</button></div>
                </section>
              </section>
              <div class="body">
                <section class="card compact" aria-labelledby="safety-heading">
                  <h2 id="safety-heading">${t("safety")}</h2><p class="muted">${t("safetyHelp")}</p>
                </section>
                <section class="card compact">
                  <label>${t("theme")}<select id="theme">${THEMES.map((name) => `<option value="${name}">${t(name)}</option>`).join("")}</select></label>
                  <p class="muted" id="version"></p>
                </section>
              </div>
            </div>
            <div class="body" id="view-feature" hidden></div>
            <div class="body" id="view-unavailable" hidden>
              <section class="card compact" aria-labelledby="availability-heading">
                <h2 id="availability-heading">${t("viewUnavailable")}</h2>
                <p id="availability-description" role="status"></p>
                <ul id="availability-limitations" class="issue-list" hidden></ul>
              </section>
            </div>
            <div class="body" id="view-diagnostics" hidden>
              <p id="diagnostic-notice" class="feedback" role="status" hidden></p>
              <div id="diagnostic-content" class="body" hidden>
                <section class="card compact" aria-labelledby="diagnostic-build-heading">
                  <h2 id="diagnostic-build-heading">${t("diagnosticBuild")}</h2>
                  <dl id="diagnostic-build" class="diff"></dl>
                </section>
                <section class="card compact" aria-labelledby="diagnostic-runtime-heading">
                  <h2 id="diagnostic-runtime-heading">${t("diagnosticRuntime")}</h2>
                  <dl id="diagnostic-runtime" class="diff"></dl>
                  <p id="diagnostic-gate-status"></p><ul id="diagnostic-gate" class="issue-list"></ul>
                </section>
                <section class="card compact" aria-labelledby="diagnostic-modules-heading">
                  <h2 id="diagnostic-modules-heading">${t("diagnosticModules")}</h2>
                  <ul id="diagnostic-modules" class="diagnostic-list"></ul>
                </section>
                <section class="card compact" aria-labelledby="diagnostic-timing-heading">
                  <h2 id="diagnostic-timing-heading">${t("diagnosticTiming")}</h2>
                  <dl id="diagnostic-timings" class="diff"></dl>
                  <p class="muted" id="diagnostic-timing-empty">${t("diagnosticNoMetrics")}</p>
                  <h3>${t("diagnosticErrors")}</h3>
                  <ul class="issue-list" id="diagnostic-errors"></ul>
                  <p class="muted" id="diagnostic-errors-empty">${t("diagnosticNoErrors")}</p>
                </section>
                <div class="actions">
                  <button type="button" id="diagnostic-copy">${t("diagnosticCopy")}</button>
                  <button type="button" id="diagnostic-export">${t("diagnosticExport")}</button>
                </div>
                <label id="diagnostic-report-fallback" hidden>${t("diagnosticReport")}
                  <textarea id="diagnostic-report" readonly rows="8"></textarea>
                </label>
              </div>
            </div>
          </div>
        </main>
      </div>`;
    this._element("menu").addEventListener("click", () => this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true })));
    this._element("mode-basic").addEventListener("click", () => this._setUiMode("basic"));
    this._element("mode-expert").addEventListener("click", () => this._setUiMode("expert"));
    this._element("mobile-route").addEventListener("change", (event) => this._setView(event.target.value, true));
    this._element("sidebar-collapse").addEventListener("click", () => {
      this._sidebarCollapsed = !this._sidebarCollapsed;
      this._element("shell").dataset.collapsed = String(this._sidebarCollapsed);
      const btn = this._element("sidebar-collapse");
      btn.setAttribute("aria-expanded", String(!this._sidebarCollapsed));
      btn.querySelector("span").textContent = this._sidebarCollapsed ? t("expandSidebar") : t("collapseSidebar");
    });
    const searchInput = this._element("global-search");
    const searchPop = this._element("global-search-results");
    const renderSearch = () => {
      const q = searchInput.value.trim().toLowerCase();
      if (!q) { searchPop.hidden = true; searchPop.replaceChildren(); return; }
      const hits = Object.keys(VIEWS)
        .filter((v) => v.includes(q) || this._translation(v).toLowerCase().includes(q))
        .slice(0, 8);
      searchPop.replaceChildren();
      for (const v of hits) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = `${this._translation(VIEWS[v])} / ${this._translation(v)}`;
        b.addEventListener("click", () => {
          searchPop.hidden = true;
          searchInput.value = "";
          this._setView(v, true);
        });
        searchPop.append(b);
      }
      searchPop.hidden = !hits.length;
    };
    searchInput.addEventListener("input", renderSearch);
    searchInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") { searchPop.hidden = true; searchInput.value = ""; }
      else if (ev.key === "Enter" && searchPop.firstElementChild) { searchPop.firstElementChild.click(); }
    });
    this._element("notif-btn").addEventListener("click", () => {
      const pop = this._element("notif-pop");
      const open = pop.hidden;
      pop.hidden = !open;
      this._element("notif-btn").setAttribute("aria-expanded", String(open));
      if (open) {
        pop.replaceChildren();
        const issues = this._dashboard?.readiness?.issues || [];
        if (!issues.length) pop.textContent = t("noNotifications");
        else {
          for (const iss of issues.slice(0, 6)) {
            const p = document.createElement("p");
            p.textContent = this._translation(iss.code || "configuration_required");
            pop.append(p);
          }
        }
      }
    });
    this._element("help-btn").addEventListener("click", () => {
      const help = this._element("context-help");
      const open = help.hidden;
      help.hidden = !open;
      this._element("help-btn").setAttribute("aria-expanded", String(open));
      if (open) {
        help.textContent = this._uiMode === "basic" ? t("basicModeHint") : `${this._translation(this._view)} — ${t("nonActuating")}`;
      }
    });
    for (const button of this.shadowRoot.querySelectorAll("button[data-view]")) {
      button.addEventListener("click", () => this._setView(button.dataset.view, true));
    }
    for (const button of this.shadowRoot.querySelectorAll("button[data-group]")) {
      button.addEventListener("click", () => this._setView(VIEW_GROUPS[button.dataset.group].views[0], true));
    }
    this._element("evaluate").addEventListener("click", () => this._send("evaluate"));
    this._element("refresh").addEventListener("click", () => {
      this._observer?.refresh?.();
      if (LAZY_VIEWS[this._view]) this._openFeature();
      else if (this._view === "tariffs") this._sendTariff("dashboard");
      else if (this._view === "forecasts") this._sendForecast("dashboard");
      else if (this._view === "diagnostics" || !WORKING_VIEWS.has(this._view)) this._sendDevelopment();
      else this._load();
    });
    this._element("retry").addEventListener("click", () => this._load());
    this._element("check-recorder").addEventListener("click", () => this._send("history"));
    this._element("manual").addEventListener("click", () => this._record("manual_applied"));
    this._element("dismiss").addEventListener("click", () => this._record("dismissed"));
    this._element("safety-toggle").addEventListener("click", () => this._toggleSafety());
    this._element("apply").addEventListener("click", () => this._send("configure", { preview_id: this._preview.preview_id }));
    this._element("discard").addEventListener("click", () => this._setPreview(null));
    this._element("theme").value = this._theme;
    this._element("theme").addEventListener("change", (event) => this._setTheme(event.currentTarget.value));
    this._element("discovery-refresh").addEventListener("click", () => this._loadDiscovery(true));
    this._input("strategy").addEventListener("change", () => this._updateStrategy());
    this._input("grid_source_type").addEventListener("change", () => {
      this._updateGridSources();
      this._setPreview(null);
    });
    const invalidateDraft = () => {
      this._renderSourceFeedback();
      this._setPreview(null);
    };
    this._element("settings").addEventListener("input", invalidateDraft);
    this._element("settings").addEventListener("change", invalidateDraft);
    this._element("settings").addEventListener("submit", (event) => this._previewSettings(event));
    this._setupPlan();
    this._element("timeline-form").addEventListener("input", () => {
      if (!this._timelineBlocked) this._clearTimeline();
    });
    this._element("timeline-form").addEventListener("submit", (event) => {
      event.preventDefault();
      if (!this._element("timeline-run").disabled) this._compareTimeline();
    });
    this._element("forecast-form").addEventListener("input", () => {
      this._forecastDraft = Object.fromEntries(new FormData(this._element("forecast-form")));
      this._forecastReport = null;
      this._forecastMessage = null;
      this._renderForecast();
    });
    this._element("forecast-form").addEventListener("submit", (event) => {
      event.preventDefault();
      if (!this._element("forecast-save").disabled) this._sendForecast("configure");
    });
    this._element("forecast-run").addEventListener("click", () => this._sendForecast("generate"));
    this._element("forecast-previous").addEventListener("click", () => this._moveForecastPage(-1));
    this._element("forecast-next").addEventListener("click", () => this._moveForecastPage(1));
    this._element("tariff-form").addEventListener("input", (event) => this._editTariff(event.target));
    this._element("tariff-form").addEventListener("submit", (event) => this._previewTariffs(event));
    this._element("tariff-add").addEventListener("click", () => this._addTariff());
    this._element("tariff-remove").addEventListener("click", () => this._removeTariff());
    this._element("tariff-window-add").addEventListener("click", () => this._addTariffWindow());
    this._element("tariff-window-remove").addEventListener("click", () => this._removeTariffWindow());
    this._element("tariff-reset").addEventListener("click", () => {
      this._resetTariffDraft();
      this._sendTariff("dashboard");
    });
    this._element("tariff-apply").addEventListener("click", () =>
      this._tariffPreview && this._sendTariff("configure", { preview_id: this._tariffPreview.preview_id }));
    this._element("tariff-discard").addEventListener("click", () => this._setTariffPreview(null));
    this._element("tariff-plan-load").addEventListener("click", () => this._loadTariffForecast());
    this._element("tariff-plan-previous").addEventListener("click", () => this._moveTariffForecast(-1));
    this._element("tariff-plan-next").addEventListener("click", () => this._moveTariffForecast(1));
    this._element("diagnostic-copy").addEventListener("click", () => this._copyDevelopment());
    this._element("diagnostic-export").addEventListener("click", () => this._exportDevelopment());
    this._setView(this._view);
    if (this._dashboard) this._renderDashboard(true);
    if (this._tariffDashboard) {
      this._renderTariffEditor();
      this._renderTariffSummary();
    }
    if (this._tariffPreview) this._setTariffPreview(this._tariffPreview);
    this._setPreview(null);
  }

  _loadCharts() {
    if (!this._chartsPromise) {
      this._chartsPromise = import(assetUrl("charts.js")).catch(() => null);
    }
    return this._chartsPromise;
  }

  _disposeObserver() {
    this._observer?.abort();
    this._observer = null;
    const root = this._element("observer-slot");
    if (root) { root.hidden = true; root.replaceChildren(); }
  }

  async _syncObserver() {
    const root = this._element("observer-slot");
    if (!root || !this._dashboard || this._hass?.user?.is_admin !== true || !OBSERVER_VIEWS.has(this._view)) {
      this._disposeObserver();
      return;
    }
    if (this._observer?.view === this._view) return;
    this._disposeObserver();
    const ctrl = new AbortController();
    this._observer = ctrl;
    ctrl.view = this._view;
    const { signal } = ctrl;
    const call = async (command, fields = {}) => {
      if (!this.isConnected || signal.aborted || this._hass?.user?.is_admin !== true) throw new Error("inactive");
      const result = await this._callTimed("effihavex_ai/observer/" + command, fields);
      if (signal.aborted) throw new Error("inactive");
      return result;
    };
    try {
      const { mount } = await import(assetUrl("observer.js"));
      if (signal.aborted) return;
      ctrl.refresh = mount({ root, call, signal, lang: this._language, zone: this._displayZone(), view: ctrl.view,
        loadCharts: () => this._loadCharts(),
        viewLabel: (id) => Object.hasOwn(VIEWS, id) ? this._translation(id) : null });
      ctrl.refresh();
    } catch {
      if (signal.aborted) return;
      this._observer = null;
      root.hidden = false;
      root.textContent = this._language === "pl" ? "Nie wczytano panelu L0. Odśwież stronę."
        : "The L0 panel did not load. Reload this page.";
    }
  }

  _disposeFeature() {
    this._feature?.abort();
    this._feature = null;
    const root = this._element("view-feature");
    if (root) { root.hidden = true; root.replaceChildren(); }
    this._overviewFeature?.abort();
    this._overviewFeature = null;
    this._inlineSlotCtrl?.abort();
    this._inlineSlotCtrl = null;
  }

  async _mountInlineSlot(slotId, file) {
    this._inlineSlotCtrl?.abort();
    const slot = this._element(slotId);
    if (!slot || !this._dashboard || this._hass?.user?.is_admin !== true) {
      if (slot) { slot.hidden = true; slot.replaceChildren(); }
      return;
    }
    slot.hidden = false;
    const ctrl = new AbortController();
    this._inlineSlotCtrl = ctrl;
    const call = async (command, fields = {}) => {
      if (ctrl.signal.aborted || this._hass?.user?.is_admin !== true || !this.isConnected) throw new Error("inactive");
      return this._callTimed("effihavex_ai/" + command, fields);
    };
    try {
      const mod = await import(assetUrl(file));
      const navigate = (targetView) => { if (Object.hasOwn(VIEWS, targetView)) this._setView(targetView, true); };
      if (!ctrl.signal.aborted) await mod.mount({ root: slot, call, signal: ctrl.signal, lang: this._language, zone: this._displayZone(), navigate });
    } catch { /* Optional enrichment degrades cleanly */ }
  }

  async _mountBuildingOverview() {
    this._overviewFeature?.abort();
    const slot = this._element("building-overview-slot");
    if (!slot || this._view !== "overview" || !this._dashboard || this._hass?.user?.is_admin !== true) {
      if (slot) slot.replaceChildren();
      return;
    }
    this._overviewFeature = new AbortController();
    const { signal } = this._overviewFeature;
    const call = async (command, fields = {}) => {
      if (signal.aborted || this._hass?.user?.is_admin !== true || !this.isConnected) throw new Error("inactive");
      const reply = await this._callTimed("effihavex_ai/" + command, fields);
      if (signal.aborted) throw new Error("inactive");
      return reply;
    };
    try {
      const mod = await import(assetUrl("building-overview.js"));
      const navigate = (targetView) => { if (Object.hasOwn(VIEWS, targetView)) this._setView(targetView, true); };
      if (!signal.aborted) await mod.mount({ root: slot, call, signal, lang: this._language, navigate });
    } catch {
      // Optional multi-utility overview card degrades gracefully.
    }
  }

  async _openFeature() {
    this._disposeFeature();
    const view = this._view;
    if (!Object.hasOwn(LAZY_VIEWS, view) || !this._dashboard || this._hass?.user?.is_admin !== true) return;
    this._feature = new AbortController();
    const { signal } = this._feature;
    const target = this._element("view-feature");
    const root = document.createElement("div");
    root.className = "body";
    target.hidden = false;
    target.replaceChildren(root);
    root.textContent = this._language === "pl" ? "Wczytywanie…" : "Loading…";
    const call = async (command, fields = {}) => {
      if (signal.aborted || this._hass?.user?.is_admin !== true || !this.isConnected) throw new Error("inactive");
      const reply = await this._callTimed("effihavex_ai/" + command, fields);
      if (signal.aborted) throw new Error("inactive");
      return reply;
    };
    try {
      const feature = await import(assetUrl(LAZY_VIEWS[view]));
      const navigate = (targetView) => { if (Object.hasOwn(VIEWS, targetView)) this._setView(targetView, true); };
      if (!signal.aborted) await feature.mount({
        root, call, view, signal, lang: this._language, zone: this._displayZone(), dashboard: this._dashboard,
        uiMode: this._uiMode,
        navigate,
        refresh: () => { if (!signal.aborted) this._openFeature(); },
      });
    } catch {
      if (!signal.aborted) root.textContent = this._language === "pl"
        ? "Nie udało się odczytać danych. Odśwież widok." : "Data unavailable. Refresh the view.";
    }
  }

  _setView(view, push = false) {
    if (!Object.hasOwn(VIEWS, view)) view = "overview";
    if (this._view === "strategy-studio" && view !== this._view) this._clearTimeline();
    this._view = view;
    if (push && window.location.hash !== ROUTE_PREFIX + view) {
      window.history.pushState(window.history.state, "", ROUTE_PREFIX + view);
    }
    this._text("page-title", this._translation(view));
    const group = VIEWS[view];
    const picker = this._element("mobile-route");
    picker.replaceChildren(...VIEW_GROUPS[group].views.map(id => new Option(this._translation(id), id)));
    picker.value = view;
    const bc = this._element("breadcrumb");
    if (bc) bc.textContent = `${this._translation(group)} / ${this._translation(view)}`;
    for (const button of this.shadowRoot.querySelectorAll("button[data-group]")) {
      const active = button.dataset.group === group;
      button.setAttribute("aria-expanded", String(active));
      this._element("section-" + button.dataset.group).hidden = !active;
    }
    for (const button of this.shadowRoot.querySelectorAll("button[data-view]")) {
      const active = button.dataset.view === view;
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
    const overview = ["overview", "energy-flow", "data-quality"].includes(view);
    const optimize = ["optimize", "decision-history"].includes(view);
    this._element("view-overview").hidden = !overview;
    const overviewSlot = this._element("building-overview-slot");
    if (overviewSlot) overviewSlot.hidden = view !== "overview";
    this._element("overview-build").hidden = view !== "overview" || !this._element("overview-build").textContent;
    this._element("overview-measurements").hidden = view === "data-quality";
    this._element("monitoring-quality").hidden = view !== "data-quality";
    this._element("overview-readiness").hidden = view === "energy-flow";
    this._element("overview-recorder").hidden = view === "energy-flow";
    this._element("view-optimize").hidden = !optimize;
    this._element("view-strategy-studio").hidden = view !== "strategy-studio";
    this._element("optimization-recommendation").hidden = view === "decision-history";
    this._element("view-system").hidden = view !== "system";
    this._element("view-tariffs").hidden = view !== "tariffs";
    this._element("view-forecasts").hidden = view !== "forecasts";
    this._element("view-diagnostics").hidden = view !== "diagnostics";
    this._element("view-unavailable").hidden = WORKING_VIEWS.has(view);
    this._openFeature();
    this._syncObserver();
    if (view === "overview") this._mountBuildingOverview();
    if (view === "data-quality") this._mountInlineSlot("data-quality-slot", "data-quality-panel.js");
    if (view === "decision-history") this._mountInlineSlot("decision-inspector-slot", "decision-inspector.js");
    if (view === "forecasts") this._mountInlineSlot("import-forecast-slot", "import-forecast.js");
    if (view === "strategy-studio") this._mountInlineSlot("cycle-proposals-slot", "cycle-proposals.js");
    this._renderAvailability();
    this._renderDevelopment();
    this._renderDiscovery();
    this._syncControls();
    if (overview && this._dashboard) this._renderMonitoring();
    if (view === "system") this._loadDiscovery();
    if (view === "tariffs" && this._dashboard) this._sendTariff("dashboard");
    if (view === "forecasts" && this._dashboard) {
      this._populateForecastSources();
      this._renderForecast();
      if (!this._forecastChanged()) this._sendForecast("dashboard");
    }
    if ((view === "diagnostics" || !WORKING_VIEWS.has(view)) && this._dashboard && !this._development) this._sendDevelopment();
  }

  _setTheme(theme) {
    if (!THEMES.includes(theme)) return;
    this._theme = theme;
    this._element("shell").dataset.theme = theme;
    try { localStorage.setItem(THEME_STORAGE, theme); } catch { /* The selected theme still applies. */ }
  }

  _setUiMode(mode) {
    if (!UI_MODES.includes(mode)) return;
    this._uiMode = mode;
    const shell = this._element("shell");
    if (shell) shell.dataset.uiMode = mode;
    const basicBtn = this._element("mode-basic");
    const expertBtn = this._element("mode-expert");
    if (basicBtn) basicBtn.setAttribute("aria-pressed", String(mode === "basic"));
    if (expertBtn) expertBtn.setAttribute("aria-pressed", String(mode === "expert"));
    try { localStorage.setItem(UI_MODE_STORAGE, mode); } catch { /* Optional browser preference. */ }
    if (LAZY_VIEWS[this._view] && this._dashboard) this._openFeature();
  }

  _toggleSafety() {
    if (!this._dashboard || this._running === "stop") return;
    if (this._dashboard.stopped) {
      this._send("resume");
      return;
    }
    // Supersede an earlier request so its response cannot restore an obsolete proposal.
    this._disposeFeature();
    this._clearTimeline();
    this._session += 1;
    this._busy = false;
    this._send("stop");
  }

  _clearDevelopment() {
    this._diagnosticSession += 1;
    this._diagnosticBusy = false;
    this._diagnosticError = false;
    this._development = null;
    this._requests = [];
  }

  async _callTimed(type, fields = {}) {
    const session = this._diagnosticSession;
    const started = performance.now();
    let status = "pass";
    let code = null;
    try {
      return await this._hass.callWS({ type, ...fields });
    } catch (error) {
      status = "fail";
      code = ERROR_CODES.has(error?.code) ? error.code : "unknown";
      throw error;
    } finally {
      if (session === this._diagnosticSession && REQUEST_COMMANDS.has(type)) {
        this._requests = [...this._requests.slice(-(REQUEST_LIMIT - 1)), {
          command: type, status, code, milliseconds: Math.round(performance.now() - started),
        }];
        if (this._view === "diagnostics" && this._development) this._renderRequestMetrics();
      }
    }
  }

  async _sendDevelopment() {
    if (this._diagnosticBusy || this._hass?.user?.is_admin !== true || !this._dashboard) return;
    const session = this._diagnosticSession;
    this._diagnosticBusy = true;
    this._diagnosticError = false;
    this._renderAvailability();
    this._renderDevelopment();
    this._syncControls();
    try {
      const response = await this._callTimed(DEVELOPMENT_COMMAND);
      if (session !== this._diagnosticSession) return;
      this._development = developmentReport(response);
    } catch {
      if (session !== this._diagnosticSession) return;
      this._development = null;
      this._diagnosticError = true;
    } finally {
      if (session === this._diagnosticSession && this.isConnected) {
        this._diagnosticBusy = false;
        this._renderAvailability();
        this._renderDevelopment();
        this._syncControls();
      }
    }
  }

  _renderAvailability() {
    const selected = this._development?.views[this._view];
    const t = (key) => this._translation(key);
    const explanation = selected?.available === false && selected.reason ? selected.reason
      : this._diagnosticBusy ? t("availabilityLoading") : t("viewUnavailableHelp");
    this._text("availability-description", explanation);
    const list = this._element("availability-limitations");
    const details = Array.isArray(selected?.limitations) ? selected.limitations.slice(0, 4)
      .filter((item) => typeof item === "string").map((item) => item.slice(0, 256)) : [];
    this._replaceList(list, details);
    list.hidden = details.length === 0;
  }

  _diagnosticNotice(key, error = false) {
    const notice = this._element("diagnostic-notice");
    notice.hidden = !key;
    notice.classList.toggle("error", error);
    notice.textContent = this._translation(key);
  }

  _replaceList(list, rows) {
    list.replaceChildren(...rows.map((row) => {
      const item = document.createElement("li");
      item.textContent = row;
      return item;
    }));
  }

  _replaceDetails(list, entries) {
    list.replaceChildren(...entries.map(([key, value]) => {
      const row = document.createElement("div");
      const title = document.createElement("dt");
      const detail = document.createElement("dd");
      title.textContent = key;
      detail.textContent = value ?? "—";
      row.append(title, detail);
      return row;
    }));
  }

  _displayStatus(value) {
    return value ? this._translation(value, value.replace(/_/g, " ")) : "—";
  }

  _renderDevelopment() {
    if (this._view !== "diagnostics") return;
    const data = this._development;
    this._element("diagnostic-content").hidden = !data;
    this._element("diagnostic-report-fallback").hidden = true;
    if (this._diagnosticError) this._diagnosticNotice("diagnosticFailed", true);
    else this._diagnosticNotice(this._diagnosticBusy ? "diagnosticLoading" : "");
    if (!data) return;
    const t = (key) => this._translation(key);
    this._replaceDetails(this._element("diagnostic-build"), BUILD_FIELDS.map((key, index) =>
      [t(BUILD_LABELS[index]), data.build[key]]));
    this._replaceDetails(this._element("diagnostic-runtime"), [
      [t("diagnosticWorker"), this._displayStatus(data.worker.status)], [t("diagnosticProfile"), this._displayStatus(data.resources.profile)],
      [t("diagnosticQueue"), data.resources.queued_tasks],
    ]);
    this._text("diagnostic-gate-status", t("diagnosticGate") + " · " + this._displayStatus(data.fast_gate.status));
    this._replaceList(this._element("diagnostic-gate"), data.fast_gate.checks.map((check) =>
      check.id + " · " + this._displayStatus(check.status)));
    this._replaceList(this._element("diagnostic-modules"), data.modules.map((module) => [
      module.id,
      t("diagnosticImplementation") + " " + this._displayStatus(module.implementation_status),
      t("diagnosticValidation") + " " + this._displayStatus(module.validation_status),
      module.feature_level,
    ].filter(Boolean).join(" · ")));
    this._renderRequestMetrics();
  }

  _renderRequestMetrics() {
    const mostRecent = new Map(this._requests.map((item) => [item.command, item]));
    this._replaceDetails(this._element("diagnostic-timings"), [...mostRecent.values()].reverse().map((item) =>
      [item.command.replace("effihavex_ai/", ""), item.milliseconds + " ms"]));
    this._element("diagnostic-timing-empty").hidden = mostRecent.size > 0;
    const errors = [...this._development.backend_errors, ...this._requests.filter((item) => item.status === "fail")
      .map((item) => item.command.replace("effihavex_ai/", "") + " · " + item.code)].slice(-REQUEST_LIMIT);
    this._replaceList(this._element("diagnostic-errors"), errors.reverse());
    this._element("diagnostic-errors-empty").hidden = errors.length > 0;
  }

  _exportableReport() {
    if (this._hass?.user?.is_admin !== true || !this._development) return null;
    const { schema_version, non_actuating, build, modules, fast_gate, resources, worker, backend_errors } = this._development;
    return JSON.stringify({
      schema_version, non_actuating, build, fast_gate, resources, worker, backend_errors,
      modules: modules.map(({ id, implementation_status, validation_status }) => ({ id, implementation_status, validation_status })),
      frontend_requests: this._requests,
    }, null, 2);
  }

  async _copyDevelopment() {
    const report = this._exportableReport();
    if (!report) return;
    const session = this._diagnosticSession;
    try {
      if (!navigator.clipboard?.writeText) throw new Error("clipboard unavailable");
      await navigator.clipboard.writeText(report);
      if (session === this._diagnosticSession) this._diagnosticNotice("diagnosticCopied");
    } catch {
      if (session !== this._diagnosticSession) return;
      const target = this._element("diagnostic-report");
      target.value = report;
      this._element("diagnostic-report-fallback").hidden = false;
      target.focus();
      target.select();
      this._diagnosticNotice("diagnosticCopyFallback");
    }
  }

  _exportDevelopment() {
    const report = this._exportableReport();
    if (!report) return;
    const url = URL.createObjectURL(new Blob([report], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "effihavex-diagnostics.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  _input(name) { return this._element("settings").elements.namedItem(name); }

  _load(quiet = false) {
    if (typeof this._hass?.callWS !== "function" || !this.isConnected) return;
    if (this._hass.user?.is_admin === false) {
      this._text("loading-text", this._translation("administrator"));
      return;
    }
    this._send("dashboard", {}, quiet);
  }

  async _send(command, fields = {}, quiet = false) {
    if (this._busy || this._hass?.user?.is_admin === false) return;
    const session = this._session;
    this._busy = true;
    this._running = command;
    if (!quiet) {
      this._element("notice").hidden = true;
      this._syncControls();
    }
    try {
      const result = await this._callTimed(COMMAND + command, fields);
      if (session !== this._session) return;
      this._connected = true;
      if (command === "preview") {
        if (typeof result?.preview_id !== "string" || !Array.isArray(result.changes)) throw new Error("preview");
        this._setPreview(result);
        this._element("preview-title").focus();
        return;
      }
      if (command === "history") {
        if (result?.schema_version !== 1 || typeof result.status !== "string") throw new Error("history");
        this._historyCoverage = result;
        this._renderRecorderHistory();
        return;
      }
      if (!result?.settings || !result.sources || !Array.isArray(result.history)) throw new Error("dashboard");
      const hydrate = !this._dashboard || command === "configure";
      this._dashboard = result;
      this._renderDashboard(hydrate);
      if (LAZY_VIEWS[this._view] && (!this._feature || ["resume", "stop"].includes(command))) this._openFeature();
      if (["configure", "stop", "resume"].includes(command)) {
        this._setPreview(null);
        const health = result.health?.message;
        if (health) this._notice(health, true);
        else this._notice({ configure: "saved", stop: "stopHelp", resume: "resumed" }[command]);
      }
    } catch (error) {
      if (session !== this._session) return;
      if (command === "history" && this._dashboard && error?.code !== "unauthorized") {
        this._historyCoverage = {
          configuration_revision: this._dashboard.configuration_revision, status: "query_failed",
        };
        this._renderRecorderHistory();
        return;
      }
      if (error?.code === "invalid_configuration") {
        if (command === "configure") this._setPreview(null);
        this._notice(command === "configure" ? "stale_preview" : "invalid_settings", true);
      } else {
        this._connected = false;
        if (error?.code === "unauthorized") this._disposeObserver();
        this._notice(error?.code === "unauthorized" ? "unauthorized" : "requestError", true);
      }
      if (!this._dashboard) {
        this._text("loading-text", "");
        this._element("retry").hidden = false;
      }
    } finally {
      if (session === this._session) {
        this._busy = false;
        this._running = null;
        this._syncControls();
      }
    }
  }

  _notice(key, error = false) {
    const notice = this._element("notice");
    notice.classList.toggle("error", error);
    notice.textContent = this._translation(key);
    notice.hidden = false;
  }

  _syncControls() {
    const dashboard = this._dashboard;
    const blocked = this._busy || !dashboard || !this._connected;
    const optimize = this._view === "optimize";
    this._element("evaluate").hidden = !optimize || !this._connected || !dashboard;
    this._element("refresh").hidden = !dashboard || (optimize && this._connected);
    this._element("evaluate").disabled = blocked || !dashboard?.settings.enabled || dashboard?.stopped;
    this._text("evaluate", this._translation(this._running === "evaluate" ? "evaluating" : "evaluate"));
    this._element("check-recorder").disabled = blocked;
    this._text("check-recorder", this._translation(this._running === "history" ? "checkingRecorder" : "checkRecorder"));
    for (const id of ["fields", "manual", "dismiss"]) this._element(id).disabled = blocked;
    this._element("safety-toggle").disabled = !dashboard || this._running === "stop" || (dashboard.stopped && blocked);
    this._element("preview-submit").disabled = blocked || Boolean(this._sourceConflict);
    this._element("apply").disabled = blocked || !this._preview || Date.parse(this._preview.expires_at) <= Date.now();
    this._element("discard").disabled = this._busy;
    const development = this._view === "diagnostics" || !WORKING_VIEWS.has(this._view);
    const refreshing = { tariffs: this._tariffBusy, forecasts: this._forecastBusy }[this._view];
    this._element("refresh").disabled = Boolean(development ? this._diagnosticBusy : refreshing ?? this._busy);
    this._element("retry").disabled = this._busy;
    this._element("content").setAttribute("aria-busy", String(this._busy));
    if (this._view === "strategy-studio") this._syncTimeline();
    this._syncTariffControls();
  }

  _previewSettings(event) {
    event.preventDefault();
    if (!this._dashboard || this._busy) return;
    this._renderSourceFeedback();
    if (this._sourceConflict) {
      this._element("settings").querySelector('select[aria-invalid="true"]')?.focus();
      return;
    }
    const settings = {};
    for (const key of Object.keys(SETTING_LABELS)) {
      const field = this._input(key);
      if (!field) {
        if (key === "charge_efficiency") settings[key] = this._dashboard.settings[key] ?? 0.9;
        continue;
      }
      if (field.type === "checkbox") settings[key] = field.checked;
      else if (field.type === "number") {
        settings[key] = field.disabled ? (this._dashboard.settings[key] ?? (key === "charge_efficiency" ? 0.9 : undefined)) : field.valueAsNumber;
        if (!Number.isFinite(settings[key])) {
          this._notice("invalid_settings", true);
          return;
        }
      } else settings[key] = field.value;
    }
    this._send("preview", { settings });
  }

  _setPreview(preview) {
    this._preview = preview;
    this._element("preview").hidden = !preview;
    clearTimeout(this._previewTimer);
    if (preview) {
      const diff = this._element("diff");
      diff.replaceChildren();
      this._element("preview-empty").hidden = preview.changes.length > 0;
      for (const change of preview.changes) {
        if (!Object.hasOwn(SETTING_LABELS, change.field)) continue;
        const row = document.createElement("div");
        const name = document.createElement("dt");
        const values = document.createElement("dd");
        name.textContent = this._translation(SETTING_LABELS[change.field]);
        values.textContent = `${this._settingValue(change.previous)} → ${this._settingValue(change.value)}`;
        row.append(name, values);
        diff.append(row);
      }
      this._renderReadiness("preview", preview.readiness);
      this._writeTime(this._element("preview-expiry"), preview.expires_at);
      const remaining = Date.parse(preview.expires_at) - Date.now();
      if (Number.isFinite(remaining)) {
        this._previewTimer = setTimeout(() => {
          this._setPreview(null);
          this._notice("stale_preview", true);
        }, Math.min(Math.max(0, remaining) + 25, 2_147_483_647));
      }
    }
    this._syncControls();
  }

  _settingValue(value) {
    if (typeof value === "boolean") return this._translation(value ? "yes" : "no");
    if (typeof value === "number") return new Intl.NumberFormat(this._language, { maximumFractionDigits: 6 }).format(value);
    if (value === "flexible_load") return this._translation("flexibleLoad");
    if (value === "battery") return this._translation("batteryStrategy");
    if (value === "signed" || value === "split") return this._translation(value);
    return typeof value === "string" && value ? value : "—";
  }

  _record(disposition) {
    const recommendation = this._dashboard?.recommendation;
    if (recommendation?.status === "proposed" && recommendation.id
        && Date.parse(recommendation.expires_at) > Date.now() && !this._disposition()) {
      this._send("record", { recommendation_id: recommendation.id, disposition });
    }
  }

  _disposition() {
    const recommendation = this._dashboard?.recommendation;
    if (DISPOSITIONS.includes(recommendation?.disposition)) return recommendation.disposition;
    return this._dashboard.history.find((entry) => entry.recommendation_id === recommendation?.id && DISPOSITIONS.includes(entry.kind))?.kind;
  }

  _clearDiscovery() {
    this._discoverySession += 1;
    this._discovery = null;
    this._discoveryBusy = false;
    this._discoveryError = false;
    this._sourceConflict = false;
  }

  async _loadDiscovery(refresh = false) {
    if (!this.isConnected || !this._dashboard || this._hass?.user?.is_admin !== true || this._discoveryBusy
        || (!refresh && (this._discovery || this._discoveryError))) return;
    const session = this._discoverySession;
    this._discoveryBusy = true;
    this._discoveryError = false;
    this._renderDiscovery();
    try {
      const result = await this._callTimed(COMMAND + "discovery");
      if (session !== this._discoverySession) return;
      if (result?.schema_version !== 1 || !result.roles || typeof result.roles !== "object" || Array.isArray(result.roles)) {
        throw new Error("discovery response");
      }
      this._discovery = Object.fromEntries(Object.entries(SOURCE_ROLES).map(([field, [role, reason]]) => {
        const candidates = result.roles[role];
        const eligible = Array.isArray(candidates) ? candidates.slice(0, 5).filter((candidate) =>
          typeof candidate?.entity_id === "string" && /^sensor\.[a-z0-9_]{1,250}$/.test(candidate.entity_id)
            && candidate.reason === reason && ["low", "medium"].includes(candidate.confidence)) : [];
        return [field, eligible];
      }));
      this._updateSourceOptions();
      this._renderSourceFeedback();
    } catch {
      if (session === this._discoverySession) this._discoveryError = true;
    } finally {
      if (session === this._discoverySession) {
        this._discoveryBusy = false;
        this._renderDiscovery();
      }
    }
  }

  _renderDiscovery() {
    const t = (key) => this._translation(key);
    const status = this._element("discovery-status");
    const empty = this._discovery && Object.values(this._discovery).every((candidates) => !candidates.length);
    status.textContent = this._discoveryBusy ? t("discoveryLoading")
      : this._discoveryError ? t("discoveryFailed") : empty ? t("discoveryEmpty") : "";
    status.hidden = !status.textContent;
    this._element("discovery-refresh").disabled = !this._dashboard || this._discoveryBusy;
  }

  _setSources(key, candidates, value) {
    const select = this._input(key);
    select.replaceChildren(new Option(this._translation("noSource"), ""));
    const seen = new Set([""]);
    const sources = new Map();
    for (const source of Array.isArray(candidates) ? candidates.slice(0, 515) : []) {
      if (typeof source?.entity_id === "string" && source.entity_id) sources.set(source.entity_id, source);
    }
    const suggested = document.createElement("optgroup");
    suggested.label = this._translation("discoverySuggested");
    const manual = document.createElement("optgroup");
    manual.label = this._translation("discoveryManual");
    const append = (group, { entity_id: id, name, unit }) => {
      if (seen.has(id)) return;
      const label = name || id;
      group.append(new Option(unit ? `${label} (${unit})` : label, id));
      seen.add(id);
    };
    for (const candidate of this._discovery?.[key] ?? []) append(suggested, sources.get(candidate.entity_id) ?? candidate);
    if (suggested.childElementCount) {
      select.append(suggested);
      for (const source of sources.values()) append(manual, source);
      if (manual.childElementCount) select.append(manual);
    } else {
      for (const source of sources.values()) append(select, source);
    }
    if (value && !seen.has(value)) select.add(new Option(`${this._translation("missingSource")} (${value})`, value));
    select.value = value || "";
  }

  _updateSourceOptions(settings = null) {
    const { sources } = this._dashboard;
    for (const key of Object.keys(SOURCE_ROLES)) {
      const list = key === "battery_soc_entity_id" ? sources.percent : sources.power;
      this._setSources(key, list, settings ? settings[key] : this._input(key).value);
    }
  }

  _renderSourceFeedback() {
    const t = (key) => this._translation(key);
    const active = this._input("grid_source_type").value === "split" ? ["grid_import_entity_id", "grid_export_entity_id"] : ["grid_entity_id"];
    if (this._input("strategy").value === "battery") active.push("battery_power_entity_id", "battery_soc_entity_id");
    const assigned = new Map();
    for (const key of active) {
      const id = this._input(key).value;
      if (id) assigned.set(id, [...(assigned.get(id) ?? []), key]);
    }
    const list = this._element("source-conflict-roles");
    list.replaceChildren();
    for (const [id, roles] of assigned) {
      if (roles.length < 2) continue;
      const item = document.createElement("li");
      item.textContent = `${id} · ${roles.map((role) => t(SETTING_LABELS[role])).join(" / ")}`;
      list.append(item);
    }
    this._sourceConflict = list.childElementCount > 0;
    this._element("source-conflict").hidden = !this._sourceConflict;
    for (const key of Object.keys(SOURCE_ROLES)) {
      const input = this._input(key);
      const note = this._element(`${key}-discovery`);
      const candidate = this._discovery?.[key]?.find(({ entity_id: id }) => id === input.value);
      note.textContent = candidate
        ? `${t(candidate.confidence === "medium" ? "discoveryMedium" : "discoveryLow")} · ${t(candidate.reason)} ${candidate.entity_id}` : "";
      note.hidden = !note.textContent;
      const conflict = active.includes(key) && (assigned.get(input.value)?.length ?? 0) > 1;
      input.setAttribute("aria-invalid", String(conflict));
      input.setAttribute("aria-describedby", conflict ? `${note.id} source-conflict` : note.id);
    }
  }

  _hydrateSettings() {
    const { settings, settings_schema: schema } = this._dashboard;
    this._updateSourceOptions(settings);
    for (const key of Object.keys(SETTING_LABELS)) {
      if (key.endsWith("_entity_id")) continue;
      const field = this._input(key);
      if (!field) continue;
      if (field.type === "number") {
        const bounds = schema?.[key];
        if (typeof bounds?.minimum === "number") field.min = bounds.minimum;
        if (typeof bounds?.maximum === "number") field.max = bounds.maximum;
      }
      if (field.type === "checkbox") field.checked = settings[key] === true;
      else if (key === "grid_source_type") field.value = settings[key] === "split" ? "split" : "signed";
      else field.value = settings[key] ?? (key === "charge_efficiency" ? 0.9 : "");
    }
    this._updateStrategy();
    this._updateGridSources();
    this._renderSourceFeedback();
  }

  _updateGridSources() {
    const split = this._input("grid_source_type").value === "split";
    for (const [id, hidden] of [["signed-grid-fields", split], ["split-grid-fields", !split]]) {
      const fields = this._element(id);
      fields.hidden = hidden;
      for (const field of fields.querySelectorAll("input, select")) field.disabled = hidden;
    }
  }

  _updateStrategy() {
    const useBattery = this._input("strategy").value === "battery";
    this._element("battery-fields").hidden = !useBattery;
    this._element("flexible-fields").hidden = useBattery;
    for (const [id, hidden] of [["battery-fields", !useBattery], ["flexible-fields", useBattery]]) {
      for (const field of this._element(id).querySelectorAll('input[type="number"]')) field.disabled = hidden;
    }
  }

  _numeric(value) {
    if ((typeof value !== "number" && typeof value !== "string") || value === "") return null;
    const result = Number(value);
    return Number.isFinite(result) ? result : null;
  }

  _format(value, units) {
    const numeric = this._numeric(value);
    if (numeric === null) return "—";
    return `${new Intl.NumberFormat(this._language, { maximumFractionDigits: 3 }).format(numeric)} ${units}`;
  }

  _writeTime(target, source, timeZone = this._hass?.config?.time_zone) {
    target.removeAttribute("datetime");
    target.textContent = "—";
    if (typeof source !== "string") return;
    const date = new Date(source);
    if (!Number.isFinite(date.getTime())) return;
    target.dateTime = date.toISOString();
    const options = { dateStyle: "medium", timeStyle: "medium", timeZone };
    try { target.textContent = new Intl.DateTimeFormat(this._language, options).format(date); }
    catch { delete options.timeZone; target.textContent = new Intl.DateTimeFormat(this._language, options).format(date); }
  }

  _displayZone() {
    const zone = this._hass?.config?.time_zone || "UTC";
    try { return new Intl.DateTimeFormat(this._language, { timeZone: zone }).resolvedOptions().timeZone; }
    catch { return "UTC"; }
  }

  _planForm(t) {
    const decimal = (key, name, value = "") => `<label>${t(key)}
      <input type="text" inputmode="decimal" maxlength="10" name="${name}" value="${value}" required></label>`;
    const field = (key, name, value, max, min = 0) => `<label>${t(key)}
      <input type="number" min="${min}" max="${max}" name="${name}" value="${value}" ${value === "" ? "" : "required"}></label>`;
    return `<div class="body" id="plan-advanced" hidden>
      <form id="plan-form" class="body" novalidate>
        <section class="card compact">
          <h2>${t("planSite")}</h2>
          <p class="muted">${t("planHelp")}</p>
          <div class="feature-grid">
            <label>${t("planGoal")}<select name="objective" id="plan-goal">
              ${PLAN_OBJECTIVES.map((goal) => `<option value="${goal}">${t("goal_" + goal)}</option>`).join("")}
            </select></label>
            ${field("timelineHorizon", "horizon_hours", 24, 24, 1)}
            <label>${t("planResolution")}<select name="step_minutes">
              <option>15</option><option>30</option><option selected>60</option>
            </select></label>
          </div>
          <fieldset id="plan-weights" hidden>
            <legend>${t("planWeights")}</legend>
            <div class="feature-grid">${PLAN_WEIGHTS.map((goal) => field("goal_" + goal, "weight_" + goal, 1, 100)).join("")}</div>
          </fieldset>
          <p class="muted">${t("planGridHelp")}</p>
          <div class="feature-grid">
            ${decimal("planLoadCap", "max_load_kw")}${decimal("planImport", "import_limit_kw")}${decimal("planExport", "export_limit_kw")}
          </div>
        </section>
        <section class="card compact">
          <h2>${t("planMany")}</h2>
          <p id="plan-start"></p>
          <p class="muted">${t("planTimes")} ${t("planPriorityHelp")}</p>
          <div id="plan-loads"></div>
          <button type="button" id="plan-add">+ ${t("planAdd")}</button>
        </section>
        <section class="card compact">
          <p class="muted">${t("timelineSources")} <a href="#ehx/forecasts">${t("forecasts")}</a> · <a href="#ehx/tariffs">${t("tariffs")}</a></p>
          <button class="primary" type="submit" id="plan-run" disabled>${t("planCompare")}</button>
          <p role="status" id="plan-status"></p>
        </section>
      </form>
      <div class="body" id="plan-report" hidden></div>
      <template id="plan-template">
        <fieldset>
          <legend></legend>
          <div class="feature-grid">
            <label>${t("planName")}<input type="text" name="name" maxlength="80" required></label>
            ${decimal("planRated", "rated_kw")}${decimal("planPower", "power_kw")}
            ${field("planDuration", "duration_minutes", 60, 1440, 1)}
            ${field("planEarliest", "earliest_minute", 0, 1440)}${field("planLatest", "latest_minute", "", 1440)}
            ${field("planPriority", "priority", 5, 10, 1)}${decimal("planEnergy", "daily_kwh", 0)}
          </div>
          <details>
            <summary>${t("planMore")}</summary>
            <p class="muted">${t("planWindows")}</p>
            <div class="feature-grid">
              <label>${t("planAllow")}<input name="allowed" type="text" maxlength="320" placeholder="0-120, 300-480"></label>
              <label>${t("planForbid")}<input name="forbidden" type="text" maxlength="320" placeholder="60-120"></label>
            </div>
            <label class="toggle"><input type="checkbox" name="interruptible">${t("planInterruptible")}</label>
            <div class="feature-grid" data-breaks hidden>
              ${field("planRun", "min_run_minutes", "", 1440)}${field("planDown", "min_down_minutes", 0, 1440)}
            </div>
          </details>
          <button data-remove type="button">${t("planRemove")}</button>
        </fieldset>
      </template>
    </div>`;
  }

  _setupPlan() {
    const rows = this._element("plan-loads"), form = this._element("plan-form"), add = this._element("plan-add");
    const edit = () => {
      if (!this._timelineBlocked) this._clearTimeline();
      this._element("plan-weights").hidden = form.elements.objective.value !== "balanced";
      add.disabled = rows.childElementCount >= PLAN_LIMIT;
      const step = form.elements.step_minutes.value;
      for (const [i, row] of Array.from(rows.children).entries()) {
        row.querySelector("legend").textContent = this._translation("planLoad") + " " + (i + 1);
        row.querySelector("[data-remove]").hidden = rows.childElementCount < 2;
        row.querySelector("[data-breaks]").hidden = !row.elements.interruptible.checked;
        row.elements.latest_minute.placeholder = String(Number(form.elements.horizon_hours.value) * 60);
        row.elements.min_run_minutes.placeholder = step;
        for (const input of row.querySelectorAll('input[name*="minute"]')) input.step = step;
      }
    };
    const append = () => {
      if (rows.childElementCount >= PLAN_LIMIT) return;
      rows.append(this._element("plan-template").content.cloneNode(true));
      const row = rows.lastElementChild;
      row.querySelector("[data-remove]").addEventListener("click", () => {
        if (rows.childElementCount > 1) row.remove();
        edit();
        add.focus();
      });
      edit();
    };
    append();
    add.addEventListener("click", () => {
      append();
      rows.lastElementChild.querySelector('[name="name"]').focus();
    });
    form.addEventListener("input", edit);
    for (const advanced of [true, false]) {
      this._element(advanced ? "plan-many" : "plan-simple").addEventListener("click", () => {
        this._clearTimeline();
        this._element("plan-single").hidden = advanced;
        this._element("plan-advanced").hidden = !advanced;
        this._element("plan-many").setAttribute("aria-pressed", String(advanced));
        this._element("plan-simple").setAttribute("aria-pressed", String(!advanced));
        this._syncTimeline();
      });
    }
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!this._element("plan-run").disabled) this._compareTimeline(true);
    });
  }

  _readPlan() {
    const elements = (node) => Object.fromEntries(Array.from(node.elements)
      .filter((input) => input.name).map((input) => [input.name, input.type === "checkbox" ? input.checked : input.value]));
    return planFields(elements(this._element("plan-form")), Array.from(this._element("plan-loads").children, elements));
  }

  _clearTimeline(message = "") {
    this._timelineSession += 1;
    this._timelineBusy = false;
    this._timelineExpiry = null;
    clearTimeout(this._timelineTimer);
    if (!this._element("timeline-report")) return;
    this._element("timeline-report").hidden = true;
    this._element("plan-report").hidden = true;
    this._element("plan-report").replaceChildren();
    this._element("timeline-winner").hidden = true;
    this._element("timeline-rows").replaceChildren();
    for (const id of ["heading", "cost", "energy", "savings", "info"]) this._text("timeline-" + id, "");
    this._text("timeline-status", this._translation(message));
    this._text("plan-status", this._translation(message));
    this._element("timeline-form").setAttribute("aria-busy", "false");
    this._element("timeline-run").disabled = Boolean(this._timelineBlocked || this._hass?.user?.is_admin !== true);
    this._element("plan-form").setAttribute("aria-busy", "false");
    this._element("plan-run").disabled = this._element("timeline-run").disabled;
  }

  _expireTimeline() {
    if (this._timelineExpiry && this._timelineExpiry <= Date.now()) this._clearTimeline("timelineExpired");
  }

  _syncTimeline() {
    const state = this._dashboard;
    const reason = state?.stopped || this._running === "stop" ? "timeline_stopped"
      : !state || !this._connected ? "timelineError"
      : !["monitor", "advisory"].includes(state.mode) ? "timeline_mode_unavailable" : "";
    if (reason) this._clearTimeline(reason);
    else if (this._timelineBlocked) this._clearTimeline();
    this._timelineBlocked = Boolean(reason);
    this._element("timeline-run").disabled = Boolean(reason || this._timelineBusy || this._hass?.user?.is_admin !== true);
    this._element("timeline-form").setAttribute("aria-busy", String(Boolean(this._timelineBusy)));
    this._element("plan-run").disabled = this._element("timeline-run").disabled;
    this._element("plan-form").setAttribute("aria-busy", String(Boolean(this._timelineBusy)));
    if (!this._element("plan-advanced").hidden) {
      const start = new Date((Math.floor(Date.now() / HOUR_MS) + 1) * HOUR_MS);
      this._text("plan-start", this._translation("planStart") + " · " + this._planStamp(start));
    }
  }

  async _compareTimeline(advanced = false) {
    if (!this.isConnected || this._view !== "strategy-studio" || this._timelineBusy
        || this._timelineBlocked || this._hass?.user?.is_admin !== true) return;
    const fields = advanced ? this._readPlan() : timelineFields(this._element("timeline-power").value,
      this._element("timeline-duration").value, this._element("timeline-horizon").value);
    this._clearTimeline(fields.error ?? (advanced ? "planCalculating" : "timelinePending"));
    if (fields.rowIndex >= 0) this._text("plan-status", this._translation("planLoadError") + " "
      + (fields.rowIndex + 1) + ". " + this._translation("planInvalid"));
    if (fields.error) return;
    const session = this._timelineSession;
    this._timelineBusy = true;
    this._syncTimeline();
    try {
      const report = await this._callTimed(advanced ? PLAN_COMMAND : TIMELINE_COMMAND, fields);
      if (session !== this._timelineSession) return;
      if (advanced) {
        if (!validPlan(report, fields.settings)) return this._clearTimeline("planUnconfirmed");
        if (!report.plan) return this._clearTimeline("timeline_" + report.reason);
      } else {
        if (!validTimeline(report, fields)) throw new Error("timeline");
        if (!report.candidates.length) return this._clearTimeline("timeline_" + report.reason);
      }
      this._timelineExpiry = Date.parse(report.expires_at);
      if (this._timelineExpiry <= Date.now()) return this._expireTimeline();
      this._timelineTimer = setTimeout(() => this._expireTimeline(), this._timelineExpiry - Date.now() + 1);
      if (advanced) this._renderPlan(report, fields.settings);
      else this._renderTimeline(report);
    } catch (error) {
      if (session !== this._timelineSession) return;
      const code = error?.code;
      this._clearTimeline(advanced && ["invalid_configuration", "invalid_format"].includes(code) ? "planInvalid"
        : code === "unauthorized" ? code : code === "stale_configuration" ? "timelineStale" : "timelineError");
    } finally {
      if (session === this._timelineSession) {
        this._timelineBusy = false;
        this._syncTimeline();
      }
    }
  }

  _planStamp(value) {
    const zone = this._displayZone(), instant = new Date(value);
    const date = new Intl.DateTimeFormat(this._language, { timeZone: zone, day: "numeric", month: "short" });
    return date.format(instant) + " · " + this._forecastClock(zone).format(instant);
  }

  _renderPlan(report, settings) {
    const t = (key) => this._translation(key);
    const { plan, currency } = report;
    const reason = plan.reason ? t((TIMELINE_GAPS.has(plan.reason) ? "timeline_" : "plan_") + plan.reason) : "";
    const status = plan.status === "ready" ? "planReady" : plan.status === "fallback" ? "planFallback" : "planUnknown";
    this._text("plan-status", [t(status), reason, t("planEvaluated") + " · " + plan.evaluated].filter(Boolean).join(" "));
    if (plan.status === "unavailable") return;
    const root = this._element("plan-report");
    const node = (parent, tag, text = "", className = "") => {
      const child = document.createElement(tag);
      child.textContent = text;
      child.className = className;
      parent.append(child);
      return child;
    };
    const amount = new Intl.NumberFormat(this._language, { minimumFractionDigits: 2, maximumFractionDigits: 4 });
    const money = (value) => amount.format(value) + " " + currency;
    const hero = node(root, "section", "", "hero");
    const main = node(hero, "div");
    const label = node(main, "p", t("planRuns"), "status");
    label.dataset.state = plan.optimal ? "proposed" : "unavailable";
    node(main, "h2", t("goal_" + plan.objective));
    node(main, "p", [t("timelineGrid") + " " + this._format(plan.grid_kwh, "kWh"),
      t("timelinePV") + " " + this._format(plan.pv_kwh, "kWh"), t("planPeak") + " " + this._format(plan.peak_kw, "kW")].join(" · "));
    if (plan.savings !== null) node(main, "p", t("planSaving") + " · " + money(plan.savings));
    const costs = node(hero, "div", "", "hero-power");
    node(costs, "small", t("planCosts"));
    node(costs, "strong", money(plan.cost));
    const runs = node(root, "section", "", "card compact");
    node(runs, "h2", t("planRuns"));
    node(runs, "p", [report.profile_name, this._displayZone(), t("timelineIssued") + " " + this._planStamp(report.issued_at),
      t("timelineExpires") + " " + this._planStamp(report.expires_at)].join(" · "), "muted");
    const first = Date.parse(report.expires_at), span = settings.horizon_hours * HOUR_MS;
    const axis = node(runs, "div", "", "forecast-scale");
    node(axis, "span", this._planStamp(first));
    node(axis, "span", this._planStamp(first + span));
    for (const load of settings.loads) {
      const line = node(runs, "div", "", "plan-row");
      node(line, "h3", load.name + " · " + this._format(load.power_kw, "kW"));
      const rail = node(line, "div", "", "plan-rail");
      rail.setAttribute("aria-hidden", "true");
      const blocks = plan.runs.filter((part) => part.id === load.id).sort((a, b) => Date.parse(a.start) - Date.parse(b.start));
      for (const block of blocks) {
        const segment = node(rail, "span");
        segment.style.left = (Date.parse(block.start) - first) / span * 100 + "%";
        segment.style.width = (Date.parse(block.end) - Date.parse(block.start)) / span * 100 + "%";
        node(line, "p", this._planStamp(block.start) + " – " + this._planStamp(block.end));
      }
    }
    const alternatives = node(root, "section", "", "card compact");
    node(alternatives, "h2", t("planVariants"));
    node(alternatives, "p", t("planCostHelp"), "muted");
    const table = node(node(alternatives, "div", "", "table-scroll"), "table", "", "monitoring-table");
    table.setAttribute("aria-label", t("planVariants"));
    const header = node(node(table, "thead"), "tr");
    for (const key of ["planGoal", "planCosts", "timelineGrid", "timelinePV", "planPeak"]) {
      node(header, "th", t(key)).scope = "col";
    }
    const body = node(table, "tbody");
    for (const choice of plan.alternatives) {
      const row = node(body, "tr", "", choice.objective === plan.objective ? "timeline-best" : "");
      node(row, "th", t("goal_" + choice.objective)).scope = "row";
      node(row, "td", money(choice.cost));
      node(row, "td", this._format(choice.grid_kwh, "kWh"));
      node(row, "td", this._format(choice.pv_kwh, "kWh"));
      node(row, "td", this._format(choice.peak_kw, "kW"));
    }
    root.hidden = false;
  }

  _renderTimeline(report) {
    const t = (key) => this._translation(key);
    const { candidates, best_index: best, currency } = report;
    const zone = this._displayZone();
    const date = new Intl.DateTimeFormat(this._language, { timeZone: zone, day: "numeric", month: "short" });
    const clock = this._forecastClock(zone);
    const stamp = (value) => date.format(new Date(value)) + " · " + clock.format(new Date(value));
    const amount = new Intl.NumberFormat(this._language, { minimumFractionDigits: 2, maximumFractionDigits: 4 });
    const fine = new Intl.NumberFormat(this._language, { maximumSignificantDigits: 3 });
    const money = (value) => {
      const magnitude = Math.abs(Number(value));
      return (magnitude > 0 && magnitude < 0.0001 ? fine : amount).format(value) + " " + currency;
    };
    const addInterval = (parent, slot) => {
      for (const value of [slot.start, slot.end]) {
        const time = document.createElement("time");
        const sameDay = value === slot.end && date.format(new Date(slot.start)) === date.format(new Date(slot.end));
        time.dateTime = new Date(value).toISOString();
        time.textContent = sameDay ? clock.format(new Date(value)) : stamp(value);
        if (value === slot.end) parent.append(" – ");
        parent.append(time);
      }
    };
    const energy = (slot) => [
      t("timelineGrid") + " " + this._format(slot.grid_kwh, "kWh"), t("timelinePV") + " " + this._format(slot.pv_kwh, "kWh"),
    ];
    const coverage = t("timelineCoverage").replace("{count}", report.valid_count).replace("{total}", candidates.length);
    this._text("timeline-status", report.reason ? coverage + " · " + t("timeline_" + report.reason) : coverage);
    this._text("timeline-info", [report.profile_name, zone, t("timelineIssued") + " " + stamp(report.issued_at),
      t("timelineExpires") + " " + stamp(report.expires_at)].join(" · "));
    if (best !== null) {
      const winner = candidates[best];
      addInterval(this._element("timeline-heading"), winner);
      this._text("timeline-cost", money(winner.cost));
      this._text("timeline-energy", energy(winner).join(" · "));
      this._text("timeline-savings", report.savings === null ? t("timelineNoSaving")
        : t("timelineSaving").replace("{start}", stamp(candidates[0].start)).replace("{value}", money(report.savings)));
      this._element("timeline-winner").hidden = false;
    }
    const rows = this._element("timeline-rows");
    const costs = candidates.filter((slot) => !slot.reason).map(({ cost }) => Number(cost));
    const low = Math.min(0, ...costs);
    const span = Math.max(0, ...costs) - low || 1;
    rows.style.setProperty("--origin", -100 * low / span + "%");
    for (const [index, slot] of candidates.entries()) {
      const row = rows.insertRow();
      const heading = document.createElement("th");
      heading.scope = "row";
      addInterval(heading, slot);
      row.append(heading);
      if (slot.reason) {
        const gap = row.insertCell();
        gap.colSpan = 2;
        gap.className = "muted";
        gap.textContent = t("timeline_" + slot.reason);
        continue;
      }
      const split = row.insertCell();
      for (const label of energy(slot)) {
        const line = document.createElement("span");
        line.textContent = label;
        split.append(line);
      }
      const price = row.insertCell();
      const cost = Number(slot.cost);
      const bar = document.createElement("span");
      bar.className = "timeline-bar";
      bar.setAttribute("aria-hidden", "true");
      bar.style.setProperty("--offset", 100 * (Math.min(0, cost) - low) / span + "%");
      bar.style.setProperty("--extent", 100 * Math.abs(cost) / span + "%");
      price.append(money(slot.cost), bar);
      if (index === best) {
        row.className = "timeline-best";
        const mark = document.createElement("strong");
        mark.textContent = t("timelineMark");
        heading.append(mark);
      }
    }
    const chartBox = this._element("timeline-chart-svg");
    if (chartBox) {
      this._loadCharts().then((charts) => {
        if (!charts?.renderStrategyTimelineSvg || !chartBox.isConnected || this._view !== "strategy-studio") return;
        chartBox.replaceChildren(charts.renderStrategyTimelineSvg({
          candidates,
          bestIndex: best,
          currency: report?.currency || "PLN",
          lang: this._language,
        }));
        chartBox.hidden = false;
      });
    }
    this._element("timeline-report").hidden = false;
  }

  _clearForecast() {
    this._forecastSession += 1;
    this._forecastDashboard = null;
    this._forecastDraft = null;
    this._forecastReport = null;
    this._forecastMessage = null;
    this._forecastBusy = false;
    this._forecastPage = 0;
  }

  _forecastChanged() {
    return this._forecastDraft && Object.keys(FORECAST_SETTINGS).some((field) =>
      this._forecastDraft[field] !== this._forecastDashboard?.settings[field]);
  }

  async _sendForecast(command) {
    if (!this.isConnected || this._forecastBusy || this._hass?.user?.is_admin !== true || !this._dashboard) return;
    const revision = this._forecastDashboard?.configuration_revision;
    if (command !== "dashboard" && !revision) return;
    const fields = command === "dashboard" ? {} : { configuration_revision: revision };
    if (command === "configure") fields.settings = this._forecastDraft;
    const session = this._forecastSession;
    this._forecastBusy = command;
    this._forecastMessage = null;
    if (command === "generate") this._forecastReport = null;
    this._renderForecast();
    try {
      const result = await this._callTimed(FORECAST_COMMAND + command, fields);
      if (session !== this._forecastSession) return;
      if (command === "generate") {
        if (!validForecast(result, revision)) throw new Error("forecast");
        this._forecastReport = result;
        this._forecastPage = 0;
      } else {
        if (result?.schema_version !== 1 || !FORECAST_REVISION.test(result.configuration_revision)
            || !Array.isArray(result.sources) || !Object.keys(FORECAST_SETTINGS).every((field) =>
              result.settings?.[field] === "" || SENSOR_ID.test(result.settings?.[field]))) {
          throw new Error("forecast settings");
        }
        if (revision !== result.configuration_revision) this._forecastReport = null;
        if (command === "configure" || !this._forecastChanged() || revision !== result.configuration_revision) {
          this._forecastDraft = { ...result.settings };
        }
        this._forecastDashboard = result;
        if (command === "configure") this._forecastMessage = "forecastSaved";
        this._populateForecastSources();
      }
    } catch (error) {
      if (session !== this._forecastSession) return;
      this._forecastReport = null;
      const stale = error?.code === "stale_configuration";
      const unauthorized = error?.code === "unauthorized";
      if (stale || unauthorized || command === "dashboard") {
        this._forecastDashboard = null;
        this._forecastDraft = null;
        this._populateForecastSources();
      }
      this._forecastMessage = unauthorized ? "unauthorized" : stale ? "forecastStale"
        : { dashboard: "forecastLoadError", configure: "forecastSaveError", generate: "forecastError" }[command];
    } finally {
      if (session === this._forecastSession) {
        this._forecastBusy = false;
        this._renderForecast();
      }
    }
  }

  _populateForecastSources() {
    const sources = this._forecastDashboard?.sources.slice(0, 514) ?? [];
    for (const [key, role] of Object.entries(FORECAST_SETTINGS)) {
      const selected = this._forecastDraft?.[key] ?? "";
      const select = this._element("forecast-" + role);
      select.replaceChildren(new Option(this._translation("forecastNotConfigured"), ""));
      for (const source of sources) {
        if (!SENSOR_ID.test(source?.entity_id)) continue;
        const label = source.name || source.entity_id;
        select.add(new Option(`${label} (${source.unit}) · ${source.entity_id}`, source.entity_id));
      }
      select.value = selected;
      if (selected && !select.value) {
        select.add(new Option(`${this._translation("missingSource")} (${selected})`, selected, false, true));
      }
    }
  }

  _renderForecast() {
    const t = (key) => this._translation(key);
    const busy = this._forecastBusy;
    const disabled = Boolean(busy || !this._forecastDashboard);
    const { pv_entity_id: pv, base_load_entity_id: load } = this._forecastDraft ?? {};
    const duplicate = Boolean(pv && pv === load);
    const changed = this._forecastChanged();
    this._element("view-forecasts").setAttribute("aria-busy", String(Boolean(busy)));
    this._element("forecast-fields").disabled = disabled;
    this._element("forecast-save").disabled = disabled || duplicate || !changed;
    this._element("forecast-run").disabled = disabled || changed || (!pv && !load);
    this._syncControls();
    const message = this._element("forecast-status");
    const progress = { dashboard: "forecastLoading", generate: "forecastRunning" }[busy];
    const help = duplicate ? "sourceConflict" : changed ? "forecastSaveFirst" : !pv && !load ? "forecastChoose" : "";
    message.textContent = t(progress || this._forecastMessage || help);
    message.hidden = !message.textContent;
    message.className = duplicate || this._forecastMessage && this._forecastMessage !== "forecastSaved"
      ? "feedback error" : "muted";
    const report = this._forecastReport;
    this._element("forecast-report").hidden = !report;
    this._forecastZone = this._displayZone();
    this._text("forecast-zone", this._forecastZone);
    this._writeTime(this._element("forecast-issued"), report?.issued_at, this._forecastZone);
    const summaries = this._element("forecast-summaries");
    summaries.replaceChildren();
    for (const target of report?.targets ?? []) {
      if (target.status === "not_configured") continue;
      const summary = document.createElement("section");
      summary.className = "card compact";
      const heading = document.createElement("h3");
      heading.textContent = t(FORECAST_TARGETS[target.role]);
      const state = document.createElement("p");
      state.textContent = t("forecast_status_" + target.status);
      const coverage = document.createElement("p");
      coverage.className = "muted";
      coverage.textContent = t("forecastCoverage").replace("{total}", report.lookback_hours)
        .replace("{available}", target.history_hours);
      summary.append(heading, state);
      if (["ready", "partial", "insufficient_history"].includes(target.status)) summary.append(coverage);
      if (target.latest_ended_at) {
        const latest = document.createElement("p");
        latest.className = "muted";
        const time = document.createElement("time");
        this._writeTime(time, target.latest_ended_at, this._forecastZone);
        latest.append(t("forecastLatest") + " ", time);
        summary.append(latest);
      }
      const { hours, mae_kw: error } = target.accuracy ?? {};
      if (Number.isInteger(hours) && hours > 0 && hours <= target.history_hours && Number.isFinite(error) && error >= 0) {
        const accuracy = document.createElement("p");
        accuracy.className = "muted";
        accuracy.textContent = t("forecastAccuracy").replace("{mae}", this._format(error, "kW")).replace("{hours}", hours);
        summary.append(accuracy);
      }
      if (target.points.length) {
        const chartEl = this._forecastChart(target.points);
        summary.append(chartEl);
        this._loadCharts().then((charts) => {
          if (!charts?.renderForecastBandSvg || !chartEl.isConnected) return;
          const svg = charts.renderForecastBandSvg({ points: target.points, lang: this._language, unit: "kW" });
          const existing = chartEl.querySelector(".ehx-forecast-svg");
          if (existing) existing.replaceWith(svg);
          else chartEl.append(svg);
        });
      }
      summaries.append(summary);
    }
    this._renderForecastTable();
  }

  _forecastClock(zone = this._forecastZone) {
    return new Intl.DateTimeFormat(this._language, {
      timeZone: zone, hourCycle: "h23", hour: "2-digit", minute: "2-digit", timeZoneName: "shortOffset",
    });
  }

  _forecastChart(points) {
    const peak = Math.max(...points.map(({ kw }) => kw ?? 0));
    const figure = document.createElement("figure");
    figure.className = "forecast-chart";
    const caption = document.createElement("figcaption");
    caption.textContent = this._translation("forecastPeak") + " " + this._format(peak, "kW");
    if (points.some(({ kw }) => kw === null)) caption.append(" · " + this._translation("forecastGaps"));
    const plot = document.createElement("div");
    plot.className = "forecast-plot";
    plot.setAttribute("aria-hidden", "true");
    let last = null;
    for (const point of points) {
      const slot = document.createElement("span");
      if (point.kw !== null) {
        const height = 100 * point.kw / (peak || 1);
        slot.style.setProperty("--level", height + "%");
        if (last !== null) {
          slot.style.setProperty("--step", Math.abs(last - height) + "%");
          slot.style.setProperty("--base", Math.min(last, height) + "%");
        }
        last = height;
      } else {
        slot.className = "gap";
        last = null;
      }
      plot.append(slot);
    }
    const scale = document.createElement("div");
    scale.className = "forecast-scale";
    const clock = this._forecastClock();
    for (const instant of [points[0].start, points[12].start, points[23].end]) {
      const time = document.createElement("time");
      time.dateTime = new Date(instant).toISOString();
      time.textContent = clock.format(new Date(instant));
      scale.append(time);
    }
    figure.append(caption, plot, scale);
    return figure;
  }

  _moveForecastPage(step) {
    const page = this._forecastPage + step;
    if (!this._forecastReport || page < 0 || page * FORECAST_PAGE_SIZE >= FORECAST_HORIZON_HOURS) return;
    this._forecastPage = page;
    this._renderForecastTable();
  }

  _renderForecastTable() {
    const t = (key) => this._translation(key);
    const targets = this._forecastReport?.targets.filter((target) => target.points.length) ?? [];
    const rows = this._element("forecast-rows");
    rows.replaceChildren();
    this._element("forecast-details").hidden = !targets.length;
    if (!targets.length) return;
    const columns = this._element("forecast-columns");
    columns.replaceChildren();
    for (const key of ["forecastInterval", ...targets.map(({ role }) => FORECAST_TARGETS[role])]) {
      const cell = document.createElement("th");
      cell.scope = "col";
      cell.textContent = key === "forecastInterval" ? `${t(key)} · ${this._forecastZone}` : t(key);
      columns.append(cell);
    }
    const start = this._forecastPage * FORECAST_PAGE_SIZE;
    const end = Math.min(start + FORECAST_PAGE_SIZE, FORECAST_HORIZON_HOURS);
    const dateTime = new Intl.DateTimeFormat(this._language, { day: "numeric", month: "short", timeZone: this._forecastZone });
    const clock = this._forecastClock();
    for (let index = start; index < end; index++) {
      const row = rows.insertRow();
      const stamp = document.createElement("th");
      stamp.scope = "row";
      const { start: from, end: to } = targets[0].points[index];
      stamp.append(dateTime.format(new Date(from)), " · ");
      for (const instant of [from, to]) {
        const time = document.createElement("time");
        time.dateTime = new Date(instant).toISOString();
        time.textContent = clock.format(new Date(instant));
        if (instant === to) stamp.append(" – ");
        stamp.append(time);
      }
      row.append(stamp);
      for (const target of targets) {
        const point = target.points[index];
        const cell = row.insertCell();
        if (point.kw === null) {
          cell.textContent = t("forecastUnavailable");
          continue;
        }
        const value = document.createElement("strong");
        value.textContent = this._format(point.kw, "kW");
        const method = document.createElement("span");
        method.textContent = t("forecast_method_" + point.method);
        const samples = document.createElement("small");
        samples.textContent = t("forecastSamples").replace("{count}", point.sample_count);
        cell.append(value, method, samples);
      }
    }
    this._element("forecast-previous").disabled = start === 0;
    this._element("forecast-next").disabled = end === FORECAST_HORIZON_HOURS;
    this._text("forecast-page", t("forecastPage").replace("{first}", start + 1)
      .replace("{last}", end).replace("{total}", FORECAST_HORIZON_HOURS));
  }

  _clearTariffs() {
    this._tariffSession += 1;
    this._tariffForecast = null;
    this._tariffForecastBusy = false;
    this._tariffForecastFailed = false;
    this._tariffForecastPage = 0;
    this._tariffDashboard = null;
    this._tariffDraft = null;
    this._tariffPreview = null;
    this._tariffEditingId = null;
    this._tariffWindowEditingId = null;
    this._tariffBusy = false;
    this._tariffDirty = false;
    this._tariffConflict = false;
    clearTimeout(this._tariffQuoteTimer);
    clearTimeout(this._tariffPreviewTimer);
  }

  async _sendTariff(command, fields = {}) {
    if (this._tariffBusy || this._hass?.user?.is_admin === false || !this._dashboard) return;
    const session = this._tariffSession;
    this._tariffBusy = command;
    this._syncControls();
    try {
      const result = await this._callTimed(TARIFF_COMMAND + command, fields);
      if (session !== this._tariffSession) return;
      if (command === "preview") {
        if (typeof result?.preview_id !== "string" || !Array.isArray(result.changes)) throw new Error("tariff preview");
        this._setTariffPreview(result);
        this._element("tariff-preview-heading").focus();
        return;
      }
      if (result?.schema_version !== 1 || typeof result.configuration_revision !== "string"
          || !Array.isArray(result.settings?.profiles) || !Array.isArray(result.sources)) throw new Error("tariff dashboard");
      if (this._tariffDashboard?.configuration_revision !== result.configuration_revision) {
        this._tariffForecast = null;
        this._tariffForecastFailed = false;
        this._tariffForecastPage = 0;
      }
      this._tariffDashboard = result;
      if (!this._tariffDraft || command === "configure"
          || (!this._tariffDirty && result.configuration_revision !== this._tariffDraftRevision)) {
        this._resetTariffDraft();
      } else if (result.configuration_revision !== this._tariffDraftRevision) {
        this._tariffConflict = true;
        this._setTariffPreview(null);
        this._tariffNotice("tariffConflict", true);
      }
      if (command === "configure") this._tariffNotice("tariffSaved");
      this._renderTariffSummary();
    } catch (error) {
      if (session !== this._tariffSession) return;
      if (error?.code === "stale_configuration") {
        this._tariffConflict = true;
        this._setTariffPreview(null);
        this._tariffNotice("tariffConflict", true);
      } else {
        const key = error?.code === "unauthorized" ? "unauthorized"
          : command === "dashboard" ? "tariffQuoteError"
            : fields.settings?.profiles.some((profile) => profile.calendar) ? "tariffWindowInvalid" : "tariffInvalid";
        this._tariffNotice(key, true);
      }
      if (command === "dashboard" && !this._tariffDashboard) this._element("tariff-wait").hidden = true;
    } finally {
      if (session === this._tariffSession) {
        this._tariffBusy = false;
        this._syncControls();
      }
    }
  }

  _tariffNotice(key, error = false) {
    const notice = this._element("tariff-notice");
    notice.hidden = !key;
    notice.classList.toggle("error", error);
    notice.textContent = this._translation(key);
  }

  async _loadTariffForecast() {
    const revision = this._tariffDashboard?.configuration_revision;
    if (this._hass?.user?.is_admin !== true || !revision || this._tariffForecastBusy) return;
    const session = this._tariffSession;
    this._tariffForecastBusy = true;
    this._tariffForecastFailed = false;
    this._tariffForecast = null;
    this._tariffForecastPage = 0;
    this._renderTariffForecast();
    try {
      const result = await this._callTimed(TARIFF_COMMAND + "forecast", { hours: 24 });
      if (session !== this._tariffSession || revision !== this._tariffDashboard?.configuration_revision) return;
      if (result?.schema_version !== 1 || !["complete", "partial", "unavailable"].includes(result.status)
          || !Array.isArray(result.windows)) throw new Error("invalid price windows response");
      this._tariffForecast = { ...result, windows: result.windows.slice(0, 1440) };
    } catch {
      if (session === this._tariffSession && revision === this._tariffDashboard?.configuration_revision) {
        this._tariffForecastFailed = true;
      }
    } finally {
      if (session === this._tariffSession && this.isConnected) {
        this._tariffForecastBusy = false;
        this._renderTariffForecast();
      }
    }
  }

  _moveTariffForecast(step) {
    const page = this._tariffForecastPage + step;
    const max = Math.ceil((this._tariffForecast?.windows.length ?? 0) / TARIFF_FORECAST_PAGE_SIZE);
    if (page < 0 || page >= max) return;
    this._tariffForecastPage = page;
    this._renderTariffForecast();
  }

  _renderTariffForecast() {
    const t = (key) => this._translation(key);
    const report = this._tariffForecast;
    const text = this._tariffForecastBusy ? t("tariffPlanLoading") : this._tariffForecastFailed ? t("tariffPlanFailed")
      : report?.status === "partial" ? t("tariffPlanPartial") : report?.status === "unavailable"
        ? t(({ no_active_profile: "tariffPlanNoProfile", publication_missing: "tariffPlanNoPublication",
          publication_in_future: "tariffPlanFuture", no_manual_rates: "tariffPlanNone" })[report.reason] ?? "tariffPlanFailed") : "";
    this._element("tariff-plan-load").disabled = !!this._tariffForecastBusy || !this._tariffDashboard?.settings.active_profile_id;
    this._text("tariff-plan-status", text);
    this._element("tariff-plan-status").hidden = !text;
    const list = this._element("tariff-plan-list");
    const start = this._tariffForecastPage * TARIFF_FORECAST_PAGE_SIZE;
    const total = report?.windows.length ?? 0;
    this._element("tariff-plan-pages").hidden = total <= TARIFF_FORECAST_PAGE_SIZE;
    this._element("tariff-plan-previous").disabled = start === 0;
    this._element("tariff-plan-next").disabled = start + TARIFF_FORECAST_PAGE_SIZE >= total;
    list.hidden = total === 0;
    list.replaceChildren();
    const formattedRate = (rate, reason) => {
      if (this._numeric(rate) === null) return t(reason === "entity_validity_unverified" ? "tariffPlanEntity" : "tariffPlanUnset");
      return this._tariffNumber(rate) + " " + report.currency + "/kWh";
    };
    for (const window of report?.windows.slice(start, start + TARIFF_FORECAST_PAGE_SIZE) ?? []) {
      const row = document.createElement("li");
      const heading = document.createElement("p");
      const open = document.createElement("time");
      const close = document.createElement("time");
      const zone = this._tariffDashboard.quote?.calendar?.time_zone;
      this._writeTime(open, window.start, zone);
      this._writeTime(close, window.end, zone);
      heading.append(open, " – ", close);
      if (zone) heading.append(" · " + zone);
      const prices = document.createElement("p");
      prices.textContent = t("tariffImport") + " " + formattedRate(window.import_rate, window.import_reason)
        + " · " + t("tariffExport") + " " + formattedRate(window.export_rate, window.export_reason);
      row.append(heading, prices);
      list.append(row);
    }
  }

  _tariffField(name) { return this._element("tariff-form").elements.namedItem(name); }

  _editedTariff() { return this._tariffDraft?.profiles.find(({ id }) => id === this._tariffEditingId); }

  _editedTariffWindow() {
    return this._editedTariff()?.calendar?.rules.find(({ id }) => id === this._tariffWindowEditingId);
  }

  _tariffWeekday(day, width) {
    return new Intl.DateTimeFormat(this._language, { weekday: width, timeZone: "UTC" })
      .format(new Date(Date.UTC(2024, 0, 1 + day)));
  }

  _createTariffId(prefix) {
    const bytes = crypto.getRandomValues(new Uint8Array(8));
    return `${prefix}-${Array.from(bytes, (part) => part.toString(16).padStart(2, "0")).join("")}`;
  }

  _resetTariffDraft() {
    const { settings, configuration_revision: revision } = this._tariffDashboard;
    this._tariffDraft = structuredClone(settings);
    this._tariffDraftRevision = revision;
    this._tariffDirty = false;
    this._tariffConflict = false;
    if (!this._editedTariff()) this._tariffEditingId = settings.active_profile_id ?? settings.profiles[0]?.id;
    this._tariffNotice("");
    this._setTariffPreview(null);
    this._renderTariffEditor();
  }

  _addTariff() {
    if (this._tariffBusy || !this._tariffDraft || this._tariffDraft.profiles.length >= MAX_TARIFF_PROFILES) return;
    const id = this._createTariffId("profile");
    const rate = () => ({ mode: "unconfigured", value: null, entity_id: null });
    const homeCurrency = this._hass?.config?.currency;
    this._tariffDraft.profiles.push({
      id, name: "", currency: /^[A-Z]{3}$/.test(homeCurrency) ? homeCurrency : "",
      max_age_seconds: 3600, import_price: rate(), export_price: rate(),
    });
    if (this._tariffDraft.profiles.length === 1) this._tariffDraft.active_profile_id = id;
    this._tariffEditingId = id;
    this._changeTariffDraft();
    this._renderTariffEditor();
    this._tariffField("name").focus();
  }

  _removeTariff() {
    if (this._tariffBusy || !this._editedTariff()) return;
    const removed = this._tariffEditingId;
    this._tariffDraft.profiles = this._tariffDraft.profiles.filter(({ id }) => id !== removed);
    if (removed === this._tariffDraft.active_profile_id) this._tariffDraft.active_profile_id = null;
    this._tariffEditingId = this._tariffDraft.active_profile_id ?? this._tariffDraft.profiles[0]?.id;
    this._changeTariffDraft();
    this._renderTariffEditor();
    this._element("tariff-add").focus();
  }

  _editTariff(field) {
    if (this._tariffMutationPending() || !this._tariffDraft) return;
    if (field.id === "tariff-edit") {
      this._tariffEditingId = field.value;
      this._tariffWindowEditingId = null;
      this._renderTariffEditor();
      return;
    }
    if (field.id === "tariff-active") {
      this._tariffDraft.active_profile_id = field.value || null;
      this._changeTariffDraft();
      return;
    }
    const profile = this._editedTariff();
    if (!profile) return;
    if (field.id === "tariff-window-select") {
      this._tariffWindowEditingId = field.value;
      this._renderTariffCalendar(profile);
      return;
    }
    if (field.dataset.weekday !== undefined || field.name?.startsWith("rule_") || field.name === "time_zone") {
      this._editTariffCalendar(profile, field);
      return;
    }
    if (!field.name) return;
    if (field.name === "name") {
      profile.name = field.value;
      this._renderTariffSelectors();
    } else if (field.name === "currency") {
      profile.currency = field.value.toUpperCase();
      this._renderTariffSources(profile, profile.currency);
      if (this._editedTariffWindow()) this._renderTariffSources(this._editedTariffWindow(), profile.currency, "rule_");
    } else if (field.name === "max_age_seconds") {
      profile.max_age_seconds = field.valueAsNumber;
    } else {
      const match = /^(import_price|export_price)_(mode|value|entity_id)$/.exec(field.name);
      if (!match) return;
      const [, role, key] = match;
      profile[role][key] = field.value;
      if (key === "mode") this._renderTariffSourceMode(role, field.value);
    }
    this._changeTariffDraft();
  }

  _addTariffWindow() {
    const profile = this._editedTariff();
    if (this._tariffBusy || !profile || profile.calendar?.rules.length >= MAX_TARIFF_WINDOWS) return;
    const id = this._createTariffId("window");
    profile.calendar ??= {
      time_zone: this._tariffDashboard.default_time_zone || this._hass?.config?.time_zone || "UTC",
      rules: [],
    };
    profile.calendar.rules.push({
      id, name: "", weekdays: [...WEEKDAYS], start: "00:00", end: "24:00",
      effective_from: null, effective_until: null, import_price: null, export_price: null,
    });
    this._tariffWindowEditingId = id;
    this._changeTariffDraft();
    this._renderTariffCalendar(profile);
    this._tariffField("rule_name").focus();
  }

  _removeTariffWindow() {
    const profile = this._editedTariff();
    if (this._tariffBusy || !this._editedTariffWindow()) return;
    const remaining = profile.calendar.rules.filter(({ id }) => id !== this._tariffWindowEditingId);
    profile.calendar = remaining.length ? { ...profile.calendar, rules: remaining } : null;
    this._tariffWindowEditingId = remaining[0]?.id ?? null;
    this._changeTariffDraft();
    this._renderTariffCalendar(profile);
    this._element("tariff-window-add").focus();
  }

  _editTariffCalendar(profile, field) {
    const rule = this._editedTariffWindow();
    if (!rule) return;
    if (field.name === "time_zone") {
      profile.calendar.time_zone = field.value;
    } else if (field.dataset.weekday !== undefined) {
      const day = Number(field.dataset.weekday);
      rule.weekdays = field.checked
        ? [...new Set([...rule.weekdays, day])].sort()
        : rule.weekdays.filter((current) => current !== day);
    } else {
      const input = field.name.slice("rule_".length);
      const price = /^(import_price|export_price)_(mode|value|entity_id)$/.exec(input);
      if (price) {
        const [, role, key] = price;
        if (key === "mode" && field.value === "base") rule[role] = null;
        else rule[role] = { mode: "unconfigured", value: null, entity_id: null, ...rule[role], [key]: field.value };
        if (key === "mode") this._renderTariffSourceMode(role, field.value, "rule_");
      } else {
        rule[input] = field.value;
        if (input === "name") this._renderTariffWindowChoices(profile);
      }
    }
    this._changeTariffDraft();
  }

  _changeTariffDraft() {
    this._tariffDirty = true;
    if (!this._tariffConflict) this._tariffNotice("");
    this._setTariffPreview(null);
  }

  _syncTariffControls() {
    const count = this._tariffDraft?.profiles.length ?? 0;
    const blocked = this._tariffBusy || !this._tariffDraft;
    this._element("tariff-fields").disabled = this._tariffMutationPending() || !this._tariffDraft;
    this._element("tariff-add").disabled = !!blocked || count >= MAX_TARIFF_PROFILES;
    const profile = this._editedTariff();
    this._element("tariff-window-add").disabled = !!blocked || !profile || profile.calendar?.rules.length >= MAX_TARIFF_WINDOWS;
    this._element("tariff-remove").hidden = !this._editedTariff();
    this._element("tariff-reset").hidden = !this._tariffDirty;
    this._element("tariff-review").disabled = !!blocked || !this._tariffDirty || !!this._tariffConflict;
    this._element("tariff-apply").disabled = !!blocked || !this._tariffPreview || !!this._tariffConflict
      || Date.parse(this._tariffPreview.expires_at) <= Date.now();
    this._element("tariff-discard").disabled = !!blocked;
    this._element("view-tariffs").setAttribute("aria-busy", String(!!this._tariffBusy));
  }

  _tariffMutationPending() { return !!this._tariffBusy && this._tariffBusy !== "dashboard"; }

  _renderTariffSelectors() {
    const { profiles, active_profile_id: active } = this._tariffDraft;
    const title = (profile) => profile.name.trim() || this._translation("tariffDraft");
    const options = () => profiles.map((profile) => new Option(title(profile), profile.id));
    const activeSelect = this._element("tariff-active");
    const editor = this._element("tariff-edit");
    activeSelect.replaceChildren(new Option(this._translation("tariffInactive"), ""), ...options());
    editor.replaceChildren(...options());
    activeSelect.value = active ?? "";
    editor.value = this._tariffEditingId ?? "";
    this._element("tariff-selectors").hidden = !profiles.length;
  }

  _renderTariffEditor() {
    this._renderTariffSelectors();
    const profile = this._editedTariff();
    this._element("tariff-editor").hidden = !profile;
    for (const field of this._element("tariff-editor").querySelectorAll("input, select")) field.disabled = !profile;
    if (profile) {
      for (const key of ["name", "currency", "max_age_seconds"]) this._tariffField(key).value = profile[key];
      this._hydrateTariffPrices(profile);
      this._renderTariffSources(profile, profile.currency);
    }
    this._renderTariffCalendar(profile);
    this._syncControls();
  }

  _hydrateTariffPrices(record, prefix = "") {
    for (const role of Object.keys(PRICE_FIELDS)) {
      const mode = record[role]?.mode ?? "base";
      const value = record[role]?.value ?? "";
      const control = `${prefix}${role}`;
      this._tariffField(`${control}_mode`).value = mode;
      this._tariffField(`${control}_value`).value = this._language === "pl" ? value.replace(".", ",") : value;
      this._renderTariffSourceMode(role, mode, prefix);
    }
  }

  _renderTariffWindowChoices(profile) {
    const selector = this._element("tariff-window-select");
    const options = profile.calendar?.rules.map(({ name, id }) =>
      new Option(name.trim() || this._translation("tariffWindow"), id)) ?? [];
    selector.replaceChildren(...options);
    selector.value = this._tariffWindowEditingId ?? "";
  }

  _renderTariffCalendar(profile) {
    if (!this._editedTariffWindow()) this._tariffWindowEditingId = profile?.calendar?.rules[0]?.id ?? null;
    const rule = this._editedTariffWindow();
    const fields = this._element("tariff-calendar-rules");
    fields.hidden = !rule;
    for (const input of fields.querySelectorAll("input, select, button")) input.disabled = !rule;
    if (rule) {
      this._renderTariffWindowChoices(profile);
      this._tariffField("time_zone").value = profile.calendar.time_zone;
      for (const key of ["name", "start", "end", "effective_from", "effective_until"]) {
        this._tariffField(`rule_${key}`).value = rule[key] ?? "";
      }
      for (const input of fields.querySelectorAll("[data-weekday]")) {
        input.checked = rule.weekdays.includes(Number(input.dataset.weekday));
      }
      this._hydrateTariffPrices(rule, "rule_");
      this._renderTariffSources(rule, profile.currency, "rule_");
    }
    this._syncTariffControls();
  }

  _renderTariffSourceMode(role, mode, prefix = "") {
    for (const [key, active] of [["value", mode === "manual"], ["entity_id", mode === "entity"]]) {
      const field = this._tariffField(`${prefix}${role}_${key}`);
      field.closest("label").hidden = !active;
      field.disabled = !active;
    }
  }

  _renderTariffSources(record, currency, prefix = "") {
    const candidates = this._tariffDashboard.sources.filter((source) => source.currency === currency);
    for (const role of Object.keys(PRICE_FIELDS)) {
      const select = this._tariffField(`${prefix}${role}_entity_id`);
      select.replaceChildren(new Option(this._translation("tariffChooseEntity"), ""));
      for (const { entity_id, name, unit } of candidates) select.add(new Option(`${name || entity_id} (${unit})`, entity_id));
      const current = record[role]?.entity_id;
      if (current && !candidates.some(({ entity_id }) => entity_id === current)) select.add(new Option(current, current));
      select.value = current ?? "";
    }
  }

  _previewTariffs(event) {
    event.preventDefault();
    if (this._tariffBusy || !this._tariffDraft || !this._tariffDirty || this._tariffConflict) return;
    const settings = structuredClone(this._tariffDraft);
    for (const profile of settings.profiles) {
      profile.name = profile.name.trim();
      const { name, currency, max_age_seconds: age } = profile;
      if (!name || !/^[A-Z]{3}$/.test(currency) || !Number.isInteger(age) || age < 5 || age > 86400) {
        this._tariffNotice("tariffInvalid", true);
        return;
      }
      if (!this._normalizeTariffPrices(profile)) {
        this._tariffNotice("tariffInvalid", true);
        return;
      }
      if (profile.calendar && !this._normalizeTariffCalendar(profile.calendar)) {
        this._tariffNotice("tariffWindowInvalid", true);
        return;
      }
    }
    this._tariffNotice("");
    this._sendTariff("preview", { settings, configuration_revision: this._tariffDraftRevision });
  }

  _normalizeTariffPrices(record) {
    for (const role of Object.keys(PRICE_FIELDS)) {
      const source = record[role];
      if (source === null) continue;
      source.value = source.mode === "manual" ? source.value?.trim().replace(",", ".") : null;
      source.entity_id = source.mode === "entity" ? source.entity_id : null;
      if ((source.mode === "manual" && !/^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$/.test(source.value))
          || (source.mode === "entity" && !source.entity_id)) return false;
    }
    return true;
  }

  _normalizeTariffCalendar(calendar) {
    const time = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
    calendar.time_zone = calendar.time_zone.trim();
    if (!calendar.time_zone) return false;
    for (const rule of calendar.rules) {
      rule.name = rule.name.trim();
      rule.start = rule.start.trim();
      rule.end = rule.end.trim();
      rule.effective_from ||= null;
      rule.effective_until ||= null;
      if (!rule.name || !rule.weekdays.length || !time.test(rule.start) || (!time.test(rule.end) && rule.end !== "24:00")
          || rule.start >= rule.end || (rule.effective_from && rule.effective_until && rule.effective_from >= rule.effective_until)
          || !this._normalizeTariffPrices(rule)) return false;
    }
    return true;
  }

  _setTariffPreview(preview) {
    this._tariffPreview = preview;
    this._element("tariff-preview").hidden = !preview;
    clearTimeout(this._tariffPreviewTimer);
    if (preview) {
      const diff = this._element("tariff-diff");
      diff.replaceChildren();
      for (const change of preview.changes) {
        const [scope, profileId, key] = change.field.split(".");
        const profile = this._tariffProfile(profileId);
        const label = this._translation(TARIFF_LABELS[key ?? scope] ?? "tariffSettings");
        const row = document.createElement("div");
        const description = document.createElement("dt");
        const values = document.createElement("dd");
        description.textContent = profileId && key ? `${profile?.name || profileId} · ${label}` : label;
        const previous = this._describeTariffChange(change.previous, scope === "active_profile_id");
        const value = this._describeTariffChange(change.value, scope === "active_profile_id");
        values.textContent = `${previous} → ${value}`;
        row.append(description, values);
        diff.append(row);
      }
      if (!preview.changes.length) {
        const empty = document.createElement("dd");
        empty.textContent = this._translation("noChanges");
        diff.append(empty);
      }
      this._writeTime(this._element("tariff-preview-expiry"), preview.expires_at);
      const remaining = Date.parse(preview.expires_at) - Date.now();
      if (Number.isFinite(remaining)) this._tariffPreviewTimer = setTimeout(() => {
        this._setTariffPreview(null);
        this._tariffNotice("stale_preview", true);
      }, Math.min(Math.max(0, remaining) + 25, 2_147_483_647));
    }
    this._renderTariffSummary();
    this._syncControls();
  }

  _tariffProfile(id) {
    return this._tariffDraft?.profiles.find((profile) => profile.id === id)
      ?? this._tariffDashboard?.settings.profiles.find((profile) => profile.id === id);
  }

  _describeTariffChange(value, activeProfile = false) {
    if (activeProfile) return this._tariffProfile(value)?.name || this._translation("tariffInactive");
    if (Array.isArray(value?.rules)) {
      const rules = value.rules.map((rule) => {
        const time = `${rule.weekdays.map((day) => this._tariffWeekday(day, "short")).join(", ")} ${rule.start}–${rule.end}`;
        const dates = rule.effective_from || rule.effective_until
          ? `${rule.effective_from ?? "…"} – ${rule.effective_until ?? "…"}` : "";
        const prices = Object.entries(PRICE_FIELDS).map(([role, label]) => `${this._translation(label)} ${rule[role] === null
          ? this._translation("tariffWindowBaseRate") : this._describeTariffChange(rule[role])}`);
        return [rule.name, time, dates, ...prices].filter(Boolean).join(" · ");
      });
      return [value.time_zone, ...rules].join(" | ");
    }
    if (value?.import_price && value?.export_price) {
      const rates = Object.entries(PRICE_FIELDS).map(([role, label]) =>
        `${this._translation(label)} ${this._describeTariffChange(value[role])}`);
      if (value.calendar) rates.push(this._describeTariffChange(value.calendar));
      return [value.name, value.currency, ...rates].join(" · ");
    }
    if (value?.mode === "manual") return `${this._translation("tariffManual")} ${this._tariffNumber(value.value)}`;
    if (value?.mode === "entity") return value.entity_id || "—";
    if (value?.mode === "unconfigured") return this._translation("tariffUnconfigured");
    return this._settingValue(value);
  }

  _tariffNumber(value) {
    return this._numeric(value) === null ? "—"
      : new Intl.NumberFormat(this._language, { maximumFractionDigits: 20 }).format(value);
  }

  _tariffPriceStatus(rate) {
    if (rate?.status === "ready" && Date.parse(rate.valid_until) <= Date.now()) return "stale";
    return rate?.status;
  }

  _tariffScheduleChanged(quote) {
    return Date.parse(quote?.calendar?.next_change_at) <= Date.now();
  }

  _renderTariffSchedule(id, quote) {
    const calendar = quote?.calendar;
    this._element(id).hidden = !calendar;
    if (!calendar) return;
    const changed = this._tariffScheduleChanged(quote);
    this._text(`${id}-active`, changed ? this._translation("tariffWindowPending")
      : calendar.active_rule_name || this._translation("tariffWindowBase"));
    this._element(`${id}-change`).hidden = changed || !calendar.next_change_at;
    this._writeTime(this._element(`${id}-next`), calendar.next_change_at, calendar.time_zone);
    this._text(`${id}-zone`, calendar.time_zone);
  }

  _renderTariffQuote(id, quote, profile) {
    this._element(id).hidden = !quote;
    if (!quote) return;
    const activeId = quote.calendar?.active_rule_id;
    const rule = profile?.calendar?.rules.find(({ id: ruleId }) => ruleId === activeId);
    for (const role of Object.keys(PRICE_FIELDS)) {
      const rate = quote[role];
      const changed = this._tariffScheduleChanged(quote);
      const status = changed ? "schedule_changed" : this._tariffPriceStatus(rate);
      const field = `${id}-${role}`;
      const value = this._tariffNumber(rate?.value);
      const usable = status === "ready" && value !== "—";
      const figure = this._element(`${field}-value`);
      figure.textContent = usable ? `${value} ${quote.currency}/kWh` : "—";
      figure.title = usable ? `${rate.value} ${quote.currency}/kWh` : "";
      const entity = (rule?.[role] ?? profile?.[role])?.entity_id;
      const source = rate?.mode === "manual" ? this._translation("tariffManual")
        : rate?.mode === "entity" ? entity || this._translation("tariffEntity") : "";
      const origin = rule?.[role] ? this._translation("tariffWindowOrigin") : "";
      this._text(`${field}-source`, changed ? "" : [source, origin].filter(Boolean).join(" · "));
      this._text(`${field}-status`, changed ? this._translation("tariffWindowPending") : status === "ready" ? ""
        : this._translation(`tariff_${status}`, this._translation("tariffUnavailable")));
      this._element(`${field}-time`).hidden = !rate?.observed_at;
      this._writeTime(this._element(`${field}-observed`), rate?.observed_at);
    }
  }

  _renderTariffSummary() {
    clearTimeout(this._tariffQuoteTimer);
    this._renderTariffForecast();
    if (!this._tariffDashboard) return;
    const { configuration_revision: revision, configuration_error: configurationError, settings, quote, estimate, polish_market: polishMarket } = this._tariffDashboard;
    const profile = settings.profiles.find(({ id }) => id === settings.active_profile_id);
    this._element("tariff-context").hidden = !profile;
    this._text("tariff-context", profile ? `${profile.name} · ${this._translation("tariffRevision")} ${revision.slice(0, 8)}` : "");
    const polishBanner = this._element("tariff-polish-banner");
    const bannerParts = [];
    if (polishMarket?.is_polish_holiday_today) bannerParts.push(this._translation("polishHolidayToday"));
    if (polishMarket?.disclaimer) bannerParts.push(String(polishMarket.disclaimer));
    polishBanner.textContent = bannerParts.join(" · ");
    polishBanner.hidden = !bannerParts.length;
    this._element("tariff-wait").hidden = !!quote;
    this._text("tariff-wait", this._translation(configurationError ? "tariffSavedInvalid" : "tariffNoProfile"));
    this._renderTariffSchedule("tariff-schedule", quote);
    this._renderTariffSchedule("tariff-draft-schedule", this._tariffPreview?.quote);
    this._renderTariffQuote("tariff-quote", quote, profile);
    this._renderTariffQuote(
      "tariff-draft-quote", this._tariffPreview?.quote, this._tariffProfile(this._tariffDraft?.active_profile_id),
    );
    const estimateValid = estimate && !this._tariffScheduleChanged(quote) && !(Date.parse(estimate.valid_until) <= Date.now());
    this._element("tariff-estimate").hidden = !estimateValid;
    if (estimateValid) {
      this._text("tariff-estimate-help", this._translation("tariffEstimateHelp")
        .replace("{minutes}", this._tariffNumber(estimate.duration_minutes)));
      const priceLost = (role, quantity) =>
        this._tariffPriceStatus(quote?.[role]) !== "ready" && Number(quantity) > 0;
      const importLost = priceLost("import_price", estimate.import_kwh);
      const exportLost = priceLost("export_price", estimate.export_kwh);
      const formatted = (cost) => {
        const value = this._tariffNumber(cost);
        return value === "—" ? value : `${value} ${estimate.currency}`;
      };
      this._text("estimate-import", formatted(importLost ? null : estimate.import_cost));
      this._text("estimate-export", formatted(exportLost ? null : estimate.export_value));
      this._text("estimate-net", formatted(importLost || exportLost ? null : estimate.net_cost));
    }
    const now = Date.now();
    const expiries = [Date.parse(estimate?.valid_until), ...[quote, this._tariffPreview?.quote].flatMap((set) => [
      Date.parse(set?.calendar?.next_change_at), ...Object.keys(PRICE_FIELDS).map((role) => Date.parse(set?.[role]?.valid_until)),
    ])].filter((date) => date > now);
    if (expiries.length) {
      this._tariffQuoteTimer = setTimeout(() => {
        this._renderTariffSummary();
        if (this._tariffScheduleChanged(quote) && this._view === "tariffs" && !document.hidden) this._sendTariff("dashboard");
      }, Math.min(Math.min(...expiries) - now + 25, 2_147_483_647));
    }
  }

  _renderDashboard(hydrate) {
    this._element("loading").hidden = true;
    this._element("content").hidden = false;
    this._element("statusbar").hidden = false;
    if (hydrate) this._hydrateSettings();
    this._renderStatus();
    this._syncObserver();
    this._renderDiscovery();
    this._renderReadiness("live", this._dashboard.readiness);
    this._renderMonitoring();
    this._renderRecorderHistory();
    this._renderRecommendation();
    this._renderLog();
    if (this._view === "system") this._loadDiscovery();
    if (this._view === "tariffs" && !this._tariffDashboard) this._sendTariff("dashboard");
    if (this._view === "forecasts" && !this._forecastDashboard && !this._forecastMessage) this._sendForecast("dashboard");
    if ((this._view === "diagnostics" || !WORKING_VIEWS.has(this._view)) && !this._development && !this._diagnosticError) {
      this._sendDevelopment();
    }
  }

  _renderStatus() {
    const t = (key, fallback = "") => this._translation(key, fallback);
    const { mode, readiness, stopped, health, worker, integration_version: version } = this._dashboard;
    this._text("mode", t(mode, t("unavailable")));
    this._text("readiness-label", t(readiness?.status, t("readinessUnknown")));
    this._element("readiness-chip").dataset.state = readiness?.status === "ready" ? "ok" : "neutral";
    const unsafe = stopped || Boolean(health?.message);
    this._text("safety-label", t(health?.message, t(stopped ? "stopped" : "advisoryOnly")));
    this._element("safety-chip").dataset.state = unsafe ? "critical" : "neutral";
    this._text("safety-toggle", t(stopped ? "resume" : "stop"));
    const workerStatus = this._dashboard.worker_trial_configured
      ? (this._language === "pl" ? "Worker na żądanie" : "Worker on demand")
      : t(worker?.status);
    this._element("worker-chip").hidden = !workerStatus;
    this._text("worker-label", workerStatus);
    this._text("version", typeof version === "string" ? `${t("version")} ${version}` : "");
    const build = this._element("overview-build");
    const labels = [];
    if (typeof version === "string" && VERSION.test(version)) labels.push(`${t("version")} ${version}`);
    if (/^[a-f0-9]{12}$/.test(ASSET_VERSION)) labels.push(`${t("diagnosticFrontend")} ${ASSET_VERSION}`);
    build.textContent = labels.join(" · ");
    build.hidden = this._view !== "overview" || !build.textContent;
  }

  _renderReadiness(id, report) {
    const t = (key, fallback = "") => this._translation(key, fallback);
    this._text(`${id}-state`, t(report?.status, t("readinessUnknown")));
    this._renderIssues(id, report?.issues);
  }

  _renderIssues(id, issues) {
    const t = (key, fallback = "") => this._translation(key, fallback);
    const list = this._element(`${id}-issues`);
    list.replaceChildren();
    for (const issue of Array.isArray(issues) ? issues.slice(0, 25) : []) {
      if (!issue || typeof issue.code !== "string") continue;
      const row = document.createElement("li");
      const reason = t(issue.code, t("fallbackReason"));
      const signal = t(issue.signal);
      row.textContent = signal ? `${signal} · ${reason}` : reason;
      list.append(row);
    }
    list.hidden = list.childElementCount === 0;
  }

  _renderRecorderHistory() {
    const t = (key, fallback = "") => this._translation(key, fallback);
    if (this._historyCoverage?.configuration_revision !== this._dashboard.configuration_revision) {
      this._historyCoverage = null;
    }
    const report = this._historyCoverage;
    const checked = report?.status === "checked";
    const message = checked ? t("recorderChecked") : report ? t(`recorder_${report.status}`, t("requestError")) : "";
    this._text("recorder-status", message);
    this._element("recorder-status").hidden = !message;
    this._element("recorder-range").hidden = !checked;
    this._writeTime(this._element("recorder-start"), report?.start, "UTC");
    this._writeTime(this._element("recorder-end"), report?.end, "UTC");
    const list = this._element("recorder-signals");
    list.replaceChildren();
    const formatter = new Intl.NumberFormat(this._language);
    if (checked && Number.isInteger(report.expected_buckets) && report.expected_buckets > 0) {
      for (const signal of Array.isArray(report.signals) ? report.signals.slice(0, 4) : []) {
        const label = t(signal.role);
        const count = signal.buckets;
        if (!label || !Number.isInteger(count) || count < 0 || count > report.expected_buckets) continue;
        const row = document.createElement("div");
        const name = document.createElement("dt");
        const value = document.createElement("dd");
        name.textContent = label;
        value.textContent = `${formatter.format(count)} / ${formatter.format(report.expected_buckets)} ${t("recorderHours")}`;
        row.append(name, value);
        list.append(row);
      }
    }
    list.hidden = list.childElementCount === 0;
  }

  _renderRecommendation() {
    clearTimeout(this._expiryTimer);
    const t = (key, fallback = "") => this._translation(key, fallback);
    const { settings, recommendation, health, stopped } = this._dashboard;
    const disposition = this._disposition();
    const expiry = Date.parse(recommendation?.expires_at);
    const remaining = expiry - Date.now();
    const expired = recommendation?.status === "proposed" && remaining <= 0;
    let status = recommendation?.status ?? (settings.enabled ? "unavailable" : "disabled");
    if (disposition) status = disposition;
    else if (expired) status = "expired";
    if (stopped) status = "stopped";
    const statusText = t(status, t("advisory"));
    this._element("status").dataset.state = status;
    this._text("status", statusText);
    this._text("decision", recommendation?.action ? t(recommendation.action, statusText) : t("recommendation"));
    const noDecision = stopped ? "stopHelp" : settings.enabled ? "noDecision" : "start";
    this._text("reason", recommendation ? t(recommendation.reason, t("fallbackReason")) : t(health?.message, t(noDecision)));
    this._text("power", this._format(recommendation?.proposed_kw, "kW"));
    this._element("proposed-power").hidden = this._numeric(recommendation?.proposed_kw) === null || expired || stopped;
    this._element("evaluated").hidden = !recommendation;
    this._element("validity").hidden = !recommendation?.expires_at;
    this._writeTime(this._element("created"), recommendation?.created_at);
    this._writeTime(this._element("valid-until"), recommendation?.expires_at);
    this._element("review").hidden = !(recommendation?.status === "proposed" && recommendation.id && !disposition && !expired && !stopped);
    this._renderExplanation(recommendation?.explanation);
    if (recommendation?.status === "proposed" && !disposition && remaining > 0) {
      this._expiryTimer = setTimeout(() => this._renderRecommendation(), Math.min(remaining + 25, 2_147_483_647));
    }
  }

  _renderExplanation(explanation) {
    const box = this._element("recommendation-explanation");
    if (!box) return;
    box.replaceChildren();
    if (!explanation || typeof explanation !== "object") {
      box.hidden = true;
      return;
    }
    const t = (key) => this._translation(key);
    const title = document.createElement("h3");
    title.textContent = t("explanationTitle");
    box.append(title);
    const summary = this._language === "pl" ? explanation.summary_pl : explanation.summary_en;
    if (typeof summary === "string" && summary) {
      const p = document.createElement("p");
      p.textContent = summary;
      box.append(p);
    }
    const constraints = Array.isArray(explanation.applied_constraints) ? explanation.applied_constraints : [];
    if (constraints.length) {
      const h = document.createElement("strong");
      h.textContent = t("explanationConstraints");
      const ul = document.createElement("ul");
      ul.className = "issue-list";
      for (const c of constraints.slice(0, 12)) {
        const li = document.createElement("li");
        li.textContent = String(c);
        ul.append(li);
      }
      box.append(h, ul);
    }
    const alternatives = Array.isArray(explanation.rejected_alternatives) ? explanation.rejected_alternatives : [];
    if (alternatives.length) {
      const h = document.createElement("strong");
      h.textContent = t("explanationAlternatives");
      const ul = document.createElement("ul");
      ul.className = "issue-list";
      for (const alt of alternatives.slice(0, 8)) {
        const li = document.createElement("li");
        const altReason = this._language === "pl" ? (alt.reason_pl ?? alt.reason) : (alt.reason_en ?? alt.reason);
        li.textContent = typeof alt === "string" ? alt : `${alt.action ?? "—"}: ${altReason ?? "—"}`;
        ul.append(li);
      }
      box.append(h, ul);
    }
    if (typeof explanation.uncertainty_note === "string" && explanation.uncertainty_note) {
      const note = document.createElement("p");
      note.className = "muted";
      note.textContent = `${t("explanationNote")}: ${explanation.uncertainty_note}`;
      box.append(note);
    }
    box.hidden = false;
  }

  _renderMonitoring() {
    clearTimeout(this._monitoringTimer);
    const { monitoring, recommendation, settings } = this._dashboard;
    if (!Object.hasOwn(this._dashboard, "monitoring")) {
      const readings = recommendation?.readings;
      const gridImport = this._numeric(readings?.grid_import_kw);
      const gridExport = this._numeric(readings?.grid_export_kw);
      const split = gridImport !== null || gridExport !== null;
      this._renderMeasurementCards({
        grid: this._numeric(readings?.grid_kw), gridImport, gridExport,
        battery: this._numeric(readings?.battery_kw), soc: this._numeric(readings?.battery_soc_percent),
      }, { split, evaluated: recommendation?.created_at });
      this._renderMonitoringQuality(null, [], []);
      return;
    }

    const report = monitoring?.schema_version === 1 ? monitoring : {};
    const split = (report.grid_source_type ?? settings.grid_source_type) === "split";
    const now = Date.now();
    const deadlines = [];
    const issues = Array.isArray(report.issues) ? report.issues.slice(0, 20) : [];
    const roles = new Map();
    for (const [role, unit] of Object.entries(MONITORING_ROLES)) {
      const reading = report.roles?.[role];
      if (!reading) continue;
      let status = MONITORING_STATUSES.has(reading.status) ? reading.status : "unavailable";
      const end = Date.parse(reading.valid_until);
      if (status === "ready") {
        if (reading.unit !== unit || !Number.isFinite(reading.value) || !Number.isFinite(end)) status = "invalid";
        else if (end <= now) {
          status = "stale";
          issues.push({ code: "stale_measurement", signal: role });
        } else deadlines.push(end);
      }
      roles.set(role, { ...reading, status, value: status === "ready" ? reading.value : null });
    }

    const grid = report.grid;
    const end = Date.parse(grid?.valid_until);
    const gridRoles = split ? ["grid_import", "grid_export"] : ["grid_power"];
    const freshGrid = end > now && [grid?.net_kw, grid?.import_kw, grid?.export_kw].every(Number.isFinite)
      && gridRoles.every((role) => roles.get(role)?.status === "ready");
    if (freshGrid) deadlines.push(end);
    const freshRole = (role) => roles.get(role)?.value ?? null;
    const directionCards = split || this._view === "energy-flow";
    this._renderMeasurementCards({
      grid: freshGrid ? grid.net_kw : null,
      gridImport: split ? freshRole("grid_import") : freshGrid ? grid.import_kw : null,
      gridExport: split ? freshRole("grid_export") : freshGrid ? grid.export_kw : null,
      battery: freshRole("battery_power"), soc: freshRole("soc"),
    }, {
      live: true, split, directionCards,
      observed: {
        grid: freshGrid ? grid.observed_at : null,
        "grid-import": split ? roles.get("grid_import")?.observed_at : grid?.observed_at,
        "grid-export": split ? roles.get("grid_export")?.observed_at : grid?.observed_at,
        battery: roles.get("battery_power")?.observed_at,
        soc: roles.get("soc")?.observed_at,
      },
    });
    const rows = [...roles];
    const hasReadings = rows.some(([, reading]) => reading.status === "ready");
    const complete = freshGrid && report.status === "ready" && rows.every(([, reading]) => reading.status === "ready");
    this._renderMonitoringQuality(complete ? "ready" : hasReadings ? "partial" : "unavailable", rows, issues);
    if (deadlines.length) {
      this._monitoringTimer = setTimeout(() => this._renderMonitoring(), Math.min(Math.min(...deadlines) - now, 2_147_483_647));
    }
  }

  _renderMeasurementCards(readings, { live = false, split = false, directionCards = false, observed = {}, evaluated } = {}) {
    const t = (key) => this._translation(key);
    const { grid, gridImport, gridExport, battery, soc } = readings;
    const hasReadings = [grid, gridImport, gridExport, battery, soc].some((value) => value !== null);
    this._text("inputs-heading", t(live ? "monitoringInputs" : "inputs"));
    this._text("grid-label", t(split ? "gridBalance" : "grid"));
    const direction = grid > 0 ? t("importing") : grid < 0 ? t("exporting") : "";
    this._text("grid-direction", live && grid === null ? t(split ? "monitoringSplitMissing" : "monitoringGridMissing") : direction);
    this._element("grid-origin").hidden = grid === null || !split;
    this._element("grid-import-origin").hidden = !live || split || gridImport === null;
    this._element("grid-export-origin").hidden = !live || split || gridExport === null;
    this._text("battery-direction", battery > 0 ? t("discharging") : battery < 0 ? t("charging") : "");
    const cards = [
      ["grid", grid === null ? null : Math.abs(grid), live || grid !== null],
      ["grid-import", gridImport, live ? directionCards : gridImport !== null],
      ["grid-export", gridExport, live ? directionCards : gridExport !== null],
      ["battery", battery === null ? null : Math.abs(battery), battery !== null],
      ["soc", soc, soc !== null, "%"],
    ];
    for (const [key, value, visible, unit = "kW"] of cards) {
      this._text(key, this._format(value, unit));
      this._element(`${key}-metric`).hidden = !visible;
      const time = this._element(`${key}-observed`);
      this._writeTime(time, value === null ? null : observed[key]);
      time.hidden = !time.hasAttribute("datetime");
    }
    this._element("measurements").hidden = !hasReadings && !live;
    this._element("measured").hidden = !hasReadings;
    this._element("no-measurements").hidden = hasReadings || live;
    this._element("legacy-reading-time").hidden = live;
    this._writeTime(this._element("reading-time"), evaluated);
    const flowContainer = this._element("energy-flow-svg");
    if (flowContainer) {
      const generation = this._flowVersion = (this._flowVersion || 0) + 1;
      flowContainer.hidden = true;
      flowContainer.replaceChildren();
      if (this._view === "energy-flow" && hasReadings) {
        this._loadCharts().then((charts) => {
          if (!charts?.renderEnergyFlowSvg || this._view !== "energy-flow" || !flowContainer.isConnected ||
              generation !== this._flowVersion) return;
          const hasBat = this._dashboard?.settings?.strategy === "battery"
            && Boolean(this._dashboard?.settings?.battery_power_entity_id);
          const pvConfigured = Boolean(this._forecastSettings?.pv_entity_id);
          const svg = charts.renderEnergyFlowSvg({
            pvKw: null,
            pvState: pvConfigured ? "unavailable" : "not_installed",
            // A grid meter and battery alone do not measure total site load.
            loadKw: null,
            gridImportKw: gridImport,
            gridExportKw: gridExport,
            gridState: grid !== null && gridImport !== null && gridExport !== null ? "valid_measurement" : "unavailable",
            batteryKw: hasBat ? battery : null,
            batteryState: hasBat ? (battery !== null ? "valid_measurement" : "unavailable") : "not_installed",
            socPct: hasBat ? soc : null,
            lang: this._language,
          });
          flowContainer.replaceChildren(svg);
          flowContainer.hidden = false;
        });
      }
    }
  }

  _renderMonitoringQuality(status, roles, issues) {
    const t = (key) => this._translation(key);
    this._text("monitoring-state", status ? t("monitoring_" + status) : t("monitoringLegacy"));
    this._element("monitoring-role-list").hidden = !roles.length;
    const table = this._element("monitoring-roles");
    table.replaceChildren();
    for (const [role, reading] of roles) {
      const row = table.insertRow();
      const name = document.createElement("th");
      name.scope = "row";
      name.textContent = t(role);
      row.append(name);
      const cell = row.insertCell();
      cell.dataset.status = reading.status;
      cell.textContent = t("monitor_role_" + reading.status);
      for (const timestamp of [reading.observed_at, reading.valid_until]) {
        const time = document.createElement("time");
        this._writeTime(time, timestamp);
        row.insertCell().append(time);
      }
    }
    this._renderIssues("monitoring", issues);
  }

  _renderLog() {
    const history = this._dashboard.history.slice(0, 100);
    const log = this._element("log");
    log.replaceChildren();
    this._element("empty").hidden = history.length > 0;
    for (const event of history) {
      const row = document.createElement("li");
      const heading = document.createElement("h3");
      const time = document.createElement("time");
      const details = document.createElement("p");
      const status = this._translation(event.details?.status);
      const action = this._translation(event.details?.action);
      const reason = this._translation(event.details?.reason);
      const power = this._numeric(event.details?.proposed_kw);
      heading.textContent = this._translation(event.kind, this._translation("evaluation"));
      details.textContent = [action || status, power === null ? "" : this._format(power, "kW"), reason].filter(Boolean).join(" · ");
      this._writeTime(time, event.at);
      row.append(heading, time);
      if (details.textContent) row.append(details);
      log.append(row);
    }
  }
}

if (!customElements.get(ELEMENT)) customElements.define(ELEMENT, EffiHavexAdvisoryPanel);
