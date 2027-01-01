"use strict";
// Commands that went on in the background past their time (shell/jobs.py), as Claude Code lists its background tasks and
// dsh its job roster: one quiet line over the box while any runs, which opens them in the panel beside the chat
// (replypanel.js), each with how it stands, what it prints as it prints it, and Stop.
window.paJobs = (() => {
  const { I, el, svg, button, fill, scrolls } = window.paKit;
  // [own choice] How often the line and an open list ask how the jobs stand.
  const LOOK_MS = 3000;
  const OPEN_MS = 1000;

  const words = () => paI18n.words("jobs");
  function word(className, icon, label, run) {
    const node = button(`act-word ${className}`, "", run);
    node.append(...[icon && svg(icon), el("span", "", label)].filter(Boolean));
    return node;
  }
  const firstLine = (command) => String(command || "").trim().split("\n")[0];
  const clock = (seconds) => window.paActivity.clock(seconds, paI18n.words("activity"));
  function stateOf(job) {
    const w = words();
    if (job.state === "running") return `${w.running} · ${clock(job.seconds)}`;
    if (job.state === "stopped") return w.stopped;
    if (job.state === "limit") return w.limit;
    return fill(w.ended, { code: job.code });
  }

  // The line over the box: how many run, and the way to them. Hidden while none does. One look every LOOK_MS serves the
  // lines of every chat on the page.
  const lines = new Set();
  function line(api) {
    const node = el("div", "jobs-line");
    node.hidden = true;
    const open = word("jobs-open", null, "", () => list(open, api));
    open.setAttribute("aria-expanded", "false");
    node.append(open);
    lines.add({ node, open, placed: false });
    if (lines.size === 1) look(api);
    return node;
  }
  async function look(api) {
    while (lines.size) {
      // A line goes once its chat, which put it on the page, is gone.
      for (const one of lines) {
        if (one.node.isConnected) one.placed = true;
        else if (one.placed) lines.delete(one);
      }
      const shown = [...lines].filter((one) => one.node.isConnected);
      const rows = document.hidden || !shown.length ? null : (await api("shell/jobs").catch(() => null))?.jobs;
      if (rows) {
        const count = rows.filter((job) => job.state === "running").length;
        for (const { node, open } of shown) {
          open.lastChild.textContent = paI18n.t("jobs.line", { count });
          node.hidden = count === 0;
        }
      }
      await new Promise((next) => setTimeout(next, shown.length ? LOOK_MS : 100));
    }
  }

  // The jobs in the panel beside the chat, newest first; `opened` shows that one's output at once.
  function list(opener, api, opened = "") {
    const panel = window.paPanel.near(opener);
    const w = words();
    const mine = panel?.open(opener, w.title);
    if (!mine) return;
    panel.name.textContent = w.title;
    const rows = el("ol", "jobs-list");
    const none = el("p", "jobs-none", w.none);
    none.hidden = true;
    panel.body.replaceChildren(none, rows);
    const drawn = new Map();
    (async () => {
      while (panel.showing(mine) && rows.isConnected) {
        const jobs = (await api("shell/jobs").catch(() => null))?.jobs;
        if (jobs && panel.showing(mine)) {
          none.hidden = jobs.length > 0;
          jobs.forEach((job, n) => {
            if (!drawn.has(job.id)) drawn.set(job.id, row(job, api, job.id === opened));
            const one = drawn.get(job.id);
            one.paint(job);
            if (rows.children[n] !== one.node) rows.insertBefore(one.node, rows.children[n] || null);
          });
        }
        await new Promise((next) => setTimeout(next, OPEN_MS));
      }
    })();
  }

  // One job: its command and how it stands, Stop while it runs; opened, what it printed, followed as it prints.
  function row(job, api, open) {
    const w = words();
    const node = el("li", "jobs-row");
    const box = el("details", "jobs-job");
    const head = el("summary", "jobs-head");
    const command = el("code", "jobs-cmd", firstLine(job.command));
    command.title = job.command;
    const state = el("span", "jobs-state");
    head.append(command, state);
    const out = scrolls(el("pre", "jobs-out"));
    box.append(head, el("pre", "jobs-full", job.command), out);
    const stop = word("jobs-stop", I.stop, w.stop, async () => {
      stop.disabled = true;
      stop.lastChild.textContent = w.stopping;
      await api("shell/job/stop", { job: job.id, by: "person" }).catch(() => null);
    });
    stop.setAttribute("aria-label", fill(w.stopOne, { command: firstLine(job.command) }));
    node.append(box, stop);
    let seen = 0,
      following = false;
    async function follow() {
      following = true;
      while (box.open && node.isConnected) {
        const told = await api(`shell/jobs?job=${encodeURIComponent(job.id)}&after=${seen}`).catch(() => null);
        if (told?.lines) {
          const missed = told.count - told.lines.length - seen;
          seen = told.count;
          const atEnd = out.scrollHeight - out.scrollTop - out.clientHeight < 8;
          if (told.lines.length) out.append((missed > 0 ? "…\n" : "") + told.lines.join("\n") + "\n");
          if (atEnd) out.scrollTop = out.scrollHeight;
          if (told.state !== "running") break;
        }
        await new Promise((next) => setTimeout(next, OPEN_MS));
      }
      following = false;
    }
    box.addEventListener("toggle", () => box.open && !following && follow());
    box.open = open;
    return {
      node,
      paint(now) {
        state.textContent = stateOf(now);
        stop.hidden = now.state !== "running";
      },
    };
  }

  return { line, list };
})();
