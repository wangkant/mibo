"use strict";
// Settings › General: start at sign-in (/api/desk/shortcuts), closing the window keeps it running (/api/runtime/background),
// a notification when a reply finishes and the computer kept awake meanwhile (/api/runtime/notify, awake), the desk pet
// shown (/api/pet), the shortcut that opens the chat over any program (/api/summon) and the phone the results
// go to (/api/phone); then backing up and restoring, what the browser of earlier versions left (pastbrowser.js), and
// resetting the home (/api/desk/data, backup, open, restore, reset). The version and updates are in About (about.js).
(() => {
  const MAC = /Macintosh/.test(navigator.userAgent);
  // The keys held for a shortcut as a Mac writes them, with nothing between.
  const SIGNS = { Ctrl: "⌃", Alt: "⌥", Shift: "⇧", Cmd: "⌘" };
  // Where each messaging service says how to set it up, those of mainland China first for its language.
  const PHONES = {
    ntfy: "https://docs.ntfy.sh/subscribe/phone/",
    telegram: "https://core.telegram.org/bots/features#botfather",
    wecom: "https://developer.work.weixin.qq.com/document/path/99110",
    feishu: "https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot",
  };
  const PHONE_ORDER = paI18n.lang === "zh" ? ["wecom", "feishu", "ntfy", "telegram"] : Object.keys(PHONES);
  // A topic is as good as a password (docs.ntfy.sh/publish): 60 random bits, in the letters and digits of base 32.
  const newTopic = () => `mibo${Array.from(crypto.getRandomValues(new Uint8Array(12)),
    (byte, i) => (i % 4 ? "" : "-") + "abcdefghijklmnopqrstuvwxyz234567"[byte % 32]).join("")}`;

  window.paSetup.part("device", (kit) => {
    const { el } = kit;
    const t = kit.words("setup_device");
    const ctx = kit.ctx;
    // Shown only where the computer has it; "other" is another copy's link.
    const start = { login: "off", saving: false, known: false };
    const runtime = { info: null, background: false, switching: false };
    const node = kit.section("device");
    const pet = { saving: false };
    const summon = { saving: false, listening: false, keys: "" };
    const phone = { now: null, service: PHONE_ORDER[0], topic: newTopic(), posting: false };
    const data = { place: "", backups: [], unread: [], closed: [], working: false };
    const OFF = paI18n.t("setup_privacy.modes.off");
    node.append(kit.group("", buildStart(), buildBackground(), ...buildWhileWorking(), buildPet(), buildSummon(), buildPhone()), ...buildData());

    // ---- Start at sign-in.
    function buildStart() {
      const { row, box: on, about } = kit.switchRow("start", t.startTitle, t.startOther, (node) => setStart(node.checked));
      row.hidden = true;
      // In the switch's place while another copy starts.
      const mine = kit.button("setup-button-sm", t.startMine, () => setStart(true));
      row.append(mine);
      const error = kit.errorLine();
      about.after(error);
      Object.assign(start, { row, about, mine, error, box: on });
      return row;
    }

    function renderStart() {
      const { about, mine, box: on, login, saving, known } = start;
      on.checked = login === "on";
      // Not read yet, it cannot be changed.
      on.disabled = !known;
      kit.hold(on, saving);
      on.hidden = login === "other";
      about.hidden = mine.hidden = !on.hidden;
      kit.hold(mine, saving);
    }

    // Read each time Settings opens: the character may have changed it since.
    async function loadStart() {
      if (start.saving) return;
      try {
        const value = await ctx.api("desk/shortcuts");
        if (start.saving) return;
        start.row.hidden = !value.login_supported;
        if (!value.login_supported) return;
        Object.assign(start, { login: value.login, known: true });
        start.error.hidden = true;
      } catch (error) {
        // Read before: what was read stays. Never read: shown, switched off, with what went wrong.
        if (start.known) return;
        start.row.hidden = false;
        start.error.textContent = error?.message === "desk_shortcut_failed" ? t.startUnread : kit.say(error, t);
        start.error.hidden = false;
      }
      renderStart();
    }

    async function setStart(on) {
      start.saving = true;
      start.error.hidden = true;
      renderStart();
      try {
        const value = await ctx.api("desk/shortcut", { which: "login", on });
        Object.assign(start, { login: value.login });
      } catch (error) {
        kit.failed(start.error, error, t);
      } finally {
        start.saving = false;
        renderStart();
      }
    }

    // ---- The shortcut that opens the chat in a small window over any program (window/summon.py), shown where the app can
    // have one: its keys at the end of its row, which opens to the switch and to the keys, where a press waits for others.
    function buildSummon() {
      const fold = kit.fold(t.summonTitle);
      fold.node.dataset.fold = "summon";
      const { row, box: on } = kit.switchRow("summon", t.summonOn, "", (node) => saveSummon({ on: node.checked }));
      const keys = kit.button("setup-button-sm", "", () => listen(!summon.listening));
      keys.title = t.summonChange;
      keys.addEventListener("keydown", pressed);
      keys.addEventListener("blur", () => listen(false));
      const chosen = kit.item("summon-keys", kit.optionRow(t.summonKeys, "", keys).row);
      const rows = el("div", "setup-options");
      rows.append(row, chosen);
      const error = kit.errorLine();
      fold.body.append(rows, error);
      fold.node.hidden = true;
      Object.assign(summon, { fold, box: on, chosen, button: keys, error });
      return fold.node;
    }

    function listen(on) {
      summon.listening = on;
      const names = paI18n.words("keys");
      const name = (key) => (MAC && SIGNS[key]) || (key in names ? names[key] : key);
      const said = summon.keys.split("+").map(name).join(MAC ? "" : " + ");
      const label = on ? t.summonPress : said;
      kit.relabel(summon.button, label);
      summon.button.setAttribute("aria-label", `${t.summonKeys}: ${label}`);
      summon.fold.value(summon.box.checked ? said : OFF);
    }

    function pressed(event) {
      if (!summon.listening || event.key === "Tab") return;
      event.preventDefault();
      event.stopPropagation();
      if (event.key === "Escape") return listen(false);
      if (["Control", "Alt", "AltGraph", "Shift", "Meta"].includes(event.key)) return;
      // The key by its number, as Windows has it: held with Alt, its name may be another character's.
      const code = event.keyCode;
      const key = code === 32 ? "Space" : code > 111 && code < 136 ? `F${code - 111}` : String.fromCharCode(code);
      const held = [["Ctrl", event.ctrlKey], ["Alt", event.altKey], ["Shift", event.shiftKey], [MAC ? "Cmd" : "Win", event.metaKey]];
      saveSummon({ keys: [...held.filter(([, down]) => down).map(([name]) => name), key].join("+") });
    }

    function renderSummon(value) {
      summon.fold.node.hidden = !value.available;
      summon.chosen.hidden = !value.on;
      summon.box.checked = value.on;
      summon.keys = value.keys || "";
      summon.error.hidden = true;
      if (value.why) {
        kit.failed(summon.error, new Error(`summon_${value.why}`), t);
        summon.fold.node.open = true;
      }
      listen(false);
    }

    async function loadSummon() {
      if (summon.saving) return;
      try {
        renderSummon(await ctx.api("summon"));
      } catch {
        summon.fold.node.hidden = true;
      }
    }

    async function saveSummon(change) {
      summon.saving = true;
      kit.hold(summon.box, true);
      try {
        renderSummon(await ctx.api("summon", change));
      } catch (error) {
        if ("on" in change) summon.box.checked = !change.on;
        listen(false);
        kit.failed(summon.error, error, t);
      } finally {
        summon.saving = false;
        kit.hold(summon.box, false);
      }
    }

    // ---- The phone the results of scheduled tasks go to as well: set by a test message, its address never shown again.
    function buildPhone() {
      const fold = kit.fold(t.phoneTitle);
      kit.item("phone", fold.node);
      const services = kit.choices(t.phoneService, PHONE_ORDER.map((id) => [id, t.phoneKinds[id].name]), (id) => {
        phone.service = id;
        phone.field.error("");
        phone.error.hidden = true;
        blankPhone();
        renderPhone();
      });
      const serviceRow = kit.optionRow(t.phoneService, "", services.group);
      const address = kit.input();
      const field = kit.field(t.phoneKinds[phone.service].field, address);
      address.addEventListener("input", () => {
        if (phone.service === "ntfy") phone.topic = address.value;
        field.error("");
      });
      address.addEventListener("keydown", (event) => event.key === "Enter" && !paKit.composing(event) && save.click());
      const save = kit.button("", t.phoneTest, async () => {
        await changePhone({ service: phone.service, address: address.value }, save);
        if (!phone.now?.service) return;
        blankPhone();
        again.focus({ preventScroll: true });
      });
      const form = el("div", "setup-inline");
      form.append(field.wrap, save);
      const again = kit.button("setup-button-sm", t.phoneTest, () => changePhone({ test: true }, again));
      const remove = kit.button("setup-button-sm", t.phoneRemove, async () => {
        await changePhone({ service: "" });
        if (!phone.now?.service) services.group.querySelector("[tabindex='0']").focus({ preventScroll: true });
      });
      const actions = el("div", "setup-row-ends");
      actions.append(again, remove);
      const using = kit.optionRow("", t.phoneOn, actions);
      const only = kit.switchRow("phone-only", t.phoneOnly, "", (node) => changePhone({ titles: node.checked }));
      const sent = el("p", "setup-progress");
      sent.setAttribute("role", "status");
      const error = kit.errorLine();
      fold.body.append(el("p", "setup-option-text", t.phoneText), serviceRow.row, form, using.row, sent, only.row, error);
      Object.assign(phone, { fold, services, serviceRow, address, field, form, using, only, sent, error });
      renderPhone();
      return fold.node;
    }

    // The address as it is offered: a topic made here or typed before, or nothing.
    function blankPhone() {
      phone.address.value = phone.service === "ntfy" ? phone.topic : "";
    }

    function renderPhone() {
      const { now, service, posting } = phone;
      const kind = t.phoneKinds[now?.service || service];
      phone.fold.value(now?.service ? kind.name : now ? OFF : "");
      phone.serviceRow.row.hidden = phone.form.hidden = Boolean(now?.service);
      phone.using.row.hidden = phone.only.row.hidden = !now?.service;
      phone.using.words.firstChild.textContent = [kind.name, now?.to || (now?.service === "ntfy" && phone.kept)].filter(Boolean).join(" · ");
      phone.only.box.checked = Boolean(now?.titles);
      kit.hold(phone.only.box, posting);
      phone.services.set(service, posting);
      phone.field.label.textContent = kind.field;
      phone.field.help([kind.help, " ", kit.link(t.phoneGuide, PHONES[service])]);
      phone.address.type = service === "ntfy" ? "text" : "password";
      phone.address.readOnly = posting;
    }

    async function loadPhone() {
      if (phone.posting) return;
      try {
        phone.now = await ctx.api("phone");
        phone.error.hidden = true;
      } catch (error) {
        kit.failed(phone.error, error, t);
      }
      blankPhone();
      renderPhone();
    }

    // `pressed`: the button that sends a test, which says so meanwhile.
    async function changePhone(change, pressed) {
      if (phone.posting) return;
      phone.posting = true;
      phone.error.hidden = true;
      phone.sent.textContent = "";
      renderPhone();
      if (pressed) kit.busy(pressed, true, t.phoneTesting);
      try {
        phone.now = await ctx.api("phone", change);
        phone.kept = change.address || (change.service === "" ? "" : phone.kept);
        if (pressed) {
          const { to } = phone.now;
          phone.sent.textContent = to ? paI18n.t("setup_device.phoneSentTo", { to }) : t.phoneSent;
        }
      } catch (error) {
        kit.failed(phone.error, error, t);
      }
      phone.posting = false;
      if (pressed) kit.busy(pressed, false, t.phoneTest);
      renderPhone();
    }

    // ---- Keep running when the window closes.
    function buildBackground() {
      const { row, box: on, about } = kit.switchRow("background", t.bgTitle, t.bgOnlyWindow, (node) => setBackground(node.checked));
      row.hidden = true;
      const error = kit.errorLine();
      about.after(error);
      Object.assign(runtime, { bgRow: row, bgBox: on, bgAbout: about, bgError: error });
      return row;
    }

    function renderBackground() {
      const info = runtime.info;
      runtime.bgRow.hidden = false;
      runtime.bgBox.checked = info.background;
      runtime.bgBox.disabled = !info.canHide && !info.background;
      kit.hold(runtime.bgBox, runtime.background);
      runtime.bgAbout.hidden = !runtime.bgBox.disabled;
    }

    async function setBackground(on) {
      runtime.background = true;
      runtime.bgError.hidden = true;
      renderBackground();
      try {
        runtime.info = await ctx.api("runtime/background", { on });
      } catch (error) {
        kit.failed(runtime.bgError, error, t);
      } finally {
        runtime.background = false;
        renderBackground();
      }
    }

    // ---- While a reply or a scheduled task runs: a notification when it finishes away from the window, the computer awake.
    function buildWhileWorking() {
      const rows = [
        { route: "notify", key: "notifyDone",
          ...kit.switchRow("notify-done", t.doneTitle, t.doneText, (node) => setSwitch("notify", node.checked)) },
        { route: "awake", key: "awake",
          ...kit.switchRow("awake", t.awakeTitle, t.awakeText, (node) => setSwitch("awake", node.checked)) },
      ];
      for (const one of rows) {
        one.row.hidden = true;
        one.error = kit.errorLine();
        one.about.after(one.error);
      }
      runtime.switches = rows;
      return rows.map((one) => one.row);
    }

    function renderSwitches() {
      for (const one of runtime.switches) {
        one.row.hidden = false;
        one.box.checked = runtime.info[one.key];
        kit.hold(one.box, runtime.switching);
      }
    }

    async function setSwitch(route, on) {
      const one = runtime.switches.find((each) => each.route === route);
      runtime.switching = true;
      one.error.hidden = true;
      renderSwitches();
      try {
        runtime.info = await ctx.api(`runtime/${route}`, { on });
      } catch (error) {
        kit.failed(one.error, error, t);
      } finally {
        runtime.switching = false;
        renderSwitches();
      }
    }

    // ---- Show the desktop pet (/api/pet, window/petoff.py): shown where the app window has the pet, on its own computer.
    function buildPet() {
      const { row, words, box: on } = kit.switchRow("pet-shown", t.petTitle, "", (node) => setPet(node.checked));
      row.hidden = true;
      const error = kit.errorLine();
      words.append(error);
      Object.assign(pet, { row, box: on, error });
      return row;
    }

    function renderPet(value) {
      pet.row.hidden = !value.available;
      pet.box.checked = value.shown;
    }

    async function loadPet() {
      if (pet.saving) return;
      try {
        renderPet(await ctx.api("pet"));
      } catch {
        pet.row.hidden = true;
      }
    }

    async function setPet(on) {
      pet.saving = true;
      pet.error.hidden = true;
      kit.hold(pet.box, true);
      try {
        renderPet(await ctx.api("pet", { shown: on }));
      } catch (error) {
        pet.box.checked = !on;
        kit.failed(pet.error, error, t);
      } finally {
        pet.saving = false;
        kit.hold(pet.box, false);
      }
    }

    // ---- Backup, restore and reset (/api/desk/data, backup, open, restore, reset): the last two start Mibo again. What goes
    // with a press is chosen in the question it opens.
    function buildData() {
      const backup = kit.button("setup-button-sm", t.backup, askBackup);
      const backupRow = kit.optionRow(t.backupTitle, "", backup);
      const saved = el("span");
      const open = el("button", "setup-link", t.openFolder);
      open.type = "button";
      open.addEventListener("click", () => ctx.api("desk/open", { place: data.place }).catch((error) => kit.failed(data.error, error, t)));
      backupRow.about.append(saved, " ", open);

      const restore = kit.button("setup-button-sm", t.restore, askRestore);
      const restoreRow = kit.optionRow(t.restoreTitle, "", restore);
      const none = el("span", "setup-fold-value", t.restoreNone);
      // On a Mac: the Desktop and Documents, which macOS asks about at a first look (panels/desk.py unread).
      const look = kit.button("setup-button-sm", t.look, lookThere);
      restoreRow.row.append(none, look);

      // Where the settings and the keys are kept, folded; open where there is something to put right: names in
      // settings.json that change nothing, or keys in a plain file (desk.Desk.settings).
      const kept = kit.fold(t.keptTitle);
      const note = el("p", "setup-under");
      note.setAttribute("aria-live", "polite");
      note.hidden = true;
      const error = kit.errorLine();
      const past = window.paPastBrowser.create("setup-button setup-button-sm", ctx.confirm, (press) => press.remove());
      const pastRow = kit.optionRow(paI18n.t("pastbrowser.title"), "", past.press);
      pastRow.words.append(past.about);
      pastRow.row.hidden = true;
      past.there.then((there) => (pastRow.row.hidden = !there));
      const card = kit.item("data", kit.group(t.dataTitle, backupRow.row, restoreRow.row, pastRow.row, kept.node));
      card.append(note, error);

      const reset = kit.button("setup-button-sm", t.reset, askReset);
      const last = kit.group("", kit.optionRow(t.resetTitle, "", reset).row);
      last.append(el("p", "setup-under", t.resetText));
      Object.assign(data, { kept, backup, saved, savedRow: backupRow, look, none, restore, restoreRow, reset, note, error });
      return [card, last];
    }

    function renderData() {
      const d = data;
      const any = d.backups.length > 0;
      d.restore.hidden = !any;
      d.look.hidden = !d.unread.length;
      d.restoreRow.about.textContent = d.closed.length ? t.restoreClosed : d.unread.length ? t.restoreUnread : "";
      d.restoreRow.about.hidden = any || !d.restoreRow.about.textContent;
      d.none.hidden = any || !d.restoreRow.about.hidden;
      const s = d.settings;
      if (s) {
        const lines = [paI18n.t("setup_device.keptFile", { path: s.file }),
          s.keys === "store" ? paI18n.t("setup_device.keptStore", { store: t.stores[s.store] })
            : paI18n.t("setup_device.keptPlain", { path: s.store })];
        if (s.broken) lines.push(paI18n.t(s.broken.kept ? "setup_device.keptBroken" : "setup_device.keptLost", { line: s.broken.line }));
        if (s.unknown.length) lines.push(paI18n.t("setup_device.keptUnknown", { names: s.unknown.join(", ") }));
        if (s.invalid.length) lines.push(paI18n.t("setup_device.keptInvalid", { names: s.invalid.join(", ") }));
        d.kept.body.replaceChildren(...lines.map((line) => el("p", "setup-help", line)));
        d.kept.value(s.file.replace(/[\\/][^\\/]*$/, ""));
        if (s.keys !== "store" || lines.length > 2) d.kept.node.open = true;
      }
      for (const control of [d.backup, d.look, d.restore, d.reset]) kit.hold(control, d.working);
    }

    function keepFound({ backups, unread, closed }) {
      Object.assign(data, { backups, unread, closed });
    }

    async function loadData() {
      if (data.working) return;
      try {
        const value = await ctx.api("desk/data");
        keepFound(value);
        data.settings = value.settings;
        // Documents, else the home, where a computer has no such folder.
        data.place = value.targets.some((one) => one.id === "documents") ? "documents" : "backups";
        if (value.restored) {
          const { error, slots } = value.restored;
          data.note.textContent = error ? kit.fill(t.errors[error], slots || {}) : t.restored;
          data.note.hidden = false;
        } else if (value.left.length) {
          data.note.textContent = paI18n.t("setup_device.resetLeft", { names: value.left.join(", ") });
          data.note.hidden = false;
        }
        data.error.hidden = true;
      } catch (error) {
        kit.failed(data.error, error, t);
      }
      renderData();
    }

    async function askBackup() {
      const sure = await ctx.confirm({ title: t.backupTitle, text: t.backupText, also: t.secrets, ok: t.backup });
      if (!sure) return;
      data.working = true;
      data.error.hidden = true;
      kit.busy(data.backup, true, t.backingUp);
      renderData();
      try {
        const value = await ctx.api("desk/backup", { to: data.place, secrets: sure.also });
        keepFound(value);
        data.saved.textContent = paI18n.t("setup_device.saved", { path: value.path.split(/[\\/]/).pop() });
        data.saved.title = value.path;
        data.savedRow.about.hidden = false;
      } catch (error) {
        kit.failed(data.error, error, t);
      } finally {
        data.working = false;
        kit.busy(data.backup, false, t.backup);
        renderData();
      }
    }

    async function lookThere() {
      data.working = true;
      data.error.hidden = true;
      renderData();
      try {
        keepFound(await ctx.api("desk/look", {}));
      } catch (error) {
        kit.failed(data.error, error, t);
      } finally {
        data.working = false;
        renderData();
      }
    }

    // Both end with Mibo closing and opening again; until then the card says so and takes no clicks.
    async function restartWith(path, payload) {
      data.working = true;
      data.error.hidden = true;
      renderData();
      try {
        await ctx.api(path, payload);
        data.note.textContent = t.restarting;
        data.note.hidden = false;
      } catch (error) {
        data.working = false;
        kit.failed(data.error, error, t);
        renderData();
      }
    }

    async function askRestore() {
      const chosen = el("select", "setup-input setup-select");
      chosen.setAttribute("aria-label", t.restoreTitle);
      chosen.append(...data.backups.map((one) => new Option(`${one.name} · ${t.places[one.place]}`, `${one.place}/${one.name}`)));
      const said = document.createTextNode("");
      const say = () => (said.data = paI18n.t("setup_device.restoreAskText", { name: chosen.value.split("/")[1] }));
      chosen.addEventListener("change", say);
      say();
      if (!(await ctx.confirm({ title: t.restoreAsk, text: said, more: chosen, ok: t.restoreOk }))) return;
      const [place, name] = chosen.value.split("/");
      restartWith("desk/restore", { place, name });
    }

    async function askReset() {
      const first = el("label", "confirm-also");
      const box = el("input");
      box.type = "checkbox";
      box.checked = true;
      first.append(box, t.resetBackup);
      if (!(await ctx.confirm({ title: t.resetAsk, text: t.resetAskText, more: first, ok: t.resetOk, danger: true }))) return;
      restartWith("desk/reset", { backupTo: box.checked ? data.place : "", secrets: false });
    }

    async function loadRuntime() {
      if (runtime.background || runtime.switching) return;
      try {
        runtime.info = await ctx.api("runtime");
        runtime.bgError.hidden = true;
      } catch (error) {
        kit.failed(runtime.bgError, error, t);
        return;
      }
      renderBackground();
      renderSwitches();
    }

    function show() {
      loadStart();
      loadSummon();
      loadPet();
      loadPhone();
      loadRuntime();
      loadData();
    }

    return { node, show };
  });
})();
