"use strict";
// Settings: the sections in the app's sidebar, one shown on the page.
// This file is the shell: the list of sections, the controls the sections share, and
// loading. Each section is a file of its own under setup/ that registers with
// paSetup.part(key, make) before app.js mounts the page; make(kit) returns
// {node, show}, built the first time the section opens, show() each time.
(() => {
  const ORDER = ["character", "model", "language", "privacy", "abilities", "device", "about"];
  // Older names for a place in Settings, as ctx.go and older links say them.
  const ALIASES = {
    figure: "character",
    look: "character",
    where: "language",
    computer: "device",
    more: "about",
    places: "privacy",
    connect: "privacy",
    shell: "privacy",
    programs: "privacy",
    skills: "abilities",
    tools: "abilities",
  };
  const ICONS = {
    check: "M20 6L9 17l-5-5",
    eye: "M2.5 12s3.5-6.5 9.5-6.5 9.5 6.5 9.5 6.5-3.5 6.5-9.5 6.5S2.5 12 2.5 12zM12 9.2a2.8 2.8 0 1 0 0 5.6 2.8 2.8 0 0 0 0-5.6z",
    eyeOff: "M3.5 3.5l17 17M10.6 5.6A10 10 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a17 17 0 0 1-2.9 3.7M6.4 6.9C3.9 8.6 2.5 12 2.5 12s3.5 6.5 9.5 6.5a9.6 9.6 0 0 0 4.3-1M9.9 9.9a2.8 2.8 0 0 0 4.2 4.2",
    out: "M14 4.5h5.5V10M19.5 4.5L11 13M18 14v4.5a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1H10",
    chevron: "M9 6l6 6-6 6",
    cross: "M6.5 6.5l11 11M17.5 6.5l-11 11",
    down: "M6 9l6 6 6-6",
    back: "M15 6l-6 6 6 6",
    search: "M11 3a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM21 21l-4.3-4.3",
    // A model service of one's own: a server somewhere.
    server: "M5 4.5h14a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1zM5 13.5h14a1 1 0 0 1 1 1v4a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-4a1 1 0 0 1 1-1zM7.5 7.5h.01M7.5 16.5h.01",
    // The sidebar's marks, one per section.
    character: "M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
    model: "M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16zM3.3 7l8.7 5 8.7-5M12 22V12",
    language: "M5 8l6 6M4 14l6-6 2-3M2 5h12M7 2h1M22 22l-5-10-5 10M14 18h6",
    privacy: "M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z",
    abilities: "M10 22V7a1 1 0 0 0-1-1H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5a1 1 0 0 0-1-1H2M15 2h6a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1z",
    device: "M10 5H3M12 19H3M14 3v4M16 17v4M21 12h-9M21 19h-5M21 5h-7M8 10v4M8 12H3",
    about: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM12 16v-4M12 8h.01",
  };

  let ctx, t;
  let state = null;
  let catalog = null;
  let root, pane;
  // Each section's maker, as its file registers it; the sections built so far; the one shown.
  const makers = {};
  const built = {};
  let current = "";

  // ------------------------------------------------------------- helpers --

  const { el, fill } = paKit;
  const icon = (name, cls = "setup-icon") => paKit.strokes(ICONS[name], cls);
  // A section's words in the page's language (its namespace in the catalog), its errors over the shared ones.
  function words(ns) {
    const own = paI18n.words(ns);
    return { ...own, errors: { ...t.errors, ...own.errors } };
  }
  // The entries whose text holds what was typed, best first, each with its fit: the summed smoothed IDF,
  // ln((N+1)/(df+1)), of the query's words (paI18n.terms) it holds. Every word must be held, as Algolia does by
  // default; when no entry holds them all, any word is enough (Algolia's removeWordsIfNoResults "allOptional", the OR
  // of an Elasticsearch match query) and a fit of 0 is left out. Nothing typed: every entry, in its order.
  function match(entries, textOf, query) {
    const typed = [...new Set(paI18n.terms(query))];
    if (!typed.length) return entries.map((one) => ({ one, fit: 0 }));
    const held = entries.map((one) => {
      const text = String(textOf(one)).toLowerCase();
      return typed.filter((word) => text.includes(word));
    });
    const idf = new Map(typed.map((word) => [word,
      Math.log((entries.length + 1) / (held.filter((words) => words.includes(word)).length + 1))]));
    const every = held.some((words) => words.length === typed.length);
    const rows = [];
    entries.forEach((one, i) => {
      const fit = held[i].reduce((sum, word) => sum + idf.get(word), 0);
      if (every ? held[i].length === typed.length : fit > 0) rows.push({ one, fit });
    });
    return rows.sort((a, b) => b.fit - a.fit);
  }
  // A failure's code, as the app's answer names it; a failed fetch has no code of its own: the app itself is gone.
  const errorCode = (error) => (error instanceof TypeError ? "offline" : error?.message || String(error));
  function say(error, words = t) {
    const code = errorCode(error);
    // A part's own words, else those of every part ("local_only", "disk_full").
    const text = words.errors[code] || t.errors[code] || words.errors.generic;
    return error?.slots ? fill(text, error.slots) : text;
  }
  function button(cls, text, onClick) {
    const node = el("button", `setup-button ${cls}`);
    node.type = "button";
    const label = el("span", "setup-button-label", text);
    node.append(label);
    if (onClick) node.addEventListener("click", onClick);
    return node;
  }
  function relabel(node, text) {
    node.querySelector(".setup-button-label").textContent = text;
  }
  // Busy: the button keeps its size and the focus, shows a spinner and its new words, and takes no press.
  function busy(node, on, text) {
    hold(node, on);
    node.classList.toggle("setup-busy", on);
    if (text !== undefined) relabel(node, text);
  }
  // A control, or a group of them, held while what it changed is saved: it takes no press. Never `disabled`, which would
  // take the focus from the person using it.
  function hold(node, on) {
    for (const name of ["aria-busy", "aria-disabled"]) {
      if (on) node.setAttribute(name, "true");
      else node.removeAttribute(name);
    }
  }
  // What was in use went with its press: the focus goes on to `next`, unless the person has it elsewhere.
  function onward(next) {
    if (document.activeElement === document.body) next?.focus({ preventScroll: true });
  }
  for (const type of ["click", "mousedown", "keydown"])
    document.addEventListener(type, (event) => {
      if (event.key === "Tab" || !event.target.closest?.('[aria-busy="true"][aria-disabled="true"]')) return;
      event.preventDefault();
      event.stopPropagation();
    }, true);
  let fieldCount = 0;
  // A label above the control, help under it, and the error under that, tied by aria. The control may be a box
  // around its input (a key with its reveal button): the label and aria go to the input itself.
  function field(label, control, help = "") {
    const id = `setup-field-${++fieldCount}`;
    const wrap = el("div", "setup-field");
    const head = el("div", "setup-label-row");
    const name = el("label", "setup-label", label);
    name.htmlFor = id;
    head.append(name);
    const controls = "input, textarea, select";
    const target = control.matches(controls) ? control : control.querySelector(controls);
    target.id = id;
    const helpLine = el("p", "setup-help", help);
    helpLine.id = `${id}-help`;
    helpLine.hidden = !help;
    const error = el("p", "setup-error");
    error.id = `${id}-error`;
    error.hidden = true;
    error.setAttribute("role", "alert");
    wrap.append(head, control, helpLine, error);
    const described = () =>
      [!helpLine.hidden && helpLine.id, !error.hidden && error.id].filter(Boolean).join(" ");
    target.setAttribute("aria-describedby", described());
    return {
      wrap,
      head,
      label: name,
      control: target,
      help(text) {
        helpLine.replaceChildren();
        if (typeof text === "string") helpLine.textContent = text;
        else if (text) helpLine.append(...text);
        helpLine.hidden = !text || (typeof text === "string" && !text);
        target.setAttribute("aria-describedby", described());
      },
      error(text) {
        error.textContent = text || "";
        error.hidden = !text;
        target.setAttribute("aria-invalid", String(Boolean(text)));
        target.setAttribute("aria-describedby", described());
      },
    };
  }
  function input(cls = "") {
    const node = el("input", `setup-input ${cls}`.trim());
    node.type = "text";
    node.autocomplete = "off";
    node.spellcheck = false;
    return node;
  }
  // A section: its name, and what it is for under it where the name does not say it.
  function section(key, lead) {
    const node = el("section", `setup-section setup-section-${key}`);
    node.dataset.part = key;
    const head = el("header", "setup-section-head");
    const heading = el("h1", "setup-section-title", t.names[key]);
    heading.id = `setup-title-${key}`;
    heading.tabIndex = -1;
    node.setAttribute("aria-labelledby", heading.id);
    head.append(heading);
    if (lead) head.append(el("p", "setup-section-hint", lead));
    node.append(head);
    return node;
  }
  // A part of a page, with an optional label over it and what can be done to it at the end of that line.
  function card(title, action) {
    const node = el("div", "setup-card");
    if (title) {
      const head = el("div", "setup-card-head");
      head.append(el("h2", "setup-card-title", title));
      if (action) head.append(action);
      node.append(head);
    }
    return node;
  }
  // A group: its label, then its rows on one ground. What is said of it under the ground is appended to it.
  function group(title, ...rows) {
    const node = card(title);
    const ground = el("div", "setup-options");
    ground.append(...rows);
    node.append(ground);
    return node;
  }
  // An item of the character's catalogue of Settings (mibo/engine/appmap.py, by the same key): Settings opened at
  // "setup/<section>/<key>" brings it into view.
  function item(key, node) {
    node.dataset.item = key;
    return node;
  }
  // A switch alone, named by `label` or by the <label> of its row.
  function toggle(id, label, changed) {
    const box = el("input", "setup-switch");
    box.type = "checkbox";
    box.id = `setup-switch-${id}`;
    box.setAttribute("role", "switch");
    if (label) box.setAttribute("aria-label", label);
    box.addEventListener("change", () => changed(box));
    return box;
  }
  // One line with a switch: its name, a short line where the name does not say enough, the switch at the end. Its id is
  // its item's key.
  function switchRow(id, name, text, changed) {
    const row = item(id, el("div", "setup-option"));
    const words = el("div", "setup-option-words");
    const label = el("label", "setup-option-name", name);
    label.htmlFor = `setup-switch-${id}`;
    const about = el("p", "setup-option-text", text);
    about.id = `setup-about-${++fieldCount}`;
    about.hidden = !text;
    words.append(label, about);
    const box = toggle(id, "", changed);
    box.setAttribute("aria-describedby", about.id);
    row.append(words, box);
    return { row, words, box, about };
  }
  // One line that leads on when it is pressed: its name, its value (`value`) and a chevron.
  function goRow(name, run) {
    const row = el("button", "setup-option setup-go");
    row.type = "button";
    const value = el("span", "setup-fold-value");
    row.append(el("span", "setup-option-words", name), value, icon("chevron", "setup-icon setup-fold-chevron"));
    row.addEventListener("click", run);
    return { row, value: (text) => (value.textContent = text) };
  }
  // One line with its name and words on the left and any control on the right.
  function optionRow(name, text, control) {
    const row = el("div", "setup-option");
    const words = el("div", "setup-option-words");
    const about = el("p", "setup-option-text", text || "");
    about.hidden = !text;
    words.append(el("p", "setup-option-name", name), about);
    row.append(words);
    if (control) row.append(control);
    return { row, words, about };
  }
  // A list in a row, [value, text, about] each: what a choice means stands under it in the open list, where the page draws
  // that list (setup.css). `changed` saves at once, so the keys open it and only Enter chooses.
  function select(label, options, changed) {
    const node = el("select", "setup-select setup-select-row");
    node.setAttribute("aria-label", label);
    node.append(...options.map(([value, text, about]) => {
      const option = new Option(text, value);
      if (about) option.dataset.about = about;
      return option;
    }));
    if (changed) paKit.chooseOpen(node).addEventListener("change", () => changed(node.value));
    return node;
  }
  // Choices of which one is on, [value, text] each, in `group`: the arrow keys, Home and End only move among them, as a
  // choice takes effect at once; Enter, Space or a press chooses. One of them is the group's Tab stop.
  function among(group, label, options, changed, { cls, role = "radio", draw = (one, text) => (one.textContent = text) }) {
    const on = role === "tab" ? "aria-selected" : "aria-checked";
    group.setAttribute("role", role === "tab" ? "tablist" : "radiogroup");
    group.setAttribute("aria-label", label);
    const all = options.map(([value, text]) => {
      const one = el("button", cls);
      one.type = "button";
      one.setAttribute("role", role);
      one.dataset.value = value;
      draw(one, text, value);
      one.addEventListener("click", () => changed(value));
      return one;
    });
    group.append(...all);
    const stop = (at) => all.forEach((one) => (one.tabIndex = one === at ? 0 : -1));
    const rest = () => stop(all.find((one) => one.getAttribute(on) === "true") || all[0]);
    paKit.rove(group, () => all, true);
    group.addEventListener("focusin", (event) => stop(event.target));
    group.addEventListener("focusout", (event) => group.contains(event.relatedTarget) || rest());
    return {
      group,
      set(value, saving = false) {
        for (const one of all) one.setAttribute(on, String(one.dataset.value === value));
        hold(group, saving);
        if (!group.contains(document.activeElement)) rest();
      },
    };
  }
  // A few choices side by side.
  const choices = (label, options, changed) =>
    among(el("div", "setup-segments"), label, options, changed, { cls: "setup-segment" });
  const tabs = (label, options, changed) =>
    among(el("div", "setup-tabs"), label, options, changed, { cls: "setup-tab", role: "tab" });
  function errorLine() {
    const line = el("p", "setup-error");
    line.setAttribute("role", "alert");
    line.hidden = true;
    return line;
  }
  function failed(line, error, words = t) {
    line.textContent = say(error, words);
    line.hidden = false;
  }
  // A fold for what most people leave alone: a row of the page, its count or present value at the end (`value`), or,
  // `small`, words inside a row.
  function fold(title, small = false) {
    const node = el("details", `setup-fold ${small ? "setup-fold-small" : "setup-fold-row"}`);
    const summary = el("summary", "setup-fold-summary");
    const name = el("span", "setup-fold-name", title);
    const count = el("span", "setup-fold-value");
    summary.append(name, count, icon("chevron", "setup-icon setup-fold-chevron"));
    const body = el("div", "setup-fold-body");
    node.append(summary, body);
    return { node, summary, body, value: (text) => (count.textContent = text || "") };
  }
  // A small icon button; an aria label says what it does.
  function iconButton(cls, mark, label, onClick) {
    const node = el("button", cls);
    node.type = "button";
    node.title = label;
    node.setAttribute("aria-label", label);
    node.append(icon(mark, "setup-icon setup-icon-sm"));
    if (onClick) node.addEventListener("click", onClick);
    return node;
  }
  // A link that opens in the browser; `out` marks it so.
  function link(text, href, out = false) {
    const a = paKit.anchor(href, "setup-link");
    if (out) a.append(el("span", "", text), icon("out", "setup-icon setup-icon-sm"));
    else a.textContent = text;
    return a;
  }
  // ---- Skills and connectors (setup/skills.js, setup/tools.js): each entry is a row of a list and has a page of its own.
  // Its mark (setup/entrymarks.js): `own` the service's, `line` an icon of what it is for.
  function entryMark({ own, line }) {
    const box = el("span", `skm-mark${own ? " skm-mark-own" : ""}`);
    box.append(paKit.svg(own || line, ""));
    return box;
  }
  // Its row, with one thing at the end. A press anywhere else opens its page; to the keys and a screen reader its name is
  // the button, as a row that was one itself would hide what stands at its end.
  function entryRow({ mark, name, hint = "", failed = false, end, open }) {
    const row = el("div", "setup-option skm-entry");
    const words = el("div", "setup-option-words");
    const press = el("button", "skm-open", name);
    press.type = "button";
    const about = el("p", `setup-option-text${failed ? " skm-failed" : ""}`, hint);
    about.title = hint;
    about.hidden = !hint;
    words.append(press, about);
    row.append(entryMark(mark), words, end);
    row.addEventListener("click", (event) => end.contains(event.target) || open());
    return row;
  }
  // What stands at the end of a row that needs the person: how it is, and that its page opens.
  function entryValue(text) {
    const end = el("span", "skm-end", text);
    end.append(icon("chevron", "setup-icon setup-fold-chevron"));
    return end;
  }
  // The top of its page: the way back, its mark and name, who it is from, and what can be done with it.
  function entryTop({ back, leave, mark, name, by = [], acts = [] }) {
    const out = el("button", "skm-back");
    out.type = "button";
    out.append(icon("back"), el("span", "", back));
    out.addEventListener("click", leave);
    const heading = el("h1", "setup-section-title", name);
    heading.tabIndex = -1;
    const from = el("p", "setup-option-text", by.filter(Boolean).join(" · "));
    from.hidden = !from.textContent;
    const names = el("div", "setup-option-words");
    names.append(heading, from);
    const top = el("div", "skm-top");
    top.append(...(mark ? [entryMark(mark)] : []), names, ...acts);
    return [out, top];
  }
  // One fact of an entry: its name, then its values, each a line of text or a node.
  function fact(name, ...values) {
    const row = el("div", "setup-option skm-fact");
    const said = el("div", "skm-fact-said");
    for (const value of values) if (value) said.append(typeof value === "string" ? el("p", "", value) : value);
    row.append(el("span", "setup-option-name", name), said);
    return row;
  }
  // The search at the end of the tabs' line.
  function searchField(label) {
    const box = el("label", "mp-search skm-search");
    const field = input("skm-search-input");
    field.type = "search";
    field.placeholder = label;
    field.setAttribute("aria-label", label);
    box.append(icon("search", "setup-icon setup-icon-sm"), field);
    return { box, field };
  }

  // What the sections are handed: the helpers, and the app's state as the shell last read it.
  const kit = {
    el, icon, fill, words, match, errorCode, say, button, relabel, hold, onward, busy, field, input, section, card, group, item,
    toggle, switchRow, goRow, optionRow, select, among, choices, tabs, errorLine, failed, fold, iconButton, link,
    entryRow, entryValue, entryTop, fact, searchField,
    get ctx() {
      return ctx;
    },
    get lang() {
      return paI18n.lang;
    },
    get state() {
      return state;
    },
    set state(value) {
      state = value;
    },
    get catalog() {
      return catalog;
    },
  };

  // ============================================================== frame ==

  // The list of sections and the way back stand in the app's sidebar; while that is folded, the list is a line over the
  // page and the way back stands in the window's bar.
  let nav, back, folded = false;
  function buildNav() {
    nav = el("nav", "setup-nav");
    nav.setAttribute("aria-label", t.nav);
    for (const key of ORDER) {
      if (!makers[key]) continue;
      const item = el("button", "setup-nav-item");
      item.type = "button";
      item.dataset.part = key;
      item.append(icon(key, "setup-icon setup-nav-icon"), el("span", "", t.names[key]));
      item.addEventListener("click", () => {
        open(key, false);
        ctx.opened();
      });
      nav.append(item);
    }
    back = el("button", "setup-back");
    back.type = "button";
    back.append(paKit.svg(paKit.I.left), el("span", "side-name", paI18n.t("modelbar.back")), el("i", "pa-dot"));
    back.addEventListener("click", () => ctx.leave());
  }
  function place(rail) {
    folded = rail;
    if (!root) return;
    const held = [nav, back].find((one) => one.contains(document.activeElement)) && document.activeElement;
    nav.classList.toggle("setup-nav-line", folded);
    if (folded) root.prepend(nav);
    else ctx.sections.append(back, nav);
    held?.focus();
    line();
  }
  // What there is in the chats meanwhile (`sign`, app.js): one that waits for an answer, new messages, or "".
  function away(sign) {
    if (!back) return;
    back.lastChild.hidden = !sign;
    const said = { asking: "petline.asked", new: "app.unread" }[sign];
    const name = [paI18n.t("modelbar.back"), said && paI18n.t(said)].filter(Boolean).join(" · ");
    back.setAttribute("aria-label", name);
    back.title = sign ? name : "";
  }
  // In the window's bar: the way back while the sidebar is folded, else the section's name once its heading is out of
  // sight.
  let past = false;
  function bar(room) {
    const wanted = folded ? "setup-back" : past ? "setup-bar-name" : "";
    if (room.firstChild?.classList.contains(wanted) && (folded || room.textContent === t.names[current])) return;
    const name = el("span", "setup-bar-name", t.names[current]);
    name.setAttribute("aria-hidden", "true");
    room.replaceChildren(...(folded ? [back] : past ? [name] : []));
  }
  function scrolled() {
    const heading = [...pane.querySelectorAll("h1")].find((one) => one.offsetParent);
    const now = Boolean(heading) && heading.getBoundingClientRect().bottom <= root.parentElement.getBoundingClientRect().top;
    if (now === past) return;
    past = now;
    ctx.bar();
  }
  // The open section in the line, with the one before it in sight where both fit, clear of the fade at the end
  // (setup.css).
  const FADE = 48;
  function line() {
    const on = nav.querySelector(".active");
    if (!folded || !on) return;
    const start = nav.firstElementChild.offsetLeft;
    const before = (on.previousElementSibling || on).offsetLeft - start;
    nav.scrollLeft = Math.max(before, on.offsetLeft + on.offsetWidth - (nav.clientWidth - FADE));
  }
  function mark(key) {
    for (const item of nav.children) {
      const on = item.dataset.part === key;
      item.classList.toggle("active", on);
      if (on) item.setAttribute("aria-current", "page");
      else item.removeAttribute("aria-current");
    }
    line();
  }

  async function mount(node, context) {
    ctx = context;
    t = paI18n.words("setup");
    root = el("div", "setup-page");
    root.lang = paI18n.locale;
    pane = el("div", "setup-pane");
    root.append(pane);
    node.replaceChildren(root);
    node.addEventListener("scroll", scrolled, { passive: true });
    buildNav();
    place(folded);
    await load();
  }
  // Until the page knows its state: the section's name, and a quiet block in the place of what it holds, or what went
  // wrong and the way to try again.
  function wait(...below) {
    const key = resolve(waiting.part);
    const node = section(key);
    node.append(...below);
    pane.replaceChildren(node);
    current = key;
    mark(key);
  }
  async function load() {
    wait(el("div", "setup-loading pa-shimmer"));
    try {
      [state, catalog] = await Promise.all([ctx.api("state"), ctx.api("catalog")]);
    } catch (error) {
      const note = el("div", "setup-note");
      note.setAttribute("role", "alert");
      const again = button("setup-button-sm", paI18n.t("setup_skills.retry"), async () => {
        await load();
        onward(pane.querySelector(".setup-note button") || pane.querySelector("h1"));
      });
      note.append(el("p", "setup-note-words", say(error)), again);
      return wait(note);
    }
    pane.replaceChildren();
    const { part, asked, place } = waiting;
    waiting = { part: "", asked: false, place: "" };
    open(resolve(part), asked, place);
  }

  // The section a name asks for; else the one shown last, else the first.
  function resolve(key) {
    if (makers[key]) return key;
    if (current) return current;
    return (state || ctx.state)?.configured ? ORDER.find((one) => makers[one]) : "model";
  }

  // `asked`: a link named this section, which may do more with it (the model opens its form); `place`: the
  // rest of the link, for the section to read. Asked for before the page finished loading: done once it has.
  let waiting = { part: "", asked: false, place: "" };
  function later(part, asked, place) {
    waiting = { part, asked, place };
    if (!root) return;
    current = resolve(part);
    pane.querySelector("h1").textContent = t.names[current];
    mark(current);
  }
  function open(key, asked, place = "") {
    if (!state) return later(key, asked, place);
    if (!built[key]) {
      built[key] = makers[key](kit);
      pane.append(built[key].node);
    }
    current = key;
    for (const [one, made] of Object.entries(built)) made.node.hidden = one !== key;
    mark(key);
    built[key].show(asked, place);
    root.parentElement.scrollTop = 0;
    past = false;
    ctx.bar();
    const { node } = built[key];
    const spot = place && node.querySelector(`[data-item="${CSS.escape(place)}"]`);
    if (spot) bring(spot, SPOT_TRIES);
    // Opened by a link, the control that was pressed is gone: the focus goes to the section it opened.
    else if (asked && !node.contains(document.activeElement)) node.querySelector("h1").focus({ preventScroll: true });
  }

  // An item named by the link, in view and marked a moment, its folds open and the focus on its first control; a section
  // draws some of its rows once its values are read, so it is looked for again a while.
  const SPOT_TRIES = 20;
  function bring(spot, tries) {
    for (let fold = spot.closest("details"); fold; fold = fold.parentElement.closest("details")) fold.open = true;
    if (!spot.offsetParent) {
      if (tries) setTimeout(() => bring(spot, tries - 1), 100);
      return;
    }
    const first = spot.querySelector(':is(summary, button, input, select, a[href]):not([tabindex="-1"])');
    if (first) first.focus({ preventScroll: true });
    spot.scrollIntoView({ block: "center" });
    spot.classList.add("setup-spot");
    setTimeout(() => spot.classList.remove("setup-spot"), 2400);
  }

  // A place in Settings by name, as app.js passes on a link like "setup/model" or "setup/tools/market/time".
  function show(part) {
    const [name, ...rest] = String(part || "").split("/");
    const key = ALIASES[name] || name;
    // Skills and connectors are tabs of one section: the tab's name goes on with the rest of the link.
    const place = (key === "abilities" && name !== key ? [name, ...rest] : rest).join("/");
    // Before the page has loaded the name waits as it is.
    if (!state) later(key, Boolean(key), place);
    else open(resolve(key), Boolean(makers[key]), place);
  }

  // The character changed a setting meanwhile: the section on screen reads its values again.
  function again() {
    if (state && root.offsetParent) built[current].show(false, "");
  }

  function part(key, make) {
    makers[key] = make;
  }

  // Skills and connectors: one section, a tab each (setup/skills.js, setup/tools.js), each built the first time it
  // opens, its search at the end of the tabs' line.
  part("abilities", () => {
    const node = section("abilities");
    const top = tabs(t.names.abilities, [["skills", t.names.skills], ["tools", t.names.tools]], (key) => tab(key, false, ""));
    const head = el("div", "setup-tabs-line");
    head.append(top.group);
    node.append(head);
    const inner = {};
    let shown = "skills";
    function tab(key, asked, place) {
      shown = key;
      top.set(key);
      if (!inner[key]) {
        inner[key] = makers[key](kit);
        node.append(inner[key].node);
        head.append(inner[key].search);
      }
      for (const [one, made] of Object.entries(inner)) made.node.hidden = made.search.hidden = one !== key;
      inner[key].show(asked, place);
    }
    // `place`: "skills" or "tools", then what that tab reads ("tools/market/<id>").
    function show(asked, place) {
      const [key, ...rest] = place.split("/");
      tab(key === "skills" || key === "tools" ? key : shown, asked, rest.join("/"));
    }
    return { node, show };
  });

  // `kit` also serves the model chooser on the start screen (setup/modelpick.js), outside Settings.
  window.paSetup = { mount, show, again, part, place, away, bar, kit };
})();
