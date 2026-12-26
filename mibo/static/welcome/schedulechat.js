"use strict";
// Scheduled tasks in the chat (panels/schedule.py). Over a message a task's run brought: a small clock mark with the
// task's name, and when it came late, when it was due. Under a reply that made or changed tasks: one row each with
// its rhythm and a button that takes it back; under one that listed them, its next time, its last result and its use this
// month; or, for a task kept off as an offer (a change in the chat that made it act or run often, or one an earlier version
// offered), the question it waits on (POST /api/schedule/offer), in the words a new one is asked in. A task that acts may be
// run once first with the person there: its result then carries the question that lists what it did and turns the task on for
// that and nothing else.
// A new task that waits for the person is asked in the chat itself (safety/cardwait.py). Under a run's result: what the run
// did not do because nobody was watching, each with a button that asks for it now in the chat, where the usual
// questions apply. A task's message, and its row where a reply listed the tasks, carry the task's menu, so one is paused,
// told again or deleted there, with no form and no model.
window.paScheduleChat = (() => {
  const { I, el, button, iconButton, svg, fill, pressHeaders, file, toBox, outRow, placeBelow, rove } = window.paKit;
  const CLOCK = '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>';
  const PAUSE = '<path d="M9 5v14M15 5v14"/>';
  const PLAY = '<path d="M8 5v14l11-7z"/>';
  const PHONE = '<rect x="7" y="2.5" width="10" height="19" rx="2"/><path d="M11 18.5h2"/>';
  const BIN = '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>';
  // A press from the app's own page: an offer's answer is taken from it alone.
  async function post(path, body) {
    const response = await fetch(`/api/${path}`, {
      method: "POST",
      credentials: "same-origin",
      headers: pressHeaders(),
      body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error || "failed");
    const value = await response.json();
    // The sidebar lists the tasks too (sidetasks.js), once what the press did is said.
    setTimeout(() => window.paChats?.());
    return value;
  }
  // The tasks as kept now, read once for every card drawn together, so an answered card shows as answered.
  let kept = null;
  function tasks() {
    if (!kept) {
      kept = file("/api/schedule", "json").then((v) => v.tasks || []).catch(() => []);
      setTimeout(() => (kept = null), 3000);
    }
    return kept;
  }
  // When a run was due, in the person's zone, which may not be the computer's (`offset` minutes from UTC); its day too
  // where it came on another one (`came`).
  function when({ due, offset }, came) {
    const [at, then] = [due * 1000, came].map((ms) => new Date(ms + offset * 60000));
    const time = at.toISOString().slice(11, 16);
    return at.toISOString().slice(0, 10) === then.toISOString().slice(0, 10) ? time
      : `${at.toLocaleDateString(paI18n.locale, { day: "numeric", month: "short", timeZone: "UTC" })} ${time}`;
  }

  // ---- A task's menu: read as the task is now, so on an old message too it holds what can be done today
  let menu = null;
  function closeMenu(back = false) {
    if (!menu) return;
    const { node, from } = menu;
    menu = null;
    node.remove();
    from.setAttribute("aria-expanded", "false");
    if (back) from.focus();
  }
  // What a press did, beside the task's name.
  const outcome = (action, task, t) => ({
    later: () => fill(t.next, { next: task.retry }),
    run: () => t.menu.started,
    once: () => t.menu.started,
    pause: () => t.notice,
    resume: () => `${t.menu.resumed} · ${fill(t.next, { next: task.nextText })}`,
    delete: () => t.menu.deleted,
    phone: () => (task.phone ? t.menu.phoneAdded : t.menu.phoneDropped),
  })[action]();
  // Into the message box, before what is already written there: the change itself is said in their own words.
  function writeIn(chat, text) {
    const input = chat.querySelector(".chat-input");
    input.value = text + input.value;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.focus();
  }
  // `told(words, undo)`: where the outcome is said, with the undo of a deletion. `write(text)`: begins a message with `text`.
  async function openMenu(id, from, { told, write = (text) => writeIn(from.closest(".chat"), text) }) {
    const again = menu?.from === from;
    closeMenu(again);
    if (again) return;
    const t = paI18n.words("schedulechat");
    const [all, phone] = await Promise.all([file("/api/schedule", "json").then((v) => v.tasks, () => null),
      file("/api/phone", "json").then((v) => v.service, () => "")]);
    const task = all?.find((one) => one.id === id);
    if (!task) return told(all ? t.menu.missing : t.menu.failed);
    // A second press before the first was answered.
    closeMenu();
    const act = (action, more = {}) => async () => {
      closeMenu(true);
      try {
        const { tasks: now } = await post("schedule", { action, id, ...more });
        const undo = action === "delete" && button("pa-btn pa-btn-sm", t.undo, async () => {
          told(await post("schedule/undo", { id, deleted: true }).then(() => t.undone, () => t.undoGone));
        });
        told(outcome(action, now.find((one) => one.id === id), t), undo);
      } catch (refused) {
        told({ schedule_gone: t.menu.missing, schedule_too_many: t.menu.full }[refused.message] || t.menu.failed);
      }
    };
    const change = () => {
      closeMenu();
      write(fill(t.menu.changeText, task));
    };
    const node = el("div", "side-menu");
    node.id = "task-menu";
    node.setAttribute("role", "menu");
    const entries = [
      // One that waits for their press can be run again too: its result brings the card again.
      ...(task.offer && !task.once ? [] : task.kind === "remind"
        ? [["later10", I.alarm, act("later", { minutes: 10 })], ["later60", I.alarm, act("later", { minutes: 60 })]]
        // One that acts, run by a press, is run with them there: what it was not allowed is asked, and may be from then on.
        : task.running ? [] : [["run", PLAY, act(task.once ? "once" : "run")]]),
      ...(task.offer ? [] : [["change", I.pencil, change]]),
      ...(task.active ? [["pause", PAUSE, act("pause")]] : []),
      ...(!task.active && !task.offer && task.next ? [["resume", PLAY, act("resume")]] : []),
      ...(phone && !task.offer ? [["phone", PHONE, act("phone", { on: !task.phone })]] : []),
      ["delete", BIN, act("delete")],
    ];
    for (const [key, icon, run] of entries) {
      const item = button(`side-menu-item${key === "delete" ? " side-menu-danger" : ""}`, "", run);
      item.setAttribute("role", "menuitem");
      item.dataset.key = key;
      item.append(svg(icon, ""), el("span", "", key === "run" ? t.doIt : t.menu[key === "phone" && task.phone ? "phoneOff" : key]));
      node.append(item);
    }
    document.body.append(node);
    menu = { node, from };
    from.setAttribute("aria-expanded", "true");
    rove(node, () => [...node.children]);
    node.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      closeMenu(true);
    });
    placeBelow(node, from);
    node.firstChild.focus();
  }
  document.addEventListener("click", (event) => {
    if (menu && !event.target.closest("#task-menu")) closeMenu();
  });
  // The thread moves under it as a reply comes in: it stays at its button.
  document.addEventListener("scroll", () => {
    if (!menu) return;
    const { top, bottom } = menu.from.getBoundingClientRect();
    if (bottom < 0 || top > innerHeight) closeMenu();
    else placeBelow(menu.node, menu.from);
  }, true);
  window.addEventListener("resize", () => closeMenu());
  function menuButton(task, told) {
    const more = iconButton("icon-btn task-more", I.more, paI18n.t("app.more", { title: task.title }), (event) => {
      event.stopPropagation();
      openMenu(task.id, more, { told });
    });
    more.setAttribute("aria-haspopup", "menu");
    more.setAttribute("aria-expanded", "false");
    return more;
  }

  // Over a run's message, which came at `came`: the clock, the task's name, how it stands, when it was due if it came late,
  // and its menu.
  function mark(task, came, t) {
    const node = el("div", "task-mark");
    if (task.failed || task.notice) node.classList.add("task-mark-off");
    const state = el("span", "task-mark-state", [task.failed ? t.failed : task.notice ? t.notice : "",
      task.late ? fill(t.late, { due: when(task, came) }) : ""].filter(Boolean).join(" · "));
    node.append(svg(CLOCK, "i task-mark-icon"), el("span", "task-mark-title", task.title), state);
    if (task.id) {
      state.setAttribute("role", "status");
      node.append(menuButton(task, (words, undo) => {
        state.classList.add("told");
        state.replaceChildren(words, ...(undo ? [undo] : []));
      }));
    }
    return node;
  }

  // A rhythm that names its own next time (a one-time task) says it once.
  const timesOf = (note, t) => [note.rhythm, note.next && !note.rhythm.includes(note.next) && fill(t.next, note),
    note.phone && t.phone].filter(Boolean).join(" · ");
  // A task as the reply listed it: its row, with its last result and its use of the model, and its menu.
  function listedLine(note, t) {
    const about = el("span", "", [timesOf(note, t), !note.active && t.notice, note.last, note.used].filter(Boolean).join(" · "));
    about.setAttribute("role", "status");
    return outRow(el("div", "task-note wraps"), { tile: I.alarm, name: note.title, about },
      menuButton(note, (words, undo) => about.replaceChildren(words, ...(undo ? [undo] : []))));
  }

  // A task made or changed by the reply: its row, and its undo.
  function noteLine(note, t) {
    const row = el("div", "task-note wraps");
    const undo = button("pa-btn pa-btn-sm out-act", t.undo, async () => {
      toBox(undo);
      undo.disabled = true;
      const gone = await post("schedule/undo", { id: note.id, reply: note.reply }).then(() => t.undone, () => t.undoGone);
      undo.remove();
      if (once) once.remove();
      row.querySelector(".out-about").textContent = gone;
    });
    // One whose runs only prepare their act: run once with them there, later runs do it.
    const once = note.once && button("pa-btn pa-btn-sm out-act", t.once, async () => {
      toBox(once);
      once.disabled = true;
      const said = await post("schedule", { action: "once", id: note.id }).then(() => t.menu.started, () => t.gone);
      once.remove();
      row.querySelector(".out-about").textContent = said;
    });
    if (once) once.title = t.onceHint;
    const about = [note.state !== "made" && t.states[note.state], note.state !== "paused" && note.rhythm, note.phone && t.phone].filter(Boolean).join(" · ");
    return outRow(row, { tile: I.alarm, name: note.title, about }, ...(once ? [once] : []), undo);
  }

  // The acts of a run they watched, one a line; one asked every time says so.
  function actList(acts, t) {
    const list = el("ul", "task-acts");
    list.append(...acts.map((act) => el("li", "", act.asks ? fill(t.eachTime, { act: act.text }) : act.text)));
    return list;
  }

  // A task kept off as an offer, a standing permission and so worth a press: the question a new one is asked with, when it
  // runs and what for, what its runs do unasked, and its buttons; once answered the line of what became of it. After a run
  // they watched (`note.tried`): what that run did, to turn the task on for.
  function offerCard(note, t) {
    const node = el("div", "task-offer");
    const told = el("span", "", [note.rhythm, note.tried ? "" : note.request, note.phone && t.phone].filter(Boolean).join(" · "));
    const row = outRow(el("div", "wraps"), { tile: I.alarm,
      name: note.tried && note.active ? note.title : fill(note.tried ? t.turnOnTitle : t.ask, note), about: told });
    const more = el("div", "task-offer-more");
    const scope = note.scope || {};
    const acts = (note.tried && note.did) || scope.watched;
    if (acts?.length) more.append(el("p", "", fill(t.askScope, { scope: "" }).trim()), actList(acts, t), el("p", "", t.triedRule));
    else if (acts) more.append(el("p", "", t.didNothing));
    // An act each time, as their message gave it: site, act, recipient, then the words or what to write about.
    else if (scope.act) more.append(el("p", "", fill(t.askScope, {
      scope: [scope.site, scope.act, scope.to, scope.text || scope.about].filter(Boolean).join(" · ") })));
    else if (note.kind !== "remind") more.append(el("p", "", (note.acts || []).includes("browser") ? t.browser : t.askReads));
    const use = note.likely && window.paActivity.asked({ detail: { lines: [note.likely] } });
    if (use) more.append(use);
    const buttons = el("div", "ask-buttons");
    const answered = (text) => {
      node.classList.add("answered");
      buttons.remove();
      row.querySelector(".out-name").textContent = note.title;
      told.textContent = text;
    };
    const on = !note.tried ? t.made : note.active ? t.states.changed : t.turnedOn;
    // A press stands for this card's own words (`seal`).
    const { id, seal } = note;
    const answer = (send) => async () => {
      toBox(node);
      for (const b of buttons.querySelectorAll("button")) b.disabled = true;
      answered(await send().catch((refused) => refused.message === "schedule_too_many" ? t.menu.full : t.gone));
    };
    const settle = (yes) => answer(() => post("schedule/offer", { id, yes, seal }).then(() => yes ? on : t.notMade));
    const once = answer(() => post("schedule", { action: "once", id, seal }).then(() => t.menu.started));
    for (const [cls, text, press, hint = ""] of note.tried
      ? [["", t.menu.change, () => writeIn(node.closest(".chat"), fill(t.menu.changeText, note))], ["pa-btn-primary", note.active ? t.allowRuns : t.turnOn, settle(true)]]
      : [["", paI18n.t("ask.decline"), settle(false)], ...(note.once ? [["", t.once, once, t.onceHint]] : []),
        ["pa-btn-primary", paI18n.t("ask.acts.standing"), settle(true)]]) {
      const b = button(`pa-btn ${cls}`.trim(), text, press);
      b.title = hint;
      buttons.append(b);
    }
    node.append(row, more, buttons);
    // Answered before (another window, a reload), or another task since: said as it stands.
    tasks().then((list) => {
      if (node.classList.contains("answered")) return;
      const now = list.find((one) => one.id === id);
      if (!now) answered(t.notMade);
      else if (now.trying) answered(t.menu.started);
      else if (note.tried ? !now.tried : !now.offer) answered(on);
      else if (seal && now.seal !== seal) answered(t.gone);
    });
    return node;
  }

  // What the run did not do, each with a button that asks for it now in the chat.
  function proposals(list, t, ask) {
    const node = el("div", "task-proposals");
    node.append(el("p", "task-proposals-head", t.proposals));
    for (const what of list) {
      const row = el("div", "task-proposal");
      const b = button("pa-btn pa-btn-sm", t.doIt, () => {
        ask(fill(t.askText, { what }));
        b.replaceWith(el("span", "task-note-done", t.asked));
      });
      row.append(el("p", "task-proposal-text", what), b);
      node.append(row);
    }
    return node;
  }

  function decorate(node, item, ask) {
    const t = paI18n.words("schedulechat");
    if (item.task) {
      node.classList.add("from-task");
      node.prepend(mark(item.task, new Date(item.at).getTime(), t));
    }
    if (item.schedule?.length) {
      const list = el("div", "out");
      const drawn = { offer: offerCard, listed: listedLine };
      list.append(...item.schedule.map((note) => (drawn[note.state] || noteLine)(note, t)));
      node.append(list);
    }
    if (item.proposals?.length) node.append(proposals(item.proposals, t, ask));
  }

  return { decorate, menu: openMenu, writeIn };
})();
