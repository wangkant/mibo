"use strict";
// Settings › Privacy & security (page key "privacy"): what the character may do on this computer, then what it may
// read and keep.
// - Permissions: the one acting mode (/api/shell {mode}: off, read only, automatic review, safety/acting.py), the one table
//   of permission rules for folders, programs, sites and connectors with the person's own sentences (/api/rules,
//   panels/rules.py; /api/shell/pick; a program's tier at /api/programs {tier}) and what is never done (the never lists),
//   the record (/api/shell/log, /api/programs/log), and under Advanced what most people leave alone: the protection level
//   (/api/guardset), Windows' limits on commands (/api/shell {limits}) and pictures of windows (/api/programs {pictures},
//   Windows). Everything about an action is decided by the app (mibo/shell, mibo/desk, mibo/safety/acting.py), not the
//   model; raising what it may do is taken only from the app window's own page.
// - Privacy: whether the character notices what is in front (/api/remarks/settings), whether it says fewer lines of
//   its own, and the programs it never looks at; and the web search service whose key the person brings (/api/search:
//   panels/search.py).
// The page says a choice in a few words; the rules in full are in docs/RULES.md and its translations, which Learn more opens.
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
  // The papers of the running version, at its release's tag.
  const PAPERS = "https://github.com/wangkant/mibo/blob/v{v}/";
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
    const remarks = { on: true, fewer: false, ignore: [], here: true, saving: false, known: false };
    const rules = {};
    // The service in use (null until read), the one chosen for a new key, and whether a change is under way.
    const search = { now: null, api: "brave", posting: false };
    const node = kit.section("privacy");
    node.append(buildMode(), kit.group("", buildRules(), buildRecord(), buildAdvanced()),
      kit.group(t.privacyTitle, ...buildRemarks(), buildSearch()));

    // ============================================================ what it may do on this computer ==

    // ---- How much it does by itself: the one acting mode, for every place it acts in (safety/acting.py), as Claude Code's
    // one permission mode is chosen in one place (code.claude.com/docs/en/permission-modes), each with its own line, and
    // under them what no mode changes, with the way to the rules in full. Raising it from off says what that means first.
    function buildMode() {
      const box = kit.item("mode", kit.card(t.modeName));
      const options = MODES.map((value) => [value, t.modes[value]]);
      const mode = kit.among(el("div", "setup-options"), t.modeName, options, setMode, {
        cls: "setup-option setup-choice",
        draw(one, text, value) {
          const words = el("span", "setup-option-words");
          words.append(el("span", "setup-option-name", text), el("span", "setup-option-text", t.modeTexts[value]));
          one.append(words, kit.icon("check", "setup-icon setup-choice-tick"));
        },
      });
      kit.hold(mode.group, true);
      const elevated = el("p", "setup-error", sh.elevated);
      elevated.hidden = true;
      const error = kit.errorLine();
      const always = el("p", "setup-under");
      const more = kit.link(t.learnMore, PAPERS.replace("{v}", kit.state.version) + t.learnAt);
      always.append(t.modeAlways, paI18n.t("setup_device.join"), more);
      box.append(mode.group, elevated, error, always, ...(DESK ? [] : [el("p", "setup-under", t.onlyWindows)]));
      Object.assign(act, { mode, elevated, modeError: error });
      return box;
    }

    async function setMode(value) {
      if (value === act.view.mode) return;
      const pressed = document.activeElement;
      if (act.view.mode === "off") {
        const sure = await ctx.confirm({ title: t.modeAsk, text: t.modeAskText, ok: t.modeYes });
        pressed.focus();
        if (!sure) return;
      }
      act.mode.set(value);
      await shellChange({ mode: value }, act.modeError);
    }

    // ---- What most people leave alone, folded.
    function buildAdvanced() {
      const fold = kit.fold(paI18n.t("setup_model.advanced"));
      fold.node.dataset.fold = "advanced";
      const rows = el("div", "setup-options");
      rows.append(buildGuards(), buildLimits(), buildPictures());
      fold.body.append(rows);
      return fold.node;
    }

    // ---- Which guardrails hold (mibo/guards): the line names the set the models in use give; the select lets the person
    // keep the full set for every model. Back to "by model" is taken from the app's own page only (/api/guardset).
    function buildGuards() {
      const options = [["model", g.by_model, g.by_model_text], ["full", g.full_always, g.full_chosen]];
      // What is never done differs between the sets, so the lists are read again.
      const select = kit.select(g.name, options, (choice) => loadGuards({ choice }).then(loadAct));
      select.disabled = true;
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
      const asked = (act.guards.asked = {});
      try {
        const view = await ctx.api("guardset", change);
        // A later press has asked again: its answer is the one that shows, whichever comes last.
        if (act.guards.asked !== asked) return;
        act.guards.view = view;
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

    // ---- Pictures of a window only a picture can work (other programs' windows, on Windows), shown while it may act; what
    // is sent, and where, is said in full when it is turned on.
    function buildPictures() {
      const pic = kit.switchRow("pictures", pr.pictures, pr.picturesText, (box) => setPictures(box.checked));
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
      const fold = kit.fold(r.fold_zero);
      kit.item("rules", fold.node);
      const list = el("div");
      const said = el("div", "setup-allow-rules");
      kit.item("standing", said);
      const saidList = el("div");
      said.append(el("p", "setup-option-name", r.saidTitle), saidList);
      const kind = kit.select(r.addKind, ADDED.map((value) => [value, r.kinds[value]]));
      const input = kit.input();
      const decision = kit.select(r.addDecision, []);
      const error = kit.errorLine();
      const add = kit.button("setup-button-sm", r.add, addRule);
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !paKit.composing(event)) addRule();
      });
      kind.addEventListener("change", fillAdd);
      const addRow = el("div", "setup-shell-add");
      addRow.append(kind, input, decision);
      const acts = el("div", "setup-acts");
      acts.append(add);
      // In the app window: the system's own folder dialog (pywebview), and the folder picked is allowed.
      if (ctx.told) acts.append(kit.button("setup-button-sm", sh.pick, pickFolder));
      fold.body.append(el("p", "setup-help", r.text), list, addRow, acts, error, said, buildNever());
      Object.assign(rules, { fold, list, saidList, kind, input, decision, add, error, rows: [], kept: new Map(), said: new Map() });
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
      if (row.kind === "site") return [row.key === "*" ? r.everySite : row.key, [kind]];
      if (row.kind === "connector") {
        return [row.tool ? paI18n.t("setup_rules.tool", { server: row.key, tool: row.tool })
          : paI18n.t("setup_rules.writeTools", { server: row.key }), [kind]];
      }
      if (row.match === "name") return [paI18n.t("setup_rules.word", { word: row.key }), [kind]];
      return [row.shown || baseName(row.key),
        [kind, row.within ? paI18n.t("setup_rules.within", { folder: row.within }) : "", row.exe || row.key]];
    }

    // A rule's row, and how it is told anew in place.
    function ruleRow() {
      let row;
      const controls = el("div", "setup-programs-controls");
      const pick = kit.select("", [], (value) => changeRules({
        change: { ...(row.id === null ? { kind: row.kind, key: row.key } : { id: row.id }), ...sent(value) } }));
      // What a kept program may do in its windows: full, clicks only or look only, never more than its category
      // allows (desk/grants.py: a tier is lowered, never raised past it). /api/programs gives that most; until it
      // has answered only the tier as kept is offered, and the list is filled again when the control is used.
      const tier = kit.select("", [], (value) => deskChange({ tier: { key: row.key, tier: value } }, rules.error).then(loadRules));
      const fill = () => {
        const kept = act.desk?.grants.find((one) => one.key === row.key);
        const tiers = ["full", "click", "view"];
        tier.replaceChildren(...(kept ? tiers.slice(tiers.indexOf(kept.most)) : [row.tier])
          .map((value) => new Option(pr.tiers[value], value)));
        tier.value = kept ? kept.tier : row.tier;
      };
      tier.addEventListener("focus", fill);
      controls.append(pick);
      const made = listRow(controls, () => changeRules({ remove: row.id }));
      return {
        node: made.node,
        control: pick,
        update(now) {
          row = now;
          const [name, line] = named(row);
          const words = line.filter(Boolean).join(" · ");
          made.say(name, words, [name, words].join("\n"), row.id === null ? "" : paI18n.t("setup_rules.remove", { name }));
          pick.setAttribute("aria-label", paI18n.t("setup_rules.decisionOf", { name }));
          pick.replaceChildren(...choices(row).map(([value, label]) => new Option(label, value)));
          pick.value = chosen(row);
          tier.setAttribute("aria-label", paI18n.t("setup_programs.tierOf", { name }));
          if (!row.tier || !DESK) return tier.remove();
          fill();
          controls.append(tier);
        },
      };
    }

    // A sentence of theirs, with its day, its decision when it is a limit (safety/standing.py: ask), and the app's question
    // it followed (standing.asked_before).
    function saidRow() {
      let row;
      const made = listRow(null, () => changeRules({ remove: row.id }));
      return {
        node: made.node,
        control: made.off,
        update(now) {
          row = now;
          const limit = row.decision === "ask" ? [r.decisions.ask] : [];
          made.say(row.key, [new Date(row.at * 1000).toLocaleDateString(paI18n.locale), ...limit, ...(row.about || []).slice(-1)].join(" · "),
            [row.key, ...(row.about || [])].join("\n"), paI18n.t("setup_privacy.standingRemove", { text: row.key }));
        },
      };
    }

    // The rows of `list` as they now are, each kept by what it names, so a control in one keeps the focus while it is told
    // anew. A row that went with the focus in it hands it to the row in its place, else to the field that adds one.
    function drawList(list, kept, rows, make, none) {
      const names = rows.map((row) => JSON.stringify([row.kind, row.match, row.key, row.tool, row.within]));
      const held = list.contains(document.activeElement) && document.activeElement;
      const at = held ? [...kept.values()].findIndex((one) => one.node.contains(held)) : -1;
      for (const [name, one] of [...kept])
        if (!names.includes(name)) {
          one.node.remove();
          kept.delete(name);
        }
      list.querySelector(":scope > .setup-help")?.remove();
      rows.forEach((row, n) => {
        const one = kept.get(names[n]) || make();
        one.update(row);
        kept.set(names[n], one);
        if (list.children[n] !== one.node) list.insertBefore(one.node, list.children[n] || null);
      });
      if (!rows.length) list.append(el("p", "setup-help", none));
      if (!held || held === document.activeElement) return;
      const next = kept.get(names[Math.min(at, names.length - 1)]);
      (held.isConnected ? held : next ? next.control : rules.input).focus();
    }

    function drawRules() {
      const said = rules.rows.filter((row) => row.kind === "said");
      const rows = rules.rows.filter((row) => row.kind !== "said");
      const count = rules.rows.length;
      rules.fold.value(count && paI18n.t("setup_rules.count", { count }));
      drawList(rules.list, rules.kept, rows, ruleRow, r.none);
      drawList(rules.saidList, rules.said, said, saidRow, t.standingText);
    }

    function fillAdd() {
      const kind = rules.kind.value;
      rules.input.placeholder = r.placeholders[kind];
      rules.input.setAttribute("aria-label", r.placeholders[kind]);
      rules.decision.replaceChildren(...choices({ kind }).map(([value, label]) => new Option(label, value)));
    }

    async function addRule() {
      const key = rules.input.value.trim();
      if (rules.adding) return;
      if (!key) return rules.input.focus();
      rules.adding = true;
      kit.busy(rules.add, true);
      const done = await changeRules({ add: { kind: rules.kind.value, key, ...sent(rules.decision.value) } });
      kit.busy(rules.add, false);
      rules.adding = false;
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
    // its cross (none for a default row); `say` tells it.
    function listRow(control, remove) {
      const node = el("div", "setup-shell-row");
      const words = el("div", "setup-option-words");
      const name = el("p", "setup-option-name");
      const line = el("p", "setup-option-text");
      words.append(name, line);
      const end = el("div", "setup-shell-row-end");
      if (control) end.append(control);
      const off = kit.iconButton("setup-word-off", "cross", "", remove);
      node.append(words, end);
      function say(called, about, tip, label) {
        name.textContent = called;
        line.textContent = about;
        words.title = tip;
        if (!label) return off.remove();
        off.title = label;
        off.setAttribute("aria-label", label);
        if (!off.isConnected) end.append(off);
      }
      return { node, off, say };
    }

    // ---- Never: the commands never run and the programs never operated, whatever a rule says; under the rules.
    function buildNever() {
      const fold = kit.fold(t.neverFold, true);
      kit.item("never", fold.node);
      const commands = el("ul", "setup-shell-never");
      const programs = el("div", "setup-part");
      programs.hidden = true;
      const named = el("ul", "setup-shell-never");
      programs.append(el("p", "setup-help", pr.neverText), named);
      fold.body.append(el("p", "setup-help", sh.neverText), commands, programs, el("p", "setup-help", sh.asksText));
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
    // set up through the administrator prompt, shell/netguard.py). The line says what the level in use does; a step down, or
    // up to strong, says what it does first.
    function buildLimits() {
      const select = kit.select(sh.limitsTitle, LIMITS.map((value) => [value, t.limits[value], t.limitsTexts[value]]), setLimits);
      const { row, about } = kit.optionRow(sh.limitsTitle, " ", select);
      kit.item("limits", row);
      row.hidden = true;
      const failed = el("p", "setup-option-text", t.limitsPart);
      const error = kit.errorLine();
      about.after(failed, error);
      Object.assign(act, { limitsRow: row, limitsAbout: about, limits: select, limitsFailed: failed, limitsError: error });
      return row;
    }

    function renderLimits() {
      const kept = act.view.limits;
      act.limitsRow.hidden = !kept;
      if (!kept) return;
      act.limits.value = kept.level;
      kit.hold(act.limits, false);
      act.limitsAbout.textContent = t.limitsTexts[kept.level];
      act.limitsFailed.hidden = kept.level === "off" || !kept.failed.length;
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
      kit.hold(act.limits, true);
      await shellChange({ limits: level }, act.limitsError);
    }

    // ---- The record: every command, and what was done in which program, newest first; cleared together.
    function buildRecord() {
      const fold = kit.fold(t.recordFold);
      kit.item("record", fold.node);
      const commands = el("div", "setup-shell-log");
      const programs = el("div", "setup-shell-log");
      const programsPart = el("div", "setup-part");
      programsPart.append(el("p", "setup-option-name", t.recordPrograms), programs);
      programsPart.hidden = true;
      const clear = kit.button("setup-button-sm", pr.logClear, clearRecord);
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
      const outcome = (sh.outcomes[row.outcome] || row.outcome || "") + (row.outcome === "ran" && Number(row.code) ? paI18n.t("setup_shell.code", { count: row.code }) : "")
        + (sh.hows[row.how] ? ` · ${sh.hows[row.how]}` : "");
      item.append(el("p", "setup-option-name", said), el("p", "setup-help", `${when(row.at)} · ${outcome}`));
      if (row.command) {
        const more = kit.fold(sh.command, true);
        more.body.append(paKit.scrolls(el("pre", "setup-shell-pre", row.command)));
        if (row.out) more.body.append(el("p", "setup-help", sh.result), paKit.scrolls(el("pre", "setup-shell-pre", row.out)));
        item.append(more.node);
      }
      return item;
    }

    function programSaid(row) {
      if (row.do === "switch") return pr.switchLine[row.line] || row.line || "";
      // No language's word order holds for a label beside what it was done to, so each stands apart.
      return [pr.does[row.do] || row.do, row.target, row.kind && (pr.kinds[row.kind] || row.kind),
        row.status && (pr.statuses[row.status] || row.status)].filter(Boolean).join(" · ");
    }

    function programEntry(row) {
      const item = el("div", "setup-shell-entry");
      const where = [row.program, row.window].filter(Boolean).join(" · ");
      item.append(el("p", "setup-option-name", programSaid(row)), el("p", "setup-help", [row.t, where].filter(Boolean).join(" · ")));
      if (row.text) {
        const more = kit.fold(pr.typed, true);
        more.body.append(paKit.scrolls(el("pre", "setup-shell-pre", row.text)));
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
      if (!(await ctx.confirm({ title: pr.logClearAsk, text: pr.logClearText, ok: pr.logClear, danger: true }))) return;
      try {
        await Promise.all([ctx.api("shell/log", { clear: true }), act.desk && ctx.api("programs/log", { clear: true })]);
      } catch (error) {
        kit.failed(act.recordError, error, t);
      }
      loadRecord();
    }

    function renderAct() {
      const { view, desk } = act;
      act.mode.set(view.mode);
      act.elevated.hidden = !view.elevated;
      act.pictures.row.hidden = !desk || view.mode === "off";
      if (desk) {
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
      kit.hold(act.mode.group, true);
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

    // ---- Remarks on what is in front, and the programs it never looks at: the desktop pet's, so shown where there is one.
    function buildRemarks() {
      const { row, words, box: on } = kit.switchRow("remarks", t.remarksTitle, "",
        (node) => saveRemarks({ on: node.checked }));
      const error = kit.errorLine();
      words.append(error);
      // Shown only while the switch is on.
      const fold = kit.fold(t.ignoreFold);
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
        if (event.key !== "Enter" || paKit.composing(event) || !name) return;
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
      fold.body.append(el("p", "setup-help", t.remarksText), help, list);
      Object.assign(remarks, { row, box: on, error, fold, list, add });
      return [row, buildFewer(), fold.node];
    }

    // ---- Fewer lines of its own: also what asking for fewer messages in the chat turns on, taken back here.
    function buildFewer() {
      const { row, box: on } = kit.switchRow("fewer", t.fewerTitle, "", (node) => saveRemarks({ fewer: node.checked }));
      Object.assign(remarks, { fewerRow: row, fewerBox: on });
      return row;
    }

    function renderRemarks() {
      const { box: on, fold, list, add, ignore, saving, known } = remarks;
      on.checked = remarks.on;
      for (const one of [on, remarks.fewerBox]) {
        one.disabled = !known;
        kit.hold(one, saving);
      }
      remarks.row.hidden = !remarks.here;
      remarks.fewerRow.hidden = !(remarks.here && remarks.on);
      remarks.fewerBox.checked = remarks.fewer;
      fold.node.hidden = !(remarks.here && remarks.on);
      fold.value(ignore.length && paI18n.t("setup_privacy.ignoreCount", { count: ignore.length }));
      list.replaceChildren(
        ...ignore.map((name) => {
          const chip = el("span", "setup-word");
          const off = kit.iconButton("setup-word-off", "cross", paI18n.t("setup_privacy.ignoreRemove", { name }), () => unignore(name));
          kit.hold(off, saving);
          chip.append(el("span", "", name), off);
          return chip;
        }),
      );
      if (ignore.length < IGNORE_MAX) list.append(add);
      add.disabled = !known;
      add.readOnly = saving;
    }

    async function unignore(name) {
      const sure = await ctx.confirm({ title: paI18n.t("setup_privacy.ignoreAsk", { name }), text: t.ignoreAskText, ok: t.remove, danger: true });
      if (!sure) return;
      await saveRemarks({ ignore: remarks.ignore.filter((n) => n !== name) });
      remarks.add.focus();
    }

    async function loadRemarks() {
      if (remarks.saving) return;
      try {
        const value = await ctx.api("remarks/settings");
        if (remarks.saving) return;
        Object.assign(remarks, { on: value.on, fewer: value.fewer, ignore: value.ignore, here: value.available, known: true });
        remarks.error.hidden = true;
      } catch (error) {
        kit.failed(remarks.error, error, t);
      }
      renderRemarks();
    }

    // The server answers with the cleaned whole: names trimmed, no doubles.
    async function saveRemarks(change) {
      const { on, fewer, ignore } = remarks;
      Object.assign(remarks, change);
      remarks.saving = true;
      remarks.error.hidden = true;
      renderRemarks();
      try {
        const value = await ctx.api("remarks/settings", change);
        Object.assign(remarks, { on: value.on, fewer: value.fewer, ignore: value.ignore });
        return true;
      } catch (error) {
        Object.assign(remarks, { on, fewer, ignore });
        kit.failed(remarks.error, error, t);
        return false;
      } finally {
        remarks.saving = false;
        renderRemarks();
      }
    }

    // ---- Web search: the keyless engines, or a search API whose key the person brings; the key is never shown.
    function buildSearch() {
      const fold = kit.fold(t.searchTitle);
      kit.item("search-key", fold.node);
      const remove = kit.button("setup-button-sm", t.searchRemove, () => changeSearch({ search: "" }));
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
      const save = kit.button("", t.searchSave, () => {
        if (!key.value.trim()) {
          keyField.error(paI18n.t("setup_model.errors.key_required"));
          return key.focus();
        }
        kit.busy(save, true, t.searchChecking);
        changeSearch({ search: search.api, key: key.value }).then(() => {
          kit.busy(save, false, t.searchSave);
          if (error.hidden) key.value = "";
        });
      });
      key.addEventListener("input", () => keyField.error(""));
      key.addEventListener("keydown", (event) => event.key === "Enter" && !paKit.composing(event) && save.click());
      const keyRow = el("div", "setup-inline");
      keyRow.append(keyField.wrap, save);
      fold.body.append(using.row, apiRow.row, keyRow, error);
      Object.assign(search, { fold, remove, using, apis, apiRow, key, keyField, keyRow, error });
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
      search.using.row.hidden = !chosen;
      if (chosen) {
        search.using.about.replaceChildren(searchMark(search.now), el("span", "", chosen.name));
        search.using.about.hidden = false;
      }
      search.fold.value(chosen ? chosen.name : search.now === null ? "" : t.searchKeyless);
      kit.hold(search.remove, search.posting);
      search.apiRow.row.hidden = search.keyRow.hidden = Boolean(chosen);
      search.apis.set(search.api, search.posting);
      const get = paI18n.t("setup_privacy.searchGet", { name: SEARCH_APIS[search.api].name });
      search.keyField.help([kit.link(get, SEARCH_APIS[search.api].keys)]);
      search.key.readOnly = search.posting;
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
      changeSearch();
    }

    return { node, show };
  });
})();
