"use strict";
// The agents of theirs under the character's card (engine/agentchats.py): a row each that opens its own chat, kept like the
// other chats; a menu on each row (rename in place, edit its instructions, delete after one question, as a chat is
// deleted); and the row that makes one. Making one and editing its instructions go through one dialog: saving it is
// the person's own act on the app's own page, so nothing more is asked. Claude Code's custom subagents (/agents: a
// name and instructions of their own), ChatGPT's GPTs (Create in the sidebar, each with its own chats) and Grok's named
// Bots (each with a job, listed by name) are what this follows. app.js mounts it with the list it keeps and draws it
// with the rest of the sidebar. `at(id, asking)`: what a chat is at; `folded()`: whether the sidebar is its marks alone;
// `remove(row, …)`: a row's one question before it goes.
window.paSideAgents = ({ api, agents, at, folded, open, reload, rerender, remove }) => {
  const $ = (id) => document.getElementById(id);
  const say = (key) => paI18n.t(`agents.${key}`);
  const find = (id) => agents().find((agent) => agent.id === id);
  // The chat on screen, as app.js last drew the sidebar.
  let current = "";
  // The agents whose last assignment ended and whose chat was on screen since: at rest again.
  const seen = new Set();
  const ENDED = new Set(["finished", "failed", "stopped"]);
  const { I, el, button, svg, mark, badge, renaming, placeBelow, rove } = window.paKit;

  // ---- The section: first in the list under the character's card, before the chats by day.
  const box = el("section", "side-group side-agents");
  const label = el("h2", "side-group-label");
  label.id = "side-group-agents";
  // What an agent is for, until there is one.
  const about = el("p", "side-agents-about");
  const list = el("ul");
  list.setAttribute("aria-labelledby", label.id);
  const adding = el("li");
  const add = button("side-item", "", () => openForm());
  add.id = "side-agent-new";
  add.append(svg(I.plus), el("span"));
  adding.append(add);
  box.append(label, about, list);

  // Rows are kept by id, so one with its menu open is not rebuilt under the pointer.
  const rows = new Map();
  function draw() {
    const side = $("side-chats");
    if (side.firstChild !== box) side.prepend(box);
    label.textContent = say("title");
    about.textContent = say("about");
    about.hidden = agents().length > 0;
    add.querySelector("span").textContent = add.dataset.tip = say("new");
    const placed = new Set();
    agents().forEach((agent, index) => {
      const row = rows.get(agent.id) || agentRow(agent.id);
      rows.set(agent.id, row);
      placed.add(agent.id);
      paintRow(row, agent, Boolean(agent.chat) && current === agent.chat);
      if (list.children[index] !== row) list.insertBefore(row, list.children[index] || null);
    });
    for (const [id, row] of rows)
      if (!placed.has(id)) {
        row.remove();
        rows.delete(id);
      }
    list.append(adding);
  }

  function agentRow(id) {
    const row = el("li", "side-chat side-agent");
    row.dataset.id = id;
    const opener = button("side-chat-open", "", () => openAgent(id));
    const slot = el("span", "side-slot");
    slot.append(el("span", "agent-mark"), el("span", "run-badge"));
    const words = el("span", "side-words");
    const state = el("span", "side-state");
    state.setAttribute("aria-live", "polite");
    words.append(el("span", "side-chat-title"), state);
    opener.append(slot, words);
    const more = button("side-chat-more", "", (event) => {
      event.stopPropagation();
      if (menu.id === id) closeMenu();
      else openMenu(id, more);
    });
    more.setAttribute("aria-haspopup", "menu");
    more.setAttribute("aria-expanded", "false");
    more.append(svg(I.more));
    row.append(opener, more);
    return row;
  }

  // What the agent is at: its chat's own state, else what became of its last assignment, until that chat is on screen.
  function runOf(agent, on) {
    if (!ENDED.has(agent.runState)) seen.delete(agent.id);
    else if (on && !document.hidden) seen.add(agent.id);
    const now = at(agent.chat, agent.asking);
    if (now.run || !agent.runState || seen.has(agent.id)) return now;
    return { run: agent.runState, line: agent.runState === "stopped" ? paI18n.t("chat.stopped") : say(agent.runState) };
  }

  function paintRow(row, agent, on) {
    const opener = row.querySelector(".side-chat-open");
    const { run, line } = runOf(agent, on);
    mark(agent, opener.querySelector(".agent-mark"));
    badge(opener.querySelector(".run-badge"), run);
    row.querySelector(".side-chat-title").textContent = agent.name;
    const state = row.querySelector(".side-state");
    // A step changes too often to be read out.
    state.setAttribute("aria-live", run === "running" ? "off" : "polite");
    // The list polls even when nothing changed. Announce each transition only once.
    if (state.textContent !== line) state.textContent = line;
    if (run) row.dataset.run = run;
    else delete row.dataset.run;
    opener.title = folded() ? "" : line ? `${agent.name} · ${line}` : agent.name;
    opener.dataset.tip = agent.name;
    opener.dataset.tipNote = line;
    row.classList.toggle("active", on);
    if (on) opener.setAttribute("aria-current", "page");
    else opener.removeAttribute("aria-current");
    row.querySelector(".side-chat-more").setAttribute("aria-label", paI18n.t("app.more", { title: agent.name }));
  }

  // Its chat, made the first time it is opened.
  async function openAgent(id) {
    const agent = find(id);
    if (!agent) return;
    if (!agent.chat) {
      try {
        agent.chat = (await api("agents/chat", { id })).chat.id;
      } catch {
        // Deleted meanwhile: the list read again shows it gone.
        return reload();
      }
      reload();
    }
    open(agent.chat);
  }

  // ---- A row's menu: rename, edit its instructions, delete
  const menuBox = el("div", "side-menu browse-over");
  menuBox.id = "agent-menu";
  menuBox.setAttribute("role", "menu");
  menuBox.hidden = true;
  const items = [
    ["agent-stop", "stop", '<rect x="5" y="5" width="14" height="14" rx="2"/>', stopAssignment],
    ["agent-rename", "rename", I.pencil, () => rename()],
    ["agent-edit", "edit", '<path d="M4 6h16M4 12h16M4 18h10"/>', () => openForm(find(menu.id))],
    ["agent-delete", "delete", '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>', drop],
  ].map(([id, key, path, run]) => {
    const item = button(`side-menu-item${key === "delete" ? " side-menu-danger" : ""}`, "", (event) => {
      event.stopPropagation();
      run();
    });
    item.id = id;
    item.dataset.key = key;
    item.setAttribute("role", "menuitem");
    item.append(svg(path, ""), el("span"));
    menuBox.append(item);
    return item;
  });
  document.body.append(menuBox);

  const menu = { id: "", from: null, runId: "" };
  const visibleItems = () => items.filter((item) => !item.hidden);
  function openMenu(id, from) {
    closeMenu();
    menu.id = id;
    menu.runId = find(id)?.runId || "";
    menu.from = from;
    from.setAttribute("aria-expanded", "true");
    from.closest(".side-chat").classList.add("menu-open");
    for (const item of items) {
      const stop = item.dataset.key === "stop";
      item.hidden = stop && !menu.runId;
      item.querySelector("span").textContent = stop ? paI18n.t("chat.stop") : say(item.dataset.key);
    }
    menuBox.hidden = false;
    // Under the button, so it stays over the sidebar.
    placeBelow(menuBox, from);
    window.paOver?.();
    visibleItems()[0].focus();
  }
  function closeMenu(focusBack = false) {
    if (!menu.id) return;
    menuBox.hidden = true;
    window.paOver?.();
    menu.from.setAttribute("aria-expanded", "false");
    menu.from.closest(".side-chat")?.classList.remove("menu-open");
    if (focusBack) menu.from.focus();
    menu.id = "";
    menu.runId = "";
    menu.from = null;
  }
  rove(menuBox, visibleItems);

  async function stopAssignment() {
    const { id, runId } = menu;
    closeMenu(true);
    if (!runId) return;
    try {
      await api("agents/stop", { id, runId });
    } catch {
      // Keep the actual state visible if the request did not reach the app.
    }
    await reload();
  }

  // Delete asks once, in the middle of the window, then goes with its chat.
  function drop() {
    const { id } = menu;
    closeMenu(true);
    remove(rows.get(id), "agents/delete", id, { title: say("deleteAsk"), text: say("deleteNote"), ok: say("delete") });
  }

  // Its name changed in place, its mark beside the field: in its row, or in the title bar (`bar`, app.js).
  function rename(id = menu.id, bar = null) {
    closeMenu();
    const agent = find(id);
    const row = rows.get(id);
    if (!agent || !row) return;
    const { box: field, start } = renaming({
      name: agent.name,
      label: say("name"),
      async save(name) {
        try {
          await api("agents/edit", { id, name });
        } catch (refused) {
          return refusal(refused.message);
        }
        await reload();
        return "";
      },
      done() {
        row.classList.remove("renaming");
        rerender();
        if (document.activeElement === document.body)
          (bar ? bar.querySelector("button") : row.querySelector(".side-chat-open"))?.focus();
      },
    });
    field.prepend(mark(agent));
    if (bar) bar.replaceChildren(field);
    else {
      row.classList.add("renaming");
      row.prepend(field);
    }
    start();
  }

  // ---- The dialog: a new agent (name, instructions, reading only), or the instructions of one
  const sheet = el("dialog", "agent-form");
  sheet.id = "agent-form";
  sheet.setAttribute("aria-labelledby", "agent-form-title");
  const form = el("form");
  form.noValidate = true;
  const heading = el("h2", "agent-form-title");
  heading.id = "agent-form-title";
  // A field under its label, with its hint and what is wrong with it below, both read out with it.
  function field(control, id, hint = null) {
    control.id = id;
    const wrap = el("div", "agent-field");
    const name = el("label");
    name.htmlFor = id;
    const error = el("p", "agent-error");
    error.id = `${id}-error`;
    error.setAttribute("role", "alert");
    if (hint) hint.id = `${id}-hint`;
    wrap.append(name, control, error, ...(hint ? [hint] : []));
    function wrong(text) {
      error.textContent = text;
      control.setAttribute("aria-invalid", String(Boolean(text)));
      control.setAttribute("aria-describedby", [text && error.id, hint?.id].filter(Boolean).join(" "));
    }
    return { wrap, name, control, wrong };
  }
  const nameField = field(el("input", "pa-input"), "agent-name");
  nameField.control.autocomplete = "off";
  const taskHint = el("p", "agent-hint");
  const taskField = field(el("textarea", "pa-input"), "agent-task", taskHint);
  // Beside the name being typed, the mark it will have; over instructions being edited, whose they are.
  const who = el("div", "agent-who");
  const whose = el("span", "agent-mark");
  const itsName = el("strong");
  who.append(whose, itsName, nameField.wrap);
  function paintMark(tone) {
    const name = nameField.control.value.trim();
    mark({ name, tone }, whose);
    if (!name) whose.append(svg(I.talk));
  }
  nameField.control.addEventListener("input", () => paintMark(whose.dataset.tone));
  const reads = el("label", "agent-switch");
  const readsText = el("span", "agent-switch-text");
  readsText.append(el("span"), el("span", "agent-hint"));
  const readsInput = el("input", "pa-switch");
  readsInput.type = "checkbox";
  readsInput.setAttribute("role", "switch");
  readsInput.id = "agent-reads";
  reads.append(readsText, readsInput);
  // A refusal that is about no field.
  const error = el("p", "agent-error");
  error.setAttribute("role", "alert");
  const actions = el("div", "agent-actions");
  const cancel = button("pa-btn pa-btn-ghost", "", () => sheet.close());
  const saveButton = el("button", "pa-btn pa-btn-primary");
  saveButton.type = "submit";
  actions.append(cancel, saveButton);
  form.append(heading, who, taskField.wrap, reads, error, actions);
  sheet.append(form);
  document.body.append(sheet);

  // The agent whose instructions are open, none for a new one, and the fields as they were opened.
  let editing = null,
    opened = "";
  const values = () => JSON.stringify([nameField.control.value, taskField.control.value, readsInput.checked]);
  async function openForm(agent = null) {
    closeMenu(true);
    editing = agent;
    heading.textContent = say(agent ? "editTitle" : "new");
    nameField.name.textContent = say("name");
    nameField.control.placeholder = say("namePlaceholder");
    taskField.name.textContent = say("instructions");
    taskField.control.placeholder = say("instructionsPlaceholder");
    taskHint.textContent = say("instructionsHint");
    readsText.firstChild.textContent = say("readsOnly");
    readsText.lastChild.textContent = say("readsOnlyNote");
    cancel.textContent = paI18n.t("app.cancel");
    saveButton.textContent = say(agent ? "save" : "create");
    who.classList.toggle("still", Boolean(agent));
    nameField.wrap.hidden = Boolean(agent);
    itsName.hidden = !agent;
    itsName.textContent = agent?.name || "";
    nameField.control.value = agent?.name || "";
    taskField.control.value = agent?.task || "";
    readsInput.checked = Boolean(agent?.readsOnly);
    showError("");
    paintMark(agent?.tone ?? "");
    opened = values();
    sheet.showModal();
    window.paOver?.();
    try {
      // The colour the next one takes, and the lengths the app keeps to (engine/kepthelpers.py): the fields take no
      // more, and the app still refuses.
      const { tone, nameMax, taskMax } = await api("agents");
      nameField.control.maxLength = nameMax;
      taskField.control.maxLength = taskMax;
      if (!editing) paintMark(tone);
    } catch {
      // Unread: the app's own refusal still says when one is too long.
    }
  }

  // A refusal by its code (panels/agents.py ERRORS), said under the field it is about.
  function refusal(code) {
    const words = paI18n.words("agents").errors;
    return words[code] || words.generic;
  }
  function showError(code) {
    const about = code.startsWith("agent_name") ? nameField : code.startsWith("agent_task") ? taskField : null;
    for (const one of [nameField, taskField]) one.wrong(one === about ? refusal(code) : "");
    error.textContent = code && !about ? refusal(code) : "";
    about?.control.focus();
  }

  let saving = false;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (saving) return;
    saving = true;
    const agent = editing;
    const task = { task: taskField.control.value, readsOnly: readsInput.checked };
    try {
      const sent = agent ? await api("agents/edit", { id: agent.id, ...task })
        : await api("agents", { name: nameField.control.value, ...task });
      sheet.close();
      await reload();
      // A new one opens its chat at once, ready for its first task.
      if (!agent) await openAgent(sent.id);
    } catch (refused) {
      showError(refused.message);
    } finally {
      saving = false;
    }
  });
  // A press on the page behind closes it while nothing is written. The form fills the dialog, so what reaches the
  // dialog itself was behind it.
  sheet.addEventListener("click", (event) => event.target === sheet && values() === opened && sheet.close());
  sheet.addEventListener("close", () => window.paOver?.());
  document.addEventListener("click", (event) => {
    if (menu.id && !event.target.closest("#agent-menu")) closeMenu();
  });
  $("side-chats").addEventListener("scroll", () => closeMenu());
  window.addEventListener("resize", () => closeMenu());

  return {
    draw(chat) {
      current = chat;
      draw();
    },
    rename,
    menuOpen: () => Boolean(menu.id),
    closeMenu,
  };
};
