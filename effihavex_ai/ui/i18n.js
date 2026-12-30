// Lightweight zero-build PL/EN localization helper for EffiHavex AI Add-on Ingress UI.
// Uses strictly relative ./assets/locales/*.json paths compatible with HAOS Ingress.

const STORAGE_KEY = "ehx_ui_lang";
const SUPPORTED = new Set(["pl", "en"]);

let _dicts = { pl: {}, en: {} };
let _lang = "pl";

export async function initI18n() {
  const saved = safeReadStorage();
  if (saved && SUPPORTED.has(saved)) {
    _lang = saved;
  }
  const [plRes, enRes] = await Promise.all([
    fetch("./assets/locales/pl.json", { cache: "no-store" }),
    fetch("./assets/locales/en.json", { cache: "no-store" }),
  ]);
  if (plRes.ok) _dicts.pl = await plRes.json();
  if (enRes.ok) _dicts.en = await enRes.json();
  applyDocumentMeta();
  return _lang;
}

function safeReadStorage() {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

function safeWriteStorage(lang) {
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // Ignore restricted storage contexts.
  }
}

function applyDocumentMeta() {
  document.documentElement.lang = _lang;
  const title = _dicts[_lang]?.["app.page_title"];
  if (title) document.title = title;
}

export function getLang() {
  return _lang;
}

export function setLang(lang, { persistLocal = true } = {}) {
  const norm = String(lang || "").trim().toLowerCase();
  if (!SUPPORTED.has(norm)) return _lang;
  _lang = norm;
  if (persistLocal) safeWriteStorage(_lang);
  applyDocumentMeta();
  return _lang;
}

export function t(key, params = {}) {
  const table = _dicts[_lang] || _dicts.pl || {};
  let template = table[key];
  if (template === undefined) {
    template = _dicts.pl?.[key] ?? _dicts.en?.[key] ?? key;
  }
  if (!params || typeof params !== "object") return template;
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (_match, name) => {
    const val = params[name];
    return val === undefined || val === null ? "—" : String(val);
  });
}

export function pluralDuplicates(n, lang = _lang) {
  const count = Math.abs(Number(n) || 0);
  if (lang === "en") {
    return count === 1 ? "1 duplicate" : `${count} duplicates`;
  }
  if (count === 1) return "1 duplikat";
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 >= 2 && mod10 <= 4 && !(mod100 >= 12 && mod100 <= 14)) {
    return `${count} duplikaty`;
  }
  return `${count} duplikatów`;
}

export function formatLocalTime(iso, tz = "Europe/Warsaw", lang = _lang) {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "pl-PL", {
      timeZone: tz || "Europe/Warsaw",
      dateStyle: "short",
      timeStyle: "medium",
    }).format(new Date(iso));
  } catch {
    return String(iso);
  }
}

export function formatNumber(val, digits = 2, suffix = "") {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  return `${Number(val).toFixed(digits)}${suffix}`;
}

export function formatSigned(val, digits = 2, suffix = "") {
  if (val === null || val === undefined || !Number.isFinite(Number(val))) return "—";
  const n = Number(val);
  return `${n > 0 ? "+" : ""}${n.toFixed(digits)}${suffix}`;
}
