// Settings › Connections: the sites signed in to in Mibo's own browser, one way for every site, mail too
// (panels/signins.py). On the page's surface, the sites signed in to and those signed out with a saved password: each is
// the site's icon and name, when it was last used, whether a password is saved, and its state or Sign in; the row opens
// the site's own choices, where it is signed out. The first time a site is signed in, one line says what can now be asked
// there. With no site yet the surface holds the well-known sites and a field for any other address, which Sign in to a
// site opens in a dialog afterwards; the row comes once the person has signed in, in the pane, however long it took.
// Under it the general switches every signed-in site follows unless it has a choice of its own, and how many other sites
// keep cookies here with the two ways to clear all.
// The app never reads a cookie or a password; setup/connect.js mounts this inside its own root, with its kit.
(() => {
  "use strict";

  const CROSS = ["M7 7l10 10", "M17 7L7 17"];
  const PLUS = ["M12 5v14", "M5 12h14"];
  // While a sign-in waits in the pane, the list is asked again this often, for at most this long.
  const POLL_MS = 2000;
  const POLL_MAX_MS = 11 * 60 * 1000;
  // Background browsing and automatic sign-in: a guarded site (any but the content platforms the app knows, and
  // among those a mailbox or a sensitive site) takes neither from the general switch.
  const GUARDED = ["background", "auto"];

  // The well-known sites offered while there is none yet.
  const FIRST_SITES = 10;
  const FIRST_MAIL = 2;

  let kit, ctx, t, add, list, empty, kept, said, waitLine, freshLine, general;
  let data = null;
  let polling = null;
  // The site whose first sign-in the line above the list tells of.
  let told = null;

  async function call(path, body) {
    const response = await fetch(`/api/${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: paKit.pressHeaders(),
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
    });
    const value = await response.json().catch(() => ({}));
    if (!response.ok || value.error) throw new Error(value.error || "generic");
    return value;
  }

  const { el } = paKit;
  const icon = (paths, cls = "places-icon") => paKit.strokes(paths, cls);
  function button(cls, text, run, paths) {
    const node = el("button", `places-btn ${cls}`);
    node.type = "button";
    if (paths) node.append(icon(paths));
    node.append(el("span", "", text));
    node.addEventListener("click", run);
    return node;
  }
  function ago(seconds) {
    if (!seconds) return "";
    const minutes = Math.max(0, Math.round((Date.now() / 1000 - seconds) / 60));
    if (minutes < 1) return t.ago.now;
    if (minutes < 60) return paI18n.t("sites.ago.m", { count: minutes });
    if (minutes < 1440) return paI18n.t("sites.ago.h", { count: Math.round(minutes / 60) });
    return paI18n.t("sites.ago.d", { count: Math.round(minutes / 1440) });
  }
  // The site's own icon (as the browser kept it, or its mark), else its first letter.
  function mark(row) {
    const badge = el("span", "sites-mark");
    badge.setAttribute("aria-hidden", "true");
    const src = row.icon || row.mark;
    if (src) {
      const img = el("img", "sites-icon");
      img.src = src;
      img.alt = "";
      badge.append(img);
    } else {
      badge.append([...row.name][0].toUpperCase());
    }
    return badge;
  }
  function line(row) {
    if (row.state === "unsure") return t.unsureLine;
    if (row.used) return paI18n.t("sites.used", { when: ago(row.used) });
    if (row.at) return paI18n.t("sites.signedAt", { when: ago(row.at) });
    return new URL(row.home).hostname.replace(/^www\./, "");
  }
  // A button that takes no press and says so while `work` runs.
  async function busy(node, work) {
    // The words come after the mark.
    const label = node.lastElementChild;
    const was = label.textContent;
    kit.hold(node, true);
    label.textContent = t.working;
    try {
      return await work();
    } catch (error) {
      say(error.message === "signin_window" ? t.noWindow : error.message === "signin_invalid" ? t.addFailed : t.failed);
      return null;
    } finally {
      if (node.isConnected) {
        kit.hold(node, false);
        label.textContent = was;
      }
    }
  }
  function say(words) {
    said.replaceChildren(el("span", "places-alert-mark", "!"), el("span", "", words));
    said.hidden = !words;
  }

  // ---- the list
  let drawn = "";
  function paint() {
    if (!data) return;
    for (const [name, one] of Object.entries(general)) one.box.checked = data.general[name];
    // Asked every two seconds while a sign-in waits: what is unchanged stays, with the focus in it.
    const shown = JSON.stringify(data.sites.map((row) => [row, line(row)]));
    if (shown !== drawn) {
      drawn = shown;
      const held = list.contains(document.activeElement) && document.activeElement.closest(".sites-row").dataset.site;
      list.replaceChildren(...data.sites.map(rowOf));
      if (held) list.querySelector(`[data-site="${CSS.escape(held)}"] button`)?.focus();
    }
    const none = !data.sites.length;
    list.hidden = add.hidden = none;
    empty.hidden = !none;
    if (none && !empty.children.length)
      empty.append(el("h2", "setup-card-title", t.add), el("p", "setup-option-text", t.pickAbout),
        pickGrid([...data.picks.filter((p) => !p.mail).slice(0, FIRST_SITES), ...data.picks.filter((p) => p.mail).slice(0, FIRST_MAIL)]),
        addressForm("places-btn-primary"));
    const name = data.waiting && (data.picks.find((p) => p.site === data.waiting)?.name || data.waiting);
    waitLine.hidden = !data.waiting;
    const words = data.waiting ? paI18n.t("sites.waiting", { name }) : "";
    if (waitLine.lastChild.textContent !== words) waitLine.lastChild.textContent = words;
    // The first time a site is signed in, it takes the general switches and one line says so, once.
    for (const row of data.sites.filter((one) => one.fresh && one.state === "in")) {
      told = row;
      row.fresh = false;
      call("signins", { op: "seen", site: row.site }).catch(() => {});
    }
    freshLine.hidden = !told;
    freshLine.textContent = told ? paI18n.t("sites.fresh", { name: told.name, example: told.example }) : "";
    paintKept();
    if (sheet.site) sheet.draw();
  }
  function stateOf(row) {
    const node = el("span", "sites-state", t.state[row.state]);
    node.dataset.state = row.state;
    return node;
  }
  function rowOf(row) {
    const node = el("div", "sites-row");
    node.dataset.site = row.site;
    const main = el("button", "sites-row-main");
    main.type = "button";
    const words = el("span", "sites-row-words");
    words.append(el("span", "setup-option-name", row.name),
      el("span", "setup-option-text", [line(row), row.saved && t.saved].filter(Boolean).join(" · ")));
    main.append(mark(row), words);
    main.addEventListener("click", () => sheet.open(row.site));
    node.append(main);
    if (row.state === "out") {
      const action = button("places-btn-secondary places-btn-sm", t.signIn, () => signIn({ url: row.home }, action));
      node.append(action);
    } else main.append(stateOf(row), kit.icon("chevron", "setup-icon setup-icon-sm sites-row-go"));
    return node;
  }
  // Sign in: the site's sign-in comes up in the pane; the list is asked again until the wait there ends.
  async function signIn(what, node) {
    const answer = await busy(node, () => call("signins", { op: "signin", ...what }));
    if (!answer) return false;
    if (answer.status === "busy") {
      say(t.busy);
      return false;
    }
    watch();
    return true;
  }
  function watch() {
    const began = Date.now();
    let quiet = 0;
    clearInterval(polling);
    load();
    polling = setInterval(async () => {
      await load();
      // Two more looks after the wait ends, then stop.
      quiet = data?.waiting ? 0 : quiet + 1;
      if (quiet > 2 || Date.now() - began > POLL_MAX_MS) clearInterval(polling);
    }, POLL_MS);
  }
  async function signOut(row, node) {
    const sure = await ctx.confirm({ ...t.sureOut, title: paI18n.t("sites.sureOut.title", { name: row.name }), danger: true });
    if (!sure) return;
    const next = await busy(node, () => call("signins", { op: "signout", site: row.site }));
    if (next) {
      data = next;
      sheet.close();
      paint();
    }
  }
  async function change(body, node, path = "signins") {
    const next = node ? await busy(node, () => call(path, body)) : await call(path, body).catch((error) => {
      say(error.message === "signin_window" ? t.noWindow : t.failed);
      return null;
    });
    if (next) {
      data = next;
      paint();
    }
    return next;
  }

  // ---- what the browser keeps on this computer besides the sites listed above
  function paintKept() {
    if (kept.others !== data.others) {
      kept.others = data.others;
      kept.about.textContent = [t.keptAbout, data.others ? paI18n.t("sites.others", { count: data.others }) : "", t.passwordsNote]
        .filter(Boolean).join(paI18n.t("setup_device.join"));
    }
  }
  function buildKept() {
    const card = kit.card(t.keptTitle);
    const about = el("p", "setup-help");
    const all = button("places-btn-secondary places-btn-sm", t.clearSessions, async () => {
      if (await ctx.confirm({ ...t.sureSessions, danger: true })) change({ op: "clear", what: "sessions" }, all);
    });
    const passwords = button("places-btn-secondary places-btn-sm", t.clearPasswords, async () => {
      if (await ctx.confirm({ ...t.surePasswords, danger: true })) change({ op: "clear", what: "passwords" }, passwords);
    });
    const row = el("div", "setup-acts");
    row.append(all, passwords);
    card.append(about, row);
    kept = { about };
    return card;
  }

  // A panel in the look every place in Connections opens: a head with a badge, a title and ×, a body, a foot.
  function panel(cls, onClose) {
    const dialog = el("dialog", `places-sheet ${cls}`);
    dialog.lang = document.documentElement.lang;
    const head = el("header", "places-sheet-head");
    const badge = el("span", "");
    const words = el("div", "places-sheet-words");
    const title = el("h2", "confirm-title");
    const under = el("p", "setup-option-text");
    under.hidden = true;
    words.append(title, under);
    title.id = `${cls}-title`;
    dialog.setAttribute("aria-labelledby", title.id);
    const close = el("button", "places-sheet-close");
    close.type = "button";
    close.title = t.close;
    close.setAttribute("aria-label", t.close);
    close.append(icon(CROSS));
    close.addEventListener("click", onClose);
    head.append(badge, words, close);
    const body = el("div", "places-sheet-body");
    const foot = el("footer", "places-sheet-foot");
    dialog.append(head, body, foot);
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      onClose();
    });
    dialog.addEventListener("click", (event) => event.target === dialog && onClose());
    document.body.append(dialog);
    return { dialog, badge, title, under, body, foot };
  }

  // ---- Sign in to a site: the well-known sites by their own marks, mail after, and any other address
  // `done`: the sign-in has come up in the pane.
  function pickGrid(picks, done = () => {}) {
    const grid = el("div", "sites-pick-grid");
    for (const pick of picks) {
      const item = el("button", "sites-pick");
      item.type = "button";
      if (pick.icon || pick.mark) item.append(mark(pick));
      item.append(el("span", "sites-pick-name", pick.name));
      item.addEventListener("click", async () => {
        kit.hold(grid, true);
        const went = await signIn({ id: pick.id }, item);
        kit.hold(grid, false);
        if (went) done();
      });
      grid.append(item);
    }
    return grid;
  }
  function addressForm(look, done = () => {}) {
    const form = el("form", "sites-add");
    const input = el("input", "places-input");
    input.type = "text";
    input.spellcheck = false;
    input.autocomplete = "off";
    input.placeholder = t.otherHint;
    input.setAttribute("aria-label", t.otherHint);
    const go = el("button", `places-btn ${look}`);
    go.type = "submit";
    go.append(el("span", "", t.other));
    form.append(input, go);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!input.value.trim()) return input.focus();
      if (await signIn({ url: input.value.trim() }, go)) done();
    });
    return form;
  }
  const picker = {
    open() {
      if (!this.dialog) Object.assign(this, panel("sites-picker", () => this.close()));
      this.badge.replaceWith((this.badge = el("span", "sites-mark")));
      this.badge.append(icon(PLUS));
      this.title.textContent = t.pickTitle;
      const done = () => this.close();
      const nodes = [el("p", "setup-option-text", t.pickAbout)];
      for (const [label, picks] of [[t.pickSites, data.picks.filter((p) => !p.mail)], [t.pickMail, data.picks.filter((p) => p.mail)]])
        nodes.push(el("p", "sites-label", label), pickGrid(picks, done));
      nodes.push(addressForm("places-btn-secondary", done));
      this.body.replaceChildren(...nodes);
      this.foot.replaceChildren(el("span", "places-gap"), button("places-btn-secondary places-btn-quiet", t.close, done));
      if (!this.dialog.open) this.dialog.showModal();
    },
    close() {
      if (this.dialog?.open) this.dialog.close();
    },
  };

  // ---- the general switches, each an item of the character's catalogue of Settings (engine/appmap.py)
  function generalSwitches() {
    const of = (name) => [t.choices[name].name, t.choices[name].help, (box) => setGeneral(name, box)];
    return {
      here: kit.switchRow("sites-here", ...of("here")),
      task: kit.switchRow("sites-task", ...of("task")),
      background: kit.switchRow("sites-background", ...of("background")),
      auto: kit.switchRow("sites-auto", ...of("auto")),
    };
  }
  // Turning background browsing on says the sites' terms first, for every site or for one, as a site's own switch does
  // in Settings › Privacy; until the yes the switch stays off.
  async function agreed(name, box, title) {
    if (!box.checked || name !== "background") return true;
    box.checked = false;
    const sure = await ctx.confirm({ title, text: paI18n.t("setup_privacy.feedWarn"), ok: paI18n.t("setup_privacy.feedYes") });
    box.checked = Boolean(sure);
    return box.checked;
  }
  async function setGeneral(name, box) {
    if (!(await agreed(name, box, t.backgroundAsk))) return;
    const on = box.checked;
    if (!(await change({ name, on }, null, "signins/general"))) box.checked = !on;
  }

  // ---- one site's choices: each its own, or the general switch's
  const sheet = {
    site: "",
    open(site) {
      if (!this.dialog) Object.assign(this, panel("sites-sheet", () => this.close()));
      this.site = site;
      this.draw();
      if (!this.dialog.open) this.dialog.showModal();
    },
    draw() {
      const row = data.sites.find((r) => r.site === this.site);
      if (!row) return this.close();
      // Drawn again after each change made in it: the control that was used has the keys again, or Done once it is gone.
      const used = this.dialog.contains(document.activeElement) && document.activeElement;
      this.badge.replaceWith((this.badge = mark(row)));
      this.title.textContent = row.name;
      this.under.replaceChildren(stateOf(row), " ", [line(row), row.saved && t.saved].filter(Boolean).join(" · "));
      this.under.hidden = false;
      const nodes = [];
      const group = el("div", "setup-options");
      for (const name of ["here", "task", "background", "auto"]) {
        const one = kit.switchRow(`site-${name}`, t.choices[name].name, t.choices[name].help, async (box) => {
          if (!(await agreed(name, box, paI18n.t("setup_privacy.feedAsk")))) return;
          if (!(await change({ op: "choose", site: row.site, name, on: box.checked }))) box.checked = !box.checked;
        });
        one.row.classList.add("sites-choice");
        one.box.checked = name === "auto" ? row.auto === "always" : row[name];
        if (name === "background" && row.stopped) one.words.append(el("p", "setup-option-now", t.stopped));
        const source = el("p", "setup-option-text sites-choice-source");
        if (row.own.includes(name)) {
          const back = el("button", "sites-follow", t.follow);
          back.type = "button";
          // The choice goes back to the general one, and its link with it.
          back.addEventListener("click", async () => {
            one.box.focus();
            await change({ op: "follow", site: row.site, name });
          });
          source.append(el("span", "", t.own), back);
        } else {
          source.textContent = row.guarded && GUARDED.includes(name) ? t.guarded : t.follows;
        }
        one.words.append(source);
        group.append(one.row);
      }
      nodes.push(el("p", "sites-label", t.allowTitle), group);
      // What the person chose Always allow for on this site, each taken back here.
      if (row.allowed.length) {
        const allowed = el("div", "setup-options");
        for (const kind of row.allowed) {
          const off = button("places-btn-secondary places-btn-quiet places-btn-sm", t.allowedOff, async () => {
            const done = await busy(off, () => call("browser/allowed", { site: row.site, kind, on: false }));
            if (done) load();
          });
          allowed.append(kit.optionRow(t.allowedKind[kind] || kind, "", off).row);
        }
        nodes.push(el("p", "sites-label", t.allowedTitle), allowed, el("p", "setup-help", t.allowedNote));
      }
      this.body.replaceChildren(...nodes);
      const act = row.state === "in"
        ? button("places-btn-secondary", t.signOut, () => signOut(row, act))
        : button("places-btn-secondary", t.signIn, () => {
          this.close();
          signIn({ url: row.home }, act);
        });
      this.foot.replaceChildren(act, el("span", "places-gap"), button("places-btn-primary", t.done, () => this.close()));
      if (used && !used.isConnected) (document.getElementById(used.id) || this.foot.lastChild).focus();
    },
    close() {
      const site = this.site;
      this.site = "";
      if (this.dialog?.open) this.dialog.close();
      // The row it opened from may have been drawn anew meanwhile.
      list.querySelector(`[data-site="${CSS.escape(site)}"] button`)?.focus({ preventScroll: true });
    },
  };

  async function load() {
    try {
      data = await call("signins");
      say("");
      paint();
    } catch {
      say(t.unavailable);
    }
  }

  function mount(root, setupKit, head) {
    kit = setupKit;
    ctx = kit.ctx;
    t = paI18n.words("sites");
    add = button("places-btn-primary sites-open", t.add, () => data && picker.open(), PLUS);
    add.hidden = true;
    head.append(el("p", "setup-section-hint", t.about), add);
    said = el("div", "places-alert");
    said.setAttribute("role", "alert");
    said.hidden = true;
    const stage = kit.stage("sites");
    waitLine = el("p", "sites-wait");
    waitLine.setAttribute("role", "status");
    waitLine.append(el("span", "sites-wait-turn"), el("span"));
    waitLine.hidden = true;
    freshLine = el("p", "sites-wait");
    freshLine.setAttribute("role", "status");
    freshLine.hidden = true;
    list = el("div", "sites-list");
    empty = el("div", "sites-empty");
    empty.hidden = true;
    stage.append(waitLine, freshLine, list, empty);
    general = generalSwitches();
    const defaults = kit.card(t.generalTitle);
    const rows = el("div", "setup-options");
    rows.append(...Object.values(general).map((one) => one.row));
    defaults.append(el("p", "setup-help", t.generalAbout), rows);
    root.append(said, stage, defaults, buildKept());
    // Back to the window after signing in elsewhere in it: the list as it is now.
    document.addEventListener("visibilitychange", () => !document.hidden && data && load());
  }

  window.paSites = { mount, show: load };
})();
