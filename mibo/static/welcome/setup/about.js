"use strict";
// Settings › About: the version, updates and the licences. Whether a new release is out and how this copy is
// updated (GET /api/runtime, POST /api/runtime/check), the update itself on a press (POST /api/runtime/update,
// mibo/updates.py), what became of the one the last run began, and two links: the licence, and the third-party notices,
// which open as a document of their own (POST /api/runtime/notices).
(() => {
  // The licence notice of the version running, at its release's tag; an installed copy carries it as NOTICE.txt.
  const NOTICE = "https://github.com/wangkant/mibo/blob/v{v}/NOTICE";
  // While an update downloads, is checked or installs, the page asks how it goes this often.
  const POLL_MS = 500;
  const BUSY = new Set(["downloading", "verifying", "waiting", "installing"]);
  // The ways of running that update from here, with the word of that press, and what the others do instead.
  const OWN = { installer: "app.newVersion", macos: "app.updateGet" };
  const HOW = { installer: "", macos: "macText", zip: "zipText", pip: "pipText", checkout: "checkoutText", other: "otherText" };
  // Refused by the system or the signature: the installer is had by hand.
  const BY_HAND = new Set(["update_blocked", "update_failed"]);

  window.paSetup.part("about", (kit) => {
    const { el, fill, ctx } = kit;
    const t = kit.words("setup_about");
    const l = kit.words("licences");
    const node = kit.section("about");
    const up = buildVersion();
    // Each opens outside the app: the licence at its release, the third-party notices in the system's own text program.
    const notice = paKit.anchor("", "setup-option setup-go");
    notice.append(el("span", "setup-option-words", t.licences), kit.icon("out", "setup-icon setup-go-out"));
    const thirdParty = kit.goRow(l.thirdParty, openNotices).row;
    thirdParty.lastChild.replaceWith(kit.icon("out", "setup-icon setup-go-out"));
    const refused = kit.errorLine();
    const licences = kit.item("licences", kit.group("", notice, thirdParty));
    licences.append(refused);
    node.append(up.group, licences);
    let info = null;
    let checking = false;
    let starting = false;
    let timer = null;

    // The version with its state and the one thing to do about it, and under them what a press does and what is new.
    function buildVersion() {
      const { row, words, about: state } = kit.optionRow("", "");
      const version = kit.item("version", words.firstChild);
      // Drawn: the figures as they grow. Heard: the state alone, once each time it changes.
      state.hidden = false;
      state.setAttribute("aria-hidden", "true");
      const heard = el("p", "setup-heard");
      heard.setAttribute("role", "status");
      const go = kit.button("setup-button-primary setup-button-sm", "", update);
      const check = kit.button("setup-button-sm", t.check, checkNow);
      const byHand = kit.link(t.getInstaller, "", true);
      byHand.className = "setup-button setup-button-sm setup-button-primary";
      row.append(check, go, byHand);
      const meter = el("div", "setup-meter");
      meter.setAttribute("role", "progressbar");
      meter.setAttribute("aria-valuemin", "0");
      meter.setAttribute("aria-valuemax", "100");
      meter.setAttribute("aria-label", t.updateTitle);
      const detail = el("p", "setup-option-text");
      const command = el("code", "setup-command");
      const keys = el("p", "setup-option-text", t.macKeys);
      const error = kit.errorLine();
      words.append(heard, meter, detail, command, keys, error);
      const notes = paKit.anchor("", "setup-option setup-go");
      const notesName = el("span", "setup-option-words");
      notes.append(notesName, kit.icon("out", "setup-icon setup-go-out"));
      // Until the state is read there is the version alone.
      for (const one of [go, byHand, meter, detail, command, keys, notes]) one.hidden = true;
      const group = kit.item("updates", kit.group("", row, notes));
      return { group, version, state, heard, meter, detail, command, keys, notes, notesName, go, byHand, check, error };
    }

    // In the system's own text program, as a page's link cannot send the token.
    async function openNotices() {
      refused.hidden = true;
      kit.hold(thirdParty, true);
      try {
        await ctx.api("runtime/notices", {});
      } catch {
        refused.textContent = l.thirdPartyFailed;
        refused.hidden = false;
      }
      kit.hold(thirdParty, false);
    }

    const megabytes = (bytes) => (bytes / 1048576).toFixed(1);

    function render() {
      const job = info.job;
      const busy = Boolean(job && BUSY.has(job.state));
      const opened = job?.state === "opened";
      const found = info.update;
      const lines = [];
      if (checking) lines.push(t.checking);
      else if (busy || opened)
        lines.push(fill(t[job.state],
          { v: job.version, done: megabytes(job.done), total: megabytes(job.total) }));
      else {
        const was = info.updated;
        // Why it did not install, where the installer's log says (updates._why).
        const why = was && !was.ok && was.why && t.failedWhy[was.why];
        if (was) lines.push(fill(was.ok ? t.updated : why ? t.updateFailedBecause : t.updateFailed,
          { v: was.version, current: info.version, why }));
        if (found) lines.push(fill(t.newer, { v: found.version }));
        else if (info.checkFailed) lines.push(t.unknown);
        else if (!was) lines.push(info.checked ? t.latest : t.never);
      }
      up.state.textContent = lines.join(t.join);
      const said = job?.state === "downloading" ? fill(t.update, { v: job.version }) : up.state.textContent;
      if (up.heard.textContent !== said) up.heard.textContent = said;
      // The bar while the file comes in.
      const share = job?.total ? Math.round((job.done / job.total) * 100) : 0;
      up.meter.hidden = job?.state !== "downloading";
      up.meter.style.setProperty("--done", `${share}%`);
      up.meter.setAttribute("aria-valuenow", String(share));
      // How this copy is updated where a press does not do it, or not all of it.
      const offer = Boolean(found) && !busy && !opened;
      up.detail.textContent = offer && HOW[info.how] ? t[HOW[info.how]] : "";
      up.detail.hidden = !up.detail.textContent;
      up.command.textContent = offer ? info.command : "";
      up.command.hidden = !up.command.textContent;
      up.keys.hidden = info.how !== "macos" || !(offer || opened);
      // The release page: its notes, or the installer by hand when the update did not go through.
      const failedJob = job?.state === "failed";
      const page = found?.url || (info.updated && !info.updated.ok ? info.updated.url : "");
      up.notes.href = page;
      up.notes.hidden = !page || busy;
      up.notesName.textContent = failedJob || (info.updated && !info.updated.ok) ? t.release : t.notes;
      if (failedJob) {
        up.error.textContent = fill(t.errors[job.error] || t.errors.generic, { need: Math.ceil(job.need / 1048576) });
        up.error.hidden = false;
      }
      const byHand = offer && (info.how === "zip" || (failedJob && BY_HAND.has(job.error)));
      up.byHand.hidden = !byHand;
      up.byHand.href = page;
      if (byHand) up.notes.hidden = failedJob;
      up.go.hidden = !(offer && info.how in OWN) || byHand;
      if (!up.go.hidden) kit.busy(up.go, starting, paI18n.t(failedJob ? "app.updateAgain" : OWN[info.how], { v: found.version }));
      kit.busy(up.check, checking, checking ? t.checking : t.check);
      up.check.hidden = busy || offer || opened;
    }

    function follow() {
      clearTimeout(timer);
      if (info?.job && BUSY.has(info.job.state) && node.isConnected) timer = setTimeout(load, POLL_MS);
    }

    async function load() {
      try {
        info = await ctx.api("runtime");
      } catch (error) {
        // Installing: the app has closed for the installer, and its window goes with it.
        if (info?.job?.state !== "installing") kit.failed(up.error, error, t);
        return;
      }
      render();
      follow();
    }

    async function checkNow() {
      checking = true;
      up.error.hidden = true;
      if (info) render();
      try {
        info = await ctx.api("runtime/check", {});
      } catch (error) {
        kit.failed(up.error, error, t);
      } finally {
        checking = false;
        if (info) render();
      }
    }

    // A press is the person's decision: the app takes the version its own check found, nothing from here.
    async function update() {
      starting = true;
      up.error.hidden = true;
      render();
      try {
        info = await ctx.api("runtime/update", {});
      } catch (error) {
        kit.failed(up.error, error, t);
      } finally {
        starting = false;
        render();
        follow();
      }
    }

    function show() {
      up.version.textContent = `Mibo ${kit.state.version}`;
      notice.href = NOTICE.replace("{v}", kit.state.version);
      up.error.hidden = true;
      load();
    }

    return { node, show };
  });
})();
