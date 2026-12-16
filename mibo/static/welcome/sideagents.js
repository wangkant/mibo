"use strict";
// The agents of theirs under the character's card (engine/agentchats.py): a row each that opens its own chat, kept like the
// other chats; a menu on each row (rename, edit its instructions, delete after one question, as a chat is deleted);
// and the row that makes one. Making, renaming and editing go through one small form on the page beside the
// sidebar: saving it is the person's own act on the app's own page, so nothing more is asked. Claude Code's custom
// subagents (/agents: a name and instructions of their own), ChatGPT's GPTs (Create in the sidebar, each with its own
// chats) and Grok's named Bots (each with a job, listed by name) are what this follows. app.js mounts it with the
// list it keeps and draws it with the rest of the sidebar.
window.paSideAgents = ({ api, confirm, agents, open, reload }) => {
  const $ = (id) => document.getElementById(id);
  const say = (key) => paI18n.t(`agents.${key}`);
  const find = (id) => agents().find((agent) => agent.id === id);
  // The chat on screen, as app.js last drew the sidebar.
  let current = "";
  const segments = new Intl.Segmenter(undefined, { granularity: "grapheme" });
  // Its first letter, as a contact without a picture shows one.
  const initial = (name) => segments.segment(name)[Symbol.iterator]().next().value.segment.toLocaleUpperCase();
  const svg = (path) => `<svg viewBox="0 0 24 24" aria-hidden="true">${path}</svg>`;
  const MORE =
    '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/></svg>';
  const el = (tag, className = "", text = "") => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  };

  // ---- The section: first in the list under the character's card, before the chats by day.
  const box = el("section", "side-group side-agents");
  const label = el("h2", "side-group-label");
  label.id = "side-group-agents";
  const list = el("ul");
  list.setAttribute("aria-labelledby", label.id);
  const adding = el("li", "side-chat");
  const add = el("button", "side-chat-open side-agent-new");
  add.type = "button";
  add.id = "side-agent-new";
  add.innerHTML = `<span class="side-agent-mark">${svg('<path d="M12 5v14M5 12h14"/>')}</span><span class="side-chat-title"></span>`;
  add.addEventListener("click", () => {
    if (form.mode === "new") closeForm();
    else openForm("new", "", add);
  });
  adding.append(add);
  box.append(label, list);

  // Rows are kept by id, so one with its menu open is not rebuilt under the pointer.
  const rows = new Map();
  function draw() {
    const side = $("side-chats");
    if (side.firstChild !== box) side.prepend(box);
    label.textContent = say("title");
    add.querySelector(".side-chat-title").textContent = say("new");
    add.classList.toggle("active", form.mode === "new");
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
    const button = el("button", "side-chat-open");
    button.type = "button";
    const words = el("span", "side-agent-words");
    const state = el("span", "side-agent-state");
    state.setAttribute("aria-live", "polite");
    words.append(el("span", "side-chat-title"), state);
    button.append(el("span", "side-agent-mark"), words);
    button.addEventListener("click", () => openAgent(id));
    const more = el("button", "side-chat-more");
    more.type = "button";
    more.setAttribute("aria-haspopup", "menu");
    more.setAttribute("aria-expanded", "false");
    more.innerHTML = MORE;
    more.addEventListener("click", (event) => {
      event.stopPropagation();
      if (menu.id === id) closeMenu();
      else openMenu(id, more);
    });
    row.append(button, more);
    return row;
  }

  function paintRow(row, agent, on) {
    const button = row.querySelector(".side-chat-open");
    row.querySelector(".side-agent-mark").textContent = initial(agent.name);
    const state = row.querySelector(".side-agent-state");
    const status = agent.runState === "stopped" ? paI18n.t("chat.stopped") : agent.runState ? say(agent.runState) : "";
    row.querySelector(".side-chat-title").textContent = agent.name;
    // The list polls even when nothing changed. Announce each transition only once.
    if (state.textContent !== status) state.textContent = status;
    if (status) row.dataset.run = agent.runState;
    else delete row.dataset.run;
    button.title = status ? agent.name + " · " + status : agent.name;
    row.classList.toggle("active", on);
    if (on) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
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
  const menuBox = el("div", "side-menu");
  menuBox.id = "agent-menu";
  menuBox.setAttribute("role", "menu");
  menuBox.hidden = true;
  const items = [
    ["agent-stop", "stop", '<rect x="5" y="5" width="14" height="14" rx="2"/>', stopAssignment],
    ["agent-rename", "rename", '<path d="M21.17 6.81a1 1 0 0 0-3.98-3.98L3.84 16.17a2 2 0 0 0-.5.83l-1.32 4.35a.5.5 0 0 0 .62.62l4.35-1.32a2 2 0 0 0 .83-.5z"/>', () => openForm("rename", menu.id, menu.from)],
    ["agent-edit", "edit", '<path d="M4 6h16M4 12h16M4 18h10"/>', () => openForm("edit", menu.id, menu.from)],
    ["agent-delete", "delete", '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>', remove],
  ].map(([id, key, path, run]) => {
    const item = el("button", `side-menu-item${key === "delete" ? " side-menu-danger" : ""}`);
    item.type = "button";
    item.id = id;
    item.dataset.key = key;
    item.setAttribute("role", "menuitem");
    item.innerHTML = `${svg(path)}<span></span>`;
    item.addEventListener("click", (event) => {
      event.stopPropagation();
      run();
    });
    menuBox.append(item);
    return item;
  });
  document.body.append(menuBox);

  const menu = { id: "", from: null, runId: "" };
  const visibleItems = () => items.filter((item) => !item.hidden);
  function openMenu(id, from) {
    closeMenu();
    closeForm();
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
    // Under the button, its right edge on the button's, so it stays over the sidebar.
    const at = from.getBoundingClientRect();
    const below = at.bottom + 4 + menuBox.offsetHeight < innerHeight - 8;
    menuBox.style.left = `${Math.max(8, at.right - menuBox.offsetWidth)}px`;
    menuBox.style.top = `${below ? at.bottom + 4 : at.top - 4 - menuBox.offsetHeight}px`;
    visibleItems()[0].focus();
  }
  function closeMenu(focusBack = false) {
    if (!menu.id) return;
    menuBox.hidden = true;
    menu.from.setAttribute("aria-expanded", "false");
    menu.from.closest(".side-chat")?.classList.remove("menu-open");
    if (focusBack) menu.from.focus();
    menu.id = "";
    menu.runId = "";
    menu.from = null;
  }
  menuBox.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      return closeMenu(true);
    }
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const shown = visibleItems();
    shown[(shown.indexOf(document.activeElement) + step + shown.length) % shown.length].focus();
  });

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
  async function remove() {
    const id = menu.id;
    closeMenu();
    if (!(await confirm({ title: say("deleteAsk"), text: say("deleteNote"), ok: say("delete") }))) return;
    try {
      await api("agents/delete", { id });
    } catch {
      // Not deleted: the list shows it as it is.
    }
    await reload();
  }

  // ---- The form: a new agent (name, instructions, reading only), its name, or its instructions
  const formBox = el("form", "agent-form");
  formBox.id = "agent-form";
  formBox.noValidate = true;
  formBox.hidden = true;
  formBox.setAttribute("role", "dialog");
  formBox.setAttribute("aria-labelledby", "agent-form-title");
  const heading = el("h2", "agent-form-title");
  heading.id = "agent-form-title";
  const field = (control, hint) => {
    const wrap = el("label", "agent-field");
    wrap.append(el("span"), control);
    if (hint) wrap.append(hint);
    return wrap;
  };
  const nameInput = el("input", "pa-input");
  nameInput.id = "agent-name";
  nameInput.autocomplete = "off";
  const taskInput = el("textarea", "pa-input");
  taskInput.id = "agent-task";
  taskInput.rows = 5;
  const taskHint = el("span", "agent-hint");
  const nameField = field(nameInput);
  const taskField = field(taskInput, taskHint);
  const reads = el("label", "agent-switch");
  const readsText = el("span", "agent-switch-text");
  readsText.append(el("span"), el("span", "agent-hint"));
  const readsInput = el("input", "pa-switch");
  readsInput.type = "checkbox";
  readsInput.id = "agent-reads";
  reads.append(readsText, readsInput);
  const error = el("p", "agent-error");
  error.setAttribute("role", "alert");
  error.hidden = true;
  const actions = el("div", "agent-actions");
  const cancel = el("button", "pa-btn pa-btn-secondary pa-btn-sm");
  cancel.type = "button";
  const saveButton = el("button", "pa-btn pa-btn-primary pa-btn-sm");
  saveButton.type = "submit";
  actions.append(cancel, saveButton);
  formBox.append(heading, nameField, taskField, reads, error, actions);
  document.body.append(formBox);

  // The lengths the app keeps to (engine/kepthelpers.py), read once: the fields take no more, and the app still refuses.
  let limited = false;
  const form = { mode: "", id: "", from: null, opened: "" };
  const values = () => JSON.stringify([nameInput.value, taskInput.value, readsInput.checked]);
  async function openForm(mode, id, from) {
    closeMenu();
    const agent = id ? find(id) : null;
    if (id && !agent) return;
    form.mode = mode;
    form.id = id;
    form.from = from;
    heading.textContent = say({ new: "new", rename: "renameTitle", edit: "editTitle" }[mode]);
    nameField.firstChild.textContent = say("name");
    nameInput.placeholder = say("namePlaceholder");
    taskField.firstChild.textContent = say("instructions");
    taskInput.placeholder = say("instructionsPlaceholder");
    taskHint.textContent = say("instructionsHint");
    readsText.firstChild.textContent = say("readsOnly");
    readsText.lastChild.textContent = say("readsOnlyNote");
    cancel.textContent = paI18n.t("app.cancel");
    saveButton.textContent = say(mode === "new" ? "create" : "save");
    nameField.hidden = mode === "edit";
    taskField.hidden = reads.hidden = mode === "rename";
    nameInput.value = agent?.name || "";
    taskInput.value = agent?.task || "";
    readsInput.checked = Boolean(agent?.readsOnly);
    showError("");
    form.opened = values();
    formBox.hidden = false;
    place();
    (mode === "edit" ? taskInput : nameInput).focus();
    if (mode === "rename") nameInput.select();
    draw();
    if (!limited) {
      try {
        const limits = await api("agents");
        nameInput.maxLength = limits.nameMax;
        taskInput.maxLength = limits.taskMax;
        limited = true;
      } catch {
        // Unread: the app's own refusal still says when one is too long.
      }
    }
  }
  // Beside the sidebar at the height of what opened it; below the title bar's name when that opened it.
  function place() {
    const at = form.from.getBoundingClientRect();
    const side = $("side").getBoundingClientRect();
    const beside = form.from.closest("#side");
    const left = beside ? side.right + 8 : at.left;
    const top = beside ? at.top - 8 : at.bottom + 6;
    formBox.style.left = `${Math.max(8, Math.min(left, innerWidth - formBox.offsetWidth - 8))}px`;
    formBox.style.top = `${Math.max(8, Math.min(top, innerHeight - formBox.offsetHeight - 8))}px`;
  }
  function closeForm(focusBack = false) {
    if (!form.mode) return;
    const from = form.from;
    form.mode = "";
    formBox.hidden = true;
    draw();
    if (focusBack && from?.isConnected) from.focus();
  }

  // A refusal by its code (panels/agents.py ERRORS), on the field it is about.
  function showError(code) {
    const words = paI18n.words("agents").errors;
    error.textContent = code ? words[code] || words.generic : "";
    error.hidden = !code;
    nameInput.setAttribute("aria-invalid", String(code.startsWith("agent_name")));
    taskInput.setAttribute("aria-invalid", String(code.startsWith("agent_task")));
    if (code.startsWith("agent_name")) nameInput.focus();
    else if (code.startsWith("agent_task")) taskInput.focus();
  }

  let saving = false;
  formBox.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (saving) return;
    saving = true;
    saveButton.disabled = true;
    const { mode, id } = form;
    try {
      const sent =
        mode === "new"
          ? await api("agents", { name: nameInput.value, task: taskInput.value, readsOnly: readsInput.checked })
          : await api("agents/edit", mode === "rename" ? { id, name: nameInput.value }
            : { id, task: taskInput.value, readsOnly: readsInput.checked });
      closeForm();
      await reload();
      // A new one opens its chat at once, ready for its first task.
      if (mode === "new") await openAgent(sent.id);
    } catch (refused) {
      showError(refused.message || "generic");
    } finally {
      saving = false;
      saveButton.disabled = false;
    }
  });
  cancel.addEventListener("click", () => closeForm(true));
  formBox.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    event.stopPropagation();
    closeForm(true);
  });
  // A click elsewhere puts the menu away, and the form while nothing in it has changed.
  document.addEventListener("click", (event) => {
    if (menu.id && !event.target.closest("#agent-menu")) closeMenu();
    if (form.mode && values() === form.opened && !event.target.closest("#agent-form") && !form.from.contains(event.target))
      closeForm();
  });
  $("side-chats").addEventListener("scroll", () => closeMenu());
  window.addEventListener("resize", () => {
    closeMenu();
    if (form.mode) place();
  });

  return {
    draw(chat) {
      current = chat;
      draw();
    },
    // The title bar's name of an agent's chat renames it there.
    rename: (id, from) => openForm("rename", id, from),
    open: () => Boolean(menu.id || form.mode),
    close(focusBack = false) {
      closeMenu(focusBack);
      closeForm(focusBack);
    },
  };
};
