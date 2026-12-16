"use strict";
// Settings › Privacy & security (page key "privacy"): what the character may do on this computer, then what it may
// read and keep.
// - Permissions: the one acting mode (/api/shell {mode}: off, read only, automatic review, safety/acting.py) with pictures of
//   windows (/api/programs {pictures}, Windows), the one table of permission rules for folders, programs, sites and
//   connectors with the person's own sentences (/api/rules, panels/rules.py; /api/shell/pick; a program's tier at
//   /api/programs {tier}), what is never done (the never lists), Windows' limits (/api/shell {limits}) and the
//   record (/api/shell/log, /api/programs/log). Everything about an action is decided by the app (mibo/shell, mibo/desk,
//   mibo/safety/acting.py), not the model; raising what it may do is taken only from the app window's own page.
// - Privacy: whether the character notices what is in front (/api/remarks/settings), whether it says fewer lines of
//   its own, and the programs it never looks at; what the app's own browser read (/api/browser {shared}, its history
//   at /api/browser/history, cleared by a time range at /api/browser/clear), the site permissions decided there
//   (/api/browser/permissions), per site its feed and what was learned of it (/api/browser/sites), and the web
//   search service whose key the person brings (/api/search: panels/search.py).
(() => {
  // As many programs as the server keeps.
  const IGNORE_MAX = 50;
  // The search APIs a key can be brought for (engine/search.py SEARCH_APIS), and where each hands out its keys.
  const SEARCH_APIS = {
    brave: { name: "Brave Search", keys: "https://api-dashboard.search.brave.com/app/keys" },
    tavily: { name: "Tavily", keys: "https://app.tavily.com/home" },
  };
  // The kinds of rule the table adds (rulespage.ADDED): connectors' come from their page, sentences from the chat.
  const ADDED = ["folder", "site", "program"];
  // The acting modes (acting.MODES) and Windows' limits (shell/panel.py LIMITS), weakest first.
  const MODES = ["off", "read", "auto"];
  const LIMITS = ["off", "standard", "strong"];
  // Other programs' windows are worked on Windows only (mibo/desk is Windows UI Automation).
  const DESK = /Windows/.test(navigator.userAgent);

  window.paSetup.part("privacy", (kit) => {
    const { el } = kit;
    const t = kit.words("setup_privacy");
    const sh = kit.words("setup_shell");
    const pr = kit.words("setup_programs");
    const r = kit.words("setup_rules");
    const g = paI18n.words("guards");
    // A rule's errors, a folder's among them (setup_shell's).
    const ruleWords = { errors: { ...sh.errors, ...r.errors } };
    const ctx = kit.ctx;
    const act = { view: null, desk: null, asked: 0 };
    const remarks = { on: true, fewer: false, ignore: [], saving: false, known: false };
    const browsing = {};
    const history = { next: null, day: "", turn: 0 };
    const places = {};
    const permits = {};
    const rules = {};
    // The service in use (null until read), the one chosen for a new key, and whether a change is under way.
    const search = { now: null, api: "brave", posting: false };
    const node = kit.section("privacy");
    const acting = kit.card(t.actTitle);
    acting.classList.add("setup-options");
    acting.append(buildMode(), buildGuards(), buildPictures(), buildRules(), buildNever(), buildLimits(), buildRecord());
    const privacy = kit.card(t.privacyTitle);
    privacy.classList.add("setup-options");
    privacy.append(buildRemarks(), buildFewer(), ...buildBrowsing(), buildPermits(), buildSites(), buildSearch());
    node.append(acting, privacy);

    // ============================================================ what it may do on this computer ==

    // ---- How much it does by itself: the one acting mode, for every place it acts in (safety/acting.py), as Claude Code's
    // one permission mode is chosen in one place (code.claude.com/docs/en/permission-modes). Raising it from off says
    // what that means first.
    function buildMode() {
      const select = el("select", "setup-input setup-select setup-input-sm");
      select.setAttribute("aria-label", t.modeName);
      for (const value of MODES) select.append(new Option(t.modes[value], value));
      select.disabled = true;
      select.addEventListener("change", () => setMode(select.value));
      const { row, about } = kit.optionRow(t.modeName, t.modeText, select);
      kit.item("mode", row);
      const elevated = el("p", "setup-error", sh.elevated);
      elevated.hidden = true;
      const error = kit.errorLine();
      about.after(elevated, error);
      Object.assign(act, { mode: select, elevated, modeError: error });
      return row;
    }

    async function setMode(value) {
      if (act.view.mode === "off") {
        act.mode.value = "off";
        const sure = await ctx.confirm({ title: t.modeAsk, text: t.modeAskText, ok: t.modeYes });
        if (!sure) return;
      }
      await shellChange({ mode: value }, act.modeError);
    }

    // ---- Which guardrails hold (mibo/guards): the line names the set the models in use give and why; the select
    // lets the person keep the full set for every model. Back to "by model" is taken from the app's own page only
    // (/api/guardset).
    function buildGuards() {
      const select = el("select", "setup-input setup-select setup-input-sm setup-select-wide");
      select.setAttribute("aria-label", g.name);
      select.append(new Option(g.by_model, "model"), new Option(g.full_always, "full"));
      select.disabled = true;
      select.addEventListener("change", () => loadGuards({ choice: select.value }));
      const { row, about } = kit.optionRow(g.name, "", select);
      kit.item("guards", row);
      const error = kit.errorLine();
      about.after(error);
      act.guards = { select, about, error, view: null };
      return row;
    }

    // The set in use, read or changed; a change not taken leaves the select on what holds.
    async function loadGuards(change) {
      const { select, about, error } = act.guards;
      error.hidden = true;
      try {
        act.guards.view = await ctx.api("guardset", change);
      } catch (failure) {
        kit.failed(error, failure, sh);
      }
      const view = act.guards.view;
      if (!view) return;
      select.value = view.choice;
      select.disabled = false;
      about.textContent = paI18n.t(`guards.${view.why}`, { model: view.model });
      about.hidden = false;
    }

    // ---- Pictures of a window only a picture can work (other programs' windows, on Windows), shown while it may act.
    function buildPictures() {
      const pic = kit.switchRow("pictures", pr.pictures, "", (box) => setPictures(box.checked));
      pic.row.hidden = true;
      pic.box.disabled = true;
      act.pictures = pic;
      return pic.row;
    }

    async function setPictures(on) {
      const sentence = paI18n.pick(act.desk.pictures.sentence);
      if (on) {
        act.pictures.box.checked = false;
        const sure = await ctx.confirm({ title: pr.picturesAsk, text: sentence, ok: t.modeYes });
        if (!sure) return;
      }
      await deskChange({ pictures: on }, act.modeError);
    }

    // ---- Permission rules: one table of the folders, programs, sites and connectors the character may use, each
    // Always allow, Ask every time or Never allow, as Windows sets an agent's access to the known folders
    // (support.microsoft.com/en-us/windows/ai/ai-features/experimental-agentic-features) and Claude a connector's
    // tools; where rows overlap, Never allow wins over Ask every time and that over Always allow, as Claude Code reads
    // its permission rules (code.claude.com/docs/en/permissions). The person's own sentences for steps that need not
    // ask are in it too (`standing`), read by the automatic review. Listed, changed and deleted at /api/rules (a change
    // that lets it do more only from the app window's own page); a folder is also added with the system's folder
    // dialog (/api/shell/pick). A kept program's tier is changed at /api/programs.
    function buildRules() {
      const fold = kit.fold(paI18n.t("setup_rules.fold", { count: 0 }));
      kit.item("rules", fold.node);
      const list = el("div", "setup-shell-list");
      const said = el("div", "setup-allow-rules");
      kit.item("standing", said);
      const saidList = el("div", "setup-shell-list");
      said.append(el("p", "setup-option-name", r.saidTitle), el("p", "setup-help", t.standingText), saidList);
      const kind = el("select", "setup-input setup-select setup-input-sm");
      kind.setAttribute("aria-label", r.addKind);
      for (const value of ADDED) kind.append(new Option(r.kinds[value], value));
      const input = kit.input();
      const decision = el("select", "setup-input setup-select setup-input-sm");
      decision.setAttribute("aria-label", r.addDecision);
      const error = kit.errorLine();
      const add = kit.button("setup-button-secondary setup-button-sm", r.add, addRule);
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.isComposing) addRule();
      });
      kind.addEventListener("change", fillAdd);
      const addRow = el("div", "setup-shell-add");
      addRow.append(kind, input, decision, add);
      // In the app window: the system's own folder dialog (pywebview), and the folder picked is allowed.
      if (ctx.told) addRow.append(kit.button("setup-button-secondary setup-button-sm", sh.pick, pickFolder));
      fold.body.append(el("p", "setup-help", r.text), el("p", "setup-help", sh.foldersText), list, said, addRow, error);
      Object.assign(rules, { fold, list, saidList, kind, input, decision, add, error, rows: [] });
      fillAdd();
      return fold.node;
    }

    // The decisions a row may take: a folder's Always allow to view only or to sort too; a program named by a word
    // and a connector tool with nothing to hold its Always allow to are never always allowed here.
    function choices(row) {
      const allow = row.kind === "folder" ? [["allow:change", r.folderAllow.change], ["allow:read", r.folderAllow.read]]
        : (row.kind === "program" && (row.id === undefined || row.match === "name"))
          || (row.kind === "connector" && !(row.tool && row.fp)) ? [] : [["allow", r.decisions.allow]];
      return [...allow, ["ask", r.decisions.ask], ["deny", r.decisions.deny]];
    }

    function chosen(row) {
      return row.kind === "folder" && row.decision === "allow" ? `allow:${row.access || "change"}` : row.decision;
    }

    function sent(value) {
      const [decision, access] = value.split(":");
      return access ? { decision, access } : { decision };
    }

    function baseName(path) {
      return path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;
    }

    // A row's name and the line under it: what it names, and its kind.
    function named(row) {
      const kind = r.kinds[row.kind];
      if (row.kind === "folder") return [baseName(row.key), [kind, row.key, row.own ? r.own : ""]];
      if (row.kind === "site") return [row.key, [kind]];
      if (row.kind === "connector") {
        return [row.tool ? paI18n.t("setup_rules.tool", { server: row.key, tool: row.tool })
          : paI18n.t("setup_rules.writeTools", { server: row.key }), [kind]];
      }
      if (row.match === "name") return [paI18n.t("setup_rules.word", { word: row.key }), [kind]];
      return [row.shown || baseName(row.key),
        [kind, row.within ? paI18n.t("setup_rules.within", { folder: row.within }) : "", row.exe || row.key]];
    }

    function ruleRow(row) {
      const [name, line] = named(row);
      const controls = el("div", "setup-programs-controls");
      const pick = el("select", "setup-input setup-select setup-input-sm");
      pick.setAttribute("aria-label", paI18n.t("setup_rules.decisionOf", { name }));
      for (const [value, label] of choices(row)) pick.append(new Option(label, value));
      pick.value = chosen(row);
      pick.addEventListener("change", () => changeRules({
        change: { ...(row.id === null ? { kind: row.kind, key: row.key } : { id: row.id }), ...sent(pick.value) } }));
      controls.append(pick);
      if (row.tier && DESK) {
        // What a kept program may do in its windows: full, clicks only or look only, never more than its category
        // allows (desk/grants.py: a tier is lowered, never raised past it). /api/programs gives that most; until it
        // has answered only the tier as kept is offered, and the list is filled again when the control is used.
        const tier = el("select", "setup-input setup-select setup-input-sm");
        const fill = () => {
          const kept = act.desk?.grants.find((one) => one.key === row.key);
          const tiers = ["full", "click", "view"];
          tier.replaceChildren(...(kept ? tiers.slice(tiers.indexOf(kept.most)) : [row.tier])
            .map((value) => new Option(pr.tiers[value], value)));
          tier.value = kept ? kept.tier : row.tier;
        };
        fill();
        tier.addEventListener("focus", fill);
        tier.setAttribute("aria-label", paI18n.t("setup_programs.tierOf", { name }));
        tier.addEventListener("change", () => deskChange({ tier: { key: row.key, tier: tier.value } }, rules.error)
          .then(loadRules));
        controls.append(tier);
      }
      const words = line.filter(Boolean).join(" · ");
      return listRow(name, words, [name, words].join("\n"), controls, paI18n.t("setup_rules.remove", { name }),
        row.id === null ? null : () => changeRules({ remove: row.id }));
    }

    // A sentence of theirs, with its day, its decision when it is a limit (safety/standing.py: ask), and the app's question
    // it followed (standing.asked_before).
    function saidRow(row) {
      const limit = row.decision === "ask" ? [r.decisions.ask] : [];
      return listRow(row.key,
        [new Date(row.at * 1000).toLocaleDateString(paI18n.locale), ...limit, ...(row.about || []).slice(-1)]
          .join(" · "),
        [row.key, ...(row.about || [])].join("\n"), null,
        paI18n.t("setup_privacy.standingRemove", { text: row.key }), () => changeRules({ remove: row.id }));
    }

    function drawRules() {
      const said = rules.rows.filter((row) => row.kind === "said");
      const rows = rules.rows.filter((row) => row.kind !== "said");
      // The person's own folders shown as default rows are no rules of theirs.
      const count = rules.rows.filter((row) => row.id !== null).length;
      rules.fold.summary.lastChild.textContent = paI18n.t("setup_rules.fold", { count });
      rules.list.replaceChildren(...(rows.length ? rows.map(ruleRow) : [el("p", "setup-help", r.none)]));
      rules.saidList.replaceChildren(...(said.length ? said.map(saidRow) : [el("p", "setup-help", t.standingNone)]));
    }

    function fillAdd() {
      const kind = rules.kind.value;
      rules.input.placeholder = r.placeholders[kind];
      rules.input.setAttribute("aria-label", r.placeholders[kind]);
      rules.decision.replaceChildren(...choices({ kind }).map(([value, label]) => new Option(label, value)));
    }

    async function addRule() {
      const key = rules.input.value.trim();
      if (!key || rules.add.disabled) return;
      kit.busy(rules.add, true);
      const done = await changeRules({ add: { kind: rules.kind.value, key, ...sent(rules.decision.value) } });
      kit.busy(rules.add, false);
      if (done) rules.input.value = "";
    }

    async function pickFolder() {
      await shellChange(null, rules.error, "shell/pick");
      loadRules();
    }

    // The rows as they stand, after `change` when it names one; whether it was taken.
    async function changeRules(change) {
      rules.error.hidden = true;
      try {
        rules.rows = (await ctx.api("rules", change)).rows;
        drawRules();
        return true;
      } catch (error) {
        // A choice that was not taken shows the rule as it stands again.
        drawRules();
        kit.failed(rules.error, error, ruleWords);
        return false;
      }
    }

    function loadRules() {
      return changeRules();
    }

    // A row of a list: a name with its line under it (cut short, the whole in the tooltip), what is set for it, and
    // its cross (none for a default row).
    function listRow(name, line, tip, control, label, remove) {
      const item = el("div", "setup-shell-row");
      const words = el("div", "setup-option-words");
      words.append(el("p", "setup-option-name", name), el("p", "setup-option-text", line));
      words.title = tip;
      const end = el("div", "setup-shell-row-end");
      if (control) end.append(control);
      if (remove) end.append(kit.iconButton("setup-word-off", "cross", label, remove));
      item.append(words, end);
      return item;
    }

    // ---- Never: the commands never run and the programs never operated, whatever a rule says.
    function buildNever() {
      const fold = kit.fold(t.neverFold);
      kit.item("never", fold.node);
      const commands = el("ul", "setup-shell-never");
      const programs = el("div");
      programs.hidden = true;
      const named = el("ul", "setup-shell-never");
      programs.append(el("p", "setup-help", pr.neverText), named);
      fold.body.append(el("p", "setup-help", sh.neverText), commands, programs);
      Object.assign(act, { commands, programs, named });
      return fold.node;
    }

    function renderNever() {
      act.commands.replaceChildren(...act.view.never.map((row) => el("li", "", paI18n.pick(row))));
      const desk = act.desk;
      act.programs.hidden = !desk;
      if (!desk) return;
      act.named.replaceChildren(...desk.never.map((row) => el("li", "", paI18n.pick(row))));
    }

    // ---- Windows' limits on every command at one of three levels, after Codex's sandbox levels
    // (developers.openai.com/codex): off, standard (the guards, shell/guards.py), strong (the guards and the hardening
    // set up through the administrator prompt, shell/netguard.py). A step down, or up to strong, says what it does first.
    function buildLimits() {
      const select = el("select", "setup-input setup-select setup-input-sm");
      select.setAttribute("aria-label", sh.limitsTitle);
      for (const value of LIMITS) select.append(new Option(t.limits[value], value));
      select.addEventListener("change", () => setLimits(select.value));
      const { row, about } = kit.optionRow(sh.limitsTitle, t.limitsText, select);
      kit.item("limits", row);
      row.hidden = true;
      const failed = el("div");
      const error = kit.errorLine();
      about.after(failed, error);
      Object.assign(act, { limitsRow: row, limits: select, limitsFailed: failed, limitsError: error });
      return row;
    }

    function renderLimits() {
      const kept = act.view.limits;
      act.limitsRow.hidden = !kept;
      if (!kept) return;
      act.limits.value = kept.level;
      act.limits.disabled = false;
      act.limitsFailed.replaceChildren(...(kept.level === "off" ? [] : kept.failed).map((path) =>
        el("p", "setup-option-text", paI18n.t("setup_shell.placeFailed", { path }))));
      if (kept.hardening.error) {
        act.limitsError.textContent = sh.errors.hardening_failed;
        act.limitsError.hidden = false;
      }
    }

    async function setLimits(level) {
      const now = act.view.limits.level;
      act.limits.value = now;
      const ask = level === "off" ? [sh.guardsOffAsk, sh.guardsOffText, sh.guardsOff]
        : level === "strong" ? [sh.hardeningOnAsk, sh.hardeningOnText, sh.hardeningOn]
          : now === "strong" ? [sh.hardeningOffAsk, sh.hardeningOffText, sh.hardeningOff] : null;
      if (ask && !(await ctx.confirm({ title: ask[0], text: ask[1], ok: ask[2] }))) return;
      act.limits.value = level;
      act.limits.disabled = true;
      await shellChange({ limits: level }, act.limitsError);
    }

    // ---- The record: every command, and what was done in which program, newest first; cleared together.
    function buildRecord() {
      const fold = kit.fold(t.recordFold);
      kit.item("record", fold.node);
      const commands = el("div", "setup-shell-log");
      const programs = el("div", "setup-shell-log");
      const programsPart = el("div");
      programsPart.append(el("p", "setup-option-name", t.recordPrograms), programs);
      programsPart.hidden = true;
      const clear = kit.button("setup-button-secondary setup-button-sm", pr.logClear, clearRecord);
      clear.hidden = true;
      const error = kit.errorLine();
      fold.body.append(el("p", "setup-option-name", t.recordCommands), commands, programsPart, clear, error);
      fold.node.addEventListener("toggle", () => fold.node.open && loadRecord());
      Object.assign(act, { record: fold, commandLog: commands, programLog: programs, programsPart, recordClear: clear, recordError: error });
      return fold.node;
    }

    function when(seconds) {
      return new Date(seconds * 1000).toLocaleString(paI18n.locale, { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
    }

    function commandEntry(row) {
      const item = el("div", "setup-shell-entry");
      const said = (row.said && paI18n.pick(row.said)) || row.granted || row.command || "";
      const outcome = (sh.outcomes[row.outcome] || row.outcome || "") + (row.outcome === "ran" ? paI18n.t("setup_shell.code", { count: row.code }) : "")
        + (sh.hows[row.how] ? ` · ${sh.hows[row.how]}` : "");
      item.append(el("p", "setup-option-name", said), el("p", "setup-help", `${when(row.at)} · ${outcome}`));
      if (row.command) {
        const more = kit.fold(sh.command);
        more.body.append(el("pre", "setup-shell-pre", row.command));
        if (row.out) more.body.append(el("p", "setup-help", sh.result), el("pre", "setup-shell-pre", row.out));
        item.append(more.node);
      }
      return item;
    }

    function programSaid(row) {
      if (row.do === "switch") return pr.switchLine[row.line] || row.line || "";
      const does = pr.does[row.do] || row.do || "";
      const target = row.target ? ` ${row.target}` : "";
      const kind = row.kind ? ` · ${pr.kinds[row.kind] || row.kind}` : "";
      const status = row.status ? ` · ${pr.statuses[row.status] || row.status}` : "";
      return `${does}${target}${kind}${status}`;
    }

    function programEntry(row) {
      const item = el("div", "setup-shell-entry");
      const where = [row.program, row.window].filter(Boolean).join(" · ");
      item.append(el("p", "setup-option-name", programSaid(row)), el("p", "setup-help", [row.t, where].filter(Boolean).join(" · ")));
      if (row.text) {
        const more = kit.fold(pr.typed);
        more.body.append(el("pre", "setup-shell-pre", row.text));
        item.append(more.node);
      }
      return item;
    }

    async function loadRecord() {
      act.recordError.hidden = true;
      try {
        const [commands, programs] = await Promise.all([ctx.api("shell/log?n=40"),
          act.desk ? ctx.api("programs/log?n=60") : { rows: null }]);
        act.commandLog.replaceChildren(...(commands.rows.length ? commands.rows.map(commandEntry) : [el("p", "setup-help", sh.logNone)]));
        act.programsPart.hidden = programs.rows === null;
        if (programs.rows) {
          act.programLog.replaceChildren(...(programs.rows.length ? programs.rows.map(programEntry) : [el("p", "setup-help", pr.logNone)]));
        }
        act.recordClear.hidden = !commands.rows.length && !programs.rows?.length;
      } catch (error) {
        kit.failed(act.recordError, error, t);
      }
    }

    async function clearRecord() {
      if (!(await ctx.confirm({ title: pr.logClearAsk, text: pr.logClearText, ok: pr.logClear }))) return;
      try {
        await Promise.all([ctx.api("shell/log", { clear: true }), act.desk && ctx.api("programs/log", { clear: true })]);
      } catch (error) {
        kit.failed(act.recordError, error, t);
      }
      loadRecord();
    }

    function renderAct() {
      const { view, desk } = act;
      act.mode.value = view.mode;
      act.mode.disabled = false;
      act.elevated.hidden = !view.elevated;
      act.pictures.row.hidden = !desk || view.mode === "off";
      if (desk) {
        act.pictures.about.textContent = paI18n.pick(desk.pictures.sentence);
        act.pictures.about.hidden = false;
        act.pictures.box.checked = desk.pictures.on;
        act.pictures.box.disabled = false;
      }
      renderNever();
      renderLimits();
    }

    // Other programs' windows are worked only on Windows (mibo/desk): elsewhere /api/programs is not there, and its
    // parts of the page stay hidden. An answer is drawn only while it is the latest asked for.
    async function loadAct() {
      const mine = ++act.asked;
      try {
        const [view, desk] = await Promise.all([ctx.api("shell"), DESK ? ctx.api("programs").catch(() => null) : null]);
        if (mine !== act.asked) return;
        Object.assign(act, { view, desk });
        act.modeError.hidden = true;
        renderAct();
      } catch (error) {
        kit.failed(act.modeError, error, t);
      }
    }

    // A change to the mode, the folders, the rules or the limits, the page drawn again from the answer; `path`
    // "shell/pick": the folder dialog in place of a change sent.
    async function shellChange(what, line, path = "shell") {
      line.hidden = true;
      act.mode.disabled = true;
      const mine = ++act.asked;
      try {
        const view = await ctx.api(path, what ?? {});
        if (mine !== act.asked) return;
        act.view = view;
      } catch (error) {
        kit.failed(line, error, sh);
      }
      if (act.view) renderAct();
    }

    // A change to what other programs may do; whether it was taken.
    async function deskChange(what, line) {
      line.hidden = true;
      try {
        act.desk = await ctx.api("programs", what);
        return true;
      } catch (error) {
        kit.failed(line, error, t);
        return false;
      } finally {
        if (act.view) renderAct();
      }
    }

    // ============================================================ privacy ==

    // ---- Remarks on what is in front, and the programs it never looks at.
    function buildRemarks() {
      const { row, box: on, about } = kit.switchRow("remarks", t.remarksTitle, t.remarksText,
        (node) => saveRemarks({ on: node.checked }));
      const error = kit.errorLine();
      about.after(error);
      // Folded under the switch, across the whole row; shown only while the switch is on.
      const fold = kit.fold(paI18n.t("setup_privacy.ignoreFold", { count: 0 }));
      fold.node.classList.add("setup-ignore");
      const list = el("div", "setup-words");
      const help = el("p", "setup-help", t.ignoreHelp);
      help.id = "setup-ignore-help";
      const add = kit.input("setup-word-input");
      add.placeholder = t.ignoreAdd;
      add.maxLength = 64;
      add.setAttribute("aria-label", t.ignoreAdd);
      add.setAttribute("aria-describedby", help.id);
      add.addEventListener("keydown", (event) => {
        const name = add.value.trim().replace(/\s+/g, " ");
        if (event.key !== "Enter" || event.isComposing || !name) return;
        event.preventDefault();
        // One already there takes no second place.
        if (remarks.ignore.some((n) => n.toLowerCase() === name.toLowerCase())) {
          add.value = "";
          return;
        }
        saveRemarks({ ignore: [...remarks.ignore, name] }).then((done) => {
          if (done) add.value = "";
          add.focus();
        });
      });
      fold.body.append(list, help);
      row.append(fold.node);
      Object.assign(remarks, { box: on, error, fold, list, add });
      return row;
    }

    // ---- Fewer lines of its own: also what asking for fewer messages in the chat turns on, taken back here.
    function buildFewer() {
      const { row, box: on } = kit.switchRow("fewer", t.fewerTitle, t.fewerText, (node) => saveRemarks({ fewer: node.checked }));
      Object.assign(remarks, { fewerRow: row, fewerBox: on });
      return row;
    }

    function renderRemarks() {
      const { box: on, fold, list, add, ignore, saving, known } = remarks;
      on.checked = remarks.on;
      on.disabled = saving || !known;
      remarks.fewerRow.hidden = !remarks.on;
      remarks.fewerBox.checked = remarks.fewer;
      remarks.fewerBox.disabled = saving || !known;
      fold.node.hidden = !remarks.on;
      fold.summary.lastChild.textContent = paI18n.t("setup_privacy.ignoreFold", { count: ignore.length });
      list.replaceChildren(
        ...ignore.map((name) => {
          const chip = el("span", "setup-word");
          const off = kit.iconButton("setup-word-off", "cross", paI18n.t("setup_privacy.ignoreRemove", { name }), () => unignore(name));
          off.disabled = saving;
          chip.append(el("span", "", name), off);
          return chip;
        }),
      );
      if (ignore.length < IGNORE_MAX) list.append(add);
      add.disabled = saving || !known;
    }

    async function unignore(name) {
      const sure = await ctx.confirm({ title: paI18n.t("setup_privacy.ignoreAsk", { name }), text: t.ignoreAskText, ok: t.remove });
      if (!sure) return;
      await saveRemarks({ ignore: remarks.ignore.filter((n) => n !== name) });
      remarks.add.focus();
    }

    async function loadRemarks() {
      if (remarks.saving) return;
      try {
        const value = await ctx.api("remarks/settings");
        if (remarks.saving) return;
        Object.assign(remarks, { on: value.on, fewer: value.fewer, ignore: value.ignore, known: true });
        remarks.error.hidden = true;
      } catch (error) {
        kit.failed(remarks.error, error, t);
      }
      renderRemarks();
    }

    // The server answers with the cleaned whole: names trimmed, no doubles.
    async function saveRemarks(change) {
      remarks.saving = true;
      remarks.error.hidden = true;
      renderRemarks();
      try {
        const value = await ctx.api("remarks/settings", change);
        Object.assign(remarks, { on: value.on, fewer: value.fewer, ignore: value.ignore });
        return true;
      } catch (error) {
        kit.failed(remarks.error, error, t);
        return false;
      } finally {
        remarks.saving = false;
        renderRemarks();
      }
    }

    // ---- The app's own browser: whether the character may use what was read there, the history, and clearing it
    // by a time range (sign-ins and saved passwords are in Settings › Connections).
    function buildBrowsing() {
      const { row, box: on, about } = kit.switchRow("browsing", t.browsingTitle, t.browsingText,
        (node) => saveBrowsing(node.checked));
      const error = kit.errorLine();
      about.after(error);
      on.disabled = true;
      const range = el("select", "setup-input setup-select setup-input-sm setup-history-range");
      range.setAttribute("aria-label", t.clearRange);
      for (const key of ["hour", "day", "all"]) {
        const option = el("option", "", t.ranges[key]);
        option.value = key;
        range.append(option);
      }
      const clear = kit.button("setup-button-secondary setup-button-sm setup-history-clear", t.clear, clearBrowsing);
      const tools = el("div", "setup-history-tools");
      tools.append(range, clear);
      const wipe = kit.optionRow(t.historyTitle, t.historyText, tools);
      kit.item("history", wipe.row);
      const done = el("p", "setup-option-now", t.cleared);
      done.hidden = true;
      wipe.about.after(done);
      wipe.row.append(buildHistory());
      row.hidden = wipe.row.hidden = true;
      Object.assign(browsing, { row, box: on, error, range, clear, wipeRow: wipe.row, done });
      return [row, wipe.row];
    }

    // The history, folded under its row: searched, a page opened again (a link opens in the app's browser), an
    // entry deleted; read a page at a time from /api/browser/history once unfolded.
    function buildHistory() {
      const fold = kit.fold(t.historyFold);
      fold.node.classList.add("setup-history");
      const search = kit.input("setup-history-search");
      search.type = "search";
      search.maxLength = 200;
      search.placeholder = t.historySearch;
      search.setAttribute("aria-label", t.historySearch);
      let timer = 0;
      search.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(() => loadHistory(true), 250);
      });
      const list = el("div", "setup-history-list");
      const more = kit.button("setup-button-secondary setup-button-sm setup-history-more", t.historyMore, () => loadHistory(false));
      more.hidden = true;
      const error = kit.errorLine();
      fold.body.append(search, list, more, error);
      fold.node.addEventListener("toggle", () => fold.node.open && loadHistory(true));
      Object.assign(history, { fold: fold.node, search, list, more, error });
      return fold.node;
    }

    async function loadHistory(first) {
      // Each fresh load counts up, so a page asked for before the search changed is dropped when it comes.
      const mine = first ? ++history.turn : history.turn;
      const query = new URLSearchParams({ q: history.search.value.trim() });
      if (!first) query.set("before", history.next);
      history.more.disabled = true;
      try {
        const value = await ctx.api(`browser/history?${query}`);
        if (mine !== history.turn) return;
        if (first) {
          history.list.replaceChildren();
          history.day = "";
          if (!value.pages.length) {
            history.list.append(el("p", "setup-help", query.get("q") ? t.historyNoMatch : t.historyNone));
          }
        }
        for (const page of value.pages) history.list.append(...entry(page));
        history.next = value.next;
        history.more.hidden = value.next === null;
        history.error.hidden = true;
      } catch (error) {
        kit.failed(history.error, error, t);
      } finally {
        history.more.disabled = false;
      }
    }

    // One entry: its time, its title and site as a link, and its delete; a line for its day before the first of it.
    function entry(page) {
      const nodes = [];
      if (page.day !== history.day) {
        history.day = page.day;
        nodes.push(el("p", "setup-history-day", dayLabel(page.at)));
      }
      const row = el("div", "setup-history-row");
      const time = new Date(page.at * 1000).toLocaleTimeString(paI18n.locale, { hour: "2-digit", minute: "2-digit" });
      const link = el("a", "setup-history-link");
      link.href = page.url;
      link.target = "_blank";
      link.rel = "noreferrer";
      link.title = page.url;
      link.append(el("span", "setup-history-title", page.title || page.host), el("span", "setup-history-host", page.host));
      const off = kit.iconButton("setup-word-off setup-history-off", "cross",
        paI18n.t("setup_privacy.historyRemove", { title: page.title || page.host }), () => removeEntry(page, row, off));
      row.append(el("span", "setup-history-time", time), link, off);
      nodes.push(row);
      return nodes;
    }

    async function removeEntry(page, row, off) {
      off.disabled = true;
      try {
        await ctx.api("browser/history", { url: page.url, day: page.day });
      } catch (error) {
        off.disabled = false;
        return kit.failed(history.error, error, t);
      }
      // A day left with no entry loses its line.
      const before = row.previousElementSibling;
      const after = row.nextElementSibling;
      row.remove();
      if (before?.classList.contains("setup-history-day") && (!after || after.classList.contains("setup-history-day"))) {
        before.remove();
      }
      if (!history.list.querySelector(".setup-history-row")) loadHistory(true);
    }

    // Today · Fri, Nov 20, as the chat's day lines read.
    function dayLabel(at) {
      const date = new Date(at * 1000);
      const start = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
      const back = Math.round((start(new Date()) - start(date)) / 86400000);
      const year = date.getFullYear() !== new Date().getFullYear() ? { year: "numeric" } : {};
      const day = date.toLocaleDateString(paI18n.locale, { weekday: "short", month: "short", day: "numeric", ...year });
      const near = back === 0 ? paI18n.t("chat.today") : back === 1 ? paI18n.t("chat.yesterday") : "";
      return near ? `${near} · ${day}` : day;
    }

    async function loadBrowsing() {
      try {
        const value = await ctx.api("browser");
        browsing.row.hidden = browsing.wipeRow.hidden = permits.fold.node.hidden = !value.builtin;
        browsing.box.checked = value.shared;
        browsing.box.disabled = false;
        browsing.error.hidden = true;
      } catch (error) {
        kit.failed(browsing.error, error, t);
      }
    }

    async function saveBrowsing(on) {
      browsing.box.disabled = true;
      browsing.error.hidden = true;
      try {
        browsing.box.checked = (await ctx.api("browser", { shared: on })).shared;
      } catch (error) {
        browsing.box.checked = !on;
        kit.failed(browsing.error, error, t);
      } finally {
        browsing.box.disabled = false;
      }
    }

    async function clearBrowsing() {
      const range = browsing.range.value;
      const sure = await ctx.confirm({ title: t.clearAsk[range], text: t.clearAskText, ok: t.clear });
      if (!sure) return;
      kit.busy(browsing.clear, true);
      browsing.done.hidden = true;
      try {
        await ctx.api("browser/clear", { range });
        browsing.done.hidden = false;
        if (history.fold.open) loadHistory(true);
      } catch (error) {
        kit.failed(browsing.error, error, t);
      } finally {
        kit.busy(browsing.clear, false);
      }
    }

    // ---- The site permissions decided in the app's browser, folded: each site's kinds, allowed always or refused,
    // each taken back with its cross (the site is asked again next time). Read once unfolded.
    function buildPermits() {
      const fold = kit.fold(t.permitsFold);
      kit.item("permits", fold.node).classList.add("setup-permits");
      const list = el("div", "setup-sites-list");
      const error = kit.errorLine();
      fold.body.append(list, error);
      fold.node.hidden = true;
      fold.node.addEventListener("toggle", () => fold.node.open && changePermits());
      Object.assign(permits, { fold, list, error });
      return fold.node;
    }

    function renderPermits(sites) {
      const kinds = paI18n.words("browse").prompt.kinds;
      if (!sites.length) return permits.list.replaceChildren(el("p", "setup-help", t.permitsNone));
      permits.list.replaceChildren(...sites.map((site) => {
        const item = el("div", "setup-site");
        const chips = el("div", "setup-words");
        item.append(el("p", "setup-option-name", site.host), chips);
        for (const { kind, state } of site.kinds) {
          // As a list's first word: capitalized where the language has capitals.
          const what = kinds[kind].charAt(0).toLocaleUpperCase(paI18n.locale) + kinds[kind].slice(1);
          const chip = el("span", "setup-word setup-permit");
          chip.append(el("span", "", `${what} · ${t.permitStates[state]}`),
            kit.iconButton("setup-word-off setup-permit-off", "cross", paI18n.t("setup_privacy.allowedOff", { what }),
              () => changePermits({ origin: site.origin, kind })));
          chips.append(chip);
        }
        return item;
      }));
    }

    // The list as it stands, after taking one back when `change` names it.
    async function changePermits(change) {
      permits.error.hidden = true;
      try {
        renderPermits((await ctx.api("browser/permissions", change)).sites);
      } catch (error) {
        kit.failed(permits.error, error, t);
      }
    }

    // ---- Per site: what the character may do there without asking, the feed read in the background, the ways kept.
    function buildSites() {
      const fold = kit.fold(paI18n.t("setup_privacy.sitesFold", { count: 0 }));
      kit.item("sites", fold.node).classList.add("setup-sites");
      const list = el("div", "setup-sites-list");
      const error = kit.errorLine();
      fold.body.append(list, error);
      fold.node.hidden = true;
      Object.assign(places, { fold, list, error });
      return fold.node;
    }

    function renderSites(rows) {
      places.fold.summary.lastChild.textContent = paI18n.t("setup_privacy.sitesFold", { count: rows.length });
      if (!rows.length) return places.list.replaceChildren(el("p", "setup-help", t.sitesNone));
      places.list.replaceChildren(...rows.map((row) => {
        const item = el("div", "setup-site");
        // Acting there without asking is a row of the permission rules above; forgetting the site takes it too.
        item.append(el("p", "setup-option-name", row.site));
        const id = `feed-${row.site.replace(/[^a-z0-9]/gi, "-")}`;
        const feed = kit.switchRow(id, t.feedTitle, row.feed.stopped ? `${t.feedWarn} ${t.feedStopped}` : t.feedWarn,
          async (node) => {
            if (node.checked) {
              node.checked = false;
              const sure = await ctx.confirm({ title: t.feedAsk, text: t.feedWarn, ok: t.feedYes });
              if (!sure) return;
            }
            changeSites("browser/sites", { site: row.site, feed: !row.feed.on });
          });
        feed.box.checked = row.feed.on;
        item.append(feed.row);
        const tools = el("div", "setup-site-tools");
        if (row.learned || row.allowed.length || row.feed.on) {
          tools.append(kit.button("setup-button-secondary setup-button-sm", t.forget, async () => {
            const sure = await ctx.confirm({ title: paI18n.t("setup_privacy.forgetAsk", { site: row.site }), text: t.forgetText, ok: t.forget });
            if (sure) changeSites("browser/sites", { site: row.site, forget: "all" });
          }));
        }
        if (tools.childElementCount) item.append(tools);
        return item;
      }));
    }

    async function loadSites() {
      try {
        const value = await ctx.api("browser/sites");
        places.fold.node.hidden = browsing.row.hidden;
        places.error.hidden = true;
        renderSites(value.sites);
      } catch (error) {
        kit.failed(places.error, error, t);
      }
    }

    async function changeSites(path, change) {
      places.error.hidden = true;
      try {
        await ctx.api(path, change);
      } catch (error) {
        kit.failed(places.error, error, t);
      }
      loadSites();
    }

    // ---- Web search: the keyless engines, or a search API whose key the person brings; the key is never shown.
    function buildSearch() {
      const fold = kit.fold(t.searchTitle);
      kit.item("search-key", fold.node);
      const remove = kit.button("setup-button-secondary setup-button-sm", t.searchRemove, () => changeSearch({ search: "" }));
      const using = kit.optionRow(t.searchUsing, "", remove);
      const apis = kit.choices(t.searchApi, Object.keys(SEARCH_APIS).map((id) => [id, SEARCH_APIS[id].name]), (id) => {
        search.api = id;
        renderSearch();
      });
      for (const item of apis.group.children) item.prepend(searchMark(item.dataset.value));
      const apiRow = kit.optionRow(t.searchApi, "", apis.group);
      const key = kit.input();
      key.type = "password";
      const keyField = kit.field(t.searchKey, key);
      const error = kit.errorLine();
      const save = kit.button("setup-button-primary", t.searchSave, () => {
        if (!key.value.trim()) return;
        kit.busy(save, true, t.searchChecking);
        changeSearch({ search: search.api, key: key.value }).then(() => {
          kit.busy(save, false, t.searchSave);
          if (error.hidden) key.value = "";
        });
      });
      key.addEventListener("keydown", (event) => event.key === "Enter" && !event.isComposing && save.click());
      const keyRow = el("div", "setup-inline");
      keyRow.append(keyField.wrap, save);
      fold.body.append(using.row, apiRow.row, keyRow, error);
      Object.assign(search, { remove, using, apis, apiRow, key, keyField, keyRow, error });
      return fold.node;
    }

    // The service's own mark (providermarks.js).
    function searchMark(id) {
      const box = el("span", "setup-search-mark");
      box.setAttribute("aria-hidden", "true");
      box.innerHTML = window.paProviderMarks?.[id] || "";
      return box;
    }

    function renderSearch() {
      const chosen = SEARCH_APIS[search.now];
      search.using.about.hidden = search.now === null;
      search.using.about.replaceChildren(...(chosen ? [searchMark(search.now), el("span", "", chosen.name)] : [t.searchKeyless]));
      search.remove.hidden = !chosen;
      search.remove.disabled = search.posting;
      search.apiRow.row.hidden = search.keyRow.hidden = Boolean(chosen);
      search.apis.set(search.api, search.posting);
      const get = paI18n.t("setup_privacy.searchGet", { name: SEARCH_APIS[search.api].name });
      search.keyField.help([kit.link(get, SEARCH_APIS[search.api].keys)]);
      search.key.disabled = search.posting;
    }

    // The service in use, after the change `change` names when it names one.
    async function changeSearch(change) {
      if (search.posting) return;
      search.posting = true;
      search.error.hidden = true;
      renderSearch();
      try {
        search.now = (await ctx.api("search", change)).search;
      } catch (error) {
        kit.failed(search.error, error, t);
      }
      search.posting = false;
      renderSearch();
    }

    renderRemarks();

    function show() {
      loadAct();
      loadGuards();
      loadRules();
      if (act.record.node.open) loadRecord();
      loadRemarks();
      loadBrowsing().then(loadSites);
      if (permits.fold.node.open) changePermits();
      changeSearch();
    }

    return { node, show };
  });
})();
