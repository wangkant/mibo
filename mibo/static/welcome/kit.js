"use strict";
// What the pages' scripts draw and ask with: elements, buttons, Lucide-style icons, a link opened the way every link
// in the app opens, menus placed and walked by keys, a day's line, the presses and files of the app's own page, and
// what a message can carry. Nothing here reads storage or the page's address until it is called.
window.paKit = (() => {
  const SVG = "http://www.w3.org/2000/svg";
  // Lucide-style strokes.
  const I = {
    up: '<path d="M12 19V5M5 12l7-7 7 7"/>',
    stop: '<rect x="5" y="5" width="14" height="14" rx="2.5"/>',
    mic: '<path d="M12 19v3"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><rect x="9" y="2" width="6" height="13" rx="3"/>',
    reply: '<path d="M9 17l-5-5 5-5"/><path d="M20 18v-2a4 4 0 0 0-4-4H4"/>',
    heart:
      '<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7z"/>',
    open: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    tv: '<rect x="2" y="7" width="20" height="15" rx="2"/><path d="m17 2-5 5-5-5"/>',
    video: '<rect x="2" y="4" width="20" height="16" rx="4"/><path d="m10 9 5 3-5 3z"/>',
    file: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M16 13H8M16 17H8M10 9H8"/>',
    branch: '<path d="M6 3v12"/><circle cx="18" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M18 9a9 9 0 0 1-9 9"/>',
    post: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    globe: '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
    shrink: '<path d="m14 10 7-7"/><path d="M20 10h-6V4"/><path d="m3 21 7-7"/><path d="M4 14h6v6"/>',
    // A file with what was written in it.
    edit: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h4"/><path d="M14 3v5h5"/><path d="M19.3 12.7 14 18l-.6 2.6 2.6-.6 5.3-5.3a1.4 1.4 0 0 0-2-2z"/>',
    tune: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    // It waits for the person.
    bang: '<path d="M12 5v8.5M12 18.5v.01"/>',
    x: '<path d="M18 6 6 18M6 6l12 12"/>',
    skip: '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6M9 9l6 6"/>',
    less: '<circle cx="12" cy="12" r="10"/><path d="M8 12h8"/>',
    raise: '<circle cx="12" cy="12" r="10"/><path d="M8 12h8M12 8v8"/>',
    seen: '<path d="M20 6 9 17l-5-5"/>',
    alert: '<circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/>',
    talk: '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22z"/>',
    folder: '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m7 10 5 5 5-5M12 15V3"/>',
    undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    save: '<path d="M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M17 21v-7H7v7M7 3v4a1 1 0 0 0 1 1h7"/>',
    copy: '<rect x="8" y="8" width="14" height="14" rx="2"/><path d="M4 16a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2"/>',
    alarm: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2M5 3 2 6M22 6l-3-3M6.38 18.7 4 21M17.64 18.67 20 21"/>',
    calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    help: '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
    // A ghost: the temporary chat.
    ghost: '<path d="M9 10h.01M15 10h.01M12 2a8 8 0 0 0-8 8v12l3-3 2.5 2.5L12 19l2.5 2.5L17 19l3 3V10a8 8 0 0 0-8-8z"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    add: '<path d="M12 6v12M6 12h12" />',
    desk: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 9h18M6.5 6.5h.01M9.5 6.5h.01"/>',
    chevron: '<path d="m9 6 6 6-6 6"/>',
    square: '<rect x="6.5" y="6.5" width="11" height="11" rx="1.5" />',
    minimize: '<rect x="3" y="4" width="18" height="16" rx="2.5" /><path d="M14.5 4v16M7 9.5l2.5 2.5L7 14.5" />',
    search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.34-4.34"/>',
    external: '<path d="M14 4h6v6" /><path d="M10 14 20 4" /><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4" />',
    private: '<path d="M3 3l18 18" /><path d="M10.6 5.1A9.8 9.8 0 0 1 12 5c5 0 8.5 4.5 9.5 7a13 13 0 0 1-2.6 3.8M6.6 6.6C4.4 8 3 10.2 2.5 12c1 2.5 4.5 7 9.5 7 1.9 0 3.6-.6 5-1.5" /><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />',
    cross: '<path d="M7 7l10 10M17 7 7 17" />',
    ask: '<circle cx="12" cy="12" r="8.5" /><path d="M12 7.5v5.5M12 16.2v.3" />',
    down: '<path d="m6 9 6 6 6-6"/>',
    right: '<path d="m9 18 6-6-6-6"/>',
    left: '<path d="m15 18-6-6 6-6"/>',
    // Lucide square-pen, as ChatGPT's new chat.
    newTalk: '<path d="M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.4 2.6a2.1 2.1 0 0 1 3 3L12.4 14.6a2 2 0 0 1-.9.5l-2.9.8a.5.5 0 0 1-.6-.6l.8-2.9a2 2 0 0 1 .5-.9z"/>',
    pencil: '<path d="M21.17 6.81a1 1 0 0 0-3.98-3.98L3.84 16.17a2 2 0 0 0-.5.83l-1.32 4.35a.5.5 0 0 0 .62.62l4.35-1.32a2 2 0 0 0 .83-.5z"/>',
  };
  // What a chat is at, a shape each, so it is told without its colour too.
  const RUNS = {
    running: '<path d="M12 3a9 9 0 1 1-8.5 6"/>',
    queued: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    asking: '<path d="M12 5v8M12 19v.01"/>',
    finished: '<path d="M19 7 10 17l-5-5"/>',
    failed: '<path d="M17 7 7 17M7 7l10 10"/>',
    stopped: '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/>',
  };

  function el(tag, className = "", text = "") {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }
  function button(className, text, run) {
    const node = el("button", className, text);
    node.type = "button";
    node.addEventListener("click", run);
    return node;
  }
  // An empty class leaves the svg without one.
  function svg(paths, className = "i") {
    const node = document.createElementNS(SVG, "svg");
    node.setAttribute("viewBox", "0 0 24 24");
    node.setAttribute("aria-hidden", "true");
    if (className) node.setAttribute("class", className);
    node.innerHTML = paths;
    return node;
  }
  // What `draw` gives, or where it fails what `plain` does: nothing that waits for the person is left out in silence. The
  // failure goes to the app's log.
  function orPlain(draw, plain) {
    try {
      return draw();
    } catch (error) {
      fault(error);
      return plain();
    }
  }
  // A failure in the page's scripts, once in the app's log (panels/appsettings.py).
  const faults = new Set();
  function fault(error) {
    const said = `${error}\n${error?.stack || ""}`;
    if (faults.has(said)) return;
    faults.add(said);
    api("page/fault", { said }).catch(() => {});
  }
  // An icon of bare path data: one string or a list of them.
  function strokes(paths, cls) {
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    if (cls) svg.setAttribute("class", cls);
    for (const d of [].concat(paths)) {
      const path = document.createElementNS(SVG, "path");
      path.setAttribute("d", d);
      svg.append(path);
    }
    return svg;
  }
  // A button holding only an icon, named for screen readers and on hover.
  function iconButton(className, paths, label, run) {
    const node = button(className, "", run);
    node.append(svg(paths));
    node.setAttribute("aria-label", label);
    node.title = label;
    return node;
  }
  // One row for what a reply leaves behind, whatever its kind: `node` holds a mark, a name, a line about it, and
  // `tail` at the right. `tile`: an icon's paths, or a node of its own (a site's mark); `about`: words or a node.
  function outRow(node, { tile, name, about = "" }, ...tail) {
    const mark = typeof tile === "string" ? el("span") : tile;
    if (typeof tile === "string") mark.append(svg(tile));
    mark.className = `out-tile ${mark.className}`.trim();
    const line = el("span", "out-about");
    if (about) line.append(about);
    const words = el("span", "out-words");
    words.append(el("span", "out-name", name), line);
    node.classList.add("out-row");
    node.append(mark, words, ...tail);
    return node;
  }
  // The mark at the end of what opens something.
  const goes = () => svg(I.chevron, "i out-go");
  // A link opened the way every link in the app opens.
  function anchor(url, className = "") {
    const node = el("a", className);
    node.href = url;
    node.target = "_blank";
    node.rel = "noopener noreferrer";
    return node;
  }
  // An agent's avatar (agentlooks.js, agents.css) beside its name; its eyes follow `run`, a name of RUNS, where it is given.
  function mark({ look }, node = el("span", "agent-mark"), run = "") {
    const drawn = [look.kind, look.colour, look.finish, run].join(" ");
    if (node.dataset.look === drawn) return node;
    node.dataset.look = drawn;
    node.setAttribute("aria-hidden", "true");
    node.replaceChildren(window.paAgentLooks.draw(look, run));
    return node;
  }
  // An agent's instructions as they are shown: one that only searches and reads says so in their last line.
  const instructionsOf = (agent) => [agent.task, agent.readsOnly && paI18n.t("agents.readsOnlyRule")].filter(Boolean).join("\n");
  // The badge `node` (agents.css .run-badge) saying what a chat is at: a name of RUNS, "new" for a plain dot, or "".
  function badge(node, run) {
    if (node.dataset.run === run) return;
    node.dataset.run = run;
    node.setAttribute("aria-hidden", "true");
    node.replaceChildren(...(RUNS[run] ? [svg(RUNS[run], "")] : []));
  }
  // A name changed where it stands: Enter or leaving the field keeps it, Escape leaves it as it was. `save(name)` gives
  // the sentence of a refusal, which stays with the field until the name is mended or left; `done()` draws the name again.
  function renaming({ name, placeholder = "", label, max, save, done }) {
    const box = el("div", "rename");
    const field = el("input", "rename-input");
    if (max) field.maxLength = max;
    field.value = name;
    field.placeholder = placeholder;
    field.setAttribute("aria-label", label);
    const error = el("p", "rename-error");
    error.id = "rename-error";
    error.setAttribute("role", "alert");
    box.append(field, error);
    let over = false,
      saving = false;
    function end() {
      over = true;
      box.remove();
      done();
    }
    async function keep(left) {
      if (over || saving) return;
      const wanted = field.value.trim();
      if (!wanted || wanted === name || (left && error.textContent)) return end();
      saving = true;
      const refused = await save(wanted);
      saving = false;
      if (!refused || ![field, document.body].includes(document.activeElement)) return end();
      error.textContent = refused;
      field.setAttribute("aria-invalid", "true");
      field.setAttribute("aria-describedby", error.id);
      field.focus();
    }
    field.addEventListener("keydown", (event) => {
      if (composing(event) || !["Enter", "Escape"].includes(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      if (event.key === "Enter") keep(false);
      else end();
    });
    // The window losing the front is no leaving: the field still has the keys when it comes back.
    field.addEventListener("blur", () => document.activeElement !== field && keep(true));
    return { box, start: () => (field.focus(), field.select()) };
  }
  // Downward from the button of an empty chat, whose greeting stays in view; upward from one at a thread's foot; where
  // the chat leaves too little room there, beside it, sliding down until it fits.
  function placeAbove(menu, button, wrap) {
    const view = (wrap.closest(".chat") || document.body).getBoundingClientRect();
    const at = button.getBoundingClientRect();
    menu.style.maxHeight = menu.style.bottom = menu.style.left = "";
    const tall = menu.scrollHeight;
    const down = Boolean(wrap.closest(".chat-empty")) && at.bottom + tall + 20 <= view.bottom;
    menu.classList.toggle("down", down);
    if (!down && tall > at.top - view.top - 20) {
      const room = view.height - 24;
      const bottom = Math.min(view.bottom - 12, view.top + 12 + Math.min(tall, room));
      menu.style.maxHeight = `${room}px`;
      menu.style.bottom = `${wrap.getBoundingClientRect().bottom - bottom}px`;
      menu.style.left = `${at.width + 8}px`;
    }
    // Whole within a chat that ends too soon at the right.
    const { left, right } = menu.getBoundingClientRect();
    const past = Math.min(right - view.right + 8, left - view.left - 8);
    if (past > 0) menu.style.left = `${left - past - wrap.getBoundingClientRect().left}px`;
  }
  // Under the button, its right edge on the button's; above it where the window ends too soon.
  function placeBelow(box, from) {
    const at = from.getBoundingClientRect();
    const below = at.bottom + 4 + box.offsetHeight < innerHeight - 8;
    box.style.left = `${Math.max(8, at.right - box.offsetWidth)}px`;
    box.style.top = `${below ? at.bottom + 4 : at.top - 4 - box.offsetHeight}px`;
  }
  // What scrolls has the keys too where the engine leaves out a box with nothing in it to press (WebKit): a stop of the
  // Tab key while there is more of it than shows, as Chromium makes one by itself.
  const scrollers = new ResizeObserver((entries) => {
    for (const { target } of entries) {
      if (target.scrollWidth > target.clientWidth || target.scrollHeight > target.clientHeight) target.tabIndex = 0;
      else target.removeAttribute("tabindex");
    }
  });
  const scrolls = (node) => (scrollers.observe(node), node);
  // The arrow keys walk `items()` round, as a menu's do; Home and End go to its ends. `across`: choices side by side,
  // which the left and right keys walk too.
  function rove(box, items, across = false) {
    box.addEventListener("keydown", (event) => {
      const shown = items();
      const at = shown.indexOf(document.activeElement);
      const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1,
        ...(across ? { ArrowRight: at + 1, ArrowLeft: at - 1 } : {}) }[event.key];
      if (to === undefined) return;
      event.preventDefault();
      shown.at(to % shown.length).focus();
    });
  }
  // One choice of a group, as the ARIA radio pattern has it: the arrow keys choose the next or the one before, round.
  function radios(box, items, choose) {
    box.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
      const all = items();
      const at = all.indexOf(document.activeElement);
      if (!step || at < 0) return;
      event.preventDefault();
      choose(all[(at + step + all.length) % all.length]);
    });
  }
  // A list that saves at once: closed, Chromium on Windows and Linux chooses in it on an arrow key or a letter, so such
  // a key opens it instead and Enter chooses. WebKit opens it by itself.
  const CHOOSING = new Set(["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"]);
  function chooseOpen(select) {
    if (!select.showPicker) return select;
    select.addEventListener("keydown", (event) => {
      // Drawn in the page (controls.css), an open list has its own keys, and the Escape that closes it closes nothing else.
      if (event.target !== select) return event.key === "Escape" && event.stopPropagation();
      const typed = event.key.length === 1 && event.key !== " ";
      if (event.ctrlKey || event.altKey || event.metaKey || !(typed || CHOOSING.has(event.key))) return;
      event.preventDefault();
      select.showPicker();
    });
    return select;
  }
  // ---- The menus of the message box (modelbar.js).
  // One row, every name at one edge and what is said of it at the other: `checked` one of a choice, `more` leads on, `back` returns.
  function menuRow(label, run, { hint = "", tail = [], checked = null, more = false, back = false, cls = "" } = {}) {
    const node = button(`side-menu-item mb-item ${cls}`.trim(), "", (event) => {
      event.stopPropagation();
      run();
    });
    node.setAttribute("role", checked === null ? "menuitem" : "menuitemradio");
    if (checked !== null) node.setAttribute("aria-checked", String(checked));
    const text = el("span", "mb-text");
    text.append(el("span", "mb-label", label));
    if (hint) text.append(el("span", "mb-hint", hint));
    if (back) node.append(svg(I.left));
    node.append(text, ...tail);
    if (checked) node.append(svg(I.seen));
    if (more) node.append(svg(I.right));
    node.classList.toggle("on", Boolean(checked));
    node.classList.toggle("more", more);
    return node;
  }
  // A quiet button and the menu it opens over the box: `rows()` gives what the menu holds, `up()` leads Escape one view
  // back instead of closing it, `opened()` is called as it opens, and only when `ready()`.
  function menuButton({ cls = "", rows, up = () => false, ready = () => true, opened = () => {} }) {
    const wrap = el("div", `mb-wrap ${cls}`.trim());
    const name = el("span", "mb-name");
    const opener = button("mb-pill", "", (event) => (open ? close() : show(event.detail === 0)));
    opener.setAttribute("aria-haspopup", "menu");
    opener.setAttribute("aria-expanded", "false");
    opener.append(name, svg(I.down));
    const menu = el("div", "side-menu mb-menu");
    menu.setAttribute("role", "menu");
    menu.hidden = true;
    wrap.append(opener, menu);
    let open = false;
    const items = () => [...menu.querySelectorAll(".mb-item, .mb-search-input")];
    const labelOf = (node) => node.querySelector(".mb-label")?.textContent;
    function place() {
      placeAbove(menu, opener, wrap);
    }
    function draw() {
      if (!open) return;
      const held = menu.contains(document.activeElement) && document.activeElement;
      menu.replaceChildren(...rows());
      place();
      // What comes after it opened leaves the keys with the row that had them.
      if (held) (items().find((node) => labelOf(node) === labelOf(held)) || items()[0]).focus();
    }
    function show(fromKeys = false) {
      if (open || !ready()) return;
      open = true;
      opened();
      opener.setAttribute("aria-expanded", "true");
      wrap.classList.add("open");
      menu.hidden = false;
      draw();
      if (fromKeys) (items().find((node) => node.getAttribute("aria-checked") === "true") || items()[0]).focus();
      document.addEventListener("pointerdown", outside, true);
      document.addEventListener("keydown", escape, true);
      addEventListener("resize", resized);
    }
    function close(focusBack = false) {
      if (!open) return;
      open = false;
      menu.hidden = true;
      wrap.classList.remove("open");
      opener.setAttribute("aria-expanded", "false");
      document.removeEventListener("pointerdown", outside, true);
      document.removeEventListener("keydown", escape, true);
      removeEventListener("resize", resized);
      if (focusBack) opener.focus();
    }
    const resized = () => close();
    const outside = (event) => !wrap.contains(event.target) && close();
    function escape(event) {
      if (event.key !== "Escape" || composing(event)) return;
      event.preventDefault();
      event.stopPropagation();
      if (!up()) close(true);
    }
    opener.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
      event.preventDefault();
      if (open) items()[0].focus();
      else show(true);
    });
    menu.addEventListener("keydown", (event) => {
      if (composing(event)) return;
      if (event.key === "Tab") return close();
      const list = items();
      const at = list.indexOf(document.activeElement);
      const typing = document.activeElement.classList.contains("mb-search-input");
      const step = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 }[event.key];
      // In the search box the other keys are its own.
      if (typing && event.key !== "ArrowDown") return;
      let next = step === undefined ? null : list.at(step % list.length);
      if (!next && event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.metaKey && !event.altKey) {
        const letter = event.key.toLocaleLowerCase();
        next = [...list.slice(at + 1), ...list.slice(0, at)].find((node) => labelOf(node)?.toLocaleLowerCase().startsWith(letter));
      }
      if (!next) return;
      event.preventDefault();
      // The page sends a letter typed outside a field to the message box (app.js).
      event.stopPropagation();
      next.focus();
    });
    return { wrap, opener, name, menu, items, isOpen: () => open, draw, place, close };
  }
  function debounce(fn, ms) {
    let timer = 0;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), ms);
    };
  }
  const hostOf = (url) => {
    try {
      // By its origin: what a site made itself (blob:) is that site's.
      return new URL(new URL(url).origin).hostname.replace(/^www\./, "");
    } catch {
      return "";
    }
  };
  // The space Chinese and Japanese put between a Han character and a Latin word goes where the value put in begins or
  // ends with a Han character itself ("前往 {name}" with 智谱 GLM).
  const HAN = /^\p{sc=Han}$/u;
  const fill = (text, values) =>
    text.replace(/(?:(?<=\p{sc=Han})( ))?\{(\w+)\}(?:( )(?=\p{sc=Han}))?/gu, (_, before = "", key, after = "") => {
      const value = [...String(values[key] ?? "")];
      return (HAN.test(value[0]) ? "" : before) + value.join("") + (HAN.test(value.at(-1)) ? "" : after);
    });
  const motion = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
  // Buttons that go once pressed hand the keys to the message box of the chat `node` is in.
  const toBox = (node) => node.closest(".chat").querySelector(".chat-input").focus({ preventScroll: true });
  // A key an input method took: WebKit sends the key that ends a composition after compositionend, with isComposing
  // false and keyCode 229 (MDN, Element: keydown event).
  const composing = (event) => event.isComposing || event.keyCode === 229;
  const token = () => sessionStorage.getItem("mibo-setup-token") || "";
  const frame = () => sessionStorage.getItem("mibo-frame") || "";
  // The page's own key as a press carries it: the window's, or the small chat's (window/petchat.py), which draws no
  // window bar.
  const pressKey = () => frame() || sessionStorage.getItem("mibo-press") || "";
  // A site's player in a frame of its own. No press in it takes the window off the app (no allow-top-navigation), which
  // the window itself refuses on Windows alone (window/winforms.py); what it opens is opened as any link is.
  const playerFrame = () => {
    const frame = el("iframe");
    frame.sandbox = "allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-presentation";
    // The page itself sends no referrer; without one YouTube refuses to play (its error 153).
    frame.referrerPolicy = "strict-origin-when-cross-origin";
    return frame;
  };
  // A press from the app's own page: its token and its key.
  const pressHeaders = () => ({ "Content-Type": "application/json", "X-Mibo-Setup-Token": token(), "X-Mibo-Window": pressKey() });

  // `own`: an ask of the app's own page carries its key. A Blob body (a picture) goes as it is;
  // `keepalive` still sends while the page closes; `signal` ends the wait.
  async function api(path, body, { own = false, keepalive = false, signal } = {}) {
    const raw = body instanceof Blob;
    const response = await fetch(`/api/${path}`, {
      keepalive,
      signal,
      method: body === undefined ? "GET" : "POST",
      headers: {
        "Content-Type": raw ? "application/octet-stream" : "application/json",
        "X-Mibo-Setup-Token": token(),
        ...(own && pressKey() ? { "X-Mibo-Window": pressKey() } : {}),
      },
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
      credentials: "same-origin",
    });
    const value = await response.json().catch(() => ({}));
    if (!response.ok || value.error) throw Object.assign(new Error(value.error || value.detail || "generic"), { slots: value.slots });
    return value;
  }
  // A file behind the API, which an <img> or a plain fetch cannot ask for without the token: `as` names the
  // Response reader ("blob", "arrayBuffer", "text").
  async function file(path, as) {
    const response = await fetch(path, { headers: { "X-Mibo-Setup-Token": token() }, credentials: "same-origin" });
    if (!response.ok) throw new Error("file_gone");
    return response[as]();
  }

  // "Today · Fri, Nov 20": the date by the locale's CLDR pattern; `w` holds the section's today and yesterday.
  function dayLabel(time, w) {
    const date = new Date(time);
    const start = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
    const back = Math.round((start(new Date()) - start(date)) / 86400000);
    const year = date.getFullYear() !== new Date().getFullYear();
    const day = date.toLocaleDateString(paI18n.locale, { weekday: "short", month: "short", day: "numeric", ...(year ? { year: "numeric" } : {}) });
    const near = back === 0 ? w.today : back === 1 ? w.yesterday : "";
    return near ? `${near} · ${day}` : day;
  }

  // What a message can carry (app/welcome.py checks it again): at most `most` things. A picture of at most `picked`
  // bytes, sent as picked when it is within `side` pixels and `picture` bytes, else drawn smaller as WebP until it
  // is; a text file of at most `file` bytes and a document of at most `document`, by its extension. A video goes as one picture a second (the rate Gemini
  // samples video at), at most `frames` (the pictures claude.ai takes in one message), each at most `frameSide` on
  // its long edge (the frame Gemini reads). Its words: at most `text` characters.
  const LIMITS = { text: 8000, most: 4, picked: 20 * 1024 * 1024, picture: 1000000, side: 1600, file: 512 * 1024,
    document: 20 * 1024 * 1024, frames: 20, frameSide: 768 };
  const PICTURES = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);
  const DOCUMENT_KINDS = new Set(["docx", "xlsx", "pptx", "pdf"]);
  const TEXT_KINDS = new Set(
    ("txt text md markdown rst csv tsv json jsonl yaml yml toml ini cfg conf log xml html htm " +
      "css scss js mjs cjs ts tsx jsx vue py ipynb java kt kts scala go rs c h cc cpp hpp cs m mm " +
      "swift rb php pl lua r sql sh bash zsh ps1 bat cmd tex bib srt vtt diff patch").split(" "),
  );
  // The characters of a text as the service counts them: code points, not UTF-16 units.
  const charsOf = (text) => [...text].length;
  const extOf = (name) => (/\.([^.]+)$/.exec(name)?.[1] || "").toLowerCase();
  // 1.2 MB, in the page's language.
  const UNITS = ["byte", "kilobyte", "megabyte", "gigabyte"];
  function sizeOf(bytes) {
    let n = bytes,
      unit = 0;
    while (n >= 1024 && unit < UNITS.length - 1) {
      n /= 1024;
      unit += 1;
    }
    return new Intl.NumberFormat(paI18n.locale, { style: "unit", unit: UNITS[unit], unitDisplay: unit ? "short" : "long",
      maximumFractionDigits: unit ? 1 : 0 }).format(n);
  }
  const base64Of = (blob) =>
    new Promise((done, fail) => {
      const reader = new FileReader();
      reader.onload = () => done(String(reader.result).split(",")[1] || "");
      reader.onerror = () => fail(reader.error);
      reader.readAsDataURL(blob);
    });
  // A picture as it is sent: as picked when small enough, else drawn smaller as WebP.
  async function sendable(file) {
    const bitmap = await createImageBitmap(file);
    try {
      let scale = Math.min(1, LIMITS.side / Math.max(bitmap.width, bitmap.height));
      if (scale === 1 && file.size <= LIMITS.picture) return file;
      for (;;) {
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(bitmap.width * scale));
        canvas.height = Math.max(1, Math.round(bitmap.height * scale));
        canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
        const blob = await new Promise((done) => canvas.toBlob(done, "image/webp", 0.85));
        if (blob.size <= LIMITS.picture) return blob;
        scale *= 0.75;
      }
    } finally {
      bitmap.close();
    }
  }
  const files = { LIMITS, PICTURES, DOCUMENT_KINDS, TEXT_KINDS, charsOf, extOf, sizeOf, base64Of, sendable };

  return {
    I, el, button, svg, orPlain, fault, strokes, iconButton, outRow, goes, anchor, mark, instructionsOf, badge, renaming, placeAbove, placeBelow, scrolls, rove, radios, chooseOpen,
    menuRow, menuButton, debounce,
    playerFrame,
    hostOf, fill, motion, toBox,
    composing, pressHeaders, token, frame, api, file, dayLabel, files,
  };
})();
