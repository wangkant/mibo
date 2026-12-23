"use strict";
// Settings › Model. On the page's surface what is in use: the model, its service, how it stands, and the one next step
// (change the model from the service's own list, or what mends a failure); the others are links under it. While a
// service is chosen the chooser (setup/modelpick.js) has the surface, and what is in use is a line over it. Then the
// measured abilities and the usage (modelbar.js), and a fold for the backup model and the models for other uses.
(() => {
  const POLL_MS = 2500;
  // How long "working" stays beside the state after a test.
  const TESTED_MS = 6000;
  // The backup model and the models for other uses, as /api/tuning names them.
  const MORE = [
    ["LLM_FALLBACK_MODEL", "fallback"],
    ["LLM_FALLBACK_BASE_URL", "fallbackBase"],
    ["LLM_FALLBACK_API_KEY", "fallbackKey"],
    ["LLM_JUDGE_MODEL", "judge"],
    ["LLM_DM_MODEL", "dm"],
    ["CONTEXT_WINDOW", "contextWindow"],
  ];
  // The help under the context window, by where the window in use when it is blank comes from (context.window).
  const WINDOW_HELP = { host: "contextWindowHost", catalogue: "contextWindowCatalog", error: "contextWindowLearned",
                        assumed: "contextWindowAssumed" };
  // A failed save or test, as a state of the top card.
  const STATE_OF = {
    key_rejected: "key", model_no_balance: "no_balance", model_not_found: "not_found", model_limited: "limited",
  };

  window.paSetup.part("model", (kit) => {
    const { ctx, el, icon, fill, button, busy, field, input, fold, link, errorCode } = kit;
    const t = paI18n.words("setup_model");
    const n = window.paModelPick.naming(kit.catalog.providers);
    const say = (code) => t.errors[code] || t.errors.generic;
    const view = {
      // This visit's last test: null before any, else {state, at}.
      tested: null,
      testing: false,
      switching: "",
      // Connected during this visit: the top card says so and offers the chat.
      done: false,
      choosing: false,
      bar: null,
      list: null,
      listOpen: false,
      query: "",
      problem: "",
    };
    let pollTimer = 0;
    let testedTimer = 0;
    const parts = {};
    const more = { loaded: false, saving: false };

    const node = kit.section("model");
    // Said under the heading while there is no model at all.
    const lead = el("p", "setup-section-hint", t.noneText);
    node.firstChild.append(lead);

    // ---- The model in use.
    const now = el("div", "mp mp-now");
    const top = el("div", "setup-now");
    const markSlot = el("span", "mp-now-mark");
    const words = el("div", "setup-now-words");
    const modelName = el("p", "setup-now-name");
    const line = el("p", "mp-now-line");
    const serviceName = el("span");
    const state = el("span", "mp-state");
    state.setAttribute("role", "status");
    line.append(serviceName, state);
    words.append(modelName, line);
    const actions = el("div", "mp-now-actions");
    const pickWrap = el("div", "mp-pick");
    const pickButton = button("mp-pick-button", t.changeModel, () => toggleList());
    pickButton.append(icon("down", "setup-icon setup-icon-sm"));
    pickButton.setAttribute("aria-haspopup", "listbox");
    pickButton.setAttribute("aria-expanded", "false");
    const listBox = el("div", "mp-list");
    listBox.hidden = true;
    pickWrap.append(pickButton, listBox);
    const chatButton = button("", t.toChat, () => ctx.go("chat"));
    const keyButton = button("", t.replaceKey, () => openChooser(true));
    const testButton = button("", t.test, runTest);
    const serviceButton = button("mp-change-service", t.changeService, () => {
      openChooser();
      picker.focus();
    });
    top.append(markSlot, words, actions);

    // A failure: what happened, and where it can be put right outside Mibo.
    const fix = el("div", "setup-note mp-fix");
    fix.setAttribute("role", "alert");
    const fixWords = el("div", "setup-note-words");
    const fixText = el("p", "mp-fix-words");
    const fixLinks = el("p", "mp-fix-links");
    fixWords.append(fixText, fixLinks);
    fix.append(fixWords);
    const links = el("div", "setup-links");
    now.append(top, fix, links);

    // ---- The chooser.
    const chooseCard = kit.stage("mp-choose-card");
    const chooseTitle = el("h2", "setup-card-title");
    const chooseHead = el("div", "setup-card-head");
    const picker = window.paModelPick.chooser({
      api: ctx.api,
      catalog: kit.catalog.providers,
      state: () => kit.state,
      who: () => {
        const s = kit.state;
        return { name: s.name || "", character: s.character || "custom", lang: (s.configured && s.lang) || paI18n.lang };
      },
      done: connected,
    });
    const cancel = button("setup-button-ghost setup-button-sm mp-choose-cancel", t.cancel, () => {
      if (picker.working()) return;
      view.choosing = false;
      paint();
      serviceButton.focus();
    });
    chooseHead.append(chooseTitle, cancel);
    chooseCard.append(chooseHead, picker.node);

    node.append(kit.item("service", now), chooseCard);
    // What the model can do, measured, and what it spent (modelbar.js).
    const info = window.paModelBar.settings(kit, node);
    const last = kit.card();
    last.classList.add("setup-options");
    last.append(kit.item("more", buildMore()));
    node.append(last);

    function openChooser(focusKey = false) {
      view.choosing = true;
      paint();
      picker.open(kit.state.configured ? kit.state.provider : "", focusKey);
    }

    async function connected(fresh) {
      kit.state = fresh;
      view.done = true;
      view.choosing = false;
      view.tested = { state: "ok", at: Date.now() };
      view.list = null;
      more.loaded = false;
      ctx.changed();
      paint();
      await loadBar();
      info.show();
      now.scrollIntoView({ behavior: paKit.motion(), block: "nearest" });
      chatButton.focus({ preventScroll: true });
    }

    // The state as best known: this visit's test, else what the last failed call was answered with, else the last
    // ability check nothing was answered after, else the agent's.
    function stateNow() {
      if (view.testing) return "testing";
      if (view.tested) return view.tested.state;
      const rec = view.bar?.abilities;
      for (const kind of [kit.state.modelProblem, rec?.answered ? "" : rec?.error])
        if (["key", "no_balance", "not_found", "limited"].includes(kind)) return kind;
      if (kit.state.modelUnreachable) return "unreachable";
      return "ok";
    }

    function paint() {
      const s = kit.state;
      const on = Boolean(s.configured);
      if (!on) view.choosing = true;
      lead.hidden = on;
      now.hidden = !on;
      // While another service is chosen, what is in use is a line over the surface.
      now.classList.toggle("setup-stage", !view.choosing);
      now.classList.toggle("mp-now-small", view.choosing);
      chooseCard.hidden = !view.choosing;
      chooseTitle.textContent = on ? t.changeTitle : t.chooseTitle;
      cancel.hidden = !on;
      parts.more.hidden = !on;
      if (!on) return;
      markSlot.replaceChildren(n.mark(s.provider));
      modelName.textContent = view.switching ? view.switching : s.model;
      modelName.title = s.model;
      serviceName.textContent = n.name(s.provider);
      const at = stateNow();
      state.className = `mp-state mp-state-${at}`;
      // Said anew only when the state is another: a passed test says so once, and its resting word is not read out.
      const fresh = view.tested && view.tested.state === "ok" && Date.now() - view.tested.at < TESTED_MS && !view.done;
      const word = view.switching ? t.switching : fresh ? t.tested : t.states[at];
      state.setAttribute("aria-live", fresh || at !== "ok" || view.switching ? "polite" : "off");
      if (state.textContent !== word) state.textContent = word;
      paintSteps(at);
      paintFix(at);
    }

    // The one next step at the right, by how the model stands; the other steps are links under it. A button is moved, not
    // made anew, so the one that was pressed keeps the focus.
    const FAILING = { key: keyButton, not_found: pickButton, no_balance: testButton, limited: testButton, unreachable: testButton };
    function paintSteps(at) {
      const held = [pickButton, chatButton, keyButton, testButton, serviceButton].find((one) => one === document.activeElement);
      const failing = at === "testing" ? view.failed : FAILING[at];
      const main = failing || (view.done ? chatButton : pickButton);
      const shown = view.choosing ? [] : view.done && !failing ? [pickButton, chatButton] : [main];
      const under = [pickButton, serviceButton, testButton].filter((one) => !shown.includes(one));
      for (const one of [pickButton, chatButton, keyButton, testButton, serviceButton]) {
        one.classList.toggle("setup-button-primary", one === main);
        one.classList.toggle("setup-button-secondary", shown.includes(one) && one !== main);
        one.classList.toggle("setup-button-link", under.includes(one));
      }
      const place = (box, ones) => {
        const nodes = ones.map((one) => (one === pickButton ? pickWrap : one));
        if (nodes.length !== box.children.length || nodes.some((one, i) => box.children[i] !== one)) box.replaceChildren(...nodes);
      };
      place(actions, shown);
      place(links, view.choosing ? [] : under);
      actions.hidden = links.hidden = view.choosing;
      if (held?.isConnected && document.activeElement !== held) held.focus();
      busy(testButton, view.testing, view.testing ? t.testing : t.test);
      kit.hold(pickButton, Boolean(view.switching) || view.testing);
      view.failed = failing;
    }

    function paintFix(at) {
      fix.hidden = view.choosing || (["ok", "testing"].includes(at) && !view.problem);
      if (fix.hidden) return;
      const said = view.problem || t.fixes[at];
      if (fixText.textContent !== said) fixText.textContent = said;
      const spec = n.spec(kit.state.provider);
      const out = [at === "key" && spec?.keyUrl && link(t.getKey, spec.keyUrl, true),
        at === "no_balance" && view.bar?.console && link(t.topUp, view.bar.console, true)].filter(Boolean);
      fixLinks.replaceChildren(...out);
      fixLinks.hidden = !out.length;
    }

    async function loadBar() {
      clearTimeout(pollTimer);
      try {
        view.bar = await ctx.api("modelbar");
      } catch {
        return;
      }
      paint();
      if (view.bar.checking) pollTimer = setTimeout(loadBar, POLL_MS);
    }

    async function runTest() {
      if (view.testing) return;
      view.testing = true;
      view.problem = "";
      view.done = false;
      paint();
      let result = "ok";
      try {
        await ctx.api("look/check", {});
      } catch (failure) {
        // A failed test comes back as its error code (app.js throws on one).
        result = STATE_OF[errorCode(failure)] || "unreachable";
      }
      view.testing = false;
      view.tested = { state: result, at: Date.now() };
      paint();
      clearTimeout(testedTimer);
      if (result === "ok") testedTimer = setTimeout(paint, TESTED_MS);
    }

    // ---- The service's models: searchable, the current one ticked.
    async function toggleList(force) {
      const opening = force ?? listBox.hidden;
      if (!opening) return closeList();
      view.listOpen = true;
      view.query = "";
      listBox.hidden = false;
      pickButton.setAttribute("aria-expanded", "true");
      paintList();
      if (!view.list) {
        try {
          view.list = await ctx.api("modelbar/models");
        } catch {
          view.list = { current: kit.state.model, recent: [], models: [], free: [] };
        }
        if (view.listOpen) paintList();
      }
      listBox.querySelector("input")?.focus();
    }
    function closeList() {
      view.listOpen = false;
      listBox.hidden = true;
      pickButton.setAttribute("aria-expanded", "false");
    }
    const search = input("mp-search-input");
    search.placeholder = t.search;
    search.setAttribute("aria-label", t.search);
    const searchBox = el("label", "mp-search");
    searchBox.append(icon("search", "setup-icon setup-icon-sm"), search);
    const rows = el("div", "mp-rows");
    rows.setAttribute("role", "listbox");
    rows.setAttribute("aria-label", t.changeModel);
    listBox.append(searchBox, rows);
    search.addEventListener("input", () => {
      view.query = search.value;
      paintRows();
    });
    search.addEventListener("keydown", (event) => {
      if (paKit.composing(event)) return;
      if (event.key === "ArrowDown") {
        event.preventDefault();
        rows.querySelector(".mp-row")?.focus();
      } else if (event.key === "Enter") {
        event.preventDefault();
        rows.querySelector(".mp-row")?.click();
      }
    });
    listBox.addEventListener("keydown", (event) => {
      if (paKit.composing(event)) return;
      if (event.key === "Escape") {
        event.stopPropagation();
        closeList();
        pickButton.focus();
        return;
      }
      const all = [...rows.querySelectorAll(".mp-row")];
      const at = all.indexOf(document.activeElement);
      if (at < 0) return;
      const next = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      (next < 0 ? search : all[Math.min(next, all.length - 1)]).focus();
    });
    document.addEventListener("pointerdown", (event) => {
      if (view.listOpen && !pickWrap.contains(event.target)) closeList();
    }, true);

    function paintList() {
      search.value = view.query;
      paintRows();
    }
    function paintRows() {
      rows.replaceChildren();
      const list = view.list;
      if (!list) {
        rows.append(el("p", "mp-rows-note", t.loading));
        return;
      }
      const q = view.query.trim().toLowerCase();
      const match = (m) => !q || m.toLowerCase().includes(q);
      const free = new Set(list.free || []);
      const current = kit.state.model;
      const recent = (list.recent || []).filter((m) => m !== current && match(m));
      const rest = (list.models || []).filter((m) => m !== current && !recent.includes(m) && match(m));
      if (match(current)) rows.append(row(current, true, free));
      if (recent.length) rows.append(el("p", "mp-rows-head", t.recent), ...recent.map((m) => row(m, false, free)));
      if (rest.length) {
        if (recent.length) rows.append(el("p", "mp-rows-head", t.all));
        rows.append(...rest.slice(0, 300).map((m) => row(m, false, free)));
      }
      // A name the service does not list may still be one it runs.
      const typed = view.query.trim();
      const known = [current, ...(list.recent || []), ...(list.models || [])];
      if (typed && !known.includes(typed)) {
        const use = row(typed, false, free);
        use.querySelector(".mp-row-name").textContent = fill(t.useTyped, { name: typed });
        rows.append(use);
      }
      if (!rows.children.length) rows.append(el("p", "mp-rows-note", t.noMatch));
    }
    function row(model, current, free) {
      const item = el("button", "mp-row");
      item.type = "button";
      item.setAttribute("role", "option");
      item.setAttribute("aria-selected", String(current));
      item.append(el("span", "mp-row-name", model));
      if (free.has(model)) item.append(el("span", "mp-row-tag", t.free));
      if (current) item.append(icon("check", "setup-icon setup-icon-sm mp-row-tick"));
      item.addEventListener("click", () => {
        if (!current) return switchTo(model);
        closeList();
        pickButton.focus();
      });
      return item;
    }

    async function switchTo(model) {
      closeList();
      pickButton.focus();
      view.switching = model;
      view.problem = "";
      view.done = false;
      paint();
      try {
        view.bar = await ctx.api("modelbar/model", { model });
        kit.state = { ...kit.state, model };
        if (more.loaded) loadMore(true);
        view.tested = { state: "ok", at: Date.now() };
        view.list = null;
        ctx.changed();
      } catch (failure) {
        const code = errorCode(failure);
        view.problem = fill(t.switchFailed, { name: model }) + say(code);
      }
      view.switching = "";
      paint();
      clearTimeout(testedTimer);
      testedTimer = setTimeout(paint, TESTED_MS);
      loadBar();
      info.show();
    }

    // ---- The backup model and the models for other uses (GET/POST /api/tuning).
    function buildMore() {
      const box = fold(t.more);
      const form = el("form", "mp-more-form");
      form.noValidate = true;
      const fields = {};
      const pair = el("div", "mp-more-pair");
      for (const [name, word] of MORE) {
        const control = input();
        if (name === "LLM_FALLBACK_API_KEY") {
          control.type = "password";
          control.classList.add("setup-secret-input");
        }
        if (name === "LLM_FALLBACK_BASE_URL") control.inputMode = "url";
        if (name === "CONTEXT_WINDOW") control.inputMode = "numeric";
        const one = field(t[word], control, t[`${word}Help`]);
        control.addEventListener("input", () => {
          one.error("");
          note.textContent = "";
        });
        fields[name] = one;
        if (name === "LLM_FALLBACK_BASE_URL") form.append(pair);
        (name.startsWith("LLM_FALLBACK_") && name !== "LLM_FALLBACK_MODEL" ? pair : form).append(one.wrap);
      }
      const footRow = el("div", "setup-foot");
      const save = button("setup-button-primary", t.save);
      save.type = "submit";
      const note = el("p", "setup-foot-note");
      note.setAttribute("aria-live", "polite");
      footRow.append(save, note);
      const failLine = el("p", "setup-error");
      failLine.setAttribute("role", "alert");
      failLine.hidden = true;
      form.append(footRow, failLine);
      box.body.append(form);
      box.node.addEventListener("toggle", () => box.node.open && !more.loaded && loadMore());
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        saveMore();
      });
      Object.assign(more, { fields, save, note, failLine });
      parts.more = box.node;
      return box.node;
    }
    // `kept`: another model is in use, and what was typed here stays.
    async function loadMore(kept = false) {
      try {
        const value = await ctx.api("tuning");
        for (const [name] of MORE) {
          const one = more.fields[name].control;
          if (name === "LLM_FALLBACK_API_KEY") one.placeholder = value.secrets[name] ? t.fallbackKeyKeep : "";
          if (!kept) one.value = value.values[name] || "";
        }
        // A model left empty is another one, as its help says: that one stands in the field.
        const at = (name) => more.fields[name].control;
        at("LLM_JUDGE_MODEL").placeholder = value.values.LLM_FALLBACK_MODEL || kit.state.model;
        at("LLM_DM_MODEL").placeholder = kit.state.model;
        more.fields.LLM_FALLBACK_BASE_URL.control.placeholder = value.llmBaseUrl || "";
        const room = value.contextWindow;
        more.fields.CONTEXT_WINDOW.control.placeholder = String(room.tokens);
        more.fields.CONTEXT_WINDOW.help(fill(t[WINDOW_HELP[room.from]], { n: room.tokens.toLocaleString() }));
        more.loaded = true;
        more.failLine.hidden = true;
      } catch (failure) {
        more.failLine.textContent = say(errorCode(failure));
        more.failLine.hidden = false;
      }
    }
    async function saveMore() {
      if (more.saving) return;
      const values = {};
      for (const [name] of MORE) {
        const value = more.fields[name].control.value.trim();
        // An empty key field keeps the saved key.
        if (name === "LLM_FALLBACK_API_KEY" && !value) continue;
        values[name] = value;
      }
      more.saving = true;
      more.failLine.hidden = true;
      more.note.textContent = "";
      busy(more.save, true, t.saving);
      try {
        await ctx.api("tuning", { values });
        await loadMore();
        more.note.textContent = t.saved;
      } catch (failure) {
        const code = errorCode(failure);
        const [kind, name] = code.split(":");
        const wrong = more.fields[{ tuning_invalid: name, tuning_key_needed: "LLM_FALLBACK_API_KEY",
          tuning_https: "LLM_FALLBACK_BASE_URL" }[kind]];
        if (wrong) {
          wrong.error(say(kind));
          wrong.control.focus();
        } else {
          more.failLine.textContent = say(code);
          more.failLine.hidden = false;
        }
      } finally {
        more.saving = false;
        busy(more.save, false, t.save);
      }
    }

    // ---- Shown.
    if (!kit.state.configured) picker.open("");
    paint();
    loadBar();

    // Opened again: the model may have been connected or changed elsewhere since.
    async function show(asked) {
      // Asked for by a link while a model works: the chooser opens.
      if (asked && kit.state.configured && !view.choosing) openChooser();
      if (picker.busy() || view.switching) return;
      if (!view.testing) view.tested = null;
      try {
        const fresh = await ctx.api("state");
        const s = kit.state;
        if (fresh.configured !== s.configured || fresh.provider !== s.provider || fresh.model !== s.model) {
          view.list = null;
          kit.state = fresh;
          if (more.loaded) loadMore(true);
          if (!fresh.configured) picker.open("");
        } else kit.state = fresh;
      } catch {
        return;
      }
      paint();
      loadBar();
      info.show();
    }

    return { node, show };
  });
})();
