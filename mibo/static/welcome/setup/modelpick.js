"use strict";
// The model service chooser, the same on the start screen (start.js) and in Settings › Model (setup/model.js): every service
// the app knows in one list, by name, and in the list's place the page of the one pressed, with only what it needs (a sign-in,
// a key, a program on this computer) and one main button. It saves through /api/config, which tests first. Its controls are
// Settings' own (setup.js kit).
(() => {
  const { el, icon, fill, button, busy, hold, field, input, fold, link, choices, goRow, group, searchField, errorCode } = window.paSetup.kit;
  // Where to get a program that runs models on this computer.
  const LOCAL_GET = { ollama: "https://ollama.com/download", lmstudio: "https://lmstudio.ai/download" };
  // The services signed in to in the browser, by their row: whose sign-in it is, and whose key.
  const SIGNED = { openai: { signin: "chatgpt", key: "openai" }, openrouter: { signin: "openrouter", key: "openrouter" } };
  // A name in Chinese characters stands in the list by its pinyin, as in an address book.
  const PINYIN = { ark: "doubao", siliconflow: "guiji liudong", hunyuan: "tengxun hunyuan", bailian: "tongyi qianwen", qianfan: "wenxin",
    zhipu: "zhipu" };
  const HERE = /^(localhost|127\.0\.0\.1|\[::1\])$/;
  // What a model is known by beside its service's names, for the search.
  const MODELS = { bailian: "qwen", qianfan: "ernie", zhipu: "glm", ark: "seed" };
  const SIGNIN_POLL_MS = 1500;
  // While a model on this computer is waited for, it is looked for this often.
  const LOCAL_LOOK_MS = 3000;

  let drawn = 0;

  // A service by id, named for the page's language: its short name for the rows and the top card, and a
  // second line where it helps (setup_model.services in the catalog).
  function naming(catalog) {
    const services = paI18n.words("setup_model").services;
    const spec = (id) => catalog.find((p) => p.id === id);
    const name = (id) => (services[id] ? services[id].name : spec(id) ? spec(id).name : id);
    const sorting = (id) => (/^\p{Script=Han}/u.test(name(id)) && PINYIN[id]) || name(id);
    const { compare } = new Intl.Collator(paI18n.locale);
    return {
      spec,
      name,
      sub: (id) => services[id]?.sub || "",
      // Every list of services is in this order: by name in the page's language, one's own address after them.
      ids: catalog.map((p) => p.id).sort((a, b) => (a === "other") - (b === "other") || compare(sorting(a), sorting(b))),
      // What a search finds the service by.
      text: (id) => [id, name(id), services[id]?.sub, spec(id).name, PINYIN[id], MODELS[id]].join(" ").toLowerCase(),
      // The service of `id` at `base`: its key page and its console, which one abroad has of its own.
      at: (id, base) => spec(id).elsewhere.find((one) => one.baseUrl === base) || spec(id),
      // The service's own mark (providermarks.js); a server for one's own address.
      mark(id) {
        const box = el("span", "mp-mark");
        box.setAttribute("aria-hidden", "true");
        const own = window.paProviderMarks[id];
        // Its gradients by names of this drawing's own: those of a drawing out of sight paint nothing.
        if (own) box.innerHTML = own.replaceAll("mk-", `mk${++drawn}-`);
        else box.append(icon("server"));
        return box;
      },
    };
  }

  // ---- The chooser.
  // env: {api, catalog (providers), state() {configured, provider, baseUrl, model},
  //       who() {name, character, lang}, done(state),
  //       kept (what kept() of the chooser before gave: the start screen drawn again in another language)}
  function chooser(env) {
    const t = paI18n.words("setup_model");
    const n = naming(env.catalog);
    const say = (code) => t.errors[code] || t.errors.generic;
    // OpenAI is one row: its plan and its key are the two ways of its page.
    const rowOf = (id) => (id === "chatgpt" ? "openai" : id);
    const root = el("div", "mp mp-chooser");
    // The row whose page is open, "" for the list; the way taken on it; the service that way leads to.
    let row = "";
    let way = "key";
    let selected = "";
    let working = false;
    let found = null;
    let replacing = false;
    let looking = 0;
    // Found while the pointer was over the list.
    let late = false;
    // What was sent last, and the service it was sent for.
    let sent = {};
    let trying = "";
    // `provider`: whose approval page the browser was opened at.
    const signin = { phase: "idle", url: "", timer: 0, provider: "" };
    // The button's words, the link to the approval page, and what is said while its answer is checked.
    const BY_SIGNIN = {
      openrouter: { go: t.signin, page: t.signinOpenPage, checking: t.signinVerifying },
      chatgpt: { go: t.signinPlan, page: t.signinOpenPlan, checking: t.signinTesting },
    };
    // The ChatGPT account signed in, and those signed in with before (GET /api/signin/plan); null until read.
    let plan = null;

    // ---- The list: what this computer already has, then every service.
    const list = el("div", "mp-list-page");
    const foundBox = el("div", "mp-found");
    const search = searchField(t.searchService);
    const rows = el("div", "setup-options mp-services");
    rows.setAttribute("role", "group");
    rows.setAttribute("aria-label", t.chooseTitle);
    const none = el("p", "mp-none", t.noService);
    none.setAttribute("role", "status");
    list.append(foundBox, search.box, rows, none);
    function serviceRow(id) {
      const made = goRow(n.name(id), () => open(id));
      made.row.classList.add("mp-service");
      made.row.dataset.id = id;
      made.row.title = n.spec(id).name;
      made.row.prepend(n.mark(id));
      return made;
    }
    const listed = n.ids.filter((id) => rowOf(id) === id).map((id) => ({ id, ...serviceRow(id),
      text: ` ${n.text(id)}${SIGNED[id] ? ` ${n.text(SIGNED[id].signin)}` : ""}` }));
    rows.append(...listed.map((one) => one.row));
    const shown = () => listed.filter((one) => !one.row.hidden).map((one) => one.row);
    paKit.rove(rows, shown);
    rows.addEventListener("pointerleave", () => late && paintFound());
    search.field.addEventListener("input", paintList);
    search.field.addEventListener("keydown", (event) => {
      if (paKit.composing(event) || !["ArrowDown", "Enter"].includes(event.key)) return;
      event.preventDefault();
      if (event.key === "ArrowDown") shown()[0]?.focus();
      else if (search.field.value.trim()) shown()[0]?.click();
    });

    // ---- The page of one service.
    const page = el("form", "mp-page");
    page.noValidate = true;
    const back = button("setup-button-link mp-back", t.allServices, () => leave());
    back.prepend(icon("back", "setup-icon setup-icon-sm"));
    const top = el("div", "mp-top");
    const markSlot = el("span");
    const title = el("h2", "mp-title");
    title.tabIndex = -1;
    const by = el("p", "setup-option-text");
    const names = el("div", "setup-option-words");
    names.append(title, by);
    top.append(markSlot, names);
    const unserved = el("p", "setup-help", t.unserved);
    const ways = choices(t.waysTitle, [["signin", t.waySignin], ["key", t.key]], (value) => take(value));
    const note = el("p", "setup-help");

    // (a) A program on this computer.
    const localLine = el("p", "mp-local-line");
    const localModel = el("select", "setup-input setup-select");
    const localModelField = field(t.localModel, localModel);
    const localGet = el("p");

    // (b) The account signed in to ChatGPT, whose plan is taken without another trip to the browser.
    const planLine = el("p", "mp-plan-line");

    // (c) A key.
    const keyBox = el("div", "setup-secret");
    const key = input("setup-secret-input");
    key.type = "password";
    key.placeholder = t.keyPlaceholder;
    const reveal = el("button", "setup-reveal");
    reveal.type = "button";
    const paintReveal = () => {
      const open_ = key.type === "text";
      reveal.replaceChildren(icon(open_ ? "eyeOff" : "eye"));
      reveal.setAttribute("aria-label", open_ ? t.hideKey : t.showKey);
      reveal.title = open_ ? t.hideKey : t.showKey;
    };
    reveal.addEventListener("click", () => {
      key.type = key.type === "password" ? "text" : "password";
      paintReveal();
      key.focus();
    });
    paintReveal();
    keyBox.append(key, reveal);
    const keyField = field(t.key, keyBox);
    const getKey = link(t.getKey, "#", true);
    keyField.head.append(getKey);
    // A key already saved for this service: never shown again, only replaced.
    const savedRow = el("div", "mp-saved");
    savedRow.append(el("span", "mp-saved-dots", "••••••••••••"), el("span", "mp-saved-word", t.keySaved),
      button("setup-button-link", t.keyReplace, () => {
        replacing = true;
        paint();
        key.focus();
      }));
    keyField.wrap.insertBefore(savedRow, keyBox);
    // A key of the provider's service in the other part of the world: what was sent, sent again to that address.
    let refusedAt = [];
    const elsewhere = button("setup-button-link mp-elsewhere", "", () => {
      base.value = elsewhere.dataset.base;
      save({ ...sent, baseUrl: base.value });
    });
    const noElsewhere = () => {
      refusedAt = [];
      elsewhere.hidden = true;
    };
    noElsewhere();
    keyField.wrap.append(elsewhere);
    key.addEventListener("input", () => {
      keyField.error("");
      noElsewhere();
      paint();
    });

    // The address and the model: in sight for a custom service, folded for the rest.
    const base = input();
    base.inputMode = "url";
    base.placeholder = "https://…/v1";
    const baseField = field(t.address, base, t.addressHelp);
    const modelInput = input();
    const modelField = field(t.model, modelInput);
    const own = el("div", "mp-open");
    const adv = fold(t.advanced, true);
    adv.node.classList.add("mp-advanced");
    const localNote = el("p", "setup-help");
    adv.body.append(localNote);
    // A program at an address of its own is connected by that address, found or not.
    adv.node.addEventListener("toggle", () => paint());
    base.addEventListener("input", () => {
      baseField.error("");
      paint();
    });
    modelInput.addEventListener("input", () => modelField.error(""));

    const error = el("p", "setup-error mp-error");
    error.setAttribute("role", "alert");
    // Where the text goes and what stays here, read before the press and heard with the button.
    const about = el("p", "setup-help mp-about");
    about.id = `${key.id}-about`;
    const go = button("setup-button-primary mp-go", t.connect, () => act()?.run?.());
    go.type = "submit";
    go.setAttribute("aria-describedby", about.id);
    const goMark = el("span", "mp-go-mark");
    go.prepend(goMark);
    const line = el("p", "setup-help mp-line");
    line.setAttribute("role", "status");
    const signinOpen = link(t.signinOpenPage, "#", true);
    const signinCancel = button("setup-button-sm", t.cancel, () => signinStop());
    const wait = el("div", "mp-wait");
    wait.append(signinOpen, signinCancel);
    const planLinks = el("div", "mp-plan-links");
    page.append(back, top, unserved, ways.group, note, localLine, localModelField.wrap, localGet, planLine, own, keyField.wrap,
      error, about, go, line, wait, planLinks, adv.node);
    page.addEventListener("submit", (event) => event.preventDefault());
    root.append(list, page);

    // ---- What is shown.
    const spec = () => n.spec(selected);
    const inUse = (id) => env.state().configured && env.state().provider === id;
    const localFound = (id = selected) => found?.local.find((one) => one.provider === id);
    // A key of this service in the environment, offered until one is typed or where none is saved.
    const envKey = () => way === "key" && savedRow.hidden && !key.value.trim() && found?.keys.find((one) => one.provider === selected);
    const under = () => signin.provider === selected && way === "signin" && ["opening", "waiting", "verifying"].includes(signin.phase);

    // What the one main button says and does as things stand; null where there is nothing to press.
    function act() {
      if (working) return { label: t.connecting, busy: true };
      if (way === "signin") {
        const words = BY_SIGNIN[selected];
        if (under()) return signin.phase === "waiting" ? null : { label: signin.phase === "opening" ? t.signinOpening : words.checking, busy: true };
        if (selected !== "chatgpt" || !plan?.email) return { label: words.go, marked: true, run: () => signinStart() };
        return plan.inUse ? null : { label: t.planUse, marked: true, run: usePlan };
      }
      if (spec().local && !localFound() && !adv.node.open) return null;
      const given = envKey();
      if (given) return { label: t.envUse, run: () => save({ provider: selected, apiKey: "", apiKeyFrom: given.variable, baseUrl: base.value.trim(), model: modelInput.value.trim() }) };
      return { label: t.connect, run: submit };
    }

    function paintList() {
      const typed = search.field.value.trim().toLowerCase();
      // One letter is how a name begins; more may stand anywhere in it.
      const asked = /^[a-z]$/.test(typed) ? ` ${typed}` : typed;
      for (const one of listed) {
        const { free, local } = n.spec(one.id);
        one.row.hidden = !one.text.includes(asked);
        // One fact to choose by, in the same words for every service it holds for.
        one.value(inUse(one.id) || (one.id === "openai" && inUse("chatgpt")) ? t.inUse : localFound(one.id) ? t.running
          : local ? n.sub(one.id) : t.allowance[free] || "");
      }
      rows.hidden = !shown().length;
      none.hidden = !rows.hidden;
      foundBox.hidden = Boolean(typed) || !foundBox.children.length;
    }
    function paintFound() {
      late = false;
      const has = [...(found?.local || []).map((one) => [one.provider, t.running]), ...(found?.keys || []).map((one) => [one.provider, one.variable])]
        .sort(([a], [b]) => n.ids.indexOf(a) - n.ids.indexOf(b));
      foundBox.replaceChildren(...(has.length ? [group(t.foundTitle, ...has.map(([id, fact]) => {
        const made = serviceRow(rowOf(id));
        made.value(fact);
        return made.row;
      }))] : []));
      paintList();
    }

    const tell = (node, text) => {
      if (node.textContent !== text) node.textContent = text;
      node.hidden = !text;
    };
    function paint() {
      list.hidden = Boolean(row);
      page.hidden = !row;
      if (!row) return paintList();
      const { local, note: said, free, served } = spec();
      const custom = selected === "other";
      const bySignin = way === "signin";
      const waiting = under() && signin.phase === "waiting";
      const running = local && localFound();
      const mine = inUse(selected) && !replacing;

      unserved.hidden = served;
      ways.group.hidden = !SIGNED[row];
      ways.set(way, working);
      tell(note, bySignin && selected === "chatgpt" ? t.planNote : local ? "" : said);

      tell(localLine, !local ? "" : running ? fill(t.localRunning, { name: n.name(selected) }) : t.localMissing);
      localGet.hidden = !local || Boolean(running);
      const names_ = running?.models || [];
      if (names_.join() !== [...localModel.options].map((one) => one.value).join()) {
        const kept = [localModel.value, mine && env.state().model].find((one) => names_.includes(one));
        localModel.replaceChildren(...names_.map((one) => new Option(one, one)));
        if (kept) localModel.value = kept;
      }
      localModelField.wrap.hidden = !running;

      const email = selected === "chatgpt" ? plan?.email : "";
      tell(planLine, email ? fill(t.planAccount, { email }) : "");

      savedRow.hidden = !mine;
      keyBox.hidden = mine;
      keyField.wrap.hidden = local || bySignin;
      const given = envKey();
      keyField.help(given ? fill(t.envFound, { variable: given.variable }) : "");
      const { keyUrl } = n.at(selected, base.value.trim());
      getKey.hidden = !keyUrl;
      if (keyUrl) getKey.href = keyUrl;

      // A custom service needs its address and model in sight; the plan has one address, and its models are the account's.
      if (custom) own.append(baseField.wrap, modelField.wrap);
      else adv.body.prepend(baseField.wrap, modelField.wrap);
      own.hidden = !custom;
      adv.node.hidden = custom || bySignin;
      modelField.help(custom || local ? "" : t.modelHelp);
      tell(localNote, local ? said : "");

      const host = paKit.hostOf(base.value.trim() || spec().baseUrl);
      const here = local || HERE.test(host);
      tell(about, [host && !here && fill(t.sendsTo, { host }), !local && (selected === "chatgpt" ? t.planStays : t.keyStays)].filter(Boolean)
        .join(paI18n.t("setup_device.join")));

      const now = act();
      go.hidden = !now;
      busy(go, Boolean(now?.busy), now?.label);
      goMark.hidden = !now?.marked;
      const status = working ? tryingLine() : waiting ? t.signinWaiting : "";
      if (line.textContent !== status) line.textContent = status;
      wait.hidden = !waiting;
      if (waiting) {
        signinOpen.href = signin.url;
        signinOpen.firstChild.textContent = BY_SIGNIN[selected].page;
      }
      signinOpen.hidden = !signin.url;
      // Signed out, the button itself goes to the last account.
      const known = email || !plan ? plan?.accounts.filter((one) => one.email && one.email !== email) : plan.accounts.filter((one, at) => at && one.email);
      planLinks.hidden = !bySignin || selected !== "chatgpt" || under() || !plan?.accounts.length;
      planLinks.replaceChildren(
        ...(known || []).map((one) => button("setup-button-link", fill(t.planAs, { email: one.email }), () => signinStart(one.id))),
        button("setup-button-link", t.planOther, () => signinStart("new")));

      for (const one of [key, base, modelInput]) one.readOnly = working;
      for (const one of [back, localModel, planLinks]) hold(one, working);
    }
    // While a service is tried: a program on this computer reads the model from the disk first.
    const tryingLine = () => (HERE.test(paKit.hostOf(sent.baseUrl))
      ? fill(t.loadingLine, { model: sent.model }) : fill(t.connectingLine, { name: n.name(trying) }));

    // ---- From the list to a page and back.
    // `id` a service: its page, on the way that fits what is there; "chatgpt" is OpenAI's sign-in.
    function open(id, focus = true) {
      row = rowOf(id);
      const signed = SIGNED[row];
      const keyed = signed && (inUse(signed.key) || found?.keys.some((one) => one.provider === signed.key));
      markSlot.replaceChildren(n.mark(row));
      title.textContent = n.name(row);
      tell(by, [n.spec(row).local ? "" : n.sub(row), t.allowance[n.spec(row).free]].filter(Boolean).join(" · "));
      goMark.replaceChildren(n.mark(row));
      localGet.replaceChildren(...(LOCAL_GET[row] ? [link(fill(t.localGet, { name: n.name(row) }), LOCAL_GET[row], true)] : []));
      adv.node.open = false;
      take(signed && (id === "chatgpt" || !keyed) ? "signin" : "key");
      if (focus) (selected === "other" ? base : keyField.wrap.hidden || keyBox.hidden ? title : key).focus();
      look();
    }
    // One of the page's ways; a sign-in left waiting on the other is given up.
    function take(next) {
      if (signin.phase === "waiting") signinStop();
      way = next;
      selected = SIGNED[row]?.[way] || row;
      replacing = false;
      const mine = inUse(selected);
      base.value = (mine && env.state().baseUrl) || spec().baseUrl;
      modelInput.value = (mine && env.state().model) || spec().model;
      key.value = "";
      noElsewhere();
      error.hidden = true;
      for (const one of [keyField, baseField, modelField]) one.error("");
      paint();
    }
    function leave(focus = true) {
      if (signin.phase === "waiting") signinStop();
      const from = listed.find((one) => one.id === row);
      row = "";
      if (late) paintFound();
      paint();
      detect();
      if (focus) (from && !from.row.hidden ? from.row : search.field).focus();
    }

    function submit() {
      const typed = key.value.trim();
      if (!spec().local && !typed && savedRow.hidden) {
        keyField.error(t.errors.key_required);
        return key.focus();
      }
      const running = !adv.node.open && localFound();
      save({
        provider: selected,
        apiKey: typed,
        baseUrl: running ? running.baseUrl : base.value.trim(),
        model: running ? localModel.value : modelInput.value.trim(),
      });
    }

    // `run`: what connects; the page says that it is tried, and why it failed.
    async function attempt(provider, run) {
      if (working) return;
      working = true;
      trying = provider;
      error.hidden = true;
      for (const one of [keyField, baseField, modelField]) one.error("");
      elsewhere.hidden = true;
      paint();
      try {
        const state = await run();
        key.value = "";
        replacing = false;
        working = false;
        env.done(state);
      } catch (failure) {
        working = false;
        place(errorCode(failure));
      }
      paint();
    }
    function save(payload) {
      sent = payload;
      return attempt(payload.provider, () => env.api("config", { ...env.who(), ...payload }));
    }

    function offerElsewhere() {
      refusedAt.push(sent.baseUrl);
      const other = [spec(), ...spec().elsewhere].find((at) => !refusedAt.includes(at.baseUrl));
      elsewhere.hidden = !other || !spec().elsewhere.length;
      if (elsewhere.hidden) return;
      elsewhere.dataset.base = other.baseUrl;
      busy(elsewhere, false, fill(t.keyElsewhere, { host: paKit.hostOf(other.baseUrl) }));
    }

    // A code from the save: under its field, else one line over the button.
    function place(code) {
      if (["key_required", "key_again", "key_rejected", "key_malformed"].includes(code) && !keyField.wrap.hidden) {
        replacing = true;
        paint();
        keyField.error(say(code));
        if (code === "key_rejected" && (sent.apiKey || sent.apiKeyFrom)) offerElsewhere();
        return key.focus();
      }
      if (["model_required", "model_not_found", "invalid_url", "https_required"].includes(code) && way === "key") {
        if (selected !== "other") adv.node.open = true;
        const wrong = code.startsWith("model") ? modelField : baseField;
        wrong.error(say(code));
        return wrong.control.focus();
      }
      tellFailure(code);
    }
    // A failure's sentence, with the way to the account where that mends it: the balance topped up, the plan's limit seen.
    function tellFailure(code) {
      const said = el("span", "", say(code));
      const at = n.at(selected, base.value.trim()).console;
      const words = { model_no_balance: t.topUp, model_plan_limit: t.planUsage }[code];
      if (words && at) said.append(" ", link(words, at, true));
      error.replaceChildren(said);
      error.hidden = false;
    }

    // ---- Signing in: the browser approves, the server keeps the key.
    async function readPlan() {
      plan = await env.api("signin/plan").catch(() => plan);
      paint();
    }
    const usePlan = () => {
      sent = {};
      return attempt("chatgpt", async () => {
        plan = await env.api("signin/plan/use", signinSaves());
        return env.api("state");
      }).then(readPlan);
    };
    function signinFollow(value) {
      const was = signin.phase;
      signin.phase = value.state === "idle" ? (was === "opening" ? "opening" : "idle") : value.state;
      signin.url = value.url || "";
      signin.provider = value.provider || signin.provider;
      const polling = signin.phase === "waiting" || signin.phase === "verifying";
      if (polling && !signin.timer) signin.timer = setInterval(signinPoll, SIGNIN_POLL_MS);
      if (!polling && signin.timer) {
        clearInterval(signin.timer);
        signin.timer = 0;
      }
      // The server keeps a finished attempt until the page has seen it.
      if (signin.phase === "done" || signin.phase === "failed") env.api("signin/cancel", {}).catch(() => {});
      if (signin.phase === "done") return signinDone();
      // Turned from while the browser was opened.
      if (signin.phase === "waiting" && !under()) return signinStop();
      if (signin.phase === "failed") {
        // One that failed in the plan's test is signed in all the same.
        if (signin.provider === "chatgpt") readPlan();
        if (way === "signin" && selected === signin.provider) tellFailure(value.error);
      }
      const held = document.activeElement;
      paint();
      // The focus goes to what can be pressed now, unless the person has it elsewhere.
      if (signin.phase === was || !row || !(held === document.body || root.contains(held))) return;
      if (signin.phase === "waiting") (signinOpen.hidden ? signinCancel : signinOpen).focus();
      else if (signin.phase === "failed" || !held.getClientRects().length || held === document.body) go.focus();
    }
    async function signinPoll() {
      try {
        signinFollow(await env.api("signin"));
      } catch (failure) {
        // An attempt that failed comes back as its error code (kit.js throws on one). Unreached, the next tick asks again.
        if (!(failure instanceof TypeError)) signinFollow({ state: "failed", error: errorCode(failure) });
      }
    }
    // What the sign-in saves with its key, as things stand.
    function signinSaves(provider = signin.provider || selected) {
      const form = env.who();
      // The model already chosen there stays; otherwise the service's own default.
      if (inUse(provider) && env.state().model) form.model = env.state().model;
      return { form, pageLang: paI18n.lang };
    }
    // `account`: one signed in with before, or "new" for another; the last one without it.
    async function signinStart(account = "") {
      Object.assign(signin, { phase: "opening", url: "", provider: selected });
      error.hidden = true;
      paint();
      try {
        signinFollow(await env.api("signin/start", { provider: selected, account, ...signinSaves() }));
      } catch (failure) {
        signinFollow({ state: "failed", error: errorCode(failure) });
      }
    }
    async function signinStop() {
      busy(signinCancel, true);
      try {
        signinFollow(await env.api("signin/cancel", {}));
      } catch {
        // Still waiting: the next poll says so.
      } finally {
        busy(signinCancel, false);
      }
    }
    async function signinDone() {
      signin.phase = "idle";
      paint();
      try {
        env.done(await env.api("state"));
      } catch {
        // The next look at the page reads it again.
      }
    }

    // What this computer has: a local program running, a key in the environment. While a model here is waited for it is
    // looked for again, and drawn only when something changed.
    async function detect() {
      clearTimeout(looking);
      const next = await env.api("detect").catch(() => found || { local: [], keys: [] });
      if (JSON.stringify(next) !== JSON.stringify(found)) {
        found = next;
        // A row about to be pressed stays under the pointer: what was found is set over the list once the pointer leaves it.
        late = rows.matches(":hover");
        if (!late) paintFound();
        paint();
      }
      look();
    }
    function look() {
      clearTimeout(looking);
      if (row && spec().local && !localFound())
        looking = setTimeout(() => (root.checkVisibility() && !document.hidden ? detect() : look()), LOCAL_LOOK_MS);
    }

    if (env.kept) {
      found = env.kept.found;
      search.field.value = env.kept.query;
      paintFound();
      if (env.kept.row) {
        open(env.kept.row, false);
        take(env.kept.way);
        key.value = env.kept.key;
        base.value = env.kept.base;
        modelInput.value = env.kept.model;
        adv.node.open = env.kept.advanced;
      }
    }
    paint();
    detect();
    readPlan();
    env.api("signin")
      .then((value) => {
        if (value.state !== "waiting" && value.state !== "verifying") return;
        open(value.provider, false);
        take("signin");
        signin.provider = value.provider;
        signinFollow(value);
      })
      .catch(() => {});

    return {
      node: root,
      kept: () => ({ row, way, found, query: search.field.value, key: key.value, base: base.value, model: modelInput.value, advanced: adv.node.open }),
      drop() {
        clearInterval(signin.timer);
        clearTimeout(looking);
      },
      // Who it is for was chosen anew: a sign-in waiting in the browser is told, or it would save who it was.
      tell: () => env.api("signin/change", signinSaves()).catch(() => {}),
      // The list, or the page of `id`; `another` key than the saved one is asked for at once.
      show(id = "", another = false) {
        search.field.value = "";
        if (!id) return leave(false);
        open(id, false);
        if (!another) return;
        replacing = true;
        paint();
        key.focus();
      },
      // Signed in to ChatGPT again, or as another account, from the card of what is in use.
      signIn(account) {
        open("chatgpt");
        signinStart(account);
      },
      planChanged: readPlan,
      focus: () => (row ? title : search.field).focus({ preventScroll: true }),
      working: () => working,
      busy: () => working || signin.phase === "waiting" || signin.phase === "verifying",
    };
  }

  window.paModelPick = { chooser, naming };
})();
