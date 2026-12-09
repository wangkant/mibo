"use strict";
// The interface's words: one catalog per language (mibo/locales/<code>.json, i18next's JSON
// layout: a namespace per script, plural forms as key_one, key_other and so on, key_zero for none),
// the same files the Python side reads. /locale.js hands the page its language and catalog before the
// other scripts run; a missing word falls back to English, then to its key.
window.paI18n = (() => {
  // The ten languages, each in its own words.
  const LANGUAGES = [
    ["zh", "简体中文"],
    ["en", "English"],
    ["zh-TW", "繁體中文"],
    ["ja", "日本語"],
    ["ko", "한국어"],
    ["es", "Español"],
    ["fr", "Français"],
    ["de", "Deutsch"],
    ["pt-BR", "Português (Brasil)"],
    ["ru", "Русский"],
  ];
  // Every open window of the app: one that changed the language says so, and the others start again in it.
  const windows = new BroadcastChannel("mibo-language");
  windows.onmessage = () => location.reload();
  let lang = "en";
  let strings = {};
  let english = {};
  const merged = new Map();

  const find = (tree, key) =>
    key.split(".").reduce((node, part) => (node && typeof node === "object" ? node[part] : undefined), tree);
  const fill = (text, values = {}) =>
    String(text).replace(/\{(\w+)\}/g, (whole, name) => (name in values ? String(values[name]) : whole));

  // A count picks the language's own plural form (Intl.PluralRules); none takes key_zero when there is one.
  function plural(tree, code, key, count) {
    if (typeof count === "number") {
      const forms = [...(count === 0 ? ["zero"] : []), new Intl.PluralRules(code).select(count), "other"];
      for (const form of forms) {
        const found = find(tree, `${key}_${form}`);
        if (typeof found === "string") return found;
      }
    }
    return find(tree, key);
  }

  function t(key, values = {}) {
    const found = plural(strings, lang, key, values.count) ?? plural(english, "en", key, values.count);
    return typeof found === "string" ? fill(found, values) : key;
  }

  const localeOf = () => (lang === "zh" ? "zh-CN" : lang);

  // Items as one phrase, joined the language's way (CLDR list patterns: "A, B, and C", "A, B und C").
  const list = (items, type = "conjunction") => new Intl.ListFormat(localeOf(), { type }).format(items);
  // A count in the language's short form (CLDR compact decimals: 12.3K in English); one decimal [own choice].
  const compact = (n) => new Intl.NumberFormat(localeOf(), { notation: "compact", maximumFractionDigits: 1 }).format(n);
  // A {language: text} map's text for this language: the tag, then its language alone, then English, then any
  // (RFC 4647 §3.4 lookup); an empty text is no text.
  function pick(map) {
    const texts = map && typeof map === "object" ? map : {};
    for (const code of [lang, lang.split("-")[0], "en"]) if (texts[code]) return texts[code];
    return Object.values(texts).find((text) => typeof text === "string" && text) || "";
  }
  // The words of a text, lowercased, as word boundaries cut it (UAX #29; ICU's dictionaries cut the scripts written
  // without spaces, such as Chinese, Japanese and Thai): "sort-mail" is sort and mail.
  const terms = (text) =>
    [...new Intl.Segmenter(localeOf(), { granularity: "word" }).segment(String(text))]
      .filter((part) => part.isWordLike)
      .map((part) => part.segment.toLowerCase());

  function overlay(base, over) {
    if (over === undefined) return base;
    if (!base || typeof base !== "object" || Array.isArray(base) || !over || typeof over !== "object" || Array.isArray(over))
      return over;
    const out = { ...base };
    for (const [key, value] of Object.entries(over)) out[key] = overlay(base[key], value);
    return out;
  }

  // A namespace's words as one object, the language's over English's.
  function words(ns) {
    if (!merged.has(ns)) merged.set(ns, overlay(english[ns] || {}, strings[ns]));
    return merged.get(ns);
  }

  function load(code, catalog, fallback) {
    lang = code;
    strings = catalog;
    english = fallback || english;
    merged.clear();
    document.documentElement.lang = code === "zh" ? "zh-CN" : code;
  }

  // Another language now: its catalog is fetched, and the page draws itself again.
  async function use(code) {
    if (code === lang) return;
    const response = await fetch(`/assets/locales/${encodeURIComponent(code)}.json`, { cache: "no-store" });
    if (!response.ok) throw new Error("language_unknown");
    load(code, await response.json());
  }

  return {
    t,
    fill,
    words,
    list,
    compact,
    pick,
    terms,
    load,
    use,
    languages: LANGUAGES,
    // This window changed the language: the others start again in it.
    told: () => windows.postMessage(lang),
    get lang() {
      return lang;
    },
    // The language as a locale for Intl and toLocale*: Chinese as written in mainland China.
    get locale() {
      return localeOf();
    },
  };
})();
