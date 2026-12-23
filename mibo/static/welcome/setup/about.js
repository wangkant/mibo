"use strict";
// Settings › About: the version, updates and the licences. Whether a new release is out and how this copy is
// updated (GET /api/runtime, POST /api/runtime/check), the update itself on a press (POST /api/runtime/update,
// mibo/updates.py), what became of the one the last run began, and the third-party notices (mibo/notices.py).
(() => {
  // The licence notice of the version running, at its release's tag; an installed copy carries it as NOTICE.txt.
  const NOTICE = "https://github.com/wangkant/mibo/blob/v{v}/NOTICE";
  // While an update downloads, is checked or installs, the page asks how it goes this often.
  const POLL_MS = 500;
  const BUSY = new Set(["downloading", "verifying", "installing"]);
  // The ways of running that update from here, and the words of the others.
  const OWN = new Set(["installer", "macos"]);
  const HOW = { installer: "installerText", macos: "macText", zip: "zipText", pip: "pipText", checkout: "checkoutText" };

  window.paSetup.part("about", (kit) => {
    const { el, fill, ctx } = kit;
    const t = kit.words("setup_about");
    const l = kit.words("licences");
    const node = kit.section("about");
    const up = buildVersion();
    const more = kit.card();
    more.classList.add("setup-options");
    const licences = kit.optionRow(t.licences, t.licenceText);
    const notice = kit.link(t.licenceLink, "", true);
    licences.words.append(notice);
    more.append(kit.item("licences", licences.row), buildNotices());
    node.append(up.stage, more);
    let info = null;
    let checking = false;
    let starting = false;
    let timer = null;

    // The version with its state, the one thing to do about it at the right, and under them what a press does.
    function buildVersion() {
      const box = kit.item("updates", kit.stage("setup-stage-figure"));
      const top = el("div", "setup-now");
      const words = el("div", "setup-now-words");
      const version = kit.item("version", el("p", "setup-now-name"));
      // Drawn: the figures as they grow. Heard: the state alone, once each time it changes.
      const state = el("p", "setup-option-text");
      state.setAttribute("aria-hidden", "true");
      const heard = el("p", "setup-heard");
      heard.setAttribute("role", "status");
      words.append(version, state, heard);
      const go = kit.button("setup-button-primary", "", update);
      const check = kit.button("setup-button-secondary", t.check, checkNow);
      top.append(words, check, go);
      const meter = el("div", "setup-meter");
      meter.setAttribute("role", "progressbar");
      meter.setAttribute("aria-valuemin", "0");
      meter.setAttribute("aria-valuemax", "100");
      meter.setAttribute("aria-label", t.updateTitle);
      const detail = el("p", "setup-option-text");
      const command = el("code", "setup-command");
      const keys = el("p", "setup-option-text", t.macKeys);
      const error = kit.errorLine();
      const links = el("div", "setup-links");
      const notes = kit.link(t.notes, "", true);
      links.append(notes);
      // Until the state is read there is the version alone.
      for (const one of [go, meter, detail, command, keys, links]) one.hidden = true;
      box.append(ctx.body("setup-figure"), top, meter, detail, command, keys, error, links);
      return { stage: box, top, version, state, heard, meter, detail, command, keys, notes, links, go, check, error };
    }

    // The licences of the software this copy carries, read the first time the fold opens. The text comes through
    // the API with the page's token, which a link cannot send (GET /api/runtime/notices).
    function buildNotices() {
      const fold = kit.fold(l.thirdParty);
      const text = el("pre", "setup-shell-pre");
      text.hidden = true;
      const error = kit.errorLine();
      fold.body.append(text, error);
      fold.node.addEventListener("toggle", async () => {
        if (!fold.node.open || !text.hidden) return;
        error.hidden = true;
        try {
          text.textContent = await ctx.attachedText("/api/runtime/notices");
          text.hidden = false;
        } catch {
          error.textContent = l.thirdPartyFailed;
          error.hidden = false;
        }
      });
      return fold.node;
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
        lines.push(fill(t[job.state], { v: job.version, done: megabytes(job.done), total: megabytes(job.total) }));
      else {
        const was = info.updated;
        if (was) lines.push(fill(was.ok ? t.updated : t.updateFailed, { v: was.version, current: info.version }));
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
      // What a press does, or how this copy is updated instead.
      const offer = Boolean(found) && !busy && !opened;
      up.detail.textContent = offer && HOW[info.how] ? t[HOW[info.how]] : offer ? t.otherText : "";
      up.detail.hidden = !up.detail.textContent;
      up.command.textContent = offer ? info.command : "";
      up.command.hidden = !up.command.textContent;
      up.keys.hidden = info.how !== "macos";
      // The release page: its notes, or the installer by hand when the update did not go through.
      const failedJob = job?.state === "failed";
      const page = found?.url || (info.updated && !info.updated.ok ? info.updated.url : "");
      up.notes.href = page;
      up.notes.hidden = !page || busy;
      up.notes.firstChild.textContent = failedJob || (info.updated && !info.updated.ok) ? t.release : t.notes;
      if (failedJob) {
        up.error.textContent = fill(t.errors[job.error] || t.errors.generic, { need: Math.ceil(job.need / 1048576) });
        up.error.hidden = false;
      }
      up.go.hidden = !(offer && OWN.has(info.how));
      if (found) kit.busy(up.go, starting, fill(info.how === "macos" ? t.download : t.update, { v: found.version }));
      kit.busy(up.check, checking, checking ? t.checking : t.check);
      up.check.hidden = busy;
      // Beside a newer version to be had, looking for one is a link under it.
      const aside = !up.go.hidden;
      const held = document.activeElement === up.check;
      up.check.classList.toggle("setup-button-link", aside);
      up.check.classList.toggle("setup-button-secondary", !aside);
      if (aside && up.check.parentNode !== up.links) up.links.append(up.check);
      else if (!aside && up.check.parentNode !== up.top) up.go.before(up.check);
      if (held) up.check.focus();
      up.links.hidden = up.notes.hidden && !aside;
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
