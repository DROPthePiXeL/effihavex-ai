// Shared PL/EN localization dictionaries for all WP11 panel modules (zero network APIs).

const UTILITY_LABELS = {
  electricity: { pl: "Energia elektryczna", en: "Electricity" },
  solar_pv: { pl: "Fotowoltaika (PV)", en: "Solar PV" },
  thermal: { pl: "Ogrzewanie / ciepło", en: "Heating / thermal" },
  water: { pl: "Woda", en: "Water" },
  gas: { pl: "Gaz", en: "Gas" },
  pellet_fuel: { pl: "Pellet / paliwa stałe", en: "Pellet / solid fuel" },
  air_ventilation: { pl: "Wentylacja i powietrze", en: "Ventilation & air" },
};

const CATEGORY_LABELS = {
  building: { pl: "Budynek", en: "Building" },
  room: { pl: "Pomieszczenie", en: "Room" },
  electricity_meter: { pl: "Licznik energii elektrycznej", en: "Electricity meter" },
  pv_inverter: { pl: "Falownik fotowoltaiczny", en: "PV inverter" },
  battery_storage: { pl: "Magazyn energii", en: "Battery storage" },
  heat_pump_hvac: { pl: "Pompa ciepła / HVAC", en: "Heat pump / HVAC" },
  gas_boiler: { pl: "Kocioł gazowy", en: "Gas boiler" },
  water_meter: { pl: "Wodomierz / CWU", en: "Water meter / DHW" },
  gas_meter: { pl: "Gazomierz", en: "Gas meter" },
  ventilation: { pl: "Wentylacja / rekuperacja", en: "Ventilation / HRV" },
  comfort_room: { pl: "Czujniki komfortu pokoju", en: "Room comfort sensors" },
  lighting_zone: { pl: "Oświetlenie", en: "Lighting zone" },
  ev_charger: { pl: "Ładowarka EV", en: "EV charger" },
  flexible_appliance: { pl: "Odbiornik elastyczny", en: "Flexible appliance" },
  generic_device: { pl: "Urządzenie ogólne", en: "Generic device" },
  inverter: { pl: "Falownik", en: "Inverter" },
  battery: { pl: "Magazyn energii", en: "Battery" },
  energy_meter: { pl: "Licznik energii", en: "Energy meter" },
  heat_pump: { pl: "Pompa ciepła", en: "Heat pump" },
};

const RELATION_LABELS = {
  supplies_electricity: { pl: "zasila elektrycznie", en: "supplies electricity to" },
  consumes_electricity: { pl: "pobiera prąd z", en: "consumes electricity from" },
  supplies_heat: { pl: "dostarcza ciepło do", en: "supplies heat to" },
  transfers_heat: { pl: "przekazuje ciepło do", en: "transfers heat to" },
  supplies_water: { pl: "dostarcza wodę do", en: "supplies water to" },
  measures: { pl: "mierzy", en: "measures" },
  controls: { pl: "steruje", en: "controls" },
  located_in: { pl: "znajduje się w", en: "located in" },
  affects_comfort: { pl: "wpływa na komfort w", en: "affects comfort in" },
  depends_on: { pl: "zależy od", en: "depends on" },
  shares_capacity_limit: { pl: "dzieli limit mocy z", en: "shares capacity limit with" },
  competes_for_energy: { pl: "konkuruje o energię z", en: "competes for energy with" },
  stores_energy_for: { pl: "magazynuje energię dla", en: "stores energy for" },
  exchanges_air_with: { pl: "wymienia powietrze z", en: "exchanges air with" },
};

const EVIDENCE_LABELS = {
  physical_configured: { pl: "Potwierdzone fizycznie", en: "Physically configured" },
  statistically_observed: { pl: "Zaobserwowane statystycznie", en: "Statistically observed" },
  model_estimated: { pl: "Oszacowane modelowo", en: "Model estimated" },
  inferred: { pl: "Wywnioskowane automatycznie", en: "Automatically inferred" },
  hypothesis: { pl: "Hipoteza", en: "Hypothesis" },
};

const DATA_STATE_LABELS = {
  valid_measurement: { pl: "Pomiar poprawny", en: "Valid measurement" },
  valid_measured_zero: { pl: "Zmierzone zero", en: "Measured zero" },
  not_installed: { pl: "Nie zainstalowano", en: "Not installed" },
  not_configured: { pl: "Nie skonfigurowano", en: "Not configured" },
  unknown: { pl: "Nieznane", en: "Unknown" },
  unavailable: { pl: "Niedostępne", en: "Unavailable" },
  stale: { pl: "Nieaktualne", en: "Stale" },
  estimated: { pl: "Szacowane", en: "Estimated" },
  inferred: { pl: "Wywnioskowane", en: "Inferred" },
  forecast: { pl: "Prognoza", en: "Forecast" },
  simulated: { pl: "Symulacja", en: "Simulated" },
  planned: { pl: "Planowane", en: "Planned" },
};

const READINESS_LABELS = {
  ready: { pl: "Gotowy", en: "Ready" },
  partial: { pl: "Częściowy", en: "Partial" },
  missing_data: { pl: "Brak danych", en: "Missing data" },
  unconfigured: { pl: "Do konfiguracji", en: "Unconfigured" },
  not_applicable: { pl: "Nie dotyczy", en: "Not applicable" },
  degraded: { pl: "Tryb ograniczony", en: "Degraded" },
  unavailable: { pl: "Niedostępny", en: "Unavailable" },
  disabled: { pl: "Wyłączony", en: "Disabled" },
  setup_required: { pl: "Wymaga konfiguracji", en: "Setup required" },
  configured: { pl: "Skonfigurowany", en: "Configured" },
  learning: { pl: "Uczenie", en: "Learning" },
  operational: { pl: "Operacyjny", en: "Operational" },
  experimental: { pl: "Eksperymentalny", en: "Experimental" },
  available_unconfigured: { pl: "Dostępny (nieskonfigurowany)", en: "Available (unconfigured)" },
};

const CAPABILITY_LABELS = {
  basic_monitoring: { pl: "Podstawowy monitoring", en: "Basic monitoring" },
  electricity_monitoring: { pl: "Monitoring energii elektrycznej", en: "Electricity monitoring" },
  pv_forecasting: { pl: "Prognoza PV", en: "PV forecasting" },
  battery_optimization: { pl: "Optymalizacja baterii", en: "Battery optimization" },
  thermal_analysis: { pl: "Analiza cieplna", en: "Thermal analysis" },
  comfort_analysis: { pl: "Komfort pomieszczeń", en: "Room comfort" },
  air_quality_ventilation: { pl: "Jakość powietrza i wentylacja", en: "Air quality & ventilation" },
  water_dhw_monitoring: { pl: "Woda i CWU", en: "Water & DHW" },
  gas_fuel_monitoring: { pl: "Gaz i paliwa", en: "Gas & fuels" },
  electricity_cost: { pl: "Koszty energii elektrycznej", en: "Electricity costs" },
  lighting_occupancy: { pl: "Oświetlenie i obecność", en: "Lighting & occupancy" },
  ev_charging: { pl: "Ładowanie EV", en: "EV charging" },
  joint_optimization: { pl: "Wspólna optymalizacja", en: "Joint optimization" },
};

const WORKER_STATUS_LABELS = {
  connected: { pl: "Połączony", en: "Connected" },
  not_configured: { pl: "Nie skonfigurowano", en: "Not configured" },
  degraded: { pl: "Przerwa / obwód otwarty", en: "Degraded / circuit open" },
  circuit_open: { pl: "Obwód otwarty", en: "Circuit open" },
  offline: { pl: "Offline", en: "Offline" },
  unknown: { pl: "Nie sprawdzono", en: "Not probed yet" },
};

const PROFILE_LABELS = {
  ultra_low: { pl: "Ultra niski", en: "Ultra Low" },
  low: { pl: "Niski", en: "Low" },
  balanced: { pl: "Zrównoważony", en: "Balanced" },
  performance: { pl: "Wydajnościowy", en: "Performance" },
  extended: { pl: "Rozszerzony", en: "Extended" },
  adaptive: { pl: "Adaptacyjny", en: "Adaptive" },
};

const MISSING_ITEM_LABELS = {
  confirmed_devices: { pl: "Potwierdź wykryte urządzenia", en: "Confirm detected devices" },
  live_measurements: { pl: "Brak aktywnych pomiarów", en: "No live measurements" },
  electricity_meter: { pl: "Dodaj licznik energii", en: "Add electricity meter" },
  live_meter_readings: { pl: "Brak bieżących odczytów licznika", en: "Missing live meter readings" },
  pv_production_history: { pl: "Brak historii produkcji PV", en: "Missing PV production history" },
  tariff_profile: { pl: "Skonfiguruj taryfę", en: "Configure a tariff profile" },
  outdoor_temperature: { pl: "Wskaż czujnik temperatury zewnętrznej", en: "Select outdoor temperature source" },
  heating_device: { pl: "Dodaj źródło ciepła", en: "Add a heating source" },
  room_comfort_sensors: { pl: "Dodaj czujniki temperatury/wilgotności", en: "Add room comfort sensors" },
  water_meter: { pl: "Dodaj wodomierz", en: "Add a water meter" },
  gas_meter: { pl: "Dodaj gazomierz", en: "Add a gas meter" },
  optional_worker_disconnected: { pl: "Opcjonalny worker nie jest połączony", en: "Optional worker is disconnected" },
};

const BUILDING_TYPE_LABELS = {
  detached_house: { pl: "Dom jednorodzinny", en: "Detached house" },
  semi_detached: { pl: "Bliźniak", en: "Semi-detached" },
  terraced: { pl: "Szeregowiec", en: "Terraced house" },
  apartment: { pl: "Mieszkanie", en: "Apartment" },
  small_commercial: { pl: "Mały obiekt / biuro", en: "Small commercial" },
  unknown: { pl: "Nieokreślony", en: "Unknown" },
};

function lookup(map, key, lang) {
  const entry = map[String(key || "")];
  if (!entry) return String(key || "—");
  return lang === "pl" ? entry.pl : entry.en;
}

export const labelUtility = (key, lang) => lookup(UTILITY_LABELS, key, lang);
export const labelCategory = (key, lang) => lookup(CATEGORY_LABELS, key, lang);
export const labelRelation = (key, lang) => lookup(RELATION_LABELS, key, lang);
export const labelEvidence = (key, lang) => lookup(EVIDENCE_LABELS, key, lang);
export const labelDataState = (key, lang) => lookup(DATA_STATE_LABELS, key, lang);
export const labelReadiness = (key, lang) => lookup(READINESS_LABELS, key, lang);
export const labelCapability = (key, lang) => lookup(CAPABILITY_LABELS, key, lang);
export const labelWorkerStatus = (key, lang) => lookup(WORKER_STATUS_LABELS, key, lang);
export const labelProfile = (key, lang) => lookup(PROFILE_LABELS, key, lang);
export const labelMissingItem = (key, lang) => lookup(MISSING_ITEM_LABELS, key, lang);
export const labelBuildingType = (key, lang) => lookup(BUILDING_TYPE_LABELS, key, lang);

export function formatMaybeValue(val, unit = "", lang = "en", state = null) {
  if (state === "not_installed") return lang === "pl" ? "Nie zainstalowano" : "Not installed";
  if (state === "not_configured") return lang === "pl" ? "Nie skonfigurowano" : "Not configured";
  if (state === "unavailable") return lang === "pl" ? "Niedostępne" : "Unavailable";
  if (val === null || val === undefined || val === "" || (typeof val === "number" && !Number.isFinite(val))) {
    return "—";
  }
  const text = typeof val === "number"
    ? new Intl.NumberFormat(lang, { maximumFractionDigits: 2 }).format(val)
    : String(val);
  return unit ? `${text} ${unit}` : text;
}

export const I18N_MAPS = Object.freeze({
  UTILITY_LABELS,
  CATEGORY_LABELS,
  RELATION_LABELS,
  EVIDENCE_LABELS,
  DATA_STATE_LABELS,
  READINESS_LABELS,
  CAPABILITY_LABELS,
  WORKER_STATUS_LABELS,
  PROFILE_LABELS,
  MISSING_ITEM_LABELS,
  BUILDING_TYPE_LABELS,
});
