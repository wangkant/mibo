"use strict";
// Scheduled tasks in the chat (panels/schedule.py). Over a message a task's run brought: a small clock mark with the
// task's name, and when it came late, when it was due. Under a reply that made or changed tasks: one row each with
// its rhythm and next time and a button that takes it back, or, for a task kept off as an offer (a change in the chat
// that made it act or run often, or one an earlier version offered), the card it waits on (POST /api/schedule/offer).
// A new task that waits for the person is asked in the chat itself (safety/cardwait.py). Under a run's result: what the run
// did not do because nobody was watching, each with a button that asks for it now in the chat, where the usual
// questions apply.
window.paScheduleChat = (() => {
  const { I, el, button, svg, fill, pressHeaders, file, toBox, outRow } = window.paKit;
  const CLOCK = '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>';
  // A press from the app's own page: an offer's answer is taken from it alone.
  async function post(path, body) {
    const response = await fetch(`/api/${path}`, {
      method: "POST",
      credentials: "same-origin",
      headers: pressHeaders(),
      body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error("failed");
    return response.json();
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
  // A time in the person's zone, `offset` minutes from UTC, which may not be the computer's.
  function when(seconds, offset) {
    const at = new Date((seconds + offset * 60) * 1000);
    const pad = (n) => String(n).padStart(2, "0");
    const time = `${pad(at.getUTCHours())}:${pad(at.getUTCMinutes())}`;
    return `${at.toLocaleDateString(paI18n.locale,
      { day: "numeric", month: "short", timeZone: "UTC" })} ${time}`;
  }

  // Over a run's message: the clock, the task's name and kind, and when it came late.
  function mark(task, t) {
    const node = el("div", "task-mark");
    if (task.failed || task.notice) node.classList.add("task-mark-off");
    node.append(svg(CLOCK, "i task-mark-icon"), el("span", "task-mark-title", task.title),
      el("span", "task-mark-kind", task.failed ? t.failed : task.notice ? t.notice : t.kinds[task.kind] || ""));
    if (task.late) {
      const late = el("p", "task-mark-late", fill(t.late, { due: when(task.due, task.offset) })
        + (task.missed ? fill(task.missedMore ? t.missedMore : t.missed, { n: task.missed }) : ""));
      const wrap = el("div", "task-mark-wrap");
      wrap.append(node, late);
      return wrap;
    }
    return node;
  }

  // A task made or changed by the reply: its row, and its undo.
  function noteLine(note, t) {
    const row = el("div", "task-note");
    const undo = button("pa-btn pa-btn-secondary pa-btn-sm out-act", t.undo, async () => {
      toBox(undo);
      undo.disabled = true;
      const gone = await post("schedule/undo", { id: note.id }).then(() => t.undone, () => t.undoGone);
      undo.remove();
      row.classList.add("wraps");
      row.querySelector(".out-about").textContent = gone;
    });
    return outRow(row, { tone: "time", tile: I.alarm, name: fill(t.states[note.state] || "{title}", note),
      about: [note.rhythm, note.next && fill(t.next, note)].filter(Boolean).join(" · ") }, undo);
  }

  // A task kept off as an offer, a standing permission and so worth a press: what it makes, its facts, and its two
  // buttons; once answered the line of what became of it.
  function offerCard(note, t) {
    const node = el("div", "task-offer");
    const told = el("span", "", t.kinds[note.kind] || "");
    const row = outRow(el("div", "wraps"), { tone: "time", tile: I.alarm, name: fill(t.offerTitle, note), about: told });
    const facts = el("dl", "task-offer-facts");
    const fact = (name, value) => facts.append(el("dt", "", name), el("dd", "", value));
    // What each run does, as it will be done: a task may come from the character's idea, so the press is on its words.
    if (note.request) fact(note.kind === "remind" ? t.offerLine : t.offerRequest, note.request);
    fact(t.offerRhythm, [note.rhythm, note.next && fill(t.next, note)].filter(Boolean).join(" · "));
    if (note.perDay) fact(t.offerRuns, fill(t.offerRunsText, { n: note.perDay }));
    const scope = note.scope || {};
    if (scope.act) {
      // An act each time, as their message gave it: site, act, recipient, then the words or what to write about.
      fact(t.offerScope, [scope.site, scope.act, scope.to, scope.text || scope.about].filter(Boolean).join(" · "));
      fact(t.offerActs, t.scopeRule);
    } else {
      fact(t.offerActs, (note.acts || []).includes("browser") ? t.browser : t.readOnly);
    }
    const buttons = el("div", "ask-buttons");
    const answered = (text) => {
      node.classList.add("answered");
      buttons.remove();
      told.textContent = text;
    };
    const answer = async (yes) => {
      toBox(node);
      for (const b of buttons.querySelectorAll("button")) b.disabled = true;
      try {
        const value = await post("schedule/offer", { id: note.id, yes });
        answered(value.active ? t.made : t.notMade);
      } catch {
        answered(t.gone);
      }
    };
    for (const [cls, text, yes] of [["pa-btn-primary", t.yes, true], ["pa-btn-ghost", t.no, false]]) {
      buttons.append(button(`pa-btn ${cls} pa-btn-sm`, text, () => answer(yes)));
    }
    node.append(row, facts, buttons);
    // Answered before (another window, a reload): said as it stands.
    tasks().then((list) => {
      if (node.classList.contains("answered")) return;
      const now = list.find((one) => one.id === note.id);
      if (!now) answered(t.notMade);
      else if (!now.offer) answered(t.made);
    });
    return node;
  }

  // What the run did not do, each with a button that asks for it now in the chat.
  function proposals(list, t, ask) {
    const node = el("div", "task-proposals");
    node.append(el("p", "task-proposals-head", t.proposals));
    for (const what of list) {
      const row = el("div", "task-proposal");
      const b = button("pa-btn pa-btn-secondary pa-btn-sm", t.doIt, () => {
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
      node.prepend(mark(item.task, t));
    }
    if (item.schedule?.length) {
      const list = el("div", "out");
      list.append(...item.schedule.map((note) => (note.state === "offer" ? offerCard(note, t) : noteLine(note, t))));
      node.append(list);
    }
    if (item.proposals?.length) node.append(proposals(item.proposals, t, ask));
  }

  return { decorate };
})();
