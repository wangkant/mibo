"use strict";
// The model service chooser, in two layouts over one core. Settings › Model (setup/model.js): a service, then only
// what it needs (a program on this computer, a sign-in, a key). The start screen (start.js): one way to a model at a
// time. Both save through /api/config, which tests first. Its controls are Settings' own (setup.js kit).
(() => {
  const { el, icon, fill, button, busy, hold, field, input, fold, link, errorCode } = window.paSetup.kit;
  // Each service's mark where it has no picture of its own: two letters on a plain tile.
  const MARKS = {
    deepseek: "DS", bailian: "QW", zhipu: "GL", moonshot: "Ki", ark: "DB", siliconflow: "SF", minimax: "MM",
    qianfan: "QF", hunyuan: "HY", openrouter: "OR", openai: "AI", anthropic: "Cl", gemini: "Ge", xai: "X",
    mistral: "Mi", groq: "Gq",
  };
  // Where to get a program that runs models on this computer.
  const LOCAL_GET = { ollama: "https://ollama.com/download", lmstudio: "https://lmstudio.ai/download" };
  // Tiles shown before "more services": in Settings, and on the start screen.
  const TILES = 9;
  const START_TILES = 5;
  // Narrower than this the start screen's tiles stand in two columns, the chosen one and "more" (start.css).
  const NARROW_PX = 480;
  const SIGNIN_POLL_MS = 1500;

  // A service by id, named for the page's language: its short name for the tiles and the top card, and a
  // second line where it helps (setup_model.services in the catalog).
  function naming(catalog) {
    const services = paI18n.words("setup_model").services;
    const spec = (id) => catalog.find((p) => p.id === id);
    return {
      spec,
      name: (id) => (services[id] ? services[id].name : spec(id) ? spec(id).name : id),
      sub: (id) => services[id]?.sub || "",
      mark(id) {
        const box = el("span", "mp-mark");
        box.setAttribute("aria-hidden", "true");
        // The service's own mark (providermarks.js); else two letters; else a server for one's own, a chip for the rest.
        const own = window.paProviderMarks?.[id];
        if (own) {
          box.classList.add("mp-mark-own");
          box.innerHTML = own;
        } else if (MARKS[id]) box.textContent = MARKS[id];
        else box.append(icon(id === "other" ? "server" : "model", "setup-icon mp-mark-icon"));
        return box;
      },
    };
  }

  // ---- The chooser.
  // env: {api, catalog (providers), state() {configured, provider, baseUrl, model},
  //       who() {name, character, lang}, done(state),
  //       start (the start screen's layout: the way it opens on and its service, /api/catalog),
  //       kept (what kept() of the chooser before gave: the start screen drawn again in another language)}
  function chooser(env) {
    const t = paI18n.words("setup_model");
    const n = naming(env.catalog);
    const say = (code) => t.errors[code] || t.errors.generic;
    const root = el("div", "mp mp-chooser");
    let selected = "";
    let expanded = false;
    let working = false;
    let found = null;
    let replacing = false;
    let detecting = false;
    // The service being tried.
    let trying = "";
    const signin = { phase: "idle", error: "", url: "", timer: 0 };

    // What this computer already has, one press away.
    const foundBox = el("div", "mp-found");
    // The tiles.
    const grid = el("div", "mp-grid");
    grid.setAttribute("role", "radiogroup");
    grid.setAttribute("aria-label", t.chooseTitle);
    const moreTile = el("button", "mp-tile mp-tile-more");
    moreTile.type = "button";
    moreTile.addEventListener("click", () => {
      expanded = !expanded;
      paintGrid();
      moreTile.focus();
    });
    // The arrow keys walk the services and choose, as in any group of radio buttons.
    paKit.radios(grid, () => [...grid.querySelectorAll('[role="radio"]')], (tile) => {
      choose(tile.dataset.id, false);
      grid.querySelector('[aria-checked="true"]').focus();
    });

    // What the chosen service needs.
    const details = el("form", "mp-details");
    details.noValidate = true;

    // (a) A program on this computer.
    const local = el("div", "mp-local");
    const localLine = el("p", "mp-local-line");
    const localModel = el("select", "setup-input setup-select");
    const localModelField = field(t.localModel, localModel);
    const localActions = el("div", "mp-inline-actions");
    const localRetry = button("setup-button-secondary setup-button-sm", t.localRetry, detect);
    const localGet = el("span");
    localActions.append(localRetry, localGet);
    local.append(localLine, localModelField.wrap, localActions);

    // (b) Signing in with OpenRouter.
    const signinBox = el("div", "mp-signin");
    const signinGo = button("mp-signin-button", t.signin, signinStart);
    const signinCancel = button("setup-button-ghost setup-button-sm", t.cancel, signinStop);
    const signinLine = el("p", "setup-help");
    signinLine.setAttribute("aria-live", "polite");
    const signinOpen = link(t.signinOpenPage, "#", true);
    const signinError = el("p", "setup-error");
    signinError.setAttribute("role", "alert");
    // The free allowance and who keeps the data, read before the press.
    const signinNote = el("p", "setup-fine");
    const signinOr = el("div", "mp-or");
    signinOr.append(el("span", "", t.signinOr));
    signinBox.append(signinGo, signinNote, signinLine, signinOpen, signinCancel, signinError, signinOr);

    // (c) A key.
    const keyBox = el("div", "setup-secret");
    const key = input("setup-secret-input");
    key.type = "password";
    key.placeholder = t.keyPlaceholder;
    const reveal = el("button", "setup-reveal");
    reveal.type = "button";
    const paintReveal = () => {
      const shown = key.type === "text";
      reveal.replaceChildren(icon(shown ? "eyeOff" : "eye"));
      reveal.setAttribute("aria-label", shown ? t.hideKey : t.showKey);
      reveal.title = shown ? t.hideKey : t.showKey;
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
    savedRow.append(el("span", "mp-saved-dots", "••••••••••••"), el("span", "mp-saved-word", t.keySaved));
    const replace = button("setup-button-link", t.keyReplace, () => {
      replacing = true;
      paintDetails();
      key.focus();
    });
    savedRow.append(replace);
    keyField.wrap.insertBefore(savedRow, keyBox);
    const envLine = el("div", "mp-env");
    const envWords = el("p", "setup-help");
    const envUse = button("setup-button-secondary setup-button-sm", t.envUse);
    envLine.append(envWords, envUse);
    keyField.wrap.append(envLine);
    key.addEventListener("input", () => {
      keyField.error("");
      paintMain();
      start?.paint();
    });
    // Where the key stays and where the model's service is, under the field, are in sight before it is sent.
    key.addEventListener("focus", () => fine.scrollIntoView({ block: "nearest" }));

    // The address and the model: open for a custom service, folded for the rest.
    const base = input();
    base.inputMode = "url";
    base.placeholder = "https://…/v1";
    const baseField = field(t.address, base, t.addressHelp);
    const modelInput = input();
    const modelField = field(t.model, modelInput, t.modelHelp);
    const open = el("div", "mp-open");
    const adv = fold(t.advanced, true);
    adv.node.classList.add("mp-advanced");
    const noteLine = el("p", "setup-help");
    adv.body.append(noteLine);
    base.addEventListener("input", () => {
      baseField.error("");
      paintSends();
    });
    modelInput.addEventListener("input", () => modelField.error(""));

    const foot = el("div", "setup-foot");
    const go = button("mp-go", t.connect);
    go.type = "submit";
    const progress = el("p", "setup-progress");
    progress.setAttribute("aria-live", "polite");
    const error = el("p", "setup-error mp-error");
    error.setAttribute("role", "alert");
    error.hidden = true;
    const fine = el("p", "setup-fine");
    const stays = el("span", "", t.keyStays);
    // Where page text, window pictures and file text go: said once for each service's host (see/when.py), never
    // asked per action. The host last told comes from /api/model/notice; a save tells the new one.
    const sends = el("span", "mp-sends");
    sends.hidden = true;
    fine.append(stays, paI18n.t("setup_device.join"), sends);
    let told = null;
    // The start screen says it every time.
    if (!env.start) env.api("model/notice").then((value) => {
      told = value.host;
      if (selected) paintSends();
    }).catch(() => {});

    details.addEventListener("submit", (event) => {
      event.preventDefault();
      submit();
    });
    const start = env.start ? startLayout() : null;
    // The button stands beside the key, or, where there is none, at the foot.
    const keyLine = el("div", "mp-key-line");
    if (!start) {
      savedRow.before(keyLine);
      keyLine.append(savedRow, keyBox, go);
      details.append(local, signinBox, open, keyField.wrap, foot, progress, error, fine, adv.node);
      root.append(foundBox, grid, details);
    }
    // One main button: the sign-in where there is one, until a key is typed.
    function paintMain() {
      const byKey = selected !== "openrouter" || Boolean(key.value.trim()) || !savedRow.hidden;
      for (const [node, main] of [[go, byKey], [signinGo, !byKey]]) {
        node.classList.toggle("setup-button-primary", main);
        node.classList.toggle("setup-button-secondary", !main);
      }
    }

    function paintGrid() {
      const ids = start ? start.services : env.catalog.map((p) => p.id);
      const most = start ? start.tiles() : TILES;
      const shown = expanded ? ids : ids.slice(0, most);
      // The chosen one stays in sight, in the last one's place.
      if (selected && !shown.includes(selected)) shown.splice(most - 1, 1, selected);
      grid.replaceChildren();
      for (const id of shown) {
        const tile = el("button", "mp-tile");
        tile.type = "button";
        tile.setAttribute("role", "radio");
        tile.setAttribute("aria-checked", String(id === selected));
        tile.tabIndex = id === selected ? 0 : -1;
        tile.dataset.id = id;
        tile.title = [n.spec(id).name, start ? "" : n.sub(id)].filter(Boolean).join(" · ");
        const words = el("span", "mp-tile-words");
        words.append(el("span", "mp-tile-name", n.name(id)));
        if (n.spec(id).free) words.append(el("span", "mp-tile-sub", t.free));
        tile.append(n.mark(id), words);
        if (id === selected) tile.append(icon("check", "setup-icon mp-tile-tick"));
        tile.addEventListener("click", () => choose(id));
        grid.append(tile);
      }
      if (ids.length > most) {
        moreTile.replaceChildren(icon("down", `setup-icon mp-more-icon${expanded ? " mp-more-up" : ""}`),
          el("span", "mp-tile-name", expanded ? t.fewerServices : t.moreServices));
        if (!start && !expanded) moreTile.append(el("span", "mp-tile-sub", String(ids.length - shown.length)));
        moreTile.setAttribute("aria-expanded", String(expanded));
        grid.append(moreTile);
      }
    }

    function choose(id, focusKey = true) {
      selected = id;
      replacing = false;
      const s = env.state();
      const spec = n.spec(id);
      const mine = s.configured && s.provider === id;
      base.value = (mine && s.baseUrl) || spec.baseUrl;
      modelInput.value = (mine && s.model) || spec.model;
      key.value = "";
      for (const f of [keyField, baseField, modelField, localModelField]) f.error("");
      error.hidden = true;
      paintGrid();
      paintFound();
      paintDetails();
      if (focusKey && !keyField.wrap.hidden && !keyBox.hidden) key.focus();
    }

    function paintFound() {
      foundBox.replaceChildren();
      const rows = [
        ...(found?.local || []).map((row) => [row.provider, fill(t.foundLocal, { name: n.name(row.provider) })]),
        ...(found?.keys || []).map((row) => [row.provider, fill(t.foundEnv, { name: n.name(row.provider), variable: row.variable })]),
      ];
      for (const [id, text] of rows) {
        if (id === selected) continue;
        const line = el("div", "mp-found-row");
        line.append(n.mark(id), el("p", "mp-found-words", text),
                    button("setup-button-secondary setup-button-sm", t.foundPick, () => choose(id)));
        foundBox.append(line);
      }
      foundBox.hidden = !foundBox.children.length;
    }

    function localFound() {
      return found?.local.find((row) => row.provider === selected) || null;
    }

    function paintDetails() {
      const s = env.state();
      const spec = n.spec(selected);
      const isLocal = spec.local;
      const custom = selected === "other";
      const mine = s.configured && s.provider === selected;
      const running = isLocal ? localFound() : null;
      details.hidden = !selected;

      local.hidden = !isLocal;
      if (isLocal) {
        const name = n.name(selected);
        localLine.textContent = fill(running ? t.localRunning : t.localMissing, { name });
        localModel.replaceChildren(...(running?.models || []).map((m) => new Option(m, m)));
        if (running && mine && running.models.includes(s.model)) localModel.value = s.model;
        localModelField.wrap.hidden = !running || running.models.length < 2;
        localRetry.hidden = Boolean(running);
        localGet.replaceChildren(...(LOCAL_GET[selected] && !running ? [link(fill(t.localGet, { name }), LOCAL_GET[selected], true)] : []));
      }

      signinBox.hidden = selected !== "openrouter";
      signinNote.textContent = spec.note;
      paintSignin();

      keyField.wrap.hidden = isLocal;
      const keepSaved = mine && !replacing;
      savedRow.hidden = !keepSaved;
      keyBox.hidden = keepSaved;
      getKey.hidden = !spec.keyUrl;
      if (spec.keyUrl) getKey.href = spec.keyUrl;
      const env_ = found?.keys.find((row) => row.provider === selected);
      envLine.hidden = !env_ || keepSaved;
      if (env_) {
        envWords.textContent = fill(t.envFound, { variable: env_.variable });
        envUse.onclick = () => save({ provider: selected, apiKey: "", apiKeyFrom: env_.variable, baseUrl: spec.baseUrl, model: spec.model });
      }

      // A custom service needs its address and model in sight; the rest keep them folded.
      noteLine.textContent = !start && selected === "openrouter" ? "" : spec.note;
      noteLine.hidden = !noteLine.textContent;
      modelField.help(custom ? "" : t.modelHelp);
      if (custom) {
        open.append(baseField.wrap, modelField.wrap);
        adv.node.hidden = true;
      } else {
        adv.body.prepend(baseField.wrap, modelField.wrap);
        adv.node.hidden = false;
        // A local program not found running may live at another address.
        if (isLocal && !running) adv.node.open = true;
      }
      open.hidden = !custom;
      if (!start) (isLocal ? foot : keyLine).append(go);
      foot.hidden = !isLocal;
      stays.hidden = isLocal;
      paintMain();
      paintSends();
      paintWorking();
    }

    // A program on this computer keeps everything here; a service at a host not yet told about is named.
    function paintSends() {
      const spec = n.spec(selected);
      let host = "";
      try {
        host = new URL(base.value.trim() || spec.baseUrl).hostname;
      } catch {
        host = "";
      }
      sends.textContent = fill(t.sendsTo, { host });
      sends.hidden = told === null || !host || spec.local || host === told;
    }

    function paintWorking() {
      busy(go, working, working ? t.connecting : t.connect);
      progress.textContent = working ? fill(t.connectingLine, { name: n.name(trying) }) : "";
      for (const one of [key, base, modelInput]) one.readOnly = working;
      for (const one of [envUse, grid]) hold(one, working);
      if (working) hold(signinGo, true);
      start?.paint();
    }

    function submit() {
      const s = env.state();
      const spec = n.spec(selected);
      const mine = s.configured && s.provider === selected;
      const typed = key.value.trim();
      if (!spec.local && !typed && !(mine && !replacing)) {
        keyField.error(t.errors.key_required);
        key.focus();
        return;
      }
      const running = spec.local ? localFound() : null;
      save({
        provider: selected,
        apiKey: typed,
        baseUrl: running && !adv.node.open ? running.baseUrl : base.value.trim(),
        model: running && !adv.node.open ? localModel.value || running.models[0] : modelInput.value.trim(),
      });
    }

    async function save(payload) {
      if (working) return;
      working = true;
      trying = payload.provider;
      error.hidden = true;
      for (const f of [keyField, baseField, modelField]) f.error("");
      paintWorking();
      try {
        const state = await env.api("config", { ...env.who(), ...payload });
        // The save told the person about this service's host.
        if (!start) told = (await env.api("model/notice")).host;
        key.value = "";
        replacing = false;
        working = false;
        env.done(state);
      } catch (failure) {
        working = false;
        place(errorCode(failure));
      } finally {
        paintWorking();
        paintSignin();
      }
    }

    // A code from the save: under its field, else one line under the button.
    function place(code) {
      const text = say(code);
      // A key found in the environment may be another service's than the one whose fields are in sight.
      const shown = !start || (start.way() === "key" && trying === selected);
      if (shown && ["key_required", "key_again", "key_rejected", "key_malformed"].includes(code) && !keyField.wrap.hidden) {
        replacing = true;
        paintDetails();
        keyField.error(text);
        key.focus();
        return;
      }
      if (shown && ["model_required", "model_not_found", "invalid_url", "https_required"].includes(code)) {
        if (selected !== "other") adv.node.open = true;
        start?.paint();
        const f = code.startsWith("model") ? modelField : baseField;
        f.error(text);
        f.control.focus();
        return;
      }
      error.textContent = text;
      error.hidden = false;
    }

    // ---- Signing in: the browser approves, the server keeps the key.
    function paintSignin() {
      const waiting = signin.phase === "waiting";
      const verifying = signin.phase === "verifying";
      const opening = signin.phase === "opening";
      busy(signinGo, opening || waiting || verifying,
        opening ? t.signinOpening : waiting || verifying ? t.signinPending : t.signin);
      if (working) hold(signinGo, true);
      signinCancel.hidden = !waiting;
      signinLine.hidden = !(waiting || verifying);
      signinLine.textContent = verifying ? t.signinVerifying : t.signinWaiting;
      signinOpen.hidden = !(waiting && signin.url);
      if (waiting && signin.url) signinOpen.href = signin.url;
      signinError.hidden = signin.phase !== "failed";
      signinError.textContent = signin.phase === "failed" ? say(signin.error) : "";
      start?.paint();
    }
    function signinFollow(value) {
      signin.phase = value.state === "idle" ? (signin.phase === "opening" ? "opening" : "idle") : value.state;
      signin.error = value.error || "";
      signin.url = value.url || "";
      const polling = signin.phase === "waiting" || signin.phase === "verifying";
      if (polling && !signin.timer) signin.timer = setInterval(signinPoll, SIGNIN_POLL_MS);
      if (!polling && signin.timer) {
        clearInterval(signin.timer);
        signin.timer = 0;
      }
      // The server keeps a finished attempt until the page has seen it.
      if (signin.phase === "done" || signin.phase === "failed") env.api("signin/cancel", {}).catch(() => {});
      if (signin.phase === "done") return signinDone();
      paintSignin();
      start?.followed();
    }
    async function signinPoll() {
      try {
        signinFollow(await env.api("signin"));
      } catch {
        // The next tick asks again.
      }
    }
    // What the sign-in saves with its key, as things stand.
    function signinSaves() {
      const form = env.who();
      const s = env.state();
      // The model already chosen at OpenRouter stays; otherwise the service's own default.
      if (s.provider === "openrouter" && s.configured && s.model) form.model = s.model;
      return { form, pageLang: paI18n.lang };
    }
    async function signinStart() {
      signin.phase = "opening";
      signin.error = "";
      paintSignin();
      try {
        signinFollow(await env.api("signin/start", { provider: "openrouter", ...signinSaves() }));
      } catch (failure) {
        signin.phase = "failed";
        signin.error = errorCode(failure);
        paintSignin();
        start?.followed();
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
      paintSignin();
      try {
        env.done(await env.api("state"));
      } catch {
        // The next look at the page reads it again.
      }
    }

    // What this computer has: a local program running, a key in the environment.
    async function detect() {
      detecting = true;
      busy(localRetry, true);
      start?.paint();
      try {
        found = await env.api("detect");
      } catch {
        found = found || { local: [], keys: [] };
      }
      detecting = false;
      busy(localRetry, false);
      paintFound();
      start?.found();
      if (selected) paintDetails();
    }

    start?.open();
    detect();
    env.api("signin")
      .then((value) => {
        if (value.state !== "waiting" && value.state !== "verifying") return;
        start?.resume();
        signinFollow(value);
      })
      .catch(() => {});

    // ---- The start screen's layout: one way to a model, its one main button, what a press sends and where, and the
    // other ways as links, in one column in the order they are read.
    function startLayout() {
      const s = paI18n.words("start_screen");
      const { way: own, first } = env.start;
      const keyed = env.catalog.filter((p) => !p.local).map((p) => p.id);
      const services = [first, ...keyed.filter((id) => id !== first)];
      let way = env.kept?.way || own;
      // Once the person has pressed or typed something, what this computer turns out to have changes nothing.
      let touched = Boolean(env.kept?.touched);
      let narrow = false;
      // The service whose key page the system's browser could not be opened for.
      let unopened = "";
      let phase = signin.phase;

      const main = button("setup-button-primary start-main", "", () => act().run?.());
      const wait = el("div", "start-wait");
      wait.append(signinOpen, signinCancel);
      const line = el("p", "start-line");
      line.setAttribute("role", "status");
      const about = el("p", "start-about");
      const missing = el("div", "start-missing");
      const links = el("div", "start-links");
      const linkTo = (text, run) => button("setup-button-link", text, run);
      const ways = {
        signin: linkTo(t.signin, () => go("signin")),
        key: linkTo(s.wayKey, () => go("key")),
        local: linkTo(s.wayLocal, () => go("local")),
      };
      const advanced = linkTo(t.advanced, () => {
        adv.node.open = !adv.node.open;
        paint();
        if (adv.node.open) base.focus();
      });
      // A key found in the environment, with where it leads right under it; never the main button, as it spends the
      // person's credit.
      const envRow = el("div", "start-links");
      const envAbout = el("p", "start-env");
      // Beside the key, whose service it is about.
      advanced.classList.add("start-advanced");
      keyField.head.append(advanced);
      keyField.wrap.classList.add("start-keyed");
      localModelField.wrap.classList.add("start-model");
      details.append(grid, open, keyField.wrap, localModelField.wrap, missing, signinError, error, main, line, wait, adv.node,
        about, envRow, envAbout, links);
      // What a press sends and where stands under the button, and is heard with it.
      about.id = `${key.id}-about`;
      main.setAttribute("aria-describedby", about.id);
      details.classList.add("start-way");
      root.classList.add("start-block");
      root.append(details);
      for (const type of ["pointerdown", "keydown", "input"]) root.addEventListener(type, () => (touched = true), true);
      // Enter in a field connects; with no key typed it says so, while the button leads to where a key is given.
      details.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" || !event.target.matches("input") || paKit.composing(event)) return;
        event.preventDefault();
        submit();
      });
      const sized = new ResizeObserver(() => {
        const now = root.clientWidth < NARROW_PX;
        if (now === narrow) return;
        narrow = now;
        root.classList.toggle("start-narrow", narrow);
        const held = grid.contains(document.activeElement);
        paintGrid();
        paint();
        if (held) grid.querySelector('[aria-checked="true"]').focus();
      });
      sized.observe(root);

      const hostIn = (id) => paKit.hostOf(n.spec(id).baseUrl);
      const sendsLine = (hosts) => fill(t.sendsTo, { host: paI18n.list(hosts, "disjunction") });
      const join = (...lines) => lines.filter(Boolean).join(paI18n.t("setup_device.join"));
      // Every model of the programs running here, each with its program.
      const running = () => (found?.local || []).flatMap((row) => row.models.map((model) => ({ row, model })));
      const picked = () => running()[Math.max(0, localModel.selectedIndex)];

      // What the main button says and does as things stand.
      function act() {
        if (working) return { label: t.connecting, busy: true };
        if (way === "signin") {
          if (signin.phase === "opening") return { label: t.signinOpening, busy: true };
          if (signin.phase === "verifying") return { label: t.signinVerifying, busy: true };
          return { label: t.signin, run: signinStart };
        }
        if (way === "local") {
          const one = picked();
          if (!one) return { label: t.localRetry, busy: detecting, run: detecting ? null : detect };
          return {
            label: fill(s.useLocal, { model: one.model, name: n.name(one.row.provider) }),
            run: () => save({ provider: one.row.provider, apiKey: "", baseUrl: one.row.baseUrl, model: one.model }),
          };
        }
        if (key.value.trim() || !n.spec(selected).keyUrl) return { label: t.connect, run: submit };
        return { label: t.getKey, icon: "out", run: keyPage };
      }

      function paint() {
        const waiting = way === "signin" && signin.phase === "waiting";
        const one = way === "local" ? picked() : null;
        root.classList.toggle("start-way-key", way === "key");
        for (const node of [grid, keyField.wrap]) node.hidden = way !== "key";
        open.hidden = way !== "key" || selected !== "other";
        getKey.hidden = unopened !== selected;
        envLine.hidden = true;
        signinError.hidden = way !== "signin" || signin.phase !== "failed";
        localModelField.wrap.hidden = way !== "local" || running().length < 2;
        missing.hidden = way !== "local" || Boolean(one);
        adv.node.hidden = way !== "key" || selected === "other" || !adv.node.open;

        const now = act();
        const words = main.querySelector(".setup-button-label");
        if (words.textContent !== now.label) {
          words.textContent = now.label;
          main.title = way === "local" && one ? now.label : "";
        }
        main.querySelector(".setup-icon")?.remove();
        if (now.icon) main.append(icon(now.icon));
        // Busy, it keeps its ink and the focus: a second press does nothing.
        main.classList.toggle("setup-busy", Boolean(now.busy));
        main.setAttribute("aria-disabled", String(Boolean(now.busy)));
        main.hidden = waiting;
        wait.hidden = !waiting;

        const said = working ? fill(t.connectingLine, { name: n.name(trying) }) : waiting ? t.signinWaiting
          : one ? fill(t.localRunning, { name: n.name(one.row.provider) }) : "";
        if (line.textContent !== said) line.textContent = said;

        about.textContent = way === "local" ? "" : way === "signin" ? join(s.signinNote, sendsLine([hostIn("openrouter")]), t.keyStays)
          : join(t.keyStays, paKit.hostOf(base.value.trim()) && sendsLine([paKit.hostOf(base.value.trim())]));

        const others = [own, own === "key" ? "signin" : "key", "local"].filter((one) => one !== way);
        const row = others.map((one) => ways[one]);
        if (row.length !== links.children.length || row.some((node, i) => links.children[i] !== node)) links.replaceChildren(...row);
        advanced.hidden = selected === "other";
        advanced.setAttribute("aria-expanded", String(adv.node.open));
        envRow.hidden = envAbout.hidden = way === "local" || !found?.keys.length;
      }

      // Another way, its first control given the focus; a sign-in left waiting is given up.
      function go(next) {
        if (signin.phase === "waiting") signinStop();
        else if (signin.phase === "failed") signin.phase = "idle";
        error.hidden = true;
        way = next;
        paint();
        (way === "key" ? grid.querySelector('[aria-checked="true"]') : localModelField.wrap.hidden ? main : localModel).focus();
      }

      async function keyPage() {
        key.focus();
        const asked = selected;
        const { opened } = await env.api("signin/keypage", { provider: asked }).catch(() => ({ opened: false }));
        unopened = opened ? "" : asked;
        paint();
      }

      // What this computer has: a model running here comes first while nothing was touched.
      function paintFoundHere() {
        const rows = found?.local || [];
        localModel.replaceChildren(...rows.map((row) => {
          const options = row.models.map((model) => new Option(model));
          if (rows.length < 2) return options;
          const group = el("optgroup");
          group.label = n.name(row.provider);
          group.append(...options);
          return group;
        }).flat());
        missing.replaceChildren(...env.catalog.filter((p) => p.local).map((p) => {
          const name = n.name(p.id);
          const row = el("p", "start-program", fill(t.localMissing, { name }));
          row.append(" ", link(fill(t.localGet, { name }), LOCAL_GET[p.id], true));
          return row;
        }));
        const keys = found?.keys || [];
        envAbout.textContent = keys.length ? sendsLine([...new Set(keys.map((one) => hostIn(one.provider)))]) : "";
        envRow.replaceChildren(...keys.map((one) => {
          const spec = n.spec(one.provider);
          return linkTo(fill(s.useEnv, { variable: one.variable }), () =>
            save({ provider: one.provider, apiKey: "", apiKeyFrom: one.variable, baseUrl: spec.baseUrl, model: spec.model }));
        }));
      }
      localModel.addEventListener("change", paint);
      base.addEventListener("input", paint);

      return {
        services,
        paint,
        tiles: () => (narrow ? 1 : START_TILES),
        way: () => way,
        open() {
          found = env.kept?.found || null;
          expanded = Boolean(env.kept?.expanded);
          paintFoundHere();
          choose(env.kept?.selected || first, false);
          if (!env.kept) return;
          key.value = env.kept.key;
          base.value = env.kept.base;
          modelInput.value = env.kept.model;
          adv.node.open = env.kept.advanced;
          paint();
        },
        found() {
          const at = localModel.selectedIndex;
          paintFoundHere();
          if (at > 0 && at < localModel.length) localModel.selectedIndex = at;
          if (!touched && running().length && signin.phase === "idle" && !root.contains(document.activeElement)) way = "local";
        },
        // A sign-in under way when the page opened.
        resume: () => (way = "signin"),
        // The sign-in moved on: the focus goes to what can be pressed now. One the person turned from is given up.
        followed() {
          if (signin.phase === phase) return;
          phase = signin.phase;
          if (phase === "waiting" && way !== "signin") return signinStop();
          const held = document.activeElement;
          if (held !== document.body && !root.contains(held)) return;
          if (phase === "waiting") (signinOpen.hidden ? signinCancel : signinOpen).focus();
          else if (phase === "failed" || held === document.body || !held.getClientRects().length) main.focus();
        },
        kept: () => ({ way, touched, selected, found, expanded, key: key.value, base: base.value, model: modelInput.value,
          advanced: adv.node.open }),
        drop() {
          clearInterval(signin.timer);
          sized.disconnect();
        },
      };
    }

    return {
      node: root,
      kept: () => start.kept(),
      drop: () => start.drop(),
      // Who it is for was chosen anew: a sign-in waiting in the browser is told, or it would save who it was.
      tell: () => env.api("signin/change", signinSaves()).catch(() => {}),
      // Opened on a service: the saved one, else the first for the page's language.
      open(id, focusKey = false) {
        const s = env.state();
        choose(id || (s.configured ? s.provider : env.catalog[0].id), focusKey);
        if (focusKey) {
          replacing = true;
          paintDetails();
          key.focus();
        }
      },
      working: () => working,
      focus: () => grid.querySelector('[aria-checked="true"]').focus({ preventScroll: true }),
      busy: () => working || signin.phase === "waiting" || signin.phase === "verifying",
    };
  }

  window.paModelPick = { chooser, naming };
})();
