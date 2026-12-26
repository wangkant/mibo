"use strict";
// The scheduled tasks in the sidebar (panels/schedule.py listed), under the agents and only while there are any: a row
// each with when it comes next, or what it is at, at its end. A press opens the chat at the newest message about it, its
// last result once it has one; its menu is the one it has in the chat (schedulechat.js). app.js mounts it with the list it
// keeps and draws it with the rest of the sidebar.
window.paSideTasks = ({ tasks, agents, openAt, writeIn, reload, rerender, railMark }) => {
  const $ = (id) => document.getElementById(id);
  const { I, el, button, iconButton } = window.paKit;
  const say = (key, values) => paI18n.t(`app.${key}`, values);
  // How many stand there before the rest are asked for, and how long what a menu's press did stays in its row
  // [own choices].
  const FIRST = 4;
  const TOLD_MS = 8000;
  const DAY_MS = 86400000;

  const box = el("section", "side-group side-tasks");
  const label = el("h2", "side-group-label");
  label.id = "side-group-tasks";
  const list = el("ul");
  list.setAttribute("aria-labelledby", label.id);
  const all = button("side-more", "", () => {
    wide = !wide;
    rerender();
  });
  const rail = railMark(I.alarm);
  box.append(label, rail.node, list, all);
  let wide = false;
  const rows = new Map();
  // What a press in a row's menu did, at its end: a deleted one stands there until then in its place, with its undo.
  let told = null;

  // The next time in the person's zone, which may not be the computer's: "08:00" today, "tomorrow 08:00", "Fri 08:00" within
  // the week, else the day.
  function when({ next, offset }) {
    const wall = (seconds) => new Date((seconds + offset * 60) * 1000);
    const at = wall(next);
    const days = Math.floor(at / DAY_MS) - Math.floor(wall(Date.now() / 1000) / DAY_MS);
    const clock = at.toISOString().slice(11, 16);
    if (days <= 0) return clock;
    const day = days === 1 ? new Intl.RelativeTimeFormat(paI18n.locale, { numeric: "auto" }).format(1, "day")
      : at.toLocaleDateString(paI18n.locale, { timeZone: "UTC", ...(days < 7 ? { weekday: "short" } : { month: "short", day: "numeric" }) });
    return days < 7 ? `${day} ${clock}` : day;
  }
  // An undo that holds the keys stays until they go elsewhere.
  function ending() {
    told.timer = setTimeout(() => {
      if (told.undo && told.undo === document.activeElement) return ending();
      told = null;
      rerender();
    }, TOLD_MS);
  }
  const STATES = { running: "agents.running", asking: "activity.status.asked", paused: "schedulechat.notice", failed: "schedulechat.failed" };

  function rowOf(id) {
    const row = el("li", "side-chat side-task");
    row.dataset.id = id;
    const find = () => tasks().find((task) => task.id === id);
    const more = iconButton("side-chat-more", I.more, "", (event) => {
      event.stopPropagation();
      menuOf(find());
    });
    more.setAttribute("aria-haspopup", "menu");
    more.setAttribute("aria-expanded", "false");
    function menuOf(task) {
      const index = tasks().indexOf(task);
      window.paScheduleChat.menu(id, more, {
        async told(text, undo) {
          clearTimeout(told?.timer);
          told = { task, index, text, undo };
          ending();
          await reload();
          rerender();
        },
        write: (text) => writeIn(task.chat, text),
      });
    }
    const opener = button("side-chat-open", "", () => {
      const task = find();
      // Nothing about it is left in the chat: its menu is what there is.
      if (task.seq) openAt(task.chat, task.seq);
      else menuOf(task);
    });
    const state = el("span", "side-when");
    state.setAttribute("role", "status");
    opener.append(el("span", "side-chat-title"), state);
    row.append(opener, more);
    return row;
  }

  function paintRow(row, task) {
    const held = row.contains(document.activeElement);
    const mine = told?.task.id === task.id ? told : null;
    const gone = !tasks().includes(task);
    const line = mine?.text || (task.state ? paI18n.t(STATES[task.state]) : when(task));
    row.classList.toggle("told", Boolean(mine));
    row.classList.toggle("gone", gone);
    row.dataset.state = task.state;
    row.querySelector(".side-chat-title").textContent = task.title;
    const state = row.querySelector(".side-when");
    if (state.textContent !== line) state.textContent = line;
    const opener = row.querySelector(".side-chat-open");
    opener.disabled = gone;
    const agent = agents().find((one) => one.id === task.agent);
    opener.title = [task.title, agent?.name, task.last].filter(Boolean).join("\n");
    const more = row.querySelector(".side-chat-more");
    more.setAttribute("aria-label", say("more", { title: task.title }));
    more.hidden = gone;
    if (!mine?.undo) row.querySelector(".pa-btn")?.remove();
    else if (gone && mine.undo.parentElement !== row) row.append(mine.undo);
    // What had the keys went out of sight.
    const now = document.activeElement;
    if (held && !(row.contains(now) && now.checkVisibility())) (mine?.undo || opener).focus();
  }

  function draw() {
    const kept = tasks();
    const shown = told && !kept.some((task) => task.id === told.task.id)
      ? [...kept.slice(0, told.index), told.task, ...kept.slice(told.index)] : kept;
    if (!shown.length) return box.remove();
    const groups = $("side-chats").querySelector(".side-agents");
    if (groups.nextElementSibling !== box) groups.after(box);
    label.textContent = say("tasks");
    const run = ["asking", "running"].find((state) => shown.some((task) => task.state === state)) || "";
    rail.draw(label.textContent, { run, line: run && paI18n.t(STATES[run]) });
    const drawn = wide ? shown : shown.slice(0, FIRST);
    drawn.forEach((task, index) => {
      const row = rows.get(task.id) || rowOf(task.id);
      rows.set(task.id, row);
      paintRow(row, task);
      if (list.children[index] !== row) list.insertBefore(row, list.children[index] || null);
    });
    for (const [id, row] of rows)
      if (!drawn.some((task) => task.id === id)) {
        row.remove();
        rows.delete(id);
      }
    all.hidden = shown.length <= FIRST;
    all.textContent = wide ? say("fewer") : say("all", { n: shown.length });
    all.setAttribute("aria-expanded", String(wide));
  }

  return { draw };
};
