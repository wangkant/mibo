"use strict";
// Settings › Skills and connectors › Connectors: the person's MCP servers (/api/mcp, connectors/mcp_hub.py) and the connector
// market (/api/mcp/market, connectors/mcp_market.py), in two views like Skills. Installed: each server's state said plainly with
// what to do next, its pinned version and updates, its values (names only: a saved value never comes back),
// its tools each asking, always allowed or never, servers brought over from other apps, and pasting a
// configuration for one the market does not have. Market: a short list chosen for the app, searched here, the
// official MCP Registry searched by name beyond it, and a detail view whose form fills the entry in. A local
// program starts only once the person allows its exact command; every tool asks on a card in the chat first.
// Market entries are data from the network: every string goes on the page as text, never as markup.
// Its words are the setup_tools namespace of the locales.
(() => {
  const MAX_FILE = 200_000;
  // A saved secret's reference in an address, as the page shows it.
  const HIDDEN = /\$\{MIBO_MCP_[A-Z0-9_]+\}/g;
  // The three forms a paste may take: code, the same in every language.
  const PASTE_EXAMPLE = ['{"mcpServers": {"time": {"command": "uvx", "args": ["mcp-server-time"]}}}',
    "https://mcp.example.com/mcp", "uvx mcp-server-time"].join("\n");

  window.paSetup.part("tools", (kit) => {
    const { el, icon, link, fact } = kit;
    const t = kit.words("setup_tools");
    // A line with a count in it, in the language's plural form.
    const counted = (key, count) => paI18n.t(`setup_tools.${key}`, { count });
    const ctx = kit.ctx;
    const node = el("div", "setup-section-tools");
    let view = null;
    let market = null;
    let timer = null;
    let shown = "installed";
    const query = { text: "", category: "" };
    let detailOf = null;

    // ---- The two views
    const tabs = kit.choices(t.views, [["installed", t.installedTab], ["market", t.marketTab]], (value) => switchTo(value));
    const installedPane = el("div", "skm-pane");
    const marketPane = el("div", "skm-pane");
    node.append(installedPane, marketPane);

    // ================================================================ installed

    const toolbar = el("div", "skm-toolbar");
    const countLine = el("p", "skm-count");
    const updateAll = kit.button("setup-button-primary setup-button-sm", "", () => updateEvery());
    updateAll.hidden = true;
    const importOpen = kit.button("setup-button-secondary setup-button-sm", t.importOpen, () => lookElsewhere());
    const actions = el("div", "skm-toolbar-actions");
    actions.append(updateAll, importOpen);
    toolbar.append(countLine, actions);
    const installedNote = el("p", "setup-help");
    installedNote.setAttribute("role", "status");
    installedNote.hidden = true;

    const importCard = kit.card(t.importTitle);
    importCard.hidden = true;
    const importList = el("div", "setup-options");
    const importError = kit.errorLine();
    const importGo = kit.button("setup-button-primary setup-button-sm", counted("importGo", 0), () => importChosen());
    const importClose = kit.button("setup-button-ghost setup-button-sm", t.importClose, () => {
      importCard.hidden = true;
      importOpen.focus();
    });
    const importButtons = el("div", "skm-row-actions");
    importButtons.append(importGo, importClose);
    importCard.append(el("p", "setup-help", t.importHelp), importList, importError, importButtons);

    // With none yet: what to do about it, in the place of the count and the rows.
    const none = el("div", "skm-none");
    const noneActs = el("div", "setup-acts");
    noneActs.append(kit.button("setup-button-primary", t.marketTab, () => {
      switchTo("market");
      search.focus();
    }));
    none.append(el("p", "", t.none), noneActs);
    none.hidden = true;
    const notes = el("div");
    const list = el("div", "setup-options skm-list");
    const listError = kit.errorLine();

    // Pasting: a configuration, an address or a command, for a server the market does not have.
    const addFold = kit.fold(t.addTitle);
    addFold.node.classList.add("skm-add");
    const more = el("div", "setup-options");
    const paste = el("textarea", "setup-input setup-textarea");
    paste.spellcheck = false;
    paste.placeholder = PASTE_EXAMPLE;
    paste.setAttribute("aria-label", t.addTitle);
    const picker = el("input");
    picker.type = "file";
    picker.hidden = true;
    picker.accept = ".json,application/json";
    const addButton = kit.button("setup-button-primary setup-button-sm", t.add, () =>
      paste.value.trim() ? adding(addButton, { add: paste.value }) : paste.focus());
    const pickButton = kit.button("setup-button-secondary setup-button-sm", t.pickFile, () => picker.click());
    const addRow = el("div", "setup-acts");
    addRow.append(addButton, pickButton, picker);
    const addError = kit.errorLine();
    const addDone = el("p", "setup-help", t.added);
    addDone.hidden = true;
    addFold.body.append(el("p", "setup-help", t.addText), el("p", "setup-help", paI18n.t("connectors_page.addTrust")), paste,
      el("p", "setup-fine", t.secretNote), addRow, addError, addDone);

    // The record.
    const record = kit.fold(t.logFold_zero);
    const logList = el("div", "setup-shell-log");
    const clear = kit.button("setup-button-secondary setup-button-sm", t.logClear, clearLog);
    const logError = kit.errorLine();
    record.body.append(logList, clear, logError);
    record.node.addEventListener("toggle", () => {
      if (record.node.open) loadLog();
    });
    more.append(addFold.node, record.node);
    installedPane.append(el("p", "setup-section-hint", t.hint), none, toolbar, installedNote, importCard, notes, list, listError, more);

    // ---- Talking to the page.
    // `name`: the server whose row was pressed, drawn afresh with the answer; `sent`: the field whose value went, emptied
    // once it is kept.
    async function change(what, line = listError, name = "", sent = null) {
      line.hidden = true;
      try {
        view = await ctx.api("mcp", what);
        if (sent) sent.value = "";
        render(name);
        return true;
      } catch (error) {
        kit.failed(line, error, t);
        return false;
      }
    }

    // The market's answer carries both views as they now are.
    function took(value, name = "") {
      view = value.view;
      market = value.market;
      render(name);
      if (shown === "market") renderMarket();
    }

    function said(text) {
      installedNote.textContent = text;
      installedNote.hidden = !text;
    }

    async function adding(button, what) {
      addError.hidden = addDone.hidden = true;
      const label = button.querySelector(".setup-button-label").textContent;
      kit.busy(button, true, t.adding);
      if (await change(what, addError)) {
        addDone.hidden = false;
        paste.value = "";
      }
      kit.busy(button, false, label);
    }

    picker.addEventListener("change", async () => {
      const file = picker.files[0];
      picker.value = "";
      if (!file) return;
      if (file.size > MAX_FILE) return kit.failed(addError, new Error("file_too_large"), t);
      adding(pickButton, { add: await file.text() });
    });

    // ---- One server.
    // A runtime Mibo can fetch, as the page says it: its release, size in MB and source.
    function runtime(row) {
      const r = view.runtimes[row.need];
      return { ...r, size: Math.round(r.size / 1048576) };
    }

    function stateLine(row) {
      if (row.need) {
        const r = runtime(row);
        if (r.state === "fetching") return kit.fill(t.runtimeGetting, r);
        return [t.runtimeErrors[r.error], kit.fill(t.runtimeNeed, r)].filter(Boolean).join(t.sentenceSep);
      }
      if (row.state === "signin") return [t.signinEnd[row.detail], t.state.signin].filter(Boolean).join(t.sentenceSep);
      if (row.state === "connected") return counted("state.connected", row.tools.length);
      if (row.state !== "failed") return t.state[row.state] || "";
      const what = row.error === "missing_value" ? row.detail.replace(/MIBO_MCP_[A-Z0-9_]+/g, t.addressKey) : row.command.split(" ")[0];
      return kit.fill(t.errors_state[row.error] || t.errors_state.other, { what });
    }

    function versionLine(row) {
      const meta = el("div", "skm-meta");
      if (row.version) meta.append(el("span", "", kit.fill(t.version, { v: row.version })));
      if (row.unpinned) meta.append(el("span", "", t.unpinned));
      if (row.latest) {
        meta.append(el("span", "skm-badge skm-badge-new", kit.fill(t.updateReady, { v: row.latest })));
        const go = kit.button("setup-button-link", t.update, async () => {
          said("");
          kit.busy(go, true, t.updating);
          try {
            took(await ctx.api("mcp/market", { update: row.name }), row.name);
            said(t.updated);
          } catch (error) {
            kit.busy(go, false, t.update);
            kit.failed(listError, error, t);
          }
        });
        meta.append(go);
      }
      return meta.childElementCount ? meta : null;
    }

    // A server's row, and `now(row)`: how it stands said in place, in a row left as it is.
    function serverRow(row) {
      const box = el("div", "setup-option skm-row setup-mcp-server");
      const line = kit.errorLine();
      const act = (what, sent = null, under = line) => change(what, under, row.name, sent);
      box.dataset.server = row.name;
      const words = el("div", "setup-option-words");
      const title = el("p", "setup-option-name", row.name);
      const pill = el("span");
      title.append(pill);
      const stands = el("p", "setup-option-text");
      const retry = el("p", "setup-help");
      const now = (row) => {
        pill.className = `skm-state skm-state-${row.state}`;
        pill.textContent = t.pill[row.state] || row.state;
        stands.textContent = stateLine(row);
        retry.hidden = !(row.state === "failed" && !row.need && row.retry_in);
        retry.textContent = retry.hidden ? "" : kit.fill(t.retryIn, { s: row.retry_in });
      };
      now(row);
      words.append(title, stands);
      const on = el("input", "setup-switch");
      on.type = "checkbox";
      on.setAttribute("role", "switch");
      on.setAttribute("aria-label", kit.fill(t.enable, { name: row.name }));
      on.checked = !row.disabled;
      // One the app refused goes back: the row, unchanged, is not drawn again.
      on.addEventListener("change", async () => {
        if (!(await act({ server: row.name, disabled: !on.checked }, null, listError))) on.checked = !row.disabled;
      });
      const mark = el("span", "skm-mark skm-mark-sm");
      mark.append(icon("plug", "skm-mark-icon"));
      box.append(mark, words, on, kit.iconButton("setup-word-off", "cross", kit.fill(t.remove, { name: row.name }), () => removeServer(row)));
      // What it runs, or where it is: whole while the person is asked to allow it, else a line.
      const runs = row.kind === "program" ? row.command : row.url.replace(HIDDEN, "…");
      const asked = row.state === "waiting" || row.state === "declined";
      const command = el("code", asked ? "setup-command" : "skm-runs", runs);
      command.title = runs;
      words.append(command);
      const meta = versionLine(row);
      if (meta) words.append(meta);
      if (row.kind === "program") words.append(el("p", "setup-fine", kit.fill(t.folder, { path: row.folder })));
      if (row.cut) words.append(el("p", "setup-fine", kit.fill(t.cut, { n: row.cut })));
      if (row.always_start) words.append(el("p", "setup-fine", t.alwaysStart));
      // What to do now.
      const buttons = el("div", "setup-acts");
      const add = (cls, text, run) => buttons.append(kit.button(`${cls} setup-button-sm`, text, run));
      if (row.state === "waiting" || row.state === "declined") {
        add("setup-button-primary", row.state === "declined" ? t.allowAgain : t.once, () => act({ start: row.name, answer: "once" }));
        add("setup-button-secondary", t.always, () => act({ start: row.name, answer: "always" }));
        if (row.state === "waiting") add("setup-button-ghost", t.no, () => act({ start: row.name, answer: "no" }));
      }
      if (row.state === "signin") add("setup-button-primary", t.signin, () => act({ signin: row.name, lang: kit.lang }));
      if (row.state === "signing_in") {
        if (row.signin_url) {
          const where = el("p", "setup-help");
          where.append(link(t.signinOpen, row.signin_url));
          words.append(where);
        }
        add("setup-button-secondary", t.signinCancel, () => act({ signin_cancel: row.name }));
      }
      if (row.state === "connected" && row.signed_in) add("setup-button-secondary", t.signout, () => signOut(row, line));
      // A missing npx or uvx: one press downloads Node.js or uv (connectors/runtimes.py), and the server goes on by itself.
      if (row.need) {
        if (runtime(row).state !== "fetching")
          add("setup-button-primary", kit.fill(t.runtimeGet, runtime(row)), () => act({ runtime: row.need }));
      } else if (row.state === "failed") {
        words.append(retry);
        if (row.detail && row.error !== "missing_value" && row.error !== "not_found") {
          const out = kit.fold(t.output, true);
          out.body.append(el("pre", "setup-shell-pre", row.detail));
          words.append(out.node);
        }
        add("setup-button-secondary", t.retry, () => act({ retry: row.name }));
      }
      if (buttons.childElementCount) words.append(buttons);
      // Saved values: the names only; a new value may be written, never read back.
      if (row.values.length) {
        const fold = kit.fold(t.values, true);
        fold.node.open = row.error === "missing_value";
        for (const value of row.values) {
          const input = kit.input();
          input.type = "password";
          input.placeholder = t.valuePlaceholder;
          const label = value.kind === "url" ? t.addressKey : value.name;
          input.setAttribute("aria-label", label);
          const save = kit.button("setup-button-secondary setup-button-sm", t.valueSave, () =>
            input.value.trim() ? act({ value: { server: row.name, kind: value.kind, name: value.name, value: input.value } }, input)
              : input.focus());
          const r = kit.optionRow(label, value.set ? t.valueSet : t.valueMissing);
          const inline = el("div", "setup-shell-add");
          inline.append(input, save);
          r.words.append(inline);
          fold.body.append(r.row);
        }
        words.append(fold.node);
      }
      // Its tools in two groups (Claude's connectors): those marked read-only run without asking, each may be set
      // to ask every time or never; those that write or delete are set at once to auto review, ask every time ("Needs approval") or
      // never, and each also to always, except a tool marked destructive or one that pays, deletes or changes an
      // account (mcp_floor.hard), which asks every time. Each choice is a row of the permission rules (safety/rules.py).
      const modeNames = ["auto", "always", "ask", "never"].map((mode) => [mode, t.mode[mode]]);
      if (row.tools.length) {
        const fold = kit.fold(kit.fill(t.tools, { n: row.tools.length }), true);
        for (const group of ["read", "write"]) {
          const tools = row.tools.filter((tool) => tool.group === group);
          if (!tools.length) continue;
          const name = counted(group === "read" ? "groupRead" : "groupWrite", tools.length);
          const head = kit.optionRow(name, group === "read" ? t.groupReadText : t.groupWriteText);
          if (group === "write") {
            const pickGroup = kit.choices(kit.fill(t.modeLabel, { name }), modeNames.filter(([mode]) => mode !== "always"),
              (mode) => act({ group: { server: row.name, group, mode } }));
            pickGroup.set(row.write);
            head.words.append(pickGroup.group);
          }
          fold.body.append(head.row);
          for (const tool of tools) {
            const marks = paI18n.list([tool.hard ? t.hardHint : tool.requires_interaction ? paI18n.t("connectors_page.askEvery")
              : tool.destructive ? t.destructiveHint : "",
              tool.changed ? t.changed : ""].filter(Boolean));
            const read = group === "read";
            const modes = read ? [["auto", t.modeRead], modeNames[2], ["never", t.mode.never]]
              : modeNames.filter(([mode]) => !tool.destructive || mode !== "always");
            const pickMode = kit.choices(kit.fill(t.modeLabel, { name: tool.name }), modes, (mode) =>
              act({ tool: { server: row.name, tool: tool.name, mode } }));
            pickMode.set(read && tool.mode === "always" ? "auto" : tool.mode);
            const r = kit.optionRow(tool.title && tool.title !== tool.name ? `${tool.title} · ${tool.name}` : tool.name, tool.description);
            if (marks) r.words.append(el("p", "setup-help", marks));
            r.words.append(pickMode.group);
            fold.body.append(r.row);
          }
        }
        words.append(fold.node);
      }
      words.append(line);
      return { node: box, now };
    }

    // Each server's row as drawn ({json, node, now}), by its name.
    const drawn = new Map();
    const presses = (node) => [...node.querySelectorAll("button, input, summary, a")];
    const called = (one) => one.getAttribute("aria-label") || one.textContent;
    const typed = (node) => [...node.querySelectorAll("input[type=password]")].filter((input) => input.value);
    // A row is not replaced under a press, nor under the field someone is in or left with a value typed.
    const held = (node) => node.matches(":active") || typed(node).length > 0
      || (node.contains(document.activeElement) && document.activeElement.type === "password");
    // `row` drawn anew in the place of `old`, with the folds the person opened, what they typed and the focus.
    function redraw(old, row) {
      const made = serverRow(row);
      const open = new Set([...old.node.querySelectorAll("details[open] > summary")].map((s) => s.textContent));
      for (const summary of made.node.querySelectorAll("details > summary"))
        if (open.has(summary.textContent)) summary.parentElement.open = true;
      const fields = [...made.node.querySelectorAll("input[type=password]")];
      for (const was of typed(old.node)) {
        const same = fields.find((input) => called(input) === called(was));
        if (same) same.value = was.value;
      }
      const at = presses(old.node).indexOf(document.activeElement);
      const name = at < 0 ? "" : called(document.activeElement);
      old.node.replaceWith(made.node);
      if (at >= 0) {
        // The same control: in its place, else by its name (two tools' choices are named alike), else the row's first.
        const all = presses(made.node);
        const same = all.filter((one) => called(one) === name);
        (same.includes(all[at]) ? all[at] : same[0] || all[0]).focus({ preventScroll: true });
      }
      return made;
    }
    // The rows as they now are: one unchanged stays, its countdown said in it, and so does one held until it is let go;
    // `name`'s, where the change was asked for, is always drawn again. True while one waits to be let go.
    function drawRows(name) {
      let waits = false,
        lost = false;
      const names = new Set(view.servers.map((row) => row.name));
      for (const [gone, { node }] of drawn)
        if (!names.has(gone)) {
          lost ||= node.contains(document.activeElement);
          node.remove();
          drawn.delete(gone);
        }
      view.servers.forEach((row, n) => {
        const json = JSON.stringify([{ ...row, retry_in: Boolean(row.retry_in) }, view.runtimes[row.need]]);
        let one = drawn.get(row.name);
        if (!one) one = { json, ...serverRow(row) };
        else if (row.name === name || (one.json !== json && !held(one.node))) one = { json, ...redraw(one, row) };
        else {
          one.now(row);
          waits ||= one.json !== json;
        }
        drawn.set(row.name, one);
        if (list.children[n] !== one.node) list.insertBefore(one.node, list.children[n] || null);
      });
      if (lost) (list.querySelector("input") || noneActs.firstChild).focus();
      return waits;
    }

    function render(name = "") {
      const empty = !view.servers.length;
      none.hidden = !empty;
      toolbar.hidden = empty;
      if (importOpen.parentNode !== (empty ? noneActs : actions)) (empty ? noneActs : actions).append(importOpen);
      countLine.textContent = counted("count", view.servers.length);
      updateAll.hidden = !view.updates;
      kit.relabel(updateAll, counted("updateAll", view.updates));
      notes.replaceChildren();
      if (view.elevated) notes.append(el("p", "setup-error", t.elevated));
      if (view.bad.length) notes.append(el("p", "setup-error", kit.fill(t.bad, { names: paI18n.list(view.bad) })));
      const waits = drawRows(name);
      // While one is starting or about to retry, or a row waits to be drawn, the page asks again.
      clearTimeout(timer);
      const fetching = Object.values(view.runtimes).some((r) => r.state === "fetching");
      if ((fetching || waits || view.servers.some((row) => row.state === "starting" || row.state === "signing_in" || row.retry_in)) && !node.closest("[hidden]"))
        timer = setTimeout(load, 2000);
    }

    async function load() {
      try {
        view = await ctx.api("mcp");
        listError.hidden = true;
        render();
      } catch (error) {
        kit.failed(listError, error, t);
      }
    }

    // Signing out ends the access at the server first; a server that did not confirm it is said once.
    async function signOut(row, line) {
      if (await change({ signout: row.name }, line, row.name) && view.revoked === false)
        notes.append(el("p", "setup-help", t.notRevoked));
    }

    async function removeServer(row) {
      const sure = await ctx.confirm({ title: kit.fill(t.removeAsk, { name: row.name }), text: t.removeText, ok: t.removeOk, danger: true });
      if (sure && await change({ remove: row.name })) market = null;
    }

    async function updateEvery() {
      said("");
      const label = updateAll.querySelector(".setup-button-label").textContent;
      kit.busy(updateAll, true, t.updating);
      try {
        const value = await ctx.api("mcp/market", { update_all: true });
        took(value);
        if (value.updates.updated.length) said(t.updated);
        const failed = Object.keys(value.updates.failed);
        listError.textContent = kit.fill(t.updatesFailed, { names: paI18n.list(failed) });
        listError.hidden = !failed.length;
      } catch (error) {
        kit.failed(listError, error, t);
      } finally {
        kit.busy(updateAll, false, label);
        render();
      }
    }

    // ---- Servers other apps keep for this account: read only on the press.
    let found = [];
    const chosen = new Set();
    async function lookElsewhere() {
      importCard.hidden = false;
      importError.hidden = true;
      chosen.clear();
      importList.replaceChildren(el("p", "setup-help", t.importLooking));
      importGo.hidden = true;
      kit.busy(importOpen, true, t.importLooking);
      try {
        found = (await ctx.api("mcp/market", { apps: true })).found;
        renderFound();
      } catch (error) {
        importList.replaceChildren();
        kit.failed(importError, error, t);
      } finally {
        kit.busy(importOpen, false, t.importOpen);
      }
    }
    function renderFound() {
      importGo.hidden = !found.some((row) => row.key && !row.problem && !row.have);
      kit.relabel(importGo, counted("importGo", 0));
      if (!found.length) return importList.replaceChildren(el("p", "setup-help", t.importNone));
      importList.replaceChildren(...found.map((row, n) => {
        const line = kit.switchRow(`mcp-import-${n}`, row.original || row.app, row.where || row.path, (box) => {
          if (box.checked) chosen.add(row.key);
          else chosen.delete(row.key);
          kit.relabel(importGo, counted("importGo", chosen.size));
        });
        // A tick each, not a switch: these are chosen, not turned on.
        line.box.className = "skm-check";
        line.box.removeAttribute("role");
        line.about.classList.add("skm-clamp", "skm-path");
        const facts = [row.app, row.values?.length ? counted("importValues", row.values.length) : ""];
        if (row.off) facts.push(t.importOff);
        if (row.taken) facts.push(t.importTaken);
        line.words.append(el("p", "skm-meta", facts.filter(Boolean).join(" · ")));
        const why = row.problem ? t.importProblems[row.problem] || t.importProblems.tools_bad_snippet : row.have ? t.importHave : "";
        if (why) {
          line.box.disabled = true;
          line.words.append(el("p", row.problem ? "setup-error" : "skm-meta", why));
        }
        return line.row;
      }));
    }
    async function importChosen() {
      if (!chosen.size) return importList.querySelector(".skm-check:enabled").focus();
      importError.hidden = true;
      kit.busy(importGo, true, t.importing);
      try {
        const value = await ctx.api("mcp/market", { import: [...chosen] });
        took(value);
        importCard.hidden = true;
        importOpen.focus();
        said(kit.fill(t.addedNames, { names: paI18n.list(value.added) }));
      } catch (error) {
        kit.failed(importError, error, t);
      } finally {
        kit.busy(importGo, false, counted("importGo", chosen.size));
      }
    }

    // ================================================================== market

    const controls = el("div", "skm-controls");
    const searchWrap = el("label", "skm-search");
    const search = kit.input("skm-search-input");
    search.type = "search";
    search.placeholder = t.search;
    search.setAttribute("aria-label", t.search);
    searchWrap.append(icon("search", "skm-search-icon"), search);
    const chips = el("div", "skm-chips");
    chips.setAttribute("role", "toolbar");
    const status = el("p", "skm-status");
    controls.append(searchWrap, chips, status);
    const marketError = kit.errorLine();
    const grid = el("div", "skm-grid");
    const registry = el("section", "skm-pane");
    const detail = el("div", "skm-detail");
    detail.hidden = true;
    marketPane.append(controls, marketError, grid, registry, detail);

    // The registry is asked once the typing stops.
    const askRegistry = paKit.debounce(searchRegistry, 450);
    search.addEventListener("input", () => {
      query.text = search.value.trim();
      // Typed before the list is in: it is drawn by these words when it comes.
      if (market) renderGrid();
      askRegistry();
    });

    async function loadMarket() {
      marketError.hidden = true;
      try {
        market = await ctx.api("mcp/market");
        renderMarket();
      } catch (error) {
        kit.failed(marketError, error, t);
      }
    }

    function renderMarket() {
      if (detailOf) return renderDetail(market.servers.find((one) => one.id === detailOf.id) || detailOf);
      renderChips();
      renderGrid();
    }

    function renderChips() {
      // The categories skills use too, named in the locales.
      const names = kit.words("setup_skills").categories;
      const held = [...chips.children].indexOf(document.activeElement);
      const used = new Set(market.servers.map((one) => one.category));
      const keys = ["", ...Object.keys(market.categories || {}).filter((key) => used.has(key))];
      chips.replaceChildren(...keys.map((key) => {
        const chip = el("button", "skm-chip", key ? names[key] : t.allCategories);
        chip.type = "button";
        chip.setAttribute("aria-pressed", String(query.category === key));
        chip.addEventListener("click", () => {
          query.category = key;
          renderChips();
          renderGrid();
        });
        return chip;
      }));
      if (held >= 0) chips.children[held].focus();
    }

    // What a search reads of an entry: its names, uses in every language, tags and publisher (kit.match ranks it).
    const textOf = (one) =>
      [one.name, one.id, ...Object.values(one.title), ...Object.values(one.about), one.publisher, ...one.tags].join(" ");

    function listed() {
      const placed = market.servers.filter((one) => !query.category || one.category === query.category);
      return kit.match(placed, textOf, query.text).map((row) => row.one);
    }

    function badges(one) {
      const row = el("div", "skm-badges");
      const way = one.ways[0];
      if (one.sync) row.append(el("span", "skm-badge", t.badgeSync));
      else if (way) row.append(el("span", "skm-badge", way.kind === "remote" ? t.badgeRemote : t.badgeLocal));
      if (way?.signin) row.append(el("span", "skm-badge", t.badgeSignin));
      if (one.sync || way?.inputs.some((row) => row.secret && row.required)) row.append(el("span", "skm-badge", t.badgeKey));
      return row;
    }

    const publisherMark = (one, size) => kit.publisherMark(one.owner, icon("plug", "skm-mark-icon"), size);

    function installedMark() {
      const done = el("span", "skm-installed");
      done.append(icon("check", "skm-installed-icon"), el("span", "", t.installed));
      return done;
    }

    function cardOf(one) {
      const card = kit.pressable(el("article", "skm-card"), paI18n.pick(one.title), () => openDetail(one));
      card.dataset.entry = one.id;
      const top = el("div", "skm-card-top");
      const names = el("div", "skm-card-names");
      names.append(el("h2", "skm-card-title", paI18n.pick(one.title)), el("p", "skm-card-by", one.publisher));
      top.append(publisherMark(one, "sm"), names);
      const foot = el("div", "skm-card-foot");
      foot.append(badges(one));
      if (one.installed) foot.append(installedMark());
      card.append(top, el("p", "skm-card-about", paI18n.pick(one.about)), foot);
      return card;
    }

    function renderGrid() {
      detail.hidden = true;
      controls.hidden = grid.hidden = registry.hidden = false;
      const rows = listed();
      status.textContent = query.text ? "" : counted("shippedLine", market.servers.length);
      if (!rows.length) {
        const empty = el("div", "skm-empty");
        empty.append(el("p", "", query.text ? kit.fill(t.noMatch, { q: query.text }) : t.noMatchCategory));
        if (query.text) {
          empty.append(kit.button("setup-button-link", t.clear, () => {
            search.value = query.text = "";
            renderGrid();
            searchRegistry();
            search.focus();
          }));
        }
        return grid.replaceChildren(empty);
      }
      grid.replaceChildren(...rows.map(cardOf));
    }

    // Beyond the chosen list: the official registry, by name, for a Latin word of three letters or more (its least).
    let asked = "";
    async function searchRegistry() {
      const q = query.text;
      asked = q;
      if (q.trim().length < 3 || !/^[\x20-\x7e]+$/.test(q)) return registry.replaceChildren();
      registry.replaceChildren(el("h2", "setup-card-title", t.registryTitle), el("p", "setup-help", t.registryLoading));
      try {
        const rows = (await ctx.api(`mcp/market/search?q=${encodeURIComponent(q)}`)).servers;
        if (asked !== q) return;
        const box = el("div", "skm-grid");
        box.append(...rows.map(cardOf));
        registry.replaceChildren(el("h2", "setup-card-title", t.registryTitle),
          el("p", "setup-help", rows.length ? t.registryNote : kit.fill(t.registryNone, { q })), ...(rows.length ? [box] : []));
      } catch (error) {
        if (asked !== q) return;
        const line = kit.errorLine();
        kit.failed(line, error, t);
        registry.replaceChildren(el("h2", "setup-card-title", t.registryTitle), line);
      }
    }

    // ---- One entry, in full, with its form.
    function openDetail(one) {
      detailOf = one;
      renderDetail(one);
      node.closest(".setup-page")?.parentElement?.scrollTo({ top: 0 });
      // The tile that was pressed is gone; back, the focus goes to it again.
      detail.querySelector("h1").focus({ preventScroll: true });
    }
    function closeDetail() {
      const was = detailOf.id;
      detailOf = null;
      renderGrid();
      [...grid.children].find((card) => card.dataset.entry === was)?.focus();
    }

    let wayAt = 0;
    function renderDetail(one) {
      controls.hidden = grid.hidden = registry.hidden = true;
      marketError.hidden = true;
      detail.hidden = false;
      if (wayAt >= one.ways.length) wayAt = 0;
      const back = el("button", "skm-back");
      back.type = "button";
      back.append(icon("back", "skm-back-icon"), el("span", "", t.back));
      back.addEventListener("click", closeDetail);

      const top = el("div", "skm-detail-top");
      const names = el("div", "skm-detail-names");
      const heading = el("h1", "skm-detail-title", paI18n.pick(one.title));
      heading.tabIndex = -1;
      names.append(heading);
      const by = el("p", "skm-detail-by");
      by.append(el("span", "", one.publisher), el("span", "", one.id));
      names.append(by);
      const act = el("div", "skm-detail-act");
      if (one.installed) act.append(installedMark());
      top.append(publisherMark(one, "lg"), names, act);

      const lead = el("div", "skm-detail-lead");
      if (!one.reviewed) lead.append(el("p", "skm-reason", t.registryNote));
      lead.append(el("p", "skm-detail-about", paI18n.pick(one.about)));

      const parts = [back, top, lead];
      if (one.sync) parts.push(...syncForm(one));
      else parts.push(...installForm(one));
      detail.replaceChildren(...parts);
    }

    function installForm(one) {
      const way = one.ways[wayAt];
      const dl = el("dl", "skm-facts");
      if (one.ways.length > 1) {
        const pickWay = kit.choices(t.way, one.ways.map((w, i) => [String(i), t.ways[w.kind]]), (value) => {
          wayAt = Number(value);
          renderDetail(one);
          kit.onward(detail.querySelector(".skm-facts [aria-checked=true]"));
        });
        pickWay.set(String(wayAt));
        fact(dl, t.way, pickWay.group);
      } else {
        fact(dl, t.way, t.ways[way.kind]);
      }
      fact(dl, t.runs, el("code", "setup-command", way.where));
      const needs = [way.signin ? t.needsSignin : "", way.needs === "node" ? t.needsNode : way.needs === "uv" ? t.needsUv : "",
        way.inputs.some((row) => row.secret && row.required) ? t.needsKey : ""].filter(Boolean);
      fact(dl, t.needs, needs.length ? paI18n.list(needs) : t.needsNothing);
      if (one.repo) fact(dl, t.source, link(one.repo.replace(/^https:\/\//, ""), one.repo));
      if (one.licence) fact(dl, t.licence, one.licence);
      const note = el("p", "setup-help", way.kind === "remote" ? t.remoteNote : t.localNote);

      // The form: one field per value the way asks for; secrets are typed and never shown again.
      const form = el("div", "skm-pane");
      const fields = way.inputs.map((row) => {
        const input = kit.input();
        if (row.secret) input.type = "password";
        if (row.default) input.placeholder = row.default;
        const help = [];
        const words = paI18n.pick(row.label);
        if (words && words !== row.name) help.push(el("span", "", words + " "));
        if (row.secret && one.get_key) help.push(link(t.getKey, one.get_key));
        const need = row.required ? t.required : t.optional;
        const field = kit.field(kit.fill(t.fieldNeed, { name: row.name, need }), input);
        if (help.length) field.help(help);
        input.addEventListener("input", () => field.error(""));
        return { row, field };
      });
      if (fields.length) {
        form.append(el("h2", "setup-card-title", t.form), ...fields.map((f) => f.field.wrap));
        if (way.inputs.some((row) => row.secret)) form.append(el("p", "setup-help", t.secretSaved));
      }
      const error = kit.errorLine();
      const go = kit.button("setup-button-primary", t.install, async () => {
        const values = {};
        const missing = fields.filter(({ row, field }) => row.required && !field.control.value.trim());
        for (const one of missing) one.field.error(t.errors.tools_required);
        if (missing.length) return missing[0].field.control.focus();
        for (const { row, field } of fields) values[row.id] = field.control.value;
        error.hidden = true;
        kit.busy(go, true, t.installing);
        try {
          const value = await ctx.api("mcp/market", { install: one.id, way: wayAt, values });
          detailOf = null;
          took(value);
          switchTo("installed");
          said(kit.fill(t.installedDone, { name: value.added[0] }));
          kit.onward(drawn.get(value.added[0]).node.querySelector("button, input"));
        } catch (failure) {
          kit.busy(go, false, t.install);
          kit.failed(error, failure, t);
        }
      });
      const row = el("div", "skm-row-actions");
      row.append(go);
      form.append(note, row, error);
      return [dl, form];
    }

    // ModelScope: its access token, and the services turned on there brought in.
    function syncForm(one) {
      const form = el("div", "skm-pane");
      const input = kit.input();
      input.type = "password";
      const help = [el("span", "", (market.synced ? t.syncSaved : "") + " ")];
      if (one.get_key) help.push(link(t.getKey, one.get_key));
      const field = kit.field(t.syncToken, input, help);
      input.addEventListener("input", () => field.error(""));
      const error = kit.errorLine();
      const done = el("p", "setup-help");
      done.hidden = true;
      const go = kit.button("setup-button-primary", t.syncGo, async () => {
        // A token saved before is used again when none is typed.
        if (!input.value.trim() && !market.synced) {
          field.error(t.errors.tools_required);
          return input.focus();
        }
        error.hidden = done.hidden = true;
        kit.busy(go, true, t.syncing);
        try {
          const value = await ctx.api("mcp/market", { modelscope: input.value });
          input.value = "";
          view = value.view;
          market = value.market;
          done.textContent = value.added.length ? counted("synced", value.added.length) : t.syncNone;
          done.hidden = false;
        } catch (failure) {
          kit.failed(error, failure, t);
        } finally {
          kit.busy(go, false, t.syncGo);
        }
      });
      const row = el("div", "skm-row-actions");
      row.append(go);
      form.append(el("h2", "setup-card-title", t.syncTitle), el("p", "setup-help", t.syncText), field.wrap,
        el("p", "setup-help", t.secretSaved), el("p", "setup-help", t.remoteNote), row, error, done);
      return [form];
    }

    // ---- The record.
    function saidRow(row) {
      const what = row.tool ? `${row.server} · ${row.tool}` : row.server;
      const how = row.how && t.how[row.how] ? ` (${t.how[row.how]})` : "";
      return `${t.outcome[row.outcome] || row.outcome}${how} · ${what}`;
    }

    async function loadLog() {
      try {
        const rows = (await ctx.api("mcp/log?n=60")).rows;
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
            more.body.append(el("pre", "setup-shell-pre", [row.args, row.out].filter(Boolean).join("\n\n")));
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

    // ================================================================= views

    function switchTo(value) {
      shown = value;
      tabs.set(value);
      installedPane.hidden = value !== "installed";
      marketPane.hidden = value !== "market";
      if (value === "market" && !market) loadMarket();
      else if (value === "market") renderMarket();
    }

    // `place`: "market" or "market/<entry id>", as a link into this section names it.
    async function show(asked, place = "") {
      const [where, ...rest] = String(place || "").split("/");
      if (where === "market") {
        detailOf = null;
        if (!market) await loadMarket().catch(() => null);
        const one = market?.servers.find((entry) => entry.id === rest.join("/"));
        switchTo("market");
        if (one) openDetail(one);
      } else {
        switchTo(shown);
      }
      load();
      if (record.node.open) loadLog();
    }

    return { node, views: tabs.group, show };
  });
})();
