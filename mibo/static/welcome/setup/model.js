"use strict";
// Settings › Model. What is in use, a row each: the model with its service and what it cannot do, changed from the service's
// own list; how it stands, with the one next step, or what mends a failure; and the way to another service. While that is
// chosen the chooser (setup/modelpick.js) has their place. Then the usage (modelbar.js), and a fold for the backup model and
// the light one.
(() => {
  const POLL_MS = 2500;
  // How long "working" stays beside the state after a test.
  const TESTED_MS = 6000;
  // The models beside the main one, as /api/tuning names them, each with its words (setup_model).
  const BACKUP = "LLM_FALLBACK_MODEL";
  const BACKUP_AT = "LLM_FALLBACK_BASE_URL";
  const BACKUP_KEY = "LLM_FALLBACK_API_KEY";
  const OTHERS = [[BACKUP, "fallback"], ["LLM_JUDGE_MODEL", "judge"], ["LLM_DM_MODEL", "dm"]];
  // A failed save or test, as a state of the top card.
  const STATE_OF = {
    key_rejected: "key", model_no_balance: "no_balance", model_not_found: "not_found", model_limited: "limited", model_region: "region",
    model_inactive: "inactive", model_privacy: "privacy", model_window_small: "window_small",
    model_plan_limit: "plan_limit", model_plan_off: "plan_off", model_signed_out: "signed_out",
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
      problem: "",
    };
    let pollTimer = 0;
    let testedTimer = 0;
    const parts = {};
    // The backup model and the light one (GET /api/tuning): null until the fold is opened.
    let tuning = null;

    const node = kit.section("model");
    // Said under the heading while there is no model at all.
    const lead = el("p", "setup-section-hint", t.noneText);
    node.firstChild.append(lead);

    // ---- The model in use.
    const now = el("div", "mp mp-now setup-options");
    const use = kit.optionRow("", "");
    const markSlot = el("span", "mp-now-mark");
    const modelName = use.words.firstChild;
    const serviceName = el("span", "mp-now-service");
    const lacks = el("span", "mp-now-lacks");
    use.about.append(serviceName, lacks);
    use.about.hidden = false;
    use.row.prepend(markSlot);
    const pickButton = button("setup-button-sm mp-pick-button", t.changeModel);
    const pick = listUnder(pickButton, t.changeModel, {
      current: () => kit.state.model,
      choose: (model) => model !== kit.state.model && switchTo(model),
    });
    use.row.append(pick.node);

    // How it stands; for a failure what happened, and where it can be put right outside Mibo.
    const stands = kit.optionRow("", "");
    const state = stands.words.firstChild;
    state.setAttribute("role", "status");
    const fix = el("div", "mp-fix");
    fix.setAttribute("role", "alert");
    const fixText = el("p", "setup-option-text mp-fix-words");
    const fixLinks = el("p", "setup-option-text mp-fix-links");
    fix.append(fixText, fixLinks);
    stands.words.append(fix);
    const chatButton = button("setup-button-sm", t.toChat, () => ctx.go("chat"));
    const keyButton = button("setup-button-sm", t.replaceKey, () => openChooser(true));
    const testButton = button("setup-button-sm", t.test, runTest);
    // For the ChatGPT plan: signed in again, as another account, or its limit looked at in ChatGPT's own settings.
    const againButton = button("setup-button-sm", t.planAgain, () => signIn(""));
    const accountButton = button("setup-button-sm", t.planOther, () => signIn("new"));
    const usageButton = paKit.anchor("", "setup-button setup-button-sm");
    usageButton.append(el("span", "setup-button-label", t.planUsage), icon("out"));
    const service = kit.goRow(t.changeService, () => {
      openChooser();
      picker.focus();
    }).row;
    service.classList.add("mp-change-service");
    now.append(use.row, stands.row, service);

    // On the ChatGPT plan: whose it is, with the way out, to its usage and to another account, and whether work the person
    // did not ask for may use it.
    const outButton = button("setup-button-sm", t.planOut, signOut);
    const planWho = kit.optionRow("", "", outButton);
    const planUsage = kit.optionRow("", "");
    const unasked = kit.switchRow("plan-unasked", t.planUnasked, t.planUnaskedText, saveUnasked);
    const planBox = kit.group("", planWho.row, planUsage.row, kit.goRow(t.planOther, () => signIn("new")).row, unasked.row);
    planBox.classList.add("mp-plan");
    // Said after a sign-out, where the first way to a model is offered again.
    const gone = el("p", "setup-help mp-plan-gone");
    gone.setAttribute("role", "status");

    // ---- The chooser.
    const chooseCard = el("div", "mp-choose-card");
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
    const cancel = button("setup-button-link mp-choose-cancel", t.cancel, () => {
      if (picker.working()) return;
      view.choosing = false;
      paint();
      service.focus();
    });
    chooseHead.append(chooseTitle, cancel);
    chooseCard.append(gone, chooseHead, picker.node);

    node.append(kit.item("service", now), planBox, chooseCard);
    // What the model spent (modelbar.js).
    const info = window.paModelBar.settings(kit, node);
    node.append(kit.group("", kit.item("more", buildMore())));

    function openChooser(another = false) {
      view.choosing = true;
      paint();
      picker.show(another ? kit.state.provider : "", another);
    }

    function signIn(account) {
      openChooser();
      picker.signIn(account);
    }

    async function connected(fresh) {
      kit.state = fresh;
      gone.textContent = "";
      view.done = true;
      view.choosing = false;
      view.tested = { state: "ok", at: Date.now() };
      view.list = null;
      // Another provider clears the models named for the one left.
      tuning = null;
      if (parts.more.open) loadMore();
      ctx.changed();
      paint();
      loadPlan();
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
        if (kind in t.fixes && kind !== "unreachable") return kind;
      if (view.plan?.inUse && !view.plan.email) return "signed_out";
      if (kit.state.modelUnreachable) return "unreachable";
      return "ok";
    }

    function paint() {
      const s = kit.state;
      const on = Boolean(s.configured);
      if (!on) view.choosing = true;
      lead.hidden = on;
      now.hidden = !on || view.choosing;
      chooseCard.hidden = !view.choosing;
      chooseTitle.textContent = on ? t.changeTitle : t.chooseTitle;
      cancel.hidden = !on;
      parts.more.hidden = !on;
      paintPlan();
      if (!on) return;
      markSlot.replaceChildren(n.mark(s.provider));
      modelName.textContent = view.switching || view.bar?.name || s.model;
      modelName.title = view.switching || s.model;
      serviceName.textContent = n.name(s.provider);
      const missing = window.paModelBar.lacks(view.bar?.abilities);
      if (lacks.textContent !== missing) lacks.textContent = missing;
      const at = stateNow();
      state.className = `setup-option-name mp-state mp-state-${at}`;
      // Said anew only when the state is another: a passed test says so once, and its resting word is not read out.
      const fresh = view.tested && view.tested.state === "ok" && Date.now() - view.tested.at < TESTED_MS && !view.done;
      const word = view.switching ? t.switching : fresh ? t.tested : t.states[at];
      state.setAttribute("aria-live", fresh || at !== "ok" || view.switching ? "polite" : "off");
      if (state.textContent !== word) state.textContent = word;
      paintSteps(at);
      paintFix(at);
    }

    function paintPlan() {
      const plan = view.plan;
      planBox.hidden = view.choosing || kit.state.provider !== "chatgpt" || !plan;
      if (planBox.hidden) return;
      planWho.row.hidden = !plan.email;
      planWho.words.firstChild.textContent = plan.email ? fill(t.planAccount, { email: plan.email }) : "";
      planUsage.words.firstChild.replaceChildren(link(t.planUsage, plan.usagePage, true));
      unasked.box.checked = plan.unasked;
    }
    async function loadPlan() {
      view.plan = await ctx.api("signin/plan").catch(() => view.plan);
      if (kit.state.configured) paint();
    }
    async function saveUnasked(box) {
      try {
        view.plan = await ctx.api("signin/plan/unasked", { allowed: box.checked });
      } catch {
        // The switch goes back to what is kept.
      }
      paintPlan();
    }
    async function signOut() {
      busy(outButton, true);
      try {
        const told = await ctx.api("signin/plan/out", {});
        view.plan = told;
        kit.state = await ctx.api("state");
        view.bar = view.list = view.tested = null;
        gone.textContent = told.ended ? t.planGone : t.planGoneHere;
        picker.planChanged();
        // What was left stands open, should it have been a slip.
        picker.show("chatgpt");
        ctx.changed();
      } catch (failure) {
        view.problem = say(errorCode(failure));
      }
      busy(outButton, false);
      paint();
      info.show();
      picker.focus();
    }

    // The one next step at the end of how the model stands. A button is moved, not made anew, so the one that was pressed
    // keeps the focus.
    const FAILING = { key: keyButton, not_found: pickButton, plan_limit: usageButton, plan_off: accountButton, signed_out: againButton };
    function paintSteps(at) {
      usageButton.href = n.at(kit.state.provider, kit.state.baseUrl).console;
      const failing = at === "ok" ? null : at === "testing" ? view.failed : FAILING[at] || testButton;
      const main = failing || (view.done ? chatButton : null);
      const shown = main && main !== pickButton && at !== "testing" ? main : testButton;
      const held = stands.row.contains(document.activeElement);
      for (const one of [pickButton, chatButton, keyButton, testButton, againButton, accountButton, usageButton])
        one.classList.toggle("setup-button-primary", one === main);
      if (stands.row.lastChild !== shown) {
        if (stands.row.lastChild !== stands.words) stands.row.lastChild.remove();
        stands.row.append(shown);
        if (held) shown.focus();
      }
      busy(testButton, view.testing, view.testing ? t.testing : t.test);
      kit.hold(pickButton, Boolean(view.switching) || view.testing);
      view.failed = failing;
    }

    function paintFix(at) {
      const retiring = at === "ok" && view.bar?.retiring;
      fix.hidden = ["ok", "testing"].includes(at) && !view.problem && !retiring;
      if (fix.hidden) return;
      const said = view.problem || (retiring ? t.retiringText : t.fixes[at]);
      if (fixText.textContent !== said) fixText.textContent = said;
      const { keyUrl } = n.at(kit.state.provider, kit.state.baseUrl);
      const out = [at === "key" && keyUrl && link(t.getKey, keyUrl, true),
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
      window.paModelBar.askPlan(ctx, view.bar, loadPlan);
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
        const code = errorCode(failure);
        result = STATE_OF[code] || "unreachable";
        if (["model_timeout", "model_down", "model_rejected"].includes(code)) view.problem = say(code);
      }
      view.testing = false;
      view.tested = { state: result, at: Date.now() };
      paint();
      clearTimeout(testedTimer);
      if (result === "ok") testedTimer = setTimeout(paint, TESTED_MS);
    }

    // ---- The service's models, in a list under a button: searchable, the one in use ticked. `first` and `last` are rows of
    // the caller's own around them, [words, chosen, run] each.
    async function loadList() {
      try {
        view.list = await ctx.api("modelbar/models");
      } catch {
        view.list = { current: kit.state.model, recent: [], models: [], free: [] };
      }
    }
    function listUnder(opener, label, { current, choose, first = () => [], last = () => [], listed = () => view.list }) {
      const node = el("div", "mp-pick");
      const box = el("div", "mp-list");
      box.hidden = true;
      opener.append(icon("down", "setup-icon setup-icon-sm"));
      opener.setAttribute("aria-haspopup", "listbox");
      opener.setAttribute("aria-expanded", "false");
      const search = input("mp-search-input");
      search.placeholder = t.search;
      search.setAttribute("aria-label", t.search);
      const searchBox = el("label", "mp-search");
      searchBox.append(icon("search", "setup-icon setup-icon-sm"), search);
      const rows = el("div", "mp-rows");
      rows.setAttribute("role", "listbox");
      rows.setAttribute("aria-label", label);
      box.append(searchBox, rows);
      node.append(opener, box);

      function show(on) {
        box.hidden = !on;
        opener.setAttribute("aria-expanded", String(on));
      }
      const taken = (run) => () => {
        show(false);
        opener.focus();
        run();
      };
      opener.addEventListener("click", async () => {
        if (!box.hidden) return show(false);
        search.value = "";
        show(true);
        draw();
        search.focus();
        if (view.list) return;
        await loadList();
        if (!box.hidden) draw();
      });
      search.addEventListener("input", draw);
      search.addEventListener("keydown", (event) => {
        if (paKit.composing(event) || !["ArrowDown", "Enter"].includes(event.key)) return;
        event.preventDefault();
        event.stopPropagation();
        const row = rows.querySelector(".mp-row");
        if (event.key === "Enter") row?.click();
        else row?.focus();
      });
      box.addEventListener("keydown", (event) => {
        if (paKit.composing(event)) return;
        if (event.key === "Escape") {
          event.stopPropagation();
          show(false);
          return opener.focus();
        }
        // The arrows go along the rows, and from the first back to the search.
        const all = [...rows.querySelectorAll(".mp-row")];
        const at = all.indexOf(document.activeElement);
        const next = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[event.key];
        if (at < 0 || next === undefined) return;
        event.preventDefault();
        (next < 0 ? search : all[Math.min(next, all.length - 1)]).focus();
      });
      document.addEventListener("pointerdown", (event) => !node.contains(event.target) && show(false), true);

      function line(words, chosen, run) {
        const item = el("button", "mp-row");
        item.type = "button";
        item.setAttribute("role", "option");
        item.setAttribute("aria-selected", String(chosen));
        const said = el("span", "mp-row-words");
        said.append(el("span", "mp-row-name", words));
        item.append(said);
        if (chosen) item.append(icon("check", "setup-icon setup-icon-sm mp-row-tick"));
        item.addEventListener("click", taken(run));
        return item;
      }
      function draw() {
        const typed = search.value.trim();
        const own = (all) => (typed ? [] : all.map((one) => line(...one)));
        const now = current();
        const list = listed();
        if (!list) return rows.replaceChildren(...own(first()), el("p", "mp-rows-note", t.loading));
        const shown = window.paModelBar.groups(list, typed, now);
        const row = (model) => {
          const item = line(shown.name(model), model === now, () => choose(model));
          item.title = model;
          const about = shown.about(model);
          if (about) item.firstChild.append(el("span", "mp-row-about", about));
          if (shown.old(model)) item.firstChild.after(el("span", "mp-row-tag mp-row-old", t.retiring));
          else if (shown.free(model)) item.firstChild.after(el("span", "mp-row-tag", t.free));
          return item;
        };
        const head = (words) => el("p", "mp-rows-head", words);
        const named = shown.recent.length || shown.good.length;
        rows.replaceChildren(...own(first()),
          ...(now && now.toLowerCase().includes(typed.toLowerCase()) ? [row(now)] : []),
          ...(shown.recent.length ? [head(t.recent), ...shown.recent.map(row)] : []),
          ...(shown.good.length ? [head(t.recommended), ...shown.good.map(row)] : []),
          ...(named && shown.rest.length ? [head(t.all)] : []), ...shown.rest.slice(0, 300).map(row),
          ...own(last()));
        // A name the service does not list may still be one it runs.
        if (typed && ![now, ...list.recent, ...list.models].includes(typed))
          rows.append(line(fill(t.useTyped, { name: typed }), false, () => choose(typed)));
      }
      return { node };
    }

    async function switchTo(model) {
      view.switching = model;
      view.problem = "";
      view.done = false;
      paint();
      try {
        view.bar = await ctx.api("modelbar/model", { model });
        kit.state = { ...kit.state, model };
        if (tuning) loadMore();
        view.tested = { state: "ok", at: Date.now() };
        view.list = null;
        ctx.changed();
      } catch (failure) {
        const code = errorCode(failure);
        view.problem = fill(t.switchFailed, { name: model }) + (paI18n.words("modelbar").errors[code] || say(code));
      }
      view.switching = "";
      paint();
      clearTimeout(testedTimer);
      testedTimer = setTimeout(paint, TESTED_MS);
      loadBar();
      info.show();
    }

    // ---- The backup model and the light one, each saved as it is chosen. What an earlier version kept here besides, a
    // model for replies alone and a context window, stands under them for as long as it is set.
    function buildMore() {
      const box = fold(t.more);
      const choices = OTHERS.map(([name, word]) => {
        const row = kit.optionRow(t[word], t[`${word}Help`]);
        const opener = button("setup-button-sm");
        const error = kit.errorLine();
        const backup = name === BACKUP;
        const away = () => backup && Boolean(tuning.values[BACKUP_AT]);
        const save = (model) => keep({ [name]: model, ...(backup && { [BACKUP_AT]: "" }) }, opener, error);
        const list = listUnder(opener, t[word], {
          current: () => (away() ? "" : tuning.values[name]),
          choose: save,
          // The main model is what stands in for none.
          listed: () => view.list && { ...view.list, current: "" },
          first: () => [[t.unused, !tuning.values[name], () => save("")]],
          last: () => (backup ? [[t.otherService, away(), other.open]] : []),
        });
        row.words.append(error);
        row.row.append(list.node);
        return { name, row, paint() {
          const model = tuning.values[name];
          row.row.hidden = name === "LLM_DM_MODEL" && !model;
          busy(opener, false, !model ? t.unused : away() ? `${model} · ${n.name(serviceAt(tuning.values[BACKUP_AT]))}` : model);
          opener.setAttribute("aria-label", `${t[word]}: ${opener.textContent}`);
        } };
      });
      kit.item("fallback", choices[0].row.row);
      kit.item("judge", choices[1].row.row);
      kit.item("dm", choices[2].row.row);
      const other = buildOther();
      const room = kit.optionRow(t.contextWindow, "");
      kit.item("context-window", room.row);
      const size = input("mp-window-input");
      size.name = "CONTEXT_WINDOW";
      size.inputMode = "numeric";
      size.setAttribute("aria-label", t.contextWindow);
      const roomError = kit.errorLine();
      room.words.append(roomError);
      room.row.append(size);
      size.addEventListener("change", () => keep({ CONTEXT_WINDOW: size.value.trim() }, null, roomError));
      const failed = kit.errorLine();
      const rows = el("div", "setup-options");
      rows.append(choices[0].row.row, other.form, ...choices.slice(1).map((one) => one.row.row), room.row);
      box.body.append(rows, failed);
      const shown = () => {
        for (const one of choices) one.paint();
        const [backup] = choices;
        backup.row.about.textContent = kit.state.provider === "chatgpt"
          ? [t.fallbackHelp, t.fallbackPlan].join(paI18n.t("setup_device.join")) : t.fallbackHelp;
        // Asked only where the app would have to guess it.
        const { tokens, from } = tuning.contextWindow;
        const set = tuning.values.CONTEXT_WINDOW;
        room.row.hidden = !set && from !== "assumed";
        room.about.textContent = fill(from === "assumed" ? t.contextWindowAssumed : t.contextWindowBlank, { n: tokens.toLocaleString(paI18n.locale) });
        room.about.hidden = false;
        size.value = set;
        size.placeholder = String(tokens);
        rows.hidden = false;
        failed.hidden = true;
      };
      rows.hidden = true;
      box.node.addEventListener("toggle", () => box.node.open && !tuning && loadMore());
      Object.assign(parts, { more: box.node, moreShown: shown, moreFailed: failed, otherForm: other.form });
      return box.node;
    }
    // The services a backup model may be at besides the main one's.
    const apart = () => n.ids.map(n.spec).filter((one) =>
      one.id === "other" || !(one.local || one.id === "chatgpt" || one.id === kit.state.provider));
    const serviceAt = (base) => apart().find((one) =>
      [one, ...one.elsewhere].some((at) => paKit.hostOf(at.baseUrl) === paKit.hostOf(base)))?.id || "other";

    async function loadMore() {
      try {
        tuning = await ctx.api("tuning");
        parts.moreShown();
      } catch (failure) {
        kit.failed(parts.moreFailed, failure, t);
      }
    }
    // Saved and drawn as it now stands; what did not go through is said in `line`.
    async function keep(values, opener, line) {
      line.hidden = true;
      const was = opener?.textContent;
      if (opener) busy(opener, true, t.saving);
      try {
        tuning = await ctx.api("tuning", { values });
        if (BACKUP in values) parts.otherForm.hidden = true;
      } catch (failure) {
        line.textContent = say(errorCode(failure).split(":")[0]);
        line.hidden = false;
        return;
      } finally {
        if (opener) busy(opener, false, was);
      }
      parts.moreShown();
    }

    // A backup model at another service: the service, its key, and the model there; an address only for one's own.
    function buildOther() {
      const form = el("form", "mp-more-form");
      form.noValidate = true;
      form.hidden = true;
      const service = el("select", "setup-input setup-select");
      const key = input("setup-secret-input");
      const model = input();
      const base = input();
      key.type = "password";
      base.inputMode = "url";
      const fields = { service: field(t.service, service), base: field(t.address, base, t.addressHelp), key: field(t.key, key), model: field(t.model, model) };
      const error = kit.errorLine();
      const save = button("setup-button-primary setup-button-sm", t.save);
      save.type = "submit";
      const foot = el("div", "setup-foot");
      foot.append(save, button("setup-button-sm", t.cancel, () => (form.hidden = true)));
      form.append(...Object.values(fields).map((one) => one.wrap), error, foot);
      function choose() {
        const spec = n.spec(service.value);
        const mine = tuning.values[BACKUP_AT] && serviceAt(tuning.values[BACKUP_AT]) === spec.id;
        base.value = mine ? tuning.values[BACKUP_AT] : spec.baseUrl;
        model.value = mine ? tuning.values[BACKUP] : spec.model;
        key.value = "";
        key.placeholder = mine && tuning.secrets[BACKUP_KEY] ? t.fallbackKeyKeep : t.keyPlaceholder;
        fields.base.wrap.hidden = spec.id !== "other";
        error.hidden = true;
        for (const one of Object.values(fields)) one.error("");
      }
      service.addEventListener("change", choose);
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        for (const [one, code] of [[fields.model, "model_required"], [fields.base, "invalid_url"]])
          if (!one.control.value.trim()) {
            one.error(say(code));
            return one.control.focus();
          }
        const typed = key.value.trim();
        await keep({ [BACKUP]: model.value.trim(), [BACKUP_AT]: base.value.trim(), ...(typed && { [BACKUP_KEY]: typed }) }, save, error);
      });
      function open() {
        service.replaceChildren(...apart().map((one) => new Option(n.name(one.id), one.id)));
        const at = tuning.values[BACKUP_AT];
        if (at) service.value = serviceAt(at);
        form.hidden = false;
        choose();
        service.focus();
      }
      return { form, open };
    }

    // ---- Shown.
    paint();
    loadBar();
    loadPlan();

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
          if (tuning) loadMore();
          if (!fresh.configured) picker.show();
        } else kit.state = fresh;
      } catch {
        return;
      }
      paint();
      loadBar();
      loadPlan();
      info.show();
    }

    return { node, show };
  });
})();
