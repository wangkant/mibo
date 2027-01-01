"use strict";
// Settings › Skills: one list, searched at the top. Installed: the skills the person added, which the character may load when a
// request fits one (/api/skills), a row each with a switch, or with what waits for the person. Available: the skills chosen for
// the market (/api/skills/market), in the catalog's own order; those their publisher ships as one plugin are one row, a
// package, while a search finds each alone. Under them the ways to add one of one's own: written here, from a folder, a zip or
// an address on a public git host, or copied from the ones other agents keep in this profile. A press on a row opens it in full.
// The catalog is data from the network: every string goes on the page as text, never as markup. What a skill may
// do is decided by the app (mibo/skills): it is guidance only, and every action is still asked in the chat.
(() => {
  const MAX_UPLOAD = 64 * 1024 * 1024;

  window.paSetup.part("skills", (kit) => {
    const { el, link, fact } = kit;
    // The safety check's own errors and notes (mibo/skills/market.py) join the page's words.
    const own = kit.words("setup_skills");
    const scan = kit.words("skillscan");
    const t = { ...own, errors: { ...own.errors, ...scan.errors }, notes: { ...own.notes, ...scan.notes } };
    const { ctx } = kit;
    const node = el("div", "setup-section-skills");
    let view = null;
    let market = null;
    // What stands in the list's place: null for the list itself, else {kind, id, from}, `from` being where its way back leads.
    let at = null;

    const short = (sha) => String(sha || "").slice(0, 7);
    const title = (one) => paI18n.pick(one.title) || one.name;
    const about = (one) => paI18n.pick(one.about);
    const markOf = (one) => window.paEntryMarks.skill(one?.category);
    const skillOf = (id) => market.skills.find((one) => one.id === id);
    const packageOf = (id) => market.packages.find((pack) => pack.id === id);
    const membersOf = (pack) => pack.skills.map(skillOf).filter(Boolean);
    const rowOf = (folder) => view.skills.find((row) => row.folder === folder);
    const unlicensed = (one) => String(one.licence.spdx).toUpperCase() === "NONE";
    function licenceName(spdx) {
      const code = String(spdx).toUpperCase();
      return code === "NONE" ? t.licenceNone : code === "CUSTOM" ? t.licenceCustom : String(spdx);
    }

    // ================================================================ the list

    const { box: search, field: typed } = kit.searchField(t.search);
    const page = el("div", "skm-page");
    const detail = el("div", "skm-page skm-detail");
    detail.hidden = true;
    // What was just done, or how many a search leaves, for a screen reader.
    const heard = el("p", "setup-heard");
    heard.setAttribute("role", "status");
    node.append(page, detail, heard);
    const failed = kit.errorLine();

    const updateAll = kit.button("setup-button-link", "", () => updateEvery());
    const installed = kit.card(t.installedTab, updateAll);
    const list = el("div", "setup-options skm-list");
    installed.append(list);
    const available = kit.group(t.available);
    const grid = available.querySelector(".setup-options");
    grid.classList.add("skm-grid");
    // Only while the catalog could not be brought up to date or is not there.
    const status = el("p", "setup-under");
    const retry = kit.button("setup-button-sm", t.retry, () => loadMarket(true));
    available.append(status, retry);
    const waiting = el("div", "setup-loading pa-shimmer");
    const none = el("p", "skm-none");
    for (const one of [installed, available, status, retry, none]) one.hidden = true;

    const addFold = kit.fold(t.addTitle);
    addFold.node.classList.add("skm-add");
    const more = kit.group("", addFold.node);
    const folderPicker = el("input");
    folderPicker.type = "file";
    folderPicker.hidden = true;
    folderPicker.webkitdirectory = true;
    folderPicker.multiple = true;
    const zipPicker = el("input");
    zipPicker.type = "file";
    zipPicker.hidden = true;
    zipPicker.accept = ".zip,application/zip";
    const pickFolder = kit.button("setup-button-sm", t.pickFolder, () => folderPicker.click());
    const pickZip = kit.button("setup-button-sm", t.pickZip, () => zipPicker.click());
    const importOpen = kit.button("setup-button-sm", t.importOpen, () => lookElsewhere());
    const picks = el("div", "setup-acts");
    picks.append(kit.button("setup-button-sm", t.writeOpen, () => go({ kind: "write", id: "" })), pickFolder, pickZip, importOpen,
      kit.button("setup-button-sm", t.openFolder, () => change({ open: true })), folderPicker, zipPicker);
    const address = kit.input();
    address.placeholder = t.addressPlaceholder;
    address.setAttribute("aria-label", t.addressPlaceholder);
    const addAddress = kit.button("setup-button-sm", t.addAddress, () => fetchAddress());
    address.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !paKit.composing(event)) fetchAddress();
    });
    const addressRow = el("div", "setup-shell-add");
    addressRow.append(address, addAddress);
    const addError = kit.errorLine();
    const addDone = el("p", "setup-help");
    addDone.hidden = true;
    // An address that holds several skills, or the ones other agents keep: which of them to add.
    const several = el("div", "setup-part");
    several.hidden = true;
    addFold.body.append(el("p", "setup-help", t.addText), picks, addressRow, several, addError, addDone);
    page.append(failed, installed, available, waiting, none, more);

    typed.addEventListener("input", paKit.debounce(() => renderList(), 120));

    function marketOf(row) {
      return row.market && market ? skillOf(row.market) : null;
    }
    // One from the market is called there as it is there; another's words come in its own language and, from its front
    // matter, in Chinese (the skill data's fields).
    function wordsOf(row) {
      const one = marketOf(row);
      return { name: row.title || (one ? title(one) : paI18n.pick({ zh: row.title_zh, en: row.name })) || row.name,
        what: (one && about(one)) || paI18n.pick({ zh: row.description_zh, en: row.description }) || row.description || "" };
    }
    const why = (codes, words) => paI18n.list(codes.map((code) => words[code] || code));

    // An installed skill's row, with its switch, an update when there is one, or that it cannot be used.
    function skillRow(row) {
      const one = marketOf(row);
      const { name, what } = wordsOf(row);
      const broken = row.problems.length > 0;
      let end;
      if (one?.update) end = updateButton(one, "setup-button-sm");
      else {
        end = kit.toggle(`skill-${row.folder}`, name, (box) => change({ name: row.name, on: box.checked }));
        end.checked = row.on && !broken;
        end.disabled = broken;
      }
      const node = kit.entryRow({ mark: markOf(one), name, end, failed: broken,
        hint: broken ? kit.fill(t.unusable, { why: why(row.problems, t.problems) }) : what,
        open: () => go({ kind: "installed", id: row.folder }) });
      node.dataset.skill = row.folder;
      return node;
    }

    // What a search reads of an entry: its names, what it does in every language, its tags, its publisher and the
    // names of its places (kit.match ranks it).
    const texts = new WeakMap();
    function textOf(one) {
      if (!texts.has(one)) {
        texts.set(one, [one.name, one.id, ...Object.values(one.title), ...Object.values(one.about), one.publisher,
          ...(one.tags || []), ...(one.category ? [t.categories[one.category], t.subs[one.sub]] : [])].join(" "));
      }
      return texts.get(one);
    }
    const USABLE = ["ready", "partial", "no"];
    // What may still be had, less what is installed: the closer fits first and, for a search, the ones that work in Mibo as
    // they are; then the catalog's order.
    function offered(query) {
      const searching = paI18n.terms(query).length > 0;
      const rows = [];
      const told = new Set();
      for (const one of market.skills) {
        const pack = one.package ? packageOf(one.package) : null;
        if (pack && !told.has(pack)) {
          told.add(pack);
          if (pack.state !== "installed") rows.push({ one: pack, pack: true, text: textOf(pack), use: 0 });
        }
        // Looking around, a skill in a package is on its package's row; a search finds it on its own.
        if (!one.installed && (searching || !pack)) rows.push({ one, text: textOf(one), use: searching ? USABLE.indexOf(one.fit) : 0 });
      }
      return kit.match(rows, (row) => row.text, query).map(({ one: row, fit }) => ({ ...row, fit }))
        .sort((a, b) => b.fit - a.fit || a.use - b.use);
    }

    // The control that had the keys keeps them, in its row drawn anew.
    function drawRows(box, rows) {
      const held = box.contains(document.activeElement) && document.activeElement;
      const row = held && held.closest(".skm-entry").dataset;
      const which = held && (held.classList.contains("skm-open") ? ".skm-open" : "input, button:not(.skm-open)");
      box.replaceChildren(...rows);
      if (!held) return;
      const again = rows.find((one) => JSON.stringify(one.dataset) === JSON.stringify(row));
      again?.querySelector(which)?.focus();
    }
    function renderList() {
      detail.hidden = true;
      page.hidden = false;
      const query = typed.value.trim();
      const mine = view ? kit.match(view.skills, (row) => [...Object.values(wordsOf(row)), row.name, marketOf(row) ? textOf(marketOf(row)) : ""].join(" "),
        query).map((row) => row.one) : [];
      installed.hidden = !mine.length;
      drawRows(list, mine.map(skillRow));
      const updates = market ? market.skills.filter((one) => one.update) : [];
      updateAll.hidden = updates.length < 2;
      kit.relabel(updateAll, paI18n.t("setup_skills.updateAll", { count: updates.length }));
      const rows = market ? offered(query) : [];
      drawRows(grid, rows.map((row) => (row.pack ? packRow(row.one) : marketRow(row.one))));
      const offline = market && market.from !== "live" && market.refresh_failed;
      const empty = Boolean(market) && !market.skills.length;
      status.textContent = empty ? t.catalogNone : offline ? kit.fill(t.catalogOffline, { date: String(market.built_at || "").slice(0, 10) }) : "";
      status.hidden = !status.textContent;
      retry.hidden = !empty;
      available.hidden = !rows.length && !empty;
      grid.hidden = !rows.length;
      more.hidden = Boolean(query);
      none.hidden = !query || !market || mine.length + rows.length > 0;
      none.textContent = none.hidden ? "" : kit.fill(t.noMatch, { q: query });
      if (query) heard.textContent = none.textContent || paI18n.t("setup_skills.count", { count: mine.length + rows.length });
    }
    // What stands now, drawn from the last answers.
    const VIEWS = { entry: renderEntry, pack: renderPack, installed: renderInstalled, write: renderWriting };
    // An entry that went meanwhile, taken out in the chat or gone from the catalog, has no page.
    const there = ({ kind, id }) => kind === "write" || Boolean({ entry: skillOf, pack: packageOf, installed: rowOf }[kind](id));
    function draw() {
      while (at && !there(at)) at = at.from;
      if (!at) return renderList();
      // What is being written stays as it is.
      if (at.kind === "write" && !detail.hidden && detail.contains(writeForm)) return;
      page.hidden = true;
      detail.hidden = false;
      detailError.hidden = true;
      VIEWS[at.kind](at);
    }

    // A page opened from the list or from a package, and the way back from it: the keys go to its name, and to the row it was
    // opened from again.
    const toTop = () => node.closest(".setup-page").parentElement.scrollTo({ top: 0 });
    function go(to) {
      at = { from: at, ...to };
      draw();
      toTop();
      if (at.kind !== "write") detail.querySelector("h1").focus({ preventScroll: true });
    }
    function leave() {
      const was = at;
      at = was.from;
      draw();
      openerOf(was)?.focus();
    }
    const KEYS = { entry: "entry", pack: "package", installed: "skill" };
    const openerOf = ({ kind, id }) => (kind === "write" ? addFold.summary
      : [...(at ? detail : page).querySelectorAll(".skm-entry")].find((row) => row.dataset[KEYS[kind]] === id)?.querySelector(".skm-open"));

    async function loadInstalled() {
      try {
        view = await ctx.api("skills");
        draw();
      } catch (error) {
        kit.failed(failed, error, t);
      }
    }
    async function loadMarket(again = false) {
      waiting.hidden = Boolean(market) && !again;
      try {
        // Try again (setup_skills.retry) fetches the catalog again now; otherwise it is fetched at most once a day.
        market = await ctx.api(again ? "skills/market?again=true" : "skills/market");
        draw();
      } catch (error) {
        kit.failed(line(), error, t);
        available.hidden = retry.hidden = false;
        grid.hidden = true;
      }
      waiting.hidden = true;
    }

    // Where a failure is said: on the page that is open.
    const detailError = kit.errorLine();
    const line = () => (at ? detailError : failed);
    // Whether `what` was changed.
    async function change(what) {
      line().hidden = true;
      try {
        view = await ctx.api("skills", what);
        if (market && what.remove) market = await ctx.api("skills/market");
        if (what.remove && at) leave();
        else draw();
        return true;
      } catch (error) {
        if (view) draw();
        kit.failed(line(), error, t);
        return false;
      }
    }

    // The market's answer carries both views as they now are.
    function took(value) {
      view = value.installed_view;
      market = value;
      draw();
    }
    // An install button goes with its press: the keys go on to the skill's row, or stay in the page it was on.
    const onward = (folder) => kit.onward(at ? detail.querySelector("h1")
      : [...list.children].find((row) => row.dataset.skill === folder)?.querySelector("input, button") || typed);

    // What of several did not go through, each with why; `called` says a failed one's name.
    function notDone(where, lead, failures, called = (id) => title(skillOf(id))) {
      const rows = Object.entries(failures);
      where.textContent = [lead, ...rows.map(([id, code]) => kit.fill(t.packageFailedOne,
        { name: called(id), why: t.errors[code] || t.errors.generic }))].join("\n");
      where.classList.add("skm-several");
      where.hidden = !rows.length;
    }

    function updateButton(one, cls) {
      const press = kit.button(cls, t.update, async () => {
        line().hidden = true;
        kit.busy(press, true, t.updating);
        try {
          took(await ctx.api("skills/market", { install: one.id }));
          heard.textContent = t.updated;
          onward(view.skills.find((row) => row.market === one.id)?.folder);
        } catch (error) {
          kit.busy(press, false, t.update);
          kit.failed(line(), error, t);
        }
      });
      return press;
    }
    async function updateEvery() {
      failed.hidden = true;
      kit.busy(updateAll, true);
      try {
        const value = await ctx.api("skills/market", { update_all: true });
        took(value);
        if (value.updates.updated.length) heard.textContent = t.updated;
        notDone(failed, t.updatesFailed, value.updates.failed);
      } catch (error) {
        kit.failed(failed, error, t);
      } finally {
        kit.busy(updateAll, false);
      }
    }

    // ---- What may be installed
    function installButton(one, cls) {
      const press = kit.button(cls, t.install, async () => {
        line().hidden = true;
        // A repository with no stated licence is asked about first; the app says which cannot be installed (market.can_install).
        const ok = unlicensed(one) && await ctx.confirm({ title: t.unlicensedAsk, text: kit.fill(t.unlicensedText, { name: title(one) }), ok: t.unlicensedOk });
        if (unlicensed(one) && !ok) return;
        kit.busy(press, true, t.installing);
        try {
          took(await ctx.api("skills/market", { install: one.id, unlicensed_ok: ok }));
          heard.textContent = kit.fill(t.installedDone, { name: title(one) });
          onward(view.skills.find((row) => row.market === one.id)?.folder);
          offerServers([one.id]);
        } catch (error) {
          kit.busy(press, false, t.install);
          kit.failed(line(), error, t);
        }
      });
      press.setAttribute("aria-label", `${t.install} ${title(one)}`);
      return press;
    }
    // What stands at an entry's end: its update, its install, or in a word why neither.
    function actOf(one, cls) {
      if (one.installed && one.update) return updateButton(one, cls);
      if (one.installed || one.blocked) return el("span", "skm-end", one.installed ? t.installed : t.viewOnly);
      return installButton(one, cls);
    }
    function marketRow(one) {
      const row = kit.entryRow({ mark: markOf(one), name: title(one), hint: about(one), end: actOf(one, "setup-button-sm"),
        open: () => go({ kind: "entry", id: one.id }) });
      row.dataset.entry = one.id;
      return row;
    }

    // Packages: a publisher's plugin holding two or more of the market's skills (mibo/skills/market.py).
    // What of a package may still be installed from here: its skills not installed that the app does not refuse.
    const restOf = (pack) => membersOf(pack).filter((one) => !one.installed && !one.blocked);
    function packAct(pack, cls) {
      const rest = restOf(pack);
      if (!rest.length) return el("span", "skm-end", pack.state === "installed" ? t.packageInstalled : t.viewOnly);
      const press = kit.button(cls, pack.installed ? kit.fill(t.packageInstallRest, { count: rest.length }) : t.packageInstall,
        () => installPack(pack, press));
      return press;
    }
    function packRow(pack) {
      const row = kit.entryRow({ mark: markOf(membersOf(pack)[0]), name: title(pack), hint: about(pack), end: packAct(pack, "setup-button-sm"),
        open: () => go({ kind: "pack", id: pack.id }) });
      row.dataset.package = pack.id;
      return row;
    }
    // A package's skills not installed yet, each installed on its own by the app; what failed is named with why.
    async function installPack(pack, press) {
      line().hidden = true;
      const asked = restOf(pack).filter(unlicensed);
      const ok = asked.length > 0 && await ctx.confirm({ title: t.unlicensedAsk, ok: t.unlicensedOk,
        text: paI18n.t("setup_skills.packageUnlicensed", { name: title(pack), count: asked.length }) });
      if (asked.length && !ok) return;
      const label = press.textContent;
      kit.busy(press, true, t.installing);
      try {
        const value = await ctx.api("skills/market", { install_package: pack.id, unlicensed_ok: ok });
        took(value);
        const { installed: done, failed: failures } = value.package;
        if (done.length) heard.textContent = paI18n.t("setup_skills.packageDone", { name: title(pack), count: done.length });
        notDone(line(), t.packageFailed, failures);
        onward("");
        offerServers(done);
      } catch (error) {
        kit.busy(press, false, label);
        kit.failed(line(), error, t);
      }
    }

    // ---- Adding one's own: which of several to take, a tick each, as these are chosen and not turned on.
    const goWords = (count) => paI18n.t("setup_skills.importGo", { count });
    const said = (names) => paI18n.t("setup_skills.added", { names: names.join(t.listSep) });
    function choose(rows, lead, take) {
      const chosen = new Set();
      const options = el("div", "setup-options");
      const press = kit.button("setup-button-primary setup-button-sm", goWords(0), () =>
        chosen.size ? take([...chosen], press) : options.querySelector(".skm-check:enabled")?.focus());
      options.append(...rows.map((row, n) => {
        const line = kit.switchRow(`take-${n}`, row.name, row.have ? t.importHave : row.description, (box) => {
          chosen[box.checked ? "add" : "delete"](row.path);
          kit.relabel(press, goWords(chosen.size));
        });
        line.box.className = "skm-check";
        line.box.removeAttribute("role");
        line.box.disabled = Boolean(row.have);
        // Where it is: which of two that are named alike.
        line.words.title = [row.host, row.path].filter(Boolean).join(" · ");
        return line.row;
      }));
      const acts = el("div", "setup-acts");
      acts.append(press);
      several.hidden = false;
      several.replaceChildren(el("p", "setup-help", lead), ...(rows.length ? [options, acts] : []));
    }

    // Skills other agents keep in this profile: looked for only on the press.
    async function lookElsewhere() {
      addError.hidden = addDone.hidden = several.hidden = true;
      kit.busy(importOpen, true, t.importLooking);
      try {
        const have = new Set(view.skills.map((row) => row.name));
        const found = (await ctx.api("skills/hosts", { list: true })).found.filter((row) => !row.problems.length)
          .map((row) => ({ ...row, have: have.has(row.name) }));
        choose(found, found.length ? t.importHelp : t.importNone, (paths, press) => adding(press, () => ctx.api("skills/hosts", { import: paths })));
      } catch (error) {
        kit.failed(addError, error, t);
      } finally {
        kit.busy(importOpen, false, t.importOpen);
      }
    }
    async function adding(press, work) {
      addError.hidden = addDone.hidden = true;
      for (const one of [pickFolder, pickZip, addAddress]) kit.hold(one, true);
      const label = press.textContent;
      kit.busy(press, true, t.adding);
      try {
        const value = await work();
        several.hidden = true;
        if (value.choose) return choose(value.choose, t.several, (paths, go) => fetchAddress(paths, go));
        view = value;
        renderList();
        addDone.textContent = said(value.added);
        addDone.hidden = !value.added.length;
        notDone(addError, t.packageFailed, value.failed || {}, String);
        kit.onward(addFold.summary);
      } catch (error) {
        kit.failed(addError, error, t);
      } finally {
        kit.busy(press, false, label);
        for (const one of [pickFolder, pickZip, addAddress]) kit.hold(one, false);
      }
    }
    function upload(blob, origin, label) {
      if (blob.size > MAX_UPLOAD) throw new Error("skill_too_large");
      return ctx.api(`skills/upload?origin=${origin}&label=${encodeURIComponent(label)}`, blob);
    }
    folderPicker.addEventListener("change", () => {
      const files = [...folderPicker.files];
      folderPicker.value = "";
      if (!files.length) return kit.failed(addError, new Error("skill_folder_empty"), t);
      const label = (files[0].webkitRelativePath || files[0].name).split("/")[0];
      adding(pickFolder, async () => upload(await window.paZip(files), "folder", label));
    });
    zipPicker.addEventListener("change", () => {
      const file = zipPicker.files[0];
      zipPicker.value = "";
      if (file) adding(pickZip, () => upload(file, "zip", file.name));
    });
    let chosenAt = "";
    function fetchAddress(pick, press = addAddress) {
      const text = pick ? chosenAt : address.value.trim();
      if (!text) return address.focus();
      adding(press, async () => {
        const value = await ctx.api("skills/fetch", { address: text, pick });
        if (value.choose) chosenAt = text;
        else address.value = "";
        return value;
      });
    }

    // Writing one here, or changing one written in Mibo (`id`): what it is called, when to use it, and its steps.
    const steps = el("textarea", "setup-input setup-textarea skm-steps");
    steps.rows = 10;
    const writeFields = {
      title: kit.field(t.writeName, kit.input()),
      description: kit.field(t.writeWhen, kit.input(), t.writeWhenHelp),
      steps: kit.field(t.writeSteps, steps, t.writeStepsHelp),
    };
    writeFields.title.control.maxLength = 64;
    writeFields.description.control.maxLength = 1024;
    steps.maxLength = 8000;
    const writeSave = kit.button("setup-button-primary", t.writeSave, () => saveWritten());
    const writeForm = el("div", "setup-part");
    const writeActs = el("div", "setup-acts");
    writeActs.append(writeSave);
    writeForm.append(...Object.values(writeFields).map((field) => field.wrap), writeActs);
    for (const field of Object.values(writeFields)) field.control.addEventListener("input", () => field.error(""));
    async function renderWriting({ id }) {
      detail.replaceChildren(...kit.entryTop({ back: t.back, leave, name: t.writeTitle }), detailError, writeForm);
      const put = (parts) => {
        for (const [part, field] of Object.entries(writeFields)) {
          field.control.value = parts[part] || "";
          field.error("");
        }
      };
      put({});
      try {
        if (id) put(await ctx.api(`skills/written/${encodeURIComponent(id)}`));
      } catch (error) {
        return kit.failed(detailError, error, t);
      }
      writeFields.title.control.focus();
    }
    async function saveWritten() {
      const empty = Object.values(writeFields).filter((field) => !field.control.value.trim());
      for (const field of empty) field.error(t.errors.skill_unfinished);
      if (empty.length) return empty[0].control.focus();
      detailError.hidden = true;
      kit.busy(writeSave, true, t.writeSaving);
      try {
        const write = { folder: at.id };
        for (const [part, field] of Object.entries(writeFields)) write[part] = field.control.value;
        view = await ctx.api("skills", { write });
        const [folder] = view.added;
        at = null;
        draw();
        heard.textContent = said([rowOf(folder).title]);
        document.getElementById(`setup-switch-skill-${folder}`).focus();
      } catch (error) {
        kit.failed(detailError, error, t);
      } finally {
        kit.busy(writeSave, false, t.writeSave);
      }
    }

    // ================================================================ one in full

    const versionOf = (ref) => (/^[0-9a-f]{7,}$/.test(ref) ? kit.fill(t.version, { ref: short(ref) }) : "");
    function originOf(row) {
      if (row.origin === "address") return kit.fill(t.fromAddress, { where: String(row.source || "").replace(/^https?:\/\//, "").replace(/\/$/, "") });
      if (row.origin === "written") return t.fromWritten;
      if (row.origin === "import") return kit.fill(t.fromImport, { host: String(row.source || "").split(":")[0] });
      return row.origin === "zip" ? t.fromZip : t.fromFolder;
    }
    const lead = (text) => el("p", "skm-lead", text);
    // The way to take one out, a group of its own at the page's foot; `send` removes it.
    function removal(name, send) {
      const press = kit.button("setup-button-sm", t.removeOk, async () => {
        const sure = await ctx.confirm({ title: kit.fill(t.removeAsk, { name }), text: t.removeText, ok: t.removeOk, danger: true });
        if (!sure) return;
        kit.busy(press, true);
        if (await send()) typed.focus();
        else kit.busy(press, false);
      });
      return kit.group("", kit.optionRow(paI18n.t("setup_skills.remove", { name }), "", press).row);
    }

    // An installed skill, from wherever it came: one the market holds is shown as it is there.
    function renderInstalled(where) {
      const row = rowOf(where.id);
      const one = marketOf(row);
      if (one) return renderEntry({ ...where, id: one.id });
      const { name, what } = wordsOf(row);
      const acts = row.origin === "written" ? [kit.button("", t.edit, () => go({ kind: "write", id: row.folder }))] : [];
      const problems = row.problems.length ? [el("p", "setup-error", kit.fill(t.unusable, { why: why(row.problems, t.problems) }))]
        : row.warnings.length ? [el("p", "setup-help", why(row.warnings, t.warnings))] : [];
      detail.replaceChildren(...kit.entryTop({ back: t.back, leave, mark: markOf(null), name, by: [originOf(row), versionOf(row.ref)], acts }),
        detailError, lead(what), ...problems, removal(name, () => change({ remove: row.folder })));
    }

    const backTo = ({ from }) => (from?.kind === "pack" ? kit.fill(t.packageBack, { name: title(packageOf(from.id)) }) : t.back);
    const risk = (level) => el("p", level === "high" ? "skm-failed" : "", level === "high" ? t.scanHigh : level === "low" ? t.scanLow : t.scanNone);

    function renderPack(where) {
      const pack = packageOf(where.id);
      const members = membersOf(pack);
      const licences = pack.licences.map(([spdx, n]) => kit.fill(t.packageLicenceCount, { name: licenceName(spdx), count: n }));
      const facts = [
        fact(t.licence, ...(pack.licences.length > 1 ? [t.licencesMixed, licences.join(t.listSep)] : [licenceName(pack.licences[0][0])])),
        fact(t.scan, risk(pack.risk), t.packageScan),
        fact(t.source, link(`${pack.source.repo}${pack.source.path ? `/${pack.source.path}` : ""}`, pack.source.url)),
        fact(t.reviewed, kit.fill(t.reviewedLine, { commit: short(pack.source.commit), date: members.map((one) => String(one.updated)).sort().pop() || "" })),
      ];
      const notes = [pack.unlicensed && paI18n.t("setup_skills.packageUnlicensedNote", { count: pack.unlicensed }),
        // The publisher's plugin may hold skills the market leaves out: said, with how many.
        pack.held > pack.skills.length && kit.fill(t.packageHeld, { held: pack.held, count: pack.skills.length })].filter(Boolean);
      detail.replaceChildren(...kit.entryTop({ back: t.back, leave, mark: markOf(members[0]), name: title(pack), acts: [packAct(pack, "setup-button-primary")],
        by: [pack.publisher, pack.state === "partly" ? kit.fill(t.packagePartly, { installed: pack.installed, count: pack.skills.length })
          : paI18n.t("setup_skills.packageCount", { count: pack.skills.length })] }),
      detailError, lead(about(pack)), ...notes.map((note) => el("p", "setup-help", note)),
      kit.group(t.packageSkills, ...members.map(marketRow)), kit.group("", ...facts));
    }

    // A skill that brings its MCP servers (mibo/skills/market.py) offers the first not installed once it is installed, as Codex
    // asks to install a skill's servers; declined, the skill stays and its page keeps the offer. Its form is the connectors'.
    const formOf = (one, server) => `setup/tools/skill/${one.id}/${server.id}`;
    async function offerServers(ids) {
      const one = ids.map(skillOf).find((skill) => skill?.servers.some((server) => !server.installed));
      if (!one) return;
      const server = one.servers.find((entry) => !entry.installed);
      const ok = await ctx.confirm({ title: t.serverAsk, ok: t.serverOk,
        text: kit.fill(t.serverText, { skill: title(one), name: paI18n.pick(server.title) }) });
      if (ok) ctx.go(formOf(one, server));
    }
    // Else a skill that needs an MCP server offers the connector the connector market lists for it (setup/tools.js).
    let connectors = [];
    function connectorOf(one) {
      if (!one.needs.tools.some((name) => name.toLowerCase() === "mcp")) return null;
      const text = [one.id, one.name, one.publisher, ...one.tags].join(" ").toLowerCase();
      return connectors.find((server) => server.match.some((word) => text.includes(word))) || null;
    }
    // What of its work is asked about as it is done.
    function asksOf(one) {
      const used = one.needs.tools.map((name) => name.toLowerCase());
      const holds = (...names) => used.some((name) => names.includes(name));
      return [(one.needs.scripts || holds("bash", "shell", "use_computer")) && t.cardCommand,
        holds("write", "edit", "multiedit", "write_file", "edit_file") && t.cardFiles].filter(Boolean);
    }
    function scanNotes(one) {
      if (!one.scan.notes.length) return null;
      const notes = el("ul", "skm-notes");
      notes.append(...one.scan.notes.map((note) => {
        const [code, ...rest] = String(note).split(":");
        const file = rest.join(":");
        return el("li", "", t.notes[code] ? t.notes[code] + (file ? kit.fill(t.noteIn, { file }) : "") : note);
      }));
      return notes;
    }

    function renderEntry(where) {
      const one = skillOf(where.id);
      const cls = "setup-button-primary";
      // Why it cannot be installed, or what will be asked before it is.
      const reason = one.scan.risk === "high" ? t.reasonHigh : one.blocked ? t.reasonLicence
        : unlicensed(one) && !one.installed ? t.unlicensedBefore : one.fit === "no" ? t.reasonNoFit : "";
      const facts = [
        fact(t.needs, one.needs.runtimes.length ? paI18n.list(one.needs.runtimes.map((name) => t.runtimes[name] || name)) : t.needsNothing),
        fact(t.cards, asksOf(one).length ? paI18n.list(asksOf(one)) : t.cardsNone),
        fact(t.fit, one.fit === "ready" ? t.fitReady : one.fit_note || t.badgePartial),
      ];
      const carried = one.servers.map((server) => [server, () => ctx.go(formOf(one, server))]);
      const matched = connectorOf(one);
      for (const [server, open] of carried.length ? carried : matched ? [[matched, () => ctx.go(`setup/tools/market/${matched.id}`)]] : []) {
        const name = paI18n.pick(server.title);
        facts.push(fact(t.connector, server.installed ? kit.fill(t.connectorHave, { name })
          : kit.button("setup-button-sm", kit.fill(t.connectorGet, { name }), open)));
      }
      const pack = one.package ? packageOf(one.package) : null;
      if (pack) facts.push(fact(t.packageFact, kit.button("setup-button-link", title(pack), () => go({ kind: "pack", id: pack.id, from: null }))));
      const moved = el("p");
      facts.push(
        fact(t.licence, licenceName(one.licence.spdx), one.licence.url && link(t.licenceLink, one.licence.url), one.licence.note),
        fact(t.source, link(`${one.source.repo}${one.source.path ? `/${one.source.path}` : ""}`, one.source.url)),
        fact(t.reviewed, kit.fill(t.reviewedLine, { commit: short(one.source.commit), date: one.updated || "" }), moved),
        fact(t.scan, risk(one.scan.risk), scanNotes(one)));
      const preview = kit.fold(t.preview);
      const text = paKit.scrolls(el("pre", "setup-shell-pre", t.previewLoading));
      preview.body.append(el("p", "setup-help", t.previewNote), text);
      const stars = one.popularity.stars == null ? "" : paI18n.t("setup_skills.stars", { count: paI18n.compact(one.popularity.stars) });
      detail.replaceChildren(...kit.entryTop({ back: backTo(where), leave, mark: markOf(one), name: title(one), by: [one.publisher, one.name, stars],
        acts: one.installed && !one.update ? [] : [actOf(one, cls)] }),
      detailError, lead(about(one)), ...(reason ? [el("p", "setup-help", reason)] : []), kit.group("", ...facts), kit.group("", preview.node),
      ...(one.installed ? [removal(title(one), async () => {
        try {
          const value = await ctx.api("skills/market", { remove: one.id });
          at = at.from;
          took(value);
          return true;
        } catch (error) {
          kit.failed(detailError, error, t);
          return false;
        }
      })] : []));
      fillPreview(one, text, moved);
    }

    // The SKILL.md and whether the source moved, asked once an entry while the page is open.
    const previews = new Map();
    async function fillPreview(one, text, moved) {
      if (!previews.has(one.id)) {
        previews.set(one.id, ctx.api(`skills/market/detail?id=${encodeURIComponent(one.id)}`).catch(() => null));
      }
      const value = await previews.get(one.id);
      // Shown as text: whatever the file holds, it never becomes part of the page.
      text.textContent = value?.fetched ? value.skill_md : t.previewFailed;
      if (!value?.fetched) previews.delete(one.id);
      else if (value.changed != null) moved.textContent = value.changed ? t.changed : t.unchanged;
    }

    async function show() {
      loadInstalled();
      ctx.api("mcp/market").then((value) => {
        connectors = value.servers;
      }).catch(() => null);
      loadMarket();
    }

    return { node, search, show };
  });
})();
