"use strict";
// Settings › Skills and connectors › Connectors: the person's MCP servers (/api/mcp, connectors/mcp_hub.py) and the connector
// market (/api/mcp/market, connectors/mcp_market.py), one list, searched at the top. Installed: a row each, with its switch
// or with what waits for the person, which opens to the server in full: how it stands and what to do next, its pinned version
// and updates, its values (names only: a saved value never comes back) and its tools each asking, always allowed or never.
// Available: a short list chosen for the app, and beyond it the official MCP Registry searched by name; a press installs one
// where nothing is to be filled in and no program is started, and opens it with its form and the exact command for the rest.
// Under them one to add by hand: a pasted configuration, or those other apps keep. A local program starts only once the
// person allows its exact command; every tool asks on a card in the chat first.
// Market entries are data from the network: every string goes on the page as text, never as markup.
// Its words are the setup_tools namespace of the locales.
(() => {
  const MAX_FILE = 200_000;
  // A saved secret's reference in an address, as the page shows it.
  const HIDDEN = /\$\{MIBO_MCP_[A-Z0-9_]+\}/g;
  // The forms a paste may take: code, the same in every language.
  const PASTE_EXAMPLE = ['{"mcpServers": {"time": {"command": "uvx", "args": ["mcp-server-time"]}}}',
    "https://mcp.example.com/mcp", "uvx mcp-server-time", "claude mcp add --transport http example https://mcp.example.com/mcp"].join("\n");
  // A server that waits for the person: its row says so in its switch's place.
  const WAITS = new Set(["waiting", "declined", "signin", "failed"]);

  window.paSetup.part("tools", (kit) => {
    const { el, link, fact, ctx } = kit;
    const t = kit.words("setup_tools");
    // A line with a count in it, in the language's plural form.
    const counted = (key, count) => paI18n.t(`setup_tools.${key}`, { count });
    const node = el("div", "setup-section-tools");
    let view = null;
    let market = null;
    let timer = null;
    // What stands in the list's place: null for the list itself, else {server: its name} or {entry: a market entry}.
    let at = null;

    // ================================================================ the list

    const { box: search, field: typed } = kit.searchField(t.search);
    const page = el("div", "skm-page");
    const detail = el("div", "skm-page skm-detail");
    detail.hidden = true;
    // What was just done, or how many a search leaves, for a screen reader.
    const heard = el("p", "setup-heard");
    heard.setAttribute("role", "status");
    node.append(page, detail, heard);

    const notes = el("div");
    const listError = kit.errorLine();
    const updateAll = kit.button("setup-button-link", "", () => updateEvery());
    const installed = kit.card(t.installedTab, updateAll);
    const list = el("div", "setup-options skm-list");
    installed.append(list);
    const available = kit.group(t.available);
    const grid = available.querySelector(".setup-options");
    grid.classList.add("skm-grid");
    const registry = el("div");
    const none = el("p", "skm-none");
    for (const one of [installed, available, none]) one.hidden = true;

    // By hand: a configuration, an address or a command, for a server the market does not have, or those of other apps.
    const addFold = kit.fold(t.addTitle);
    addFold.node.classList.add("skm-add");
    const paste = el("textarea", "setup-input setup-textarea");
    paste.spellcheck = false;
    paste.placeholder = PASTE_EXAMPLE;
    paste.setAttribute("aria-label", t.addTitle);
    const picker = el("input");
    picker.type = "file";
    picker.hidden = true;
    picker.accept = ".json,application/json";
    const addButton = kit.button("setup-button-sm", t.add, () =>
      paste.value.trim() ? adding(addButton, { add: paste.value }) : paste.focus());
    const pickButton = kit.button("setup-button-sm", t.pickFile, () => picker.click());
    const importOpen = kit.button("setup-button-sm", t.importOpen, () => lookElsewhere());
    const addRow = el("div", "setup-acts");
    addRow.append(addButton, pickButton, importOpen, picker);
    const addError = kit.errorLine();
    const addDone = el("p", "setup-help", t.added);
    addDone.hidden = true;
    const found = el("div", "setup-part");
    found.hidden = true;
    addFold.body.append(el("p", "setup-help", t.addText), el("p", "setup-help", paI18n.t("connectors_page.addTrust")), paste,
      el("p", "setup-help", t.secretNote), addRow, addError, addDone, found);

    // The record, once a tool was called.
    const record = kit.fold(t.logFold);
    const logList = el("div", "setup-shell-log");
    const clear = kit.button("setup-button-sm", t.logClear, clearLog);
    const logError = kit.errorLine();
    record.body.append(logList, clear, logError);
    record.node.addEventListener("toggle", () => {
      if (record.node.open) loadLog();
    });
    record.node.hidden = true;
    const more = kit.group("", addFold.node, record.node);
    page.append(notes, listError, installed, available, registry, none, more);

    const query = () => typed.value.trim();
    // The registry is asked once the typing stops.
    const askRegistry = paKit.debounce(searchRegistry, 450);
    typed.addEventListener("input", () => {
      renderList();
      askRegistry();
    });

    const markOf = (one) => window.paEntryMarks.connector(one?.name);
    // The market's entry a server was installed from.
    const entryOf = (row) => market?.servers.find((one) => one.installed === row.name);
    const runsOf = (row) => (row.kind === "program" ? row.command : row.url.replace(HIDDEN, "…"));
    const nameOf = (row) => (entryOf(row) ? paI18n.pick(entryOf(row).title) : row.name);
    // What a search reads of an entry: its names, uses in every language, tags and publisher (kit.match ranks it).
    const textOf = (one) =>
      [one.name, one.id, ...Object.values(one.title), ...Object.values(one.about), one.publisher, ...one.tags].join(" ");

    // An installed server's row: its switch, or how it stands where it waits for the person; an update is said in its line.
    function serverRow(row) {
      const one = entryOf(row);
      const name = nameOf(row);
      let end;
      if (WAITS.has(row.state)) {
        end = kit.entryValue(t.pill[row.state]);
        end.classList.toggle("skm-failed", row.state === "failed");
      } else {
        end = kit.toggle(`mcp-${row.name}`, kit.fill(t.enable, { name }), async (box) => {
          // One the app refused goes back.
          if (!(await change({ server: row.name, disabled: !box.checked }))) box.checked = !row.disabled;
        });
        end.checked = !row.disabled;
      }
      const node = kit.entryRow({ mark: markOf(one), name, end, open: () => go({ server: row.name }),
        hint: row.latest ? kit.fill(t.updateReady, { v: row.latest }) : one ? paI18n.pick(one.about) : runsOf(row) });
      node.dataset.server = row.name;
      return node;
    }
    // One press installs an entry that asks for nothing and starts nothing here; the rest open, to be filled in or their
    // command seen. One outside the chosen list opens too, as its publisher is to be looked at.
    const plain = (one) => one.reviewed && !one.sync && one.ways[0].kind === "remote" && !one.ways[0].inputs.length;
    function entryRow(one) {
      const name = paI18n.pick(one.title);
      const open = () => go({ entry: one });
      const press = kit.button("setup-button-sm", t.install, () => (plain(one) ? install(one, 0, {}, press) : open()));
      press.setAttribute("aria-label", `${t.install} ${name}`);
      const row = kit.entryRow({ mark: markOf(one.reviewed && one), name, hint: paI18n.pick(one.about), end: press, open });
      row.dataset.entry = one.id;
      return row;
    }

    // The installed rows are drawn anew only where something changed, and not under a press; the control that had the keys
    // keeps them. True while they wait to be let go.
    let drawn = "";
    function drawInstalled(rows) {
      const json = JSON.stringify([rows.map((row) => ({ ...row, retry_in: 0 })), Boolean(market)]);
      if (json === drawn) return false;
      if (list.matches(":active")) return true;
      drawn = json;
      const held = list.contains(document.activeElement) && document.activeElement;
      const name = held && held.closest(".skm-entry").dataset.server;
      const which = held && held.classList.contains("skm-open") ? ".skm-open" : "input, .skm-open";
      list.replaceChildren(...rows.map(serverRow));
      if (held) (rowOf("server", name)?.querySelector(which) || typed).focus();
      return false;
    }
    const rowOf = (key, value) => [...page.querySelectorAll(".skm-entry")].find((row) => row.dataset[key] === value);
    function renderList() {
      detail.hidden = true;
      page.hidden = false;
      const q = query();
      const mine = view ? kit.match(view.servers, (row) => [row.name, runsOf(row), entryOf(row) ? textOf(entryOf(row)) : ""].join(" "), q)
        .map((row) => row.one) : [];
      installed.hidden = !mine.length;
      const waits = drawInstalled(mine);
      updateAll.hidden = !view?.updates;
      kit.relabel(updateAll, counted("updateAll", view?.updates || 0));
      const rows = market ? kit.match(market.servers.filter((one) => !one.installed), textOf, q).map((row) => row.one) : [];
      const focused = grid.contains(document.activeElement) && document.activeElement;
      const entry = focused && focused.closest(".skm-entry").dataset.entry;
      grid.replaceChildren(...rows.map(entryRow));
      if (focused) (rowOf("entry", entry)?.querySelector(focused.classList.contains("skm-open") ? ".skm-open" : ".setup-button") || typed).focus();
      available.hidden = !rows.length;
      more.hidden = Boolean(q);
      none.hidden = !q || !market || mine.length + rows.length > 0;
      none.textContent = none.hidden ? "" : kit.fill(t.noMatch, { q });
      if (q && market) heard.textContent = none.textContent || counted("count", mine.length + rows.length);
      return waits;
    }

    // Beyond the chosen list: the official registry, by name, for a Latin word of three letters or more (its least).
    let asked = "";
    async function searchRegistry() {
      const q = query();
      asked = q;
      if (q.length < 3 || !/^[\x20-\x7e]+$/.test(q)) return registry.replaceChildren();
      const tell = (said, rows = []) => {
        const part = rows.length ? kit.group(t.registryTitle, ...rows) : kit.card();
        part.append(said);
        registry.replaceChildren(part);
      };
      tell(el("p", "setup-under", t.registryLoading));
      try {
        const rows = (await ctx.api(`mcp/market/search?q=${encodeURIComponent(q)}`)).servers;
        if (asked === q) tell(el("p", "setup-under", rows.length ? t.registryNote : kit.fill(t.registryNone, { q })), rows.map(entryRow));
      } catch (error) {
        if (asked !== q) return;
        const said = kit.errorLine();
        kit.failed(said, error, t);
        tell(said);
      }
    }

    // ---- A page opened from the list, and the way back from it: the keys go to its name, and to its row again.
    const detailError = kit.errorLine();
    // Where a failure is said: on the page that is open.
    const line = () => (at ? detailError : listError);
    function go(to) {
      at = to;
      shown = null;
      page.hidden = true;
      detail.hidden = false;
      detailError.hidden = true;
      if (at.server) openServer();
      else renderEntry(at.entry);
      node.closest(".setup-page").parentElement.scrollTo({ top: 0 });
      detail.querySelector("h1").focus({ preventScroll: true });
    }
    function leave() {
      const was = at;
      at = null;
      render();
      (was.server ? rowOf("server", was.server) : rowOf("entry", was.entry.id))?.querySelector(".skm-open").focus();
    }

    // ---- Talking to the page.
    // Whether `what` was changed; `sent`: the field whose value went, emptied once it is kept.
    async function change(what, under = line(), sent = null) {
      under.hidden = true;
      try {
        view = await ctx.api("mcp", what);
        if (sent) sent.value = "";
        render(true);
        return true;
      } catch (error) {
        kit.failed(under, error, t);
        return false;
      }
    }
    // The market's answer carries both views as they now are.
    function took(value) {
      view = value.view;
      market = value.market;
    }

    async function adding(press, what) {
      addError.hidden = addDone.hidden = true;
      const label = press.textContent;
      kit.busy(press, true, t.adding);
      if (await change(what, addError)) {
        addDone.hidden = false;
        paste.value = "";
      }
      kit.busy(press, false, label);
    }
    picker.addEventListener("change", async () => {
      const file = picker.files[0];
      picker.value = "";
      if (!file) return;
      if (file.size > MAX_FILE) return kit.failed(addError, new Error("file_too_large"), t);
      adding(pickButton, { add: await file.text() });
    });

    async function load() {
      try {
        view = await ctx.api("mcp");
        listError.hidden = true;
        render();
      } catch (error) {
        kit.failed(listError, error, t);
      }
    }
    async function loadMarket() {
      try {
        market = await ctx.api("mcp/market");
        if (!at) renderList();
      } catch (error) {
        kit.failed(listError, error, t);
      }
    }
    // The list, or the server open, as they now are; `pressed`: after a change asked for here.
    function render(pressed = false) {
      notes.replaceChildren();
      if (view.elevated) notes.append(el("p", "setup-error", t.elevated));
      if (view.bad.length) notes.append(el("p", "setup-error", kit.fill(t.bad, { names: paI18n.list(view.bad) })));
      const gone = at?.server && !serverAt();
      const held = detail.contains(document.activeElement);
      if (gone) at = null;
      const waits = at?.server ? drawServer(pressed) : at ? false : renderList();
      if (gone && held) typed.focus();
      // While one is starting or about to retry, or a row waits to be drawn, the page asks again.
      clearTimeout(timer);
      const fetching = Object.values(view.runtimes).some((r) => r.state === "fetching");
      if ((fetching || waits || view.servers.some((row) => row.state === "starting" || row.state === "signing_in" || row.retry_in)) && !node.closest("[hidden]"))
        timer = setTimeout(load, 2000);
    }

    async function updateEvery() {
      listError.hidden = true;
      kit.busy(updateAll, true);
      try {
        const value = await ctx.api("mcp/market", { update_all: true });
        took(value);
        if (value.updates.updated.length) heard.textContent = t.updated;
        const failed = Object.keys(value.updates.failed);
        listError.textContent = kit.fill(t.updatesFailed, { names: paI18n.list(failed) });
        listError.hidden = !failed.length;
      } catch (error) {
        kit.failed(listError, error, t);
      } finally {
        kit.busy(updateAll, false);
        render();
      }
    }

    // ================================================================ a server in full

    // A runtime Mibo can fetch, as the page says it: its release, size in MB and source.
    function runtime(row) {
      const r = view.runtimes[row.need];
      return { ...r, size: Math.round(r.size / 1048576) };
    }
    // A saved value as its field is labelled.
    const fieldOf = (value) => (value.kind === "url" ? t.addressKey : value.name);
    // The server answered 401 or 403 to a key or token saved here: that value, not the address, is to be put right.
    const keyRefused = (row) => row.error === "http" && ["401", "403"].includes(row.detail) && row.values.length > 0;
    // An address that did not answer as an MCP server: a key in it that is not taken is often said that way.
    const notServer = (row) => row.error === "protocol" && row.kind === "address";

    function stateLine(row) {
      if (row.need) {
        const r = runtime(row);
        if (r.state === "fetching") return kit.fill(t.runtimeGetting, r);
        return [t.runtimeErrors[r.error], kit.fill(t.runtimeNeed, r)].filter(Boolean).join(t.sentenceSep);
      }
      if (row.state === "signin") return [t.signinEnd[row.detail], t.state.signin].filter(Boolean).join(t.sentenceSep);
      if (row.state !== "failed") return t.state[row.state] || "";
      if (keyRefused(row)) return t.errors_state.key;
      if (notServer(row)) return t.errors_state.protocolAddress;
      const what = row.error === "missing_value"
        ? paI18n.list(row.values.filter((value) => !value.set).map(fieldOf)) || row.detail : row.command.split(" ")[0];
      return kit.fill(t.errors_state[row.error] || t.errors_state.other, { what });
    }

    // The server as it stands, in groups, and `now(row)`: how it stands said in place, in a page left as it is.
    function serverView(row) {
      const act = (what, sent = null) => change(what, detailError, sent);
      const node = el("div", "skm-page");
      node.dataset.server = row.name;
      const { row: state, words, about } = kit.optionRow("", "");
      const soon = el("p", "setup-option-text");
      words.append(soon);
      const now = (row) => {
        words.firstChild.textContent = t.pill[row.state] || row.state;
        words.firstChild.classList.toggle("skm-failed", row.state === "failed");
        about.textContent = stateLine(row);
        about.hidden = !about.textContent;
        soon.hidden = !(row.state === "failed" && !row.need && row.retry_in);
        soon.textContent = soon.hidden ? "" : kit.fill(t.retryIn, { s: row.retry_in });
      };
      now(row);
      // What to do now; what it runs is read whole while the person is asked to allow it.
      const add = (cls, text, run) => state.append(kit.button(`${cls} setup-button-sm`, text, run));
      const asks = row.state === "waiting" || row.state === "declined";
      if (asks) words.append(el("code", "setup-command", runsOf(row)));
      if (row.state === "waiting") add("", t.no, () => act({ start: row.name, answer: "no" }));
      if (asks) add("setup-button-primary", row.state === "declined" ? t.allowAgain : t.once, () => act({ start: row.name, answer: "once" }));
      if (row.state === "signin") add("setup-button-primary", t.signin, () => act({ signin: row.name, lang: kit.lang }));
      if (row.state === "signing_in") {
        if (row.signin_url) {
          const open = el("p", "setup-option-text");
          open.append(link(t.signinOpen, row.signin_url));
          words.append(open);
        }
        add("", t.signinCancel, () => act({ signin_cancel: row.name }));
      }
      if (row.state === "connected" && row.signed_in) add("", t.signout, () => signOut(row));
      // A missing npx or uvx: one press downloads Node.js or uv (connectors/runtimes.py), and the server goes on by itself.
      if (row.need && runtime(row).state !== "fetching")
        add("setup-button-primary", kit.fill(t.runtimeGet, runtime(row)), () => act({ runtime: row.need }));
      if (row.state === "failed" && !row.need) add("", t.retry, () => act({ retry: row.name }));

      const on = kit.switchRow(`mcp-on-${row.name}`, kit.fill(t.enable, { name: nameOf(row) }), "", async (box) => {
        // One the app refused goes back: the page, unchanged, is not drawn again.
        if (!(await act({ server: row.name, disabled: !box.checked }))) box.checked = !row.disabled;
      });
      on.box.checked = !row.disabled;
      const first = kit.group("", state, on.row, ...valueRows(row, act), ...appRows(row, act), ...toolRows(row, act),
        ...outputRow(row));
      if (row.cut) first.append(el("p", "setup-under", kit.fill(t.cut, { n: row.cut })));
      const runs = asks ? [] : [row.kind === "program"
        ? fact(t.runs, el("code", "setup-command", runsOf(row)), kit.fill(t.folder, { path: row.folder }), row.always_start && t.alwaysStart)
        : fact(t.ways.remote, runsOf(row))];
      const off = kit.button("setup-button-sm", t.removeOk, () => removeServer(row));
      node.append(first, kit.group("", ...runs, ...versionRow(row)),
        kit.group("", kit.optionRow(kit.fill(t.remove, { name: nameOf(row) }), "", off).row));
      return { node, now };
    }
    function versionRow(row) {
      if (!row.version && !row.unpinned) return [];
      const go = kit.button("setup-button-sm", t.update, async () => {
        kit.busy(go, true, t.updating);
        try {
          took(await ctx.api("mcp/market", { update: row.name }));
          heard.textContent = t.updated;
          render(true);
        } catch (error) {
          kit.busy(go, false, t.update);
          kit.failed(detailError, error, t);
        }
      });
      return [kit.optionRow(row.version ? kit.fill(t.version, { v: row.version }) : t.unpinned,
        row.latest && kit.fill(t.updateReady, { v: row.latest }), row.latest ? go : null).row];
    }
    function outputRow(row) {
      if (row.state !== "failed" || row.need || !row.detail || ["missing_value", "not_found"].includes(row.error) || keyRefused(row)) return [];
      const out = kit.fold(t.output);
      out.body.append(paKit.scrolls(el("pre", "setup-shell-pre", row.detail)));
      return [out.node];
    }
    // Saved values: the names only; a new value may be written, never read back.
    function valueRows(row, act) {
      if (!row.values.length) return [];
      const fold = kit.fold(t.values);
      fold.node.open = row.error === "missing_value" || keyRefused(row) || notServer(row);
      fold.body.append(...row.values.map((value) => {
        const input = kit.input();
        input.type = "password";
        input.placeholder = value.set ? t.valueSet : t.valueMissing;
        input.setAttribute("aria-label", fieldOf(value));
        const save = kit.button("setup-button-sm", t.valueSave, () =>
          input.value.trim() ? act({ value: { server: row.name, kind: value.kind, name: value.name, value: input.value } }, input)
            : input.focus());
        const line = el("div", "setup-shell-add");
        line.append(input, save);
        return kit.field(fieldOf(value), line).wrap;
      }));
      return [fold.node];
    }
    // A remote server's own sign-in app, for a service with no automatic registration (Claude Code's --client-id,
    // --client-secret and --callback-port): the secret goes to the credential store and is never shown again.
    function appRows(row, act) {
      if (!row.oauth) return [];
      const fold = kit.fold(t.appTitle);
      fold.node.open = Boolean(row.oauth.client_id) || (row.state === "signin" && row.detail === "registration");
      const client = kit.input();
      client.value = row.oauth.client_id;
      const secret = kit.input();
      secret.type = "password";
      secret.placeholder = row.oauth.secret ? t.valueSet : t.appOptional;
      const port = kit.input();
      port.inputMode = "numeric";
      port.value = row.oauth.port || "";
      port.placeholder = t.appOptional;
      const save = kit.button("setup-button-sm", t.valueSave, () => act({ oauth: { server: row.name,
        client_id: client.value.trim(), client_secret: secret.value, callback_port: Number(port.value.trim()) || 0 } }, secret));
      const acts = el("div", "setup-acts");
      acts.append(save);
      fold.body.append(el("p", "setup-help", t.appText), kit.field(t.appClient, client).wrap,
        kit.field(t.appSecret, secret).wrap, kit.field(t.appPort, port, kit.fill(t.appPortHelp, { url: "http://localhost:PORT/callback" })).wrap,
        acts);
      return [fold.node];
    }
    // Its tools in two groups (Claude's connectors): those marked read-only run without asking, each may be set
    // to ask every time or never; those that write or delete are set at once to auto review, ask every time ("Needs approval") or
    // never, and each also to always, except a tool marked destructive or one that pays, deletes or changes an
    // account (mcp_floor.hard), which asks every time. Each choice is a row of the permission rules (safety/rules.py).
    function toolRows(row, act) {
      if (!row.tools.length) return [];
      const fold = kit.fold(t.tools);
      fold.value(row.tools.length.toLocaleString(paI18n.locale));
      const modes = (left) => ["auto", "always", "ask", "never"].filter((mode) => !left || mode !== "always").map((mode) => [mode, t.mode[mode]]);
      const pick = (name, options, value, changed) => {
        const select = kit.select(kit.fill(t.modeLabel, { name }), options, changed);
        select.value = value;
        return select;
      };
      for (const group of ["read", "write"]) {
        const tools = row.tools.filter((tool) => tool.group === group);
        if (!tools.length) continue;
        const read = group === "read";
        const name = counted(read ? "groupRead" : "groupWrite", tools.length);
        const rows = el("div", "setup-options");
        rows.append(kit.optionRow(name, read ? t.groupReadText : t.groupWriteText, read ? null
          : pick(name, modes(true), row.write, (mode) => act({ group: { server: row.name, group, mode } }))).row);
        for (const tool of tools) {
          const marks = paI18n.list([tool.hard ? t.hardHint : tool.requires_interaction ? paI18n.t("connectors_page.askEvery")
            : tool.destructive ? t.destructiveHint : "",
            tool.changed ? t.changed : ""].filter(Boolean));
          const line = kit.optionRow(tool.title || tool.name, tool.description, pick(tool.name, modes(read || tool.destructive),
            read && tool.mode === "always" ? "auto" : tool.mode, (mode) => act({ tool: { server: row.name, tool: tool.name, mode } })));
          line.words.title = tool.name;
          if (marks) line.words.append(el("p", "setup-option-text", marks));
          rows.append(line.row);
        }
        fold.body.append(rows);
      }
      return [fold.node];
    }

    // The server open as drawn: {json, node, now}.
    let shown = null;
    const serverAt = () => view.servers.find((row) => row.name === at.server);
    const presses = (node) => [...node.querySelectorAll("button, input, select, summary, a")];
    const called = (one) => one.getAttribute("aria-label") || one.textContent;
    const typedIn = (node) => [...node.querySelectorAll("input[type=password]")].filter((input) => input.value);
    const foldName = (fold) => fold.querySelector(".setup-fold-name").textContent;
    // Not replaced under a press, nor under the field or list someone is in or a field left with a value typed.
    const held = (node) => node.matches(":active") || typedIn(node).length > 0
      || (node.contains(document.activeElement) && document.activeElement.matches("input[type=password], select"));
    function openServer() {
      const row = serverAt();
      detail.replaceChildren(...kit.entryTop({ back: t.back, leave, mark: markOf(entryOf(row)), name: nameOf(row),
        by: [entryOf(row) && paI18n.pick(entryOf(row).about)] }), detailError);
      drawServer(true);
    }
    // Drawn anew where something changed, with the folds the person opened, what they typed and the focus; one unchanged
    // stays, its countdown said in it. True while it waits to be let go.
    function drawServer(pressed) {
      const row = serverAt();
      const json = JSON.stringify([{ ...row, retry_in: Boolean(row.retry_in) }, view.runtimes[row.need]]);
      if (shown && !pressed && (shown.json === json || held(shown.node))) {
        shown.now(row);
        return shown.json !== json;
      }
      const was = shown?.node;
      shown = { json, ...serverView(row) };
      if (!was) return detail.append(shown.node);
      const opened = new Set([...was.querySelectorAll("details[open]")].map(foldName));
      for (const fold of shown.node.querySelectorAll("details")) fold.open ||= opened.has(foldName(fold));
      const fields = [...shown.node.querySelectorAll("input[type=password]")];
      for (const old of typedIn(was)) {
        const same = fields.find((input) => called(input) === called(old));
        if (same) same.value = old.value;
      }
      const n = presses(was).indexOf(document.activeElement);
      const name = n < 0 ? "" : called(document.activeElement);
      was.replaceWith(shown.node);
      if (n < 0) return false;
      // The same control: in its place, else by its name, else the first.
      const all = presses(shown.node);
      const same = all.filter((one) => called(one) === name);
      (same.includes(all[n]) ? all[n] : same[0] || all[0]).focus({ preventScroll: true });
      return false;
    }

    // Signing out ends the access at the server first; a server that did not confirm it is said once.
    async function signOut(row) {
      if (await change({ signout: row.name }) && view.revoked === false) detail.append(el("p", "setup-help", t.notRevoked));
    }
    async function removeServer(row) {
      const sure = await ctx.confirm({ title: kit.fill(t.removeAsk, { name: nameOf(row) }), text: t.removeText, ok: t.removeOk, danger: true });
      if (sure && await change({ remove: row.name })) loadMarket();
    }

    // ================================================================ servers other apps keep for this account

    // Read only on the press.
    async function lookElsewhere() {
      addError.hidden = addDone.hidden = found.hidden = true;
      kit.busy(importOpen, true, t.importLooking);
      try {
        const answer = await ctx.api("mcp/market", { apps: true });
        renderFound(answer.found, paI18n.list(answer.apps));
      } catch (error) {
        kit.failed(addError, error, t);
      } finally {
        kit.busy(importOpen, false, t.importOpen);
      }
    }
    function renderFound(rows, apps) {
      const chosen = new Set();
      const options = el("div", "setup-options");
      const press = kit.button("setup-button-primary setup-button-sm", counted("importGo", 0), () =>
        chosen.size ? importChosen([...chosen], press) : options.querySelector(".skm-check:enabled")?.focus());
      options.append(...rows.map((row, n) => {
        const why = row.problem ? t.importProblems[row.problem] || t.importProblems.tools_bad_snippet : row.have ? t.importHave : "";
        const facts = [row.app, row.values?.length ? counted("importValues", row.values.length) : "", row.off && t.importOff, row.taken && t.importTaken];
        const line = kit.switchRow(`mcp-import-${n}`, row.original || row.app, why || facts.filter(Boolean).join(" · "), (box) => {
          chosen[box.checked ? "add" : "delete"](row.key);
          kit.relabel(press, counted("importGo", chosen.size));
        });
        line.words.title = row.where || row.path;
        line.about.classList.toggle("skm-failed", Boolean(row.problem));
        // A tick each, not a switch: these are chosen, not turned on.
        line.box.className = "skm-check";
        line.box.removeAttribute("role");
        line.box.disabled = Boolean(why);
        return line.row;
      }));
      const acts = el("div", "setup-acts");
      acts.append(press);
      found.hidden = false;
      found.replaceChildren(el("p", "setup-help", kit.fill(rows.length ? t.importHelp : t.importNone, { apps })), ...(rows.length ? [options, acts] : []));
    }
    async function importChosen(keys, press) {
      addError.hidden = true;
      kit.busy(press, true, t.importing);
      try {
        const value = await ctx.api("mcp/market", { import: keys });
        took(value);
        found.hidden = true;
        render();
        importOpen.focus();
        heard.textContent = kit.fill(t.addedNames, { names: paI18n.list(value.added) });
      } catch (error) {
        kit.busy(press, false, counted("importGo", keys.length));
        kit.failed(addError, error, t);
      }
    }

    // ================================================================ an entry of the market in full, with its form

    // The one press goes on to the sign-in, and to the download of a runtime this device lacks (panels/tools.py). From the
    // entry's own page it leads to the server's.
    async function install(one, way, values, press) {
      line().hidden = true;
      kit.busy(press, true, t.installing);
      try {
        const value = await ctx.api("mcp/market", { install: one.id, skill: one.skill, way, values, signin: one.ways[way].signin, lang: kit.lang });
        took(value);
        const [name] = value.added;
        heard.textContent = kit.fill(t.installedDone, { name: paI18n.pick(one.title) });
        if (at) go({ server: name });
        render();
        if (!at) kit.onward(rowOf("server", name)?.querySelector("input, .skm-open"));
      } catch (error) {
        kit.busy(press, false, t.install);
        kit.failed(line(), error, t);
      }
    }

    let wayAt = 0;
    function renderEntry(one) {
      if (wayAt >= one.ways.length) wayAt = 0;
      detail.replaceChildren(...kit.entryTop({ back: t.back, leave, mark: markOf(one.reviewed && one), name: paI18n.pick(one.title), by: [one.publisher, one.id] }),
        detailError, el("p", "skm-lead", paI18n.pick(one.about)), ...(one.reviewed ? [] : [el("p", "setup-help", one.skill ? t.skillNote : t.registryNote)]),
        ...(one.sync ? syncForm(one) : installForm(one)));
    }

    // The fields, the press, and what is to be known before it.
    function form(fields, press, ...said) {
      const box = el("div", "setup-part");
      const acts = el("div", "setup-acts");
      acts.append(press);
      box.append(...fields, ...said.filter(Boolean).map((one) => el("p", "setup-help", one)), acts);
      return box;
    }
    function installForm(one) {
      const way = one.ways[wayAt];
      const facts = [];
      if (one.ways.length > 1) {
        const pickWay = kit.choices(t.way, one.ways.map((w, i) => [String(i), t.ways[w.kind]]), (value) => {
          wayAt = Number(value);
          renderEntry(one);
          kit.onward(detail.querySelector(".setup-segment[aria-checked=true]"));
        });
        pickWay.set(String(wayAt));
        facts.push(kit.optionRow(t.way, "", pickWay.group).row);
      } else if (way.kind !== "remote") facts.push(fact(t.way, t.ways[way.kind]));
      facts.push(fact(way.kind === "remote" ? t.ways.remote : t.runs, el("code", "setup-command", way.where)));
      const needed = market.runtimes[way.needs];
      const needs = [way.signin ? t.needsSignin : "",
        !needed ? "" : needed.have ? kit.fill(t.hasRuntime, needed)
          : needed.size ? kit.fill(t.needsRuntime, { ...needed, size: Math.round(needed.size / 1048576) }) : needed.title,
        way.inputs.some((row) => row.secret && row.required) ? t.needsKey : ""].filter(Boolean);
      facts.push(fact(t.needs, ...(needs.length ? needs : [t.needsNothing])));
      if (one.repo) facts.push(fact(t.source, link(one.repo.replace(/^https:\/\//, ""), one.repo)));
      if (one.licence) facts.push(fact(t.licence, one.licence));

      // One field per value the way asks for; secrets are typed and never shown again.
      const fields = way.inputs.map((row) => {
        const input = kit.input();
        if (row.secret) input.type = "password";
        if (row.default) input.placeholder = row.default;
        const help = [];
        const words = paI18n.pick(row.help);
        if (words && words !== row.name) help.push(el("span", "", words + " "));
        if (row.secret && one.get_key) help.push(link(t.getKey, one.get_key));
        // A field left blank takes its default, shown in it.
        const need = row.required && !row.default ? t.required : t.optional;
        const field = kit.field(kit.fill(t.fieldNeed, { name: paI18n.pick(row.label) || row.name, need }), input);
        if (help.length) field.help(help);
        input.addEventListener("input", () => field.error(""));
        return { row, field };
      });
      const go = kit.button("setup-button-primary", t.install, () => {
        const values = {};
        const missing = fields.filter(({ row, field }) => row.required && !row.default && !field.control.value.trim());
        for (const one of missing) one.field.error(t.errors.tools_required);
        if (missing.length) return missing[0].field.control.focus();
        for (const { row, field } of fields) values[row.id] = field.control.value;
        install(one, wayAt, values, go);
      });
      return [kit.group("", ...facts), form(fields.map((one) => one.field.wrap), go,
        way.inputs.some((row) => row.secret) && t.secretSaved, way.kind === "remote" ? t.remoteNote : t.localNote)];
    }

    // ModelScope: its access token, and the services turned on there brought in.
    function syncForm(one) {
      const input = kit.input();
      input.type = "password";
      const field = kit.field(t.syncToken, input);
      field.help([el("span", "", (market.synced ? t.syncSaved : "") + " "), ...(one.get_key ? [link(t.getKey, one.get_key)] : [])]);
      input.addEventListener("input", () => field.error(""));
      const done = el("p", "setup-help");
      done.hidden = true;
      const go = kit.button("setup-button-primary", t.syncGo, async () => {
        // A token saved before is used again when none is typed.
        if (!input.value.trim() && !market.synced) {
          field.error(t.errors.tools_required);
          return input.focus();
        }
        detailError.hidden = done.hidden = true;
        kit.busy(go, true, t.syncing);
        try {
          const value = await ctx.api("mcp/market", { modelscope: input.value });
          input.value = "";
          took(value);
          done.textContent = value.added.length ? counted("synced", value.added.length) : t.syncNone;
          done.hidden = false;
        } catch (error) {
          kit.failed(detailError, error, t);
        } finally {
          kit.busy(go, false, t.syncGo);
        }
      });
      return [form([el("p", "setup-help", t.syncText), field.wrap], go, t.secretSaved, t.remoteNote), done];
    }

    // ================================================================ the record

    function saidRow(row) {
      const what = row.tool ? `${row.server} · ${row.tool}` : row.server;
      const how = row.how && t.how[row.how] ? ` (${t.how[row.how]})` : "";
      return `${t.outcome[row.outcome] || row.outcome}${how} · ${what}`;
    }

    async function loadLog() {
      try {
        const { rows } = await ctx.api("mcp/log?n=60");
        record.node.hidden = !rows.length && !record.node.open;
        record.value(rows.length ? rows.length.toLocaleString(paI18n.locale) : "");
        logError.hidden = true;
        clear.hidden = !rows.length;
        if (!rows.length) return logList.replaceChildren(el("p", "setup-help", t.logNone));
        logList.replaceChildren(...rows.map((row) => {
          const item = el("div", "setup-shell-entry");
          const at = row.at ? new Date(row.at * 1000).toLocaleString(paI18n.locale) : "";
          item.append(el("p", "setup-option-name", saidRow(row)), el("p", "setup-help", at));
          if (row.args || row.out) {
            const more = kit.fold(t.output, true);
            more.body.append(paKit.scrolls(el("pre", "setup-shell-pre", [row.args, row.out].filter(Boolean).join("\n\n"))));
            item.append(more.node);
          }
          return item;
        }));
      } catch (error) {
        kit.failed(logError, error, t);
      }
    }

    async function clearLog() {
      const sure = await ctx.confirm({ title: t.logClearAsk, text: t.logClearText, ok: t.logClear, danger: true });
      if (!sure) return;
      try {
        await ctx.api("mcp/log", { clear: true });
        loadLog();
      } catch (error) {
        kit.failed(logError, error, t);
      }
    }

    // A server a market skill brings (setup/skills.js), by the skill's id and its own.
    async function carried(skill, id) {
      try {
        const one = (await ctx.api(`mcp/market/carried?skill=${encodeURIComponent(skill)}`)).servers.find((entry) => entry.id === id);
        return one && { ...one, skill };
      } catch (error) {
        kit.failed(listError, error, t);
        return null;
      }
    }

    // `place`: "market", "market/<entry id>" or "skill/<skill id>/<entry id>", as a link into this section names it.
    async function show(asked, place = "") {
      const [part, ...rest] = place.split("/");
      load();
      loadLog();
      await loadMarket();
      const one = part === "market" ? market?.servers.find((entry) => entry.id === rest.join("/"))
        : part === "skill" && await carried(rest.slice(0, 2).join("/"), rest.slice(2).join("/"));
      if (one) go(one.installed ? { server: one.installed } : { entry: one });
    }

    return { node, search, show };
  });
})();
