"use strict";
// Settings › Skills, three views. Installed: the skills the person added, which the character may load when a request
// fits one (/api/skills), a row each with a switch, where it came from and its version, updates from the market,
// removing one, adding one from a folder, a zip or an address on a public git host, and copying in the ones other agents
// keep in this profile.
// Built in: the skills that come with the app, in their groups, a switch each and nothing to remove; one whose name a
// folder of the person's own takes says so in place of its switch.
// Market: the catalog of public skills (/api/skills/market), searched and sorted here, a detail view with what a
// skill needs, its licence, its source and the scan's result, and its SKILL.md read from the source at that moment.
// Skills their publisher ships as one plugin are one tile, a package, that opens to its skills; each is still
// installed, updated and removed on its own, and a search finds it alone, its package named.
// The catalog is data from the network: every string goes on the page as text, never as markup. What a skill may
// do is decided by the app (mibo/skills): it is guidance only, and every action is still asked in the chat.
(() => {
  const MAX_UPLOAD = 64 * 1024 * 1024;
  // Commands and scripts run on Windows only (shell/tool.py).
  const WINDOWS = /Windows/.test(navigator.userAgent);

  window.paSetup.part("skills", (kit) => {
    const { el, icon, link, fact } = kit;
    // The safety check's own errors and notes (mibo/skills/market.py) join the page's words.
    const own = kit.words("setup_skills");
    const scan = kit.words("skillscan");
    const t = { ...own, errors: { ...own.errors, ...scan.errors }, notes: { ...own.notes, ...scan.notes } };
    const ctx = kit.ctx;
    const node = el("div", "setup-section-skills");
    let view = null;
    let market = null;
    let shown = "installed";
    const query = { text: "", category: "", sub: "", sort: "popular" };
    let detailId = "";
    // The package open, and the one a skill's view was opened from, which its back returns to.
    let packId = "";
    let detailFrom = "";

    const short = (sha) => String(sha || "").slice(0, 7);
    const title = (one) => paI18n.pick(one.title) || one.name;
    const about = (one) => paI18n.pick(one.about);
    const ownerOf = (one) => (one.source.host === "github.com" ? one.source.repo.split("/")[0] : "");
    const skillOf = (id) => market.skills.find((one) => one.id === id);
    const packageOf = (id) => market.packages.find((pack) => pack.id === id);
    const membersOf = (pack) => pack.skills.map(skillOf).filter(Boolean);
    function licenceName(spdx) {
      const code = String(spdx).toUpperCase();
      return code === "NONE" ? t.licenceNone : code === "CUSTOM" ? t.licenceCustom : String(spdx);
    }

    // ---- The three views
    const tabs = kit.choices(t.views, [["installed", t.installedTab], ["builtin", t.builtinTab], ["market", t.marketTab]], (value) => switchTo(value));
    const installedPane = el("div", "skm-pane");
    const builtinPane = el("div", "skm-pane");
    const marketPane = el("div", "skm-pane");
    node.append(installedPane, builtinPane, marketPane);

    // ================================================================ installed

    const toolbar = el("div", "skm-toolbar");
    const countLine = el("p", "skm-count");
    const updateAll = kit.button("setup-button-primary setup-button-sm", "", () => updateEvery());
    updateAll.hidden = true;
    const importOpen = kit.button("setup-button-secondary setup-button-sm", t.importOpen, () => lookElsewhere());
    const open = kit.button("setup-button-secondary setup-button-sm", t.openFolder, () => change({ open: true }));
    const tools = el("div", "skm-toolbar-actions");
    tools.append(updateAll, importOpen, open);
    toolbar.append(countLine, tools);
    const installedNote = el("p", "setup-help");
    installedNote.setAttribute("role", "status");
    installedNote.hidden = true;

    const importCard = kit.card(t.importTitle);
    importCard.hidden = true;
    const importHelp = el("p", "setup-help", t.importHelp);
    const importList = el("div", "setup-options");
    const importError = kit.errorLine();
    const importGo = kit.button("setup-button-primary setup-button-sm", paI18n.t("setup_skills.importGo", { count: 0 }), () => importChosen());
    const importClose = kit.button("setup-button-ghost setup-button-sm", t.importCancel, () => {
      importCard.hidden = true;
      importOpen.focus();
    });
    const importButtons = el("div", "skm-row-actions");
    importButtons.append(importGo, importClose);
    importCard.append(importHelp, importList, importError, importButtons);

    // With none installed: what to do about it, in the place of the count and the rows.
    const none = el("div", "skm-none");
    const noneActs = el("div", "setup-acts");
    noneActs.append(kit.button("setup-button-primary", t.marketTab, () => {
      switchTo("market");
      search.focus();
    }));
    none.append(el("p", "", t.none), noneActs);
    none.hidden = true;
    const list = el("div", "setup-options skm-list");
    const listError = kit.errorLine();

    const addFold = kit.fold(t.addTitle);
    addFold.node.classList.add("skm-add");
    const more = el("div", "setup-options");
    more.append(addFold.node);
    const addText = el("p", "setup-help", t.addText);
    const folderPicker = el("input");
    folderPicker.type = "file";
    folderPicker.hidden = true;
    folderPicker.webkitdirectory = true;
    folderPicker.multiple = true;
    const zipPicker = el("input");
    zipPicker.type = "file";
    zipPicker.hidden = true;
    zipPicker.accept = ".zip,application/zip";
    const pickFolder = kit.button("setup-button-secondary setup-button-sm", t.pickFolder, () => folderPicker.click());
    const pickZip = kit.button("setup-button-secondary setup-button-sm", t.pickZip, () => zipPicker.click());
    const picks = el("div", "setup-shell-add");
    picks.append(pickFolder, pickZip, folderPicker, zipPicker);
    const address = kit.input();
    address.placeholder = t.addressPlaceholder;
    address.setAttribute("aria-label", t.addressPlaceholder);
    const addAddress = kit.button("setup-button-secondary setup-button-sm", t.addAddress, () => fetchAddress());
    address.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !paKit.composing(event)) fetchAddress();
    });
    const addressRow = el("div", "setup-shell-add");
    addressRow.append(address, addAddress);
    const addError = kit.errorLine();
    const addDone = el("p", "setup-help");
    addDone.hidden = true;
    addFold.body.append(addText, picks, addressRow, addError, addDone);
    installedPane.append(el("p", "setup-section-hint", t.hint), none, toolbar, installedNote, importCard, list, listError, more);

    // ================================================================= built in

    const groups = el("div");
    const builtinError = kit.errorLine();
    builtinPane.append(el("p", "setup-section-hint", t.builtinHead), builtinError, groups);

    function marketOf(row) {
      return row.market && market ? market.skills.find((one) => one.id === row.market) : null;
    }

    function originOf(row) {
      if (row.origin === "market") {
        const one = marketOf(row);
        return kit.fill(t.fromMarket, { publisher: one ? one.publisher : String(row.market).split("/")[0] });
      }
      if (row.origin === "address") {
        const where = String(row.source || "").replace(/^https?:\/\//, "").replace(/\/$/, "");
        return kit.fill(t.fromAddress, { where });
      }
      if (row.origin === "import") return kit.fill(t.fromImport, { host: String(row.source || "").split(":")[0] });
      return row.origin === "zip" ? t.fromZip : t.fromFolder;
    }

    // The first letter of a name, where its publisher has no picture here.
    const letterOf = (name) => el("span", "skm-letter", [...name.trim()][0]?.toLocaleUpperCase() || "");

    // An added skill's row: its mark, its name and what it does, where it came from, an update when there is one, its
    // switch and a remove. A built-in one's: its switch alone, or in its place that a folder of the person's own of the
    // same name replaces it.
    function skillRow(row) {
      const usable = !row.problems.length;
      const replaced = row.problems.includes("replaced");
      // A built-in skill's words come in every interface language; an added one's in its own and, from its front
      // matter, in Chinese (the skill data's fields).
      const own = row.builtin ? t.builtins[row.name] : null;
      const name = (own ? own.title : paI18n.pick({ zh: row.title_zh, en: row.name })) || row.name;
      const what = (own ? own.description : paI18n.pick({ zh: row.description_zh, en: row.description })) || row.description;
      const line = kit.switchRow(`${row.builtin ? "builtin" : "skill"}-${row.folder}`, name, what,
        (box) => change({ name: row.name, on: box.checked }, row.builtin ? builtinError : listError));
      const one = marketOf(row);
      line.box.checked = row.on && usable;
      line.box.disabled = !usable;
      line.row.classList.add("skm-row");
      line.words.firstChild.title = row.name;
      line.about.classList.add("skm-clamp");
      line.about.title = what || "";
      line.row.prepend(kit.publisherMark(one ? ownerOf(one) : "", letterOf(name), "sm"));
      if (!row.builtin) {
        const from = el("p", "skm-from", [originOf(row), /^[0-9a-f]{7,}$/.test(row.ref) ? kit.fill(t.version, { ref: short(row.ref) }) : ""]
          .filter(Boolean).join(" · "));
        if (one?.update) from.append(" · ", el("span", "skm-new", t.updateReady));
        line.words.append(from);
      }
      if (!usable && !replaced) {
        const why = paI18n.list(row.problems.map((code) => t.problems[code] || code));
        line.words.append(el("p", "setup-error", kit.fill(t.unusable, { why })));
      } else if (row.warnings.length) {
        line.words.append(el("p", "setup-help", paI18n.list(row.warnings.map((code) => t.warnings[code] || code))));
      }
      if (one?.update) {
        const go = kit.button("setup-button-secondary setup-button-sm", t.update, () => updateOne(one, go));
        line.box.before(go);
      }
      if (replaced) line.box.replaceWith(el("span", "skm-replaced", t.problems.replaced));
      if (!row.builtin) line.row.append(kit.iconButton("setup-word-off", "cross", paI18n.t("setup_skills.remove", { name }), (event) => removeSkill(row, name, event.currentTarget)));
      return line.row;
    }

    // Both lists from the one answer of /api/skills, the switch that had the focus keeping it.
    function renderInstalled() {
      const focused = document.activeElement?.id;
      const waiting = market ? market.skills.filter((one) => one.update) : [];
      updateAll.hidden = !waiting.length;
      kit.relabel(updateAll, paI18n.t("setup_skills.updateAll", { count: waiting.length }));
      const empty = !view.skills.length;
      none.hidden = !empty;
      toolbar.hidden = empty;
      if (importOpen.parentNode !== (empty ? noneActs : tools)) (empty ? noneActs : tools).append(importOpen, open);
      countLine.textContent = paI18n.t("setup_skills.count", { count: view.skills.length });
      list.replaceChildren(...view.skills.map(skillRow));
      const grouped = new Map();
      for (const row of view.builtin) grouped.set(row.group, [...(grouped.get(row.group) || []), row]);
      groups.replaceChildren(...[...grouped].map(([key, rows]) => {
        const part = kit.card(t.groups[key]);
        const lines = el("div", "setup-options skm-list");
        lines.append(...rows.map(skillRow));
        part.append(lines);
        return part;
      }));
      if (focused) document.getElementById(focused)?.focus();
    }

    async function loadInstalled() {
      try {
        view = await ctx.api("skills");
        listError.hidden = true;
        renderInstalled();
      } catch (error) {
        kit.failed(listError, error, t);
      }
    }

    async function change(what, line = listError) {
      line.hidden = true;
      try {
        view = await ctx.api("skills", what);
        if (market && what.remove) market = await ctx.api("skills/market");
        renderInstalled();
      } catch (error) {
        kit.failed(line, error, t);
        if (view) renderInstalled();
      }
    }

    async function removeSkill(row, name, off) {
      const sure = await ctx.confirm({ title: kit.fill(t.removeAsk, { name }), text: t.removeText, ok: t.removeOk, danger: true });
      if (!sure) return;
      const at = view.skills.indexOf(row);
      kit.hold(off, true);
      await change({ remove: row.folder });
      const next = list.children[at] || list.lastElementChild;
      kit.onward((next || noneActs).querySelector(next ? ".setup-word-off" : "button"));
    }

    function said(text) {
      installedNote.textContent = text;
      installedNote.hidden = !text;
    }

    async function updateOne(one, button) {
      said("");
      listError.hidden = true;
      const at = [...list.children].indexOf(button.closest(".skm-row"));
      kit.busy(button, true, t.updating);
      try {
        took(await ctx.api("skills/market", { install: one.id }));
        said(t.updated);
        kit.onward([...list.querySelectorAll(".setup-switch")][at]);
      } catch (error) {
        kit.failed(listError, error, t);
        kit.busy(button, false, t.update);
      }
    }

    async function updateEvery() {
      said("");
      listError.hidden = true;
      const label = updateAll.querySelector(".setup-button-label").textContent;
      kit.busy(updateAll, true, t.updating);
      try {
        const value = await ctx.api("skills/market", { update_all: true });
        took(value);
        if (value.updates.updated.length) said(t.updated);
        notDone(listError, t.updatesFailed, value.updates.failed);
      } catch (error) {
        kit.failed(listError, error, t);
      } finally {
        kit.busy(updateAll, false, label);
        if (view) renderInstalled();
      }
    }

    // What of several did not go through, each with why.
    function notDone(line, lead, failed) {
      const rows = Object.entries(failed);
      line.textContent = [lead, ...rows.map(([id, code]) => kit.fill(t.packageFailedOne,
        { name: title(skillOf(id)), why: t.errors[code] || t.errors.generic }))].join("\n");
      line.classList.add("skm-failed");
      line.hidden = !rows.length;
    }

    // The market's answer carries both views as they now are.
    function took(value) {
      view = value.installed_view;
      market = value;
      renderInstalled();
      if (shown === "market") renderMarket();
    }

    // ---- Skills other agents keep in this profile: looked for only on the press.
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
        found = (await ctx.api("skills/hosts", { list: true })).found;
        renderFound();
      } catch (error) {
        importList.replaceChildren();
        kit.failed(importError, error, t);
      } finally {
        kit.busy(importOpen, false, t.importOpen);
      }
    }
    function renderFound() {
      const have = new Set([...view.skills, ...view.builtin].map((row) => row.name));
      const usable = found.filter((row) => !row.problems.length);
      importGo.hidden = usable.every((row) => have.has(row.name));
      kit.relabel(importGo, paI18n.t("setup_skills.importGo", { count: 0 }));
      if (!usable.length) return importList.replaceChildren(el("p", "setup-help", t.importNone));
      importList.replaceChildren(...usable.map((row, n) => {
        const line = kit.switchRow(`import-${n}`, row.name, row.description, (box) => {
          if (box.checked) chosen.add(row.path);
          else chosen.delete(row.path);
          kit.relabel(importGo, paI18n.t("setup_skills.importGo", { count: chosen.size }));
        });
        // A tick each, not a switch: these are chosen, not turned on.
        line.box.className = "skm-check";
        line.box.removeAttribute("role");
        line.about.classList.add("skm-clamp");
        line.words.append(el("p", "skm-meta skm-path", `${row.host} · ${row.path}`));
        if (have.has(row.name)) {
          line.box.disabled = true;
          line.words.append(el("p", "skm-meta", t.importHave));
        }
        return line.row;
      }));
    }
    async function importChosen() {
      if (!chosen.size) return importList.querySelector(".skm-check:enabled").focus();
      importError.hidden = true;
      kit.busy(importGo, true, t.importing);
      try {
        const value = await ctx.api("skills/hosts", { import: [...chosen] });
        view = value;
        renderInstalled();
        importCard.hidden = true;
        importOpen.focus();
        said(paI18n.t("setup_skills.added", { names: (value.added || []).join(t.listSep) }));
      } catch (error) {
        kit.failed(importError, error, t);
      } finally {
        kit.busy(importGo, false, paI18n.t("setup_skills.importGo", { count: chosen.size }));
      }
    }

    // ---- Adding from this computer or an address
    async function adding(button, work) {
      addError.hidden = addDone.hidden = true;
      for (const b of [pickFolder, pickZip, addAddress]) kit.hold(b, true);
      const label = button.querySelector(".setup-button-label").textContent;
      kit.busy(button, true, t.adding);
      try {
        const value = await work();
        view = value;
        renderInstalled();
        addDone.textContent = paI18n.t("setup_skills.added", { names: (value.added || []).join(t.listSep) });
        addDone.hidden = false;
      } catch (error) {
        kit.failed(addError, error, t);
      } finally {
        kit.busy(button, false, label);
        for (const b of [pickFolder, pickZip, addAddress]) kit.hold(b, false);
      }
    }
    function upload(blob, origin, label) {
      if (blob.size > MAX_UPLOAD) throw new Error("skill_too_large");
      return ctx.api(`skills/upload?origin=${origin}&label=${encodeURIComponent(label)}`, blob);
    }
    folderPicker.addEventListener("change", () => {
      const files = [...folderPicker.files];
      folderPicker.value = "";
      if (!files.length) {
        addError.textContent = t.errors.skill_folder_empty;
        addError.hidden = false;
        return;
      }
      const label = (files[0].webkitRelativePath || files[0].name).split("/")[0];
      adding(pickFolder, async () => upload(await window.paZip(files), "folder", label));
    });
    zipPicker.addEventListener("change", () => {
      const file = zipPicker.files[0];
      zipPicker.value = "";
      if (file) adding(pickZip, () => upload(file, "zip", file.name));
    });
    function fetchAddress() {
      const text = address.value.trim();
      if (!text) return address.focus();
      adding(addAddress, async () => {
        const value = await ctx.api("skills/fetch", { address: text });
        address.value = "";
        return value;
      });
    }

    // ================================================================== market

    const controls = el("div", "skm-controls");
    const searchWrap = el("label", "skm-search");
    const search = kit.input("skm-search-input");
    search.type = "search";
    search.placeholder = t.search;
    search.setAttribute("aria-label", t.search);
    searchWrap.append(icon("search", "skm-search-icon"), search);
    const sort = kit.select(t.sort, [["popular", t.sortPopular], ["recent", t.sortRecent]]);
    const chips = el("div", "skm-chips");
    chips.setAttribute("role", "toolbar");
    // A long category's places, under its chip.
    const subChips = el("div", "skm-chips skm-chips-inner");
    subChips.setAttribute("role", "toolbar");
    subChips.hidden = true;
    // The catalog's date on the left, the order on the right, under the categories.
    const status = el("p", "skm-status");
    const statusRow = el("div", "skm-filters");
    statusRow.append(status, sort);
    controls.append(searchWrap, chips, subChips, statusRow);
    const marketError = kit.errorLine();
    const retry = kit.button("setup-button-secondary setup-button-sm", t.retry, () => loadMarket(true));
    retry.hidden = true;
    const grid = el("div", "skm-grid");
    const detail = el("div", "skm-detail");
    detail.hidden = true;
    const flashLine = el("p", "skm-flash");
    flashLine.setAttribute("role", "status");
    marketPane.append(controls, marketError, retry, grid, detail, flashLine);

    search.addEventListener("input", paKit.debounce(() => {
      query.text = search.value.trim();
      // Typed before the list is in: it is drawn by these words when it comes.
      if (market) renderGrid();
    }, 120));
    sort.addEventListener("change", () => {
      query.sort = sort.value;
      if (market) renderGrid();
    });

    let flashTimer = null;
    function flash(text) {
      flashLine.textContent = text;
      flashLine.classList.add("on");
      clearTimeout(flashTimer);
      flashTimer = setTimeout(() => flashLine.classList.remove("on"), 2600);
    }

    function loadingGrid() {
      const blocks = [];
      for (let i = 0; i < 6; i++) blocks.push(el("div", "skm-card skm-card-loading"));
      grid.replaceChildren(...blocks);
      status.textContent = t.loading;
    }

    async function loadMarket(again = false) {
      marketError.hidden = retry.hidden = true;
      if (!market || again) loadingGrid();
      try {
        // Try again (setup_skills.retry) fetches the catalog again now; otherwise it is fetched at most once a day.
        market = await ctx.api(again ? "skills/market?again=true" : "skills/market");
        if (view) renderInstalled();
        renderMarket();
      } catch (error) {
        grid.replaceChildren();
        status.textContent = "";
        kit.failed(marketError, error, t);
        retry.hidden = false;
      }
    }

    function renderMarket() {
      const date = String(market.built_at || "").slice(0, 10);
      const offline = market.from !== "live" && market.refresh_failed;
      status.textContent = !market.skills.length ? t.catalogNone
        : market.from === "live" ? kit.fill(t.catalogLive, { date })
          : kit.fill(offline ? t.catalogOffline : t.catalogSnapshot, { date });
      status.classList.toggle("skm-status-offline", offline || !market.skills.length);
      retry.hidden = Boolean(market.skills.length);
      // No catalog at all: the line and Try again, without a search or filters for nothing.
      searchWrap.hidden = chips.hidden = sort.hidden = !market.skills.length;
      if (!market.skills.length) {
        subChips.hidden = true;
        grid.replaceChildren();
        return;
      }
      renderChips();
      const one = detailId && skillOf(detailId);
      const pack = packId && packageOf(packId);
      if (one) renderDetail(one);
      else if (pack) renderPackage(pack);
      else renderGrid();
    }

    function chip(text, on, pick) {
      const button = el("button", "skm-chip", text);
      button.type = "button";
      button.setAttribute("aria-pressed", String(on));
      button.addEventListener("click", pick);
      return button;
    }
    const picked = (change) => () => {
      change();
      renderChips();
      renderGrid();
    };
    function renderChips() {
      // The chip that was pressed has the keys again among those drawn anew.
      const held = [chips, subChips].map((row) => [row, [...row.children].indexOf(document.activeElement)]);
      const places = market.categories || {};
      const used = new Set(market.skills.map((one) => `${one.category}/${one.sub}`));
      const keys = ["", ...Object.keys(places).filter((key) => market.skills.some((one) => one.category === key))];
      chips.replaceChildren(...keys.map((key) => chip(key ? t.categories[key] : t.allCategories, query.category === key,
        picked(() => { query.category = key; query.sub = ""; }))));
      const inner = (places[query.category] || []).filter((sub) => used.has(`${query.category}/${sub}`));
      subChips.hidden = !inner.length;
      subChips.replaceChildren(...["", ...inner].map((sub) => chip(sub ? t.subs[sub] : t.allCategories,
        query.sub === sub, picked(() => { query.sub = sub; }))));
      for (const [row, at] of held) if (at >= 0) row.children[at].focus();
    }

    // What a search reads of an entry: its names, what it does in every language, its tags, its publisher and the
    // names of its places (kit.match ranks it).
    const texts = new WeakMap();
    function textOf(one) {
      if (!texts.has(one)) {
        texts.set(one, [one.name, one.id, ...Object.values(one.title), ...Object.values(one.about), one.publisher,
          ...one.tags, t.categories[one.category], t.subs[one.sub]].join(" "));
      }
      return texts.get(one);
    }
    const popularity = (one) => one.popularity.installs ?? one.popularity.stars ?? -1;
    // A package is searched by its own words, placed where any of its skills is, and ranked by its most popular and
    // most recently updated skill.
    const packFacts = new WeakMap();
    function factsOf(pack) {
      if (!packFacts.has(pack)) {
        const members = membersOf(pack);
        packFacts.set(pack, {
          members,
          text: [pack.name, pack.id, ...Object.values(pack.title), ...Object.values(pack.about), pack.publisher].join(" "),
          popular: Math.max(-1, ...members.map(popularity)),
          updated: members.map((one) => String(one.updated)).sort().pop() || "",
        });
      }
      return packFacts.get(pack);
    }
    const USABLE = ["ready", "partial", "no"];
    function listed() {
      const typed = paI18n.terms(query.text).length > 0;
      const placed = (one) => (!query.category || one.category === query.category) && (!query.sub || one.sub === query.sub);
      const rows = [];
      for (const one of market.skills) {
        // Looking around, a skill in a package is on its package's tile; a search finds it on its own.
        if (placed(one) && (typed || !one.package))
          rows.push({ one, text: textOf(one), use: typed ? USABLE.indexOf(one.fit) : 0, popular: popularity(one), updated: String(one.updated) });
      }
      for (const pack of market.packages) {
        const facts = factsOf(pack);
        if (facts.members.some(placed)) rows.push({ one: pack, pack: true, text: facts.text, use: 0, popular: facts.popular, updated: facts.updated });
      }
      // The closer fits first and, for a search, the ones that work in Mibo as they are; then the chosen order.
      return kit.match(rows, (row) => row.text, query.text).map(({ one: row, fit }) => ({ ...row, fit }))
        .sort((a, b) => b.fit - a.fit || a.use - b.use || (query.sort === "recent"
          ? b.updated.localeCompare(a.updated) || b.popular - a.popular
          : b.popular - a.popular || b.updated.localeCompare(a.updated)));
    }

    // What an entry is from here: installable as it is, after a word on its licence, or only to be looked at.
    // The app says which (market.can_install); a repository with no stated licence is asked about first.
    function stateOf(one) {
      if (one.blocked) return "view";
      return String(one.licence.spdx).toUpperCase() === "NONE" ? "unlicensed" : "ok";
    }
    function badges(one) {
      const row = el("div", "skm-badges");
      const state = stateOf(one);
      if (state === "view") row.append(el("span", "skm-badge", t.viewOnly));
      if (state === "unlicensed") row.append(el("span", "skm-badge", t.badgeUnlicensed));
      if (one.needs.scripts && state !== "view") row.append(el("span", "skm-badge", t.badgeScripts));
      if (one.fit === "partial") row.append(el("span", "skm-badge", t.badgePartial));
      if (one.fit === "no") row.append(el("span", "skm-badge", t.badgeNoFit));
      return row;
    }

    const publisherMark = (one, size) => kit.publisherMark(ownerOf(one), letterOf(title(one)), size);
    // One tile of the market: a mark, the title and who publishes it, what it does in two lines, then the foot.
    function tile(card, mark, name, by, text, foot, ...between) {
      name.className = "skm-card-title";
      name.title = name.textContent;
      const names = el("div", "skm-card-names");
      names.append(name, el("p", "skm-card-by", by));
      const top = el("div", "skm-card-top");
      top.append(mark, names);
      const about = el("p", "skm-card-about", text);
      about.title = text;
      card.append(top, about, ...between, foot);
      return card;
    }

    function actionFor(one, small) {
      const size = small ? "setup-button-sm" : "";
      if (one.installed && one.update) {
        const go = kit.button(`setup-button-primary ${size}`, t.update, (event) => {
          event.stopPropagation();
          installOne(one, go, t.update);
        });
        return go;
      }
      if (one.installed) {
        const done = el("span", "skm-installed");
        done.append(icon("check", "skm-installed-icon"), el("span", "", t.installed));
        return done;
      }
      if (stateOf(one) === "view") return null;
      const go = kit.button(`${small ? "setup-button-secondary" : "setup-button-primary"} ${size}`, t.install, (event) => {
        event.stopPropagation();
        installOne(one, go, t.install);
      });
      return go;
    }

    function renderGrid() {
      detail.hidden = true;
      controls.hidden = status.hidden = grid.hidden = false;
      const rows = listed();
      if (!rows.length) {
        const empty = el("div", "skm-empty");
        empty.append(el("p", "", query.text ? kit.fill(t.noMatch, { q: query.text }) : t.noMatchCategory));
        if (query.text) {
          empty.append(kit.button("setup-button-link", t.clear, () => {
            search.value = query.text = "";
            renderGrid();
            search.focus();
          }));
        }
        return grid.replaceChildren(empty);
      }
      grid.replaceChildren(...rows.map((row) => (row.pack ? packTile(row.one) : marketTile(row.one))));
    }

    // A skill's tile in the market; in a package's view `from` is that package, which its own view goes back to.
    // Found by a search, a skill in a package names it.
    function marketTile(one, from = "") {
      const foot = el("div", "skm-card-foot");
      const left = badges(one);
      if (popularity(one) >= 0) {
        const pop = el("span", "skm-pop");
        pop.append(icon("star", "skm-pop-icon"), el("span", "", paI18n.compact(popularity(one))));
        left.prepend(pop);
      }
      foot.append(left);
      const action = actionFor(one, true);
      if (action) foot.append(action);
      const card = kit.pressable(el("article", "skm-card"), title(one), () => openDetail(one.id, from));
      card.dataset.entry = one.id;
      const pack = !from && one.package ? packageOf(one.package) : null;
      const line = pack ? [el("p", "skm-card-pack", kit.fill(t.packageOf, { name: title(pack) }))] : [];
      return tile(card, publisherMark(one, "sm"), el("h2", "", title(one)), one.publisher, about(one), foot, ...line);
    }

    // ---- Packages: a publisher's plugin holding two or more of the market's skills (mibo/skills/market.py)
    // What of a package may still be installed from here: its skills not installed that the app does not refuse.
    const restOf = (pack) => membersOf(pack).filter((one) => !one.installed && !one.blocked);
    function packBadges(pack) {
      const row = el("div", "skm-badges");
      if (pack.state === "partly") row.append(el("span", "skm-badge", kit.fill(t.packagePartly, { installed: pack.installed, count: pack.skills.length })));
      // Each licence by name when there is one; more than one is said as such, never as the first.
      row.append(el("span", "skm-badge", pack.licences.length > 1 ? t.licencesMixed : licenceName(pack.licences[0][0])));
      row.append(el("span", `skm-badge skm-risk-badge-${pack.risk}`, t.packageRisk[pack.risk]));
      return row;
    }
    function packAction(pack, small) {
      const rest = restOf(pack);
      if (!rest.length) {
        if (pack.state !== "installed") return null;
        const done = el("span", "skm-installed");
        done.append(icon("check", "skm-installed-icon"), el("span", "", t.packageInstalled));
        return done;
      }
      const label = pack.installed ? kit.fill(t.packageInstallRest, { count: rest.length }) : t.packageInstall;
      const go = kit.button(small ? "setup-button-secondary setup-button-sm" : "setup-button-primary", label, (event) => {
        event.stopPropagation();
        installPack(pack, go, label);
      });
      return go;
    }
    function packTile(pack) {
      const foot = el("div", "skm-card-foot");
      foot.append(packBadges(pack));
      const action = packAction(pack, true);
      if (action) foot.append(action);
      const card = kit.pressable(el("article", "skm-card skm-card-package"), title(pack), () => openPackage(pack.id));
      card.dataset.package = pack.id;
      const by = `${pack.publisher} · ${paI18n.t("setup_skills.packageCount", { count: pack.skills.length })}`;
      return tile(card, publisherMark(pack, "sm"), el("h2", "", title(pack)), by, about(pack), foot);
    }

    function detailTitle(text) {
      const heading = el("h1", "skm-detail-title", text);
      heading.tabIndex = -1;
      return heading;
    }
    // The tile that was pressed is gone, and so is the button back: the focus goes to the entry's name, and to the tile
    // again.
    const toTitle = () => detail.querySelector("h1").focus({ preventScroll: true });
    const tileOf = (key, id) => [...marketPane.querySelectorAll(".skm-card")].find((card) => card.offsetParent && card.dataset[key] === id);
    const toTile = (key, id) => tileOf(key, id)?.focus();
    // An install button goes with its press: the focus stays on its tile, or in the entry it was in.
    const stay = (key, id) => kit.onward(tileOf(key, id) || detail.querySelector("h1"));
    function openPackage(id) {
      packId = id;
      detailId = detailFrom = "";
      renderPackage(packageOf(id));
      toTop();
      toTitle();
    }
    function closePackage() {
      const was = packId;
      packId = "";
      renderGrid();
      toTile("package", was);
    }

    function backButton(text, run) {
      const back = el("button", "skm-back");
      back.type = "button";
      back.append(icon("back", "skm-back-icon"), el("span", "", text));
      back.addEventListener("click", run);
      return back;
    }

    function renderPackage(pack) {
      controls.hidden = status.hidden = grid.hidden = true;
      marketError.hidden = true;
      detail.hidden = false;
      detailError = kit.errorLine();
      const top = el("div", "skm-detail-top");
      const names = el("div", "skm-detail-names");
      names.append(detailTitle(title(pack)));
      const by = el("p", "skm-detail-by");
      by.append(el("span", "", pack.publisher), el("span", "", pack.name),
        el("span", "", paI18n.t("setup_skills.packageCount", { count: pack.skills.length })));
      names.append(by);
      const act = el("div", "skm-detail-act");
      const action = packAction(pack, false);
      if (action) act.append(action);
      if (pack.state === "partly") act.append(el("span", "skm-view-only", kit.fill(t.packagePartly, { installed: pack.installed, count: pack.skills.length })));
      else if (!action) act.append(el("span", "skm-view-only", t.viewOnly));
      top.append(publisherMark(pack, "lg"), names, act);

      const lead = el("div", "skm-detail-lead");
      if (pack.unlicensed) lead.append(el("p", "skm-reason", paI18n.t("setup_skills.packageUnlicensedNote", { count: pack.unlicensed })));
      lead.append(el("p", "skm-detail-about", about(pack)), el("p", "skm-own", t.packageLead));
      // The publisher's plugin may hold skills the market leaves out: said, with how many.
      if (pack.held > pack.skills.length) lead.append(el("p", "skm-own", kit.fill(t.packageHeld, { held: pack.held, count: pack.skills.length })));

      const dl = el("dl", "skm-facts");
      const licences = pack.licences.map(([spdx, n]) => kit.fill(t.packageLicenceCount, { name: licenceName(spdx), count: n }));
      if (pack.licences.length > 1) fact(dl, t.licence, t.licencesMixed, licences.join(t.listSep));
      else fact(dl, t.licence, licenceName(pack.licences[0][0]));
      const scan = el("div", "skm-scan");
      scan.append(el("p", `skm-scan-head skm-risk-${pack.risk}`, pack.risk === "high" ? t.scanHigh : pack.risk === "low" ? t.scanLow : t.scanNone),
        el("p", "skm-own", t.packageScan));
      fact(dl, t.scan, scan);
      const sourceLine = el("p", "skm-inline");
      sourceLine.append(link(`${pack.source.repo}${pack.source.path ? `/${pack.source.path}` : ""}`, pack.source.url));
      fact(dl, t.source, sourceLine);
      fact(dl, t.reviewed, kit.fill(t.reviewedLine, { commit: short(pack.source.commit), date: factsOf(pack).updated }));

      const members = el("section", "skm-package-skills");
      const membersGrid = el("div", "skm-grid");
      membersGrid.append(...membersOf(pack).map((one) => marketTile(one, pack.id)));
      members.append(el("h2", "setup-card-title", t.packageSkills), membersGrid);
      detail.replaceChildren(backButton(t.back, closePackage), top, detailError, lead, dl, members);
    }

    // A package's skills not installed yet, each installed on its own by the app; what failed is named with why.
    async function installPack(pack, button, label) {
      marketError.hidden = detailError.hidden = true;
      const unlicensed = restOf(pack).filter((one) => String(one.licence.spdx).toUpperCase() === "NONE");
      let unlicensedOk = false;
      if (unlicensed.length) {
        unlicensedOk = await ctx.confirm({
          title: t.unlicensedAsk,
          text: paI18n.t("setup_skills.packageUnlicensed", { name: title(pack), count: unlicensed.length }),
          ok: t.unlicensedOk,
        });
        if (!unlicensedOk) return;
      }
      kit.busy(button, true, t.installing);
      try {
        const value = await ctx.api("skills/market", { install_package: pack.id, unlicensed_ok: unlicensedOk });
        took(value);
        const done = value.package.installed.length;
        if (done) flash(paI18n.t("setup_skills.packageDone", { name: title(pack), count: done }));
        notDone(detail.hidden ? marketError : detailError, t.packageFailed, value.package.failed);
        stay("package", pack.id);
      } catch (error) {
        kit.busy(button, false, label);
        kit.failed(detail.hidden ? marketError : detailError, error, t);
      }
    }

    let detailError = kit.errorLine();
    async function installOne(one, button, label) {
      marketError.hidden = detailError.hidden = true;
      let unlicensedOk = false;
      if (!one.installed && stateOf(one) === "unlicensed") {
        unlicensedOk = await ctx.confirm({ title: t.unlicensedAsk, text: kit.fill(t.unlicensedText, { name: title(one) }), ok: t.unlicensedOk });
        if (!unlicensedOk) return;
      }
      kit.busy(button, true, one.installed ? t.updating : t.installing);
      try {
        took(await ctx.api("skills/market", { install: one.id, unlicensed_ok: unlicensedOk }));
        flash(one.installed ? t.updated : kit.fill(t.installedDone, { name: title(one) }));
        stay("entry", one.id);
      } catch (error) {
        kit.busy(button, false, label);
        kit.failed(detail.hidden ? marketError : detailError, error, t);
      }
    }

    // ---- One entry, in full
    const toTop = () => node.closest(".setup-page")?.parentElement?.scrollTo({ top: 0 });
    function openDetail(id, from = "") {
      detailId = id;
      detailFrom = from;
      renderDetail(skillOf(id));
      toTop();
      toTitle();
    }
    function closeDetail() {
      const was = detailId;
      detailId = "";
      if (detailFrom && packageOf(detailFrom)) return openPackage(detailFrom);
      renderGrid();
      toTile("entry", was);
    }

    // A skill that needs an MCP server offers the connector the connector market lists for it (setup/tools.js).
    let connectors = [];
    function connectorOf(one) {
      if (!one.needs.tools.some((name) => name.toLowerCase() === "mcp")) return null;
      const text = [one.id, one.name, one.publisher, ...one.tags].join(" ").toLowerCase();
      return connectors.find((server) => server.match.some((word) => text.includes(word))) || null;
    }

    const runsCommands = (one) => one.needs.scripts
      || one.needs.tools.some((name) => ["bash", "shell", "use_computer"].includes(name.toLowerCase()));

    function cardsFor(one) {
      const used = one.needs.tools.map((name) => name.toLowerCase());
      const out = [];
      if (WINDOWS && runsCommands(one)) out.push(t.cardCommand);
      if (used.some((name) => ["write", "edit", "multiedit", "write_file", "edit_file"].includes(name))) out.push(t.cardFiles);
      return out;
    }

    function scanWords(one) {
      const box = el("div", "skm-scan");
      const level = one.scan.risk;
      box.append(el("p", `skm-scan-head skm-risk-${level}`, level === "high" ? t.scanHigh : level === "low" ? t.scanLow : t.scanNone));
      const notes = el("ul", "skm-scan-notes");
      for (const note of one.scan.notes) {
        const [code, ...rest] = String(note).split(":");
        const file = rest.join(":");
        notes.append(el("li", "", t.notes[code] ? (code === "scripts" && !WINDOWS ? t.badgeScripts : t.notes[code]) + (file ? kit.fill(t.noteIn, { file }) : "") : note));
      }
      if (notes.childElementCount) box.append(notes);
      return box;
    }

    function renderDetail(one) {
      controls.hidden = status.hidden = grid.hidden = true;
      marketError.hidden = true;
      detail.hidden = false;
      detailError = kit.errorLine();
      const from = detailFrom && packageOf(detailFrom);
      const back = backButton(from ? kit.fill(t.packageBack, { name: title(from) }) : t.back, closeDetail);

      const top = el("div", "skm-detail-top");
      const names = el("div", "skm-detail-names");
      names.append(detailTitle(title(one)));
      const by = el("p", "skm-detail-by");
      by.append(el("span", "", one.publisher), el("span", "", one.name));
      if (one.popularity.stars != null) by.append(el("span", "", paI18n.t("setup_skills.stars", { count: paI18n.compact(one.popularity.stars) })));
      names.append(by);
      const act = el("div", "skm-detail-act");
      const action = actionFor(one, false);
      if (action) act.append(action);
      if (one.installed) {
        const off = kit.button("setup-button-secondary", t.removeOk, async () => {
          const sure = await ctx.confirm({ title: kit.fill(t.removeAsk, { name: title(one) }), text: t.removeText, ok: t.removeOk, danger: true });
          if (!sure) return;
          kit.busy(off, true);
          try {
            took(await ctx.api("skills/market", { remove: one.id }));
          } catch (error) {
            kit.busy(off, false);
            kit.failed(detailError, error, t);
          }
        });
        act.append(off);
      }
      if (!action && !one.installed) act.append(el("span", "skm-view-only", t.viewOnly));
      top.append(publisherMark(one, "lg"), names, act);

      // Why it cannot be installed, or what will be asked before it is, said once right under the button.
      const state = stateOf(one);
      const reason = one.scan.risk === "high" ? t.reasonHigh : state === "view" ? t.reasonLicence
        : state === "unlicensed" && !one.installed ? t.unlicensedBefore : one.fit === "no" ? t.reasonNoFit : "";
      const lead = el("div", "skm-detail-lead");
      if (reason) lead.append(el("p", `skm-reason${state === "view" ? " skm-reason-strong" : ""}`, reason));
      lead.append(el("p", "skm-detail-about", about(one)));
      const own = el("p", "skm-own");
      own.hidden = true;
      lead.append(own);

      const dl = el("dl", "skm-facts");
      const runtimes = one.needs.runtimes.map((name) => t.runtimes[name] || name);
      fact(dl, t.needs, runtimes.length ? paI18n.list(runtimes) : t.needsNothing);
      const cards = cardsFor(one);
      const stuck = !WINDOWS && runsCommands(one);
      if (cards.length || !stuck) fact(dl, t.cards, cards.length ? paI18n.list(cards) : t.cardsNone);
      fact(dl, t.fit, stuck ? t.noCommand : one.fit === "ready" ? t.fitReady : one.fit_note || t.badgePartial);
      const server = connectorOf(one);
      if (server) {
        const name = paI18n.pick(server.title);
        const line = el("p", "skm-inline");
        line.append(server.installed ? el("span", "", kit.fill(t.connectorHave, { name }))
          : kit.button("setup-button-secondary setup-button-sm", kit.fill(t.connectorGet, { name }), () => ctx.go(`setup/tools/market/${server.id}`)));
        fact(dl, t.connector, line);
      }
      const pack = one.package ? packageOf(one.package) : null;
      if (pack) {
        const line = el("p", "skm-inline");
        line.append(kit.button("setup-button-link", title(pack), () => openPackage(pack.id)));
        fact(dl, t.packageFact, line);
      }
      const licenceLine = el("p", "skm-inline");
      licenceLine.append(el("span", "", licenceName(one.licence.spdx)));
      if (one.licence.url) licenceLine.append(link(t.licenceLink, one.licence.url));
      fact(dl, t.licence, licenceLine, one.licence.note);
      const sourceLine = el("p", "skm-inline");
      sourceLine.append(link(`${one.source.repo}${one.source.path ? `/${one.source.path}` : ""}`, one.source.url));
      fact(dl, t.source, sourceLine);
      const moved = el("p", "skm-moved");
      moved.hidden = true;
      fact(dl, t.reviewed, kit.fill(t.reviewedLine, { commit: short(one.source.commit), date: one.updated || "" }), moved);
      fact(dl, t.scan, scanWords(one));

      const previewCard = el("section", "skm-preview");
      const previewHead = el("div", "skm-preview-head");
      previewHead.append(el("h2", "", t.preview), el("span", "", t.previewNote));
      const pre = el("pre", "skm-preview-text", t.previewLoading);
      previewCard.append(previewHead, pre);

      detail.replaceChildren(back, top, detailError, lead, dl, previewCard);
      fillPreview(one, pre, moved, own);
    }

    // The SKILL.md and whether the source moved, asked once an entry while the page is open.
    const previews = new Map();
    async function fillPreview(one, pre, moved, own) {
      if (!previews.has(one.id)) {
        previews.set(one.id, ctx.api(`skills/market/detail?id=${encodeURIComponent(one.id)}`).catch(() => null));
      }
      const value = await previews.get(one.id);
      if (!pre.isConnected) return;
      if (!value?.fetched) {
        pre.textContent = t.previewFailed;
        pre.classList.add("skm-preview-failed");
        previews.delete(one.id);
        return;
      }
      // Shown as text: whatever the file holds, it never becomes part of the page.
      pre.textContent = value.skill_md;
      const description = /^description:\s*(.+)$/m.exec(value.skill_md)?.[1]?.replace(/^["'>|-]+\s*|["']$/g, "");
      if (description && description.length > 3) {
        own.replaceChildren(el("span", "skm-own-label", t.descriptionOwn), el("span", "", description));
        own.hidden = false;
      }
      if (value.changed != null) {
        moved.textContent = value.changed ? t.changed : t.unchanged;
        moved.classList.toggle("skm-moved-yes", value.changed);
        moved.hidden = false;
      }
    }

    // ================================================================= views

    function switchTo(value) {
      shown = value;
      tabs.set(value);
      installedPane.hidden = value !== "installed";
      builtinPane.hidden = value !== "builtin";
      marketPane.hidden = value !== "market";
      if (value === "market") loadMarket();
    }

    function show() {
      switchTo(shown);
      loadInstalled();
      ctx.api("mcp/market").then((value) => {
        connectors = value.servers;
      }).catch(() => null);
      // The installed view says which skills have updates, which the market's catalog knows.
      if (shown === "installed") {
        ctx.api("skills/market").then((value) => {
          market = value;
          if (view) renderInstalled();
        }).catch(() => null);
      }
    }

    return { node, views: tabs.group, show };
  });
})();
