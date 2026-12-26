"use strict";
// The agents of theirs under the character's card (engine/agentchats.py): a row each that opens its own chat, kept like the
// other chats; a menu on each row (another avatar, agentpick.js; rename in place, edit its instructions in a dialog, delete
// after one question, as a chat is deleted); and the row that begins one: a press opens a chat of its own (`begin`, app.js), and the first message there
// says what it is for. Claude Code's custom subagents (/agents: a name and instructions of their own), ChatGPT's GPTs (made
// in a conversation, each with its own chats) and Grok's named Bots (each with a job, listed by name) are what this
// follows. app.js mounts it with the list it keeps and draws it with the rest of the sidebar. `at(id, asking)`: what a chat
// is at; `folded()`: whether the sidebar is its marks alone; `remove(row, …)`: a row's one question before it goes;
// `connected()`: a model answers here; before that nothing could be begun.
window.paSideAgents = ({ api, agents, at, folded, connected, open, begin, reload, rerender, remove }) => {
  const $ = (id) => document.getElementById(id);
  const say = (key) => paI18n.t(`agents.${key}`);
  const find = (id) => agents().find((agent) => agent.id === id);
  // The chat on screen, as app.js last drew the sidebar.
  let current = "";
  // The agents whose last assignment ended and whose chat was on screen since: at rest again.
  const seen = new Set();
  const ENDED = new Set(["finished", "failed", "stopped"]);
  const { I, el, button, svg, mark, instructionsOf, placeBelow } = window.paKit;

  // ---- The section: first in the list under the character's card, before the chats by day.
  const box = el("section", "side-group side-agents");
  const label = el("h2", "side-group-label");
  label.id = "side-group-agents";
  // Why none could be begun.
  const refused = el("p", "side-agents-refused");
  refused.setAttribute("role", "alert");
  const list = el("ul");
  list.setAttribute("aria-labelledby", label.id);
  const adding = el("li");
  const add = button("side-item", "", async () => {
    refused.textContent = add.dataset.tipNote = "";
    try {
      begin((await api("agents/new", {})).chat);
    } catch (error) {
      refused.textContent = add.dataset.tipNote = refusal(error.message);
      // In a sidebar folded to its marks it stands beside the mark.
      add.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
    }
  });
  add.id = "side-agent-new";
  add.append(svg(I.plus), el("span", "side-name"));
  adding.append(add);
  box.append(label, list, refused);

  function draw() {
    const side = $("side-chats");
    if (side.firstChild !== box) side.prepend(box);
    box.hidden = !connected() && !agents().length;
    label.textContent = say("title");
    add.querySelector("span").textContent = add.dataset.tip = say("new");
    place(list, agents(), agentRow,
      (row, agent) => paintRow(row, agent, Boolean(agent.chat) && current === agent.chat));
    keep(new Set(agents().map((agent) => agent.id)));
    list.append(adding);
  }

  function agentRow(id) {
    const row = el("li", "side-chat side-agent");
    row.dataset.id = id;
    const opener = button("side-chat-open", "", () => openAgent(id));
    const slot = el("span", "side-slot");
    slot.append(el("span", "agent-mark"), el("span", "run-badge"));
    const state = el("span", "side-when");
    state.setAttribute("aria-live", "polite");
    opener.append(slot, el("span", "side-chat-title"), state);
    row.append(opener, more(id));
    return row;
  }

  // What the agent is at: its chat's own state, else what became of its last assignment, until that chat is on screen.
  function runOf(agent, on) {
    if (!ENDED.has(agent.runState)) seen.delete(agent.id);
    else if (on && !document.hidden) seen.add(agent.id);
    const now = at(agent.chat, agent.asking);
    if (now.run || !agent.runState || seen.has(agent.id)) return now;
    const word = agent.runState === "stopped" ? paI18n.t("chat.stopped") : say(agent.runState);
    return { run: agent.runState, word, line: word };
  }

  function paintRow(row, agent, on) {
    const opener = row.querySelector(".side-chat-open");
    const now = runOf(agent, on);
    show(row, now, on);
    mark(agent, opener.querySelector(".agent-mark"), now.run);
    row.querySelector(".side-chat-title").textContent = agent.name;
    opener.title = folded() ? "" : now.line ? `${agent.name} · ${now.line}` : agent.name;
    opener.dataset.tip = agent.name;
    opener.dataset.tipNote = now.line;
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

  // ---- A row's menu: its avatar, rename, edit its instructions, delete
  const menuBox = el("div", "side-menu");
  menuBox.id = "agent-menu";
  menuBox.setAttribute("role", "menu");
  menuBox.hidden = true;
  const pick = window.paAgentPick({
    api,
    placed() {
      menuBox.classList.toggle("picking", pick.whole());
      placeBelow(menuBox, menu.from);
    },
    changed: reload,
    done: () => closeMenu(true),
  });
  menuBox.append(...pick.nodes);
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

  // The assignment the row's menu can stop, as it stood when the menu opened.
  let runId = "";
  const { rows, menu, place, keep, more, show, closeMenu, rename: renameRow } = window.paSideRows({
    box: menuBox,
    items: () => (pick.whole() ? pick.items() : [...pick.items(), ...items.filter((item) => !item.hidden)]),
    first: () => items.find((item) => !item.hidden),
    across: true,
    opening(id) {
      menuBox.classList.remove("picking");
      pick.open(find(id));
      runId = find(id)?.runId || "";
      for (const item of items) {
        const stop = item.dataset.key === "stop";
        item.hidden = stop && !runId;
        item.querySelector("span").textContent = stop ? paI18n.t("chat.stop") : say(item.dataset.key);
      }
    },
    rerender,
  });

  async function stopAssignment() {
    const { id } = menu;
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
    const agent = find(id);
    if (!agent || !rows.has(id)) return closeMenu();
    renameRow(id, bar, {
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
    }, mark(agent));
  }

  // ---- The dialog: the instructions of one
  const sheet = el("dialog", "agent-form");
  sheet.id = "agent-form";
  sheet.setAttribute("aria-labelledby", "agent-form-title");
  const form = el("form");
  form.noValidate = true;
  const heading = el("h2", "agent-form-title");
  heading.id = "agent-form-title";
  const who = el("div", "agent-who");
  const whose = el("span", "agent-mark");
  const itsName = el("strong");
  who.append(whose, itsName);
  // The field under its label, what is wrong with it below, read out with it.
  const field = el("div", "agent-field");
  const named = el("label");
  named.htmlFor = "agent-task";
  const task = el("textarea", "pa-input");
  task.id = "agent-task";
  const error = el("p", "agent-error");
  error.id = "agent-task-error";
  error.setAttribute("role", "alert");
  task.setAttribute("aria-describedby", error.id);
  field.append(named, task, error);
  const actions = el("div", "agent-actions");
  const cancel = button("pa-btn", "", () => sheet.close());
  const saveButton = el("button", "pa-btn pa-btn-primary");
  saveButton.type = "submit";
  actions.append(cancel, saveButton);
  form.append(heading, who, field, actions);
  sheet.append(form);
  document.body.append(sheet);

  // The agent whose instructions are open, and the field as it was opened. One that only searches and reads says so in a line
  // of its own there; without that line it does what any agent does.
  let editing = null,
    opened = "",
    limit = "";
  async function openForm(agent) {
    closeMenu(true);
    editing = agent;
    limit = agent.readsOnly ? say("readsOnlyRule") : "";
    heading.textContent = say("editTitle");
    named.textContent = say("instructions");
    cancel.textContent = paI18n.t("app.cancel");
    saveButton.textContent = say("save");
    itsName.textContent = agent.name;
    mark(agent, whose);
    task.value = opened = instructionsOf(agent);
    showError("");
    sheet.showModal();
    try {
      // The length the app keeps to (engine/kepthelpers.py): the field takes no more, and the app still refuses.
      task.maxLength = (await api("agents")).taskMax + limit.length + 1;
    } catch {
      // Unread: the app's own refusal still says when they are too long.
    }
  }

  // A refusal by its code (panels/agents.py ERRORS).
  function refusal(code) {
    const words = paI18n.words("agents").errors;
    return words[code] || words.generic;
  }
  function showError(code) {
    error.textContent = code && refusal(code);
    task.setAttribute("aria-invalid", String(Boolean(code)));
    if (code) task.focus();
  }

  let saving = false;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (saving) return;
    saving = true;
    const limited = Boolean(limit) && task.value.includes(limit);
    try {
      await api("agents/edit", { id: editing.id, task: limited ? task.value.replace(limit, "") : task.value, readsOnly: limited });
      sheet.close();
      await reload();
    } catch (refused) {
      showError(refused.message);
    } finally {
      saving = false;
    }
  });
  // A press on the page behind closes it while nothing is written. The form fills the dialog, so what reaches the
  // dialog itself was behind it.
  sheet.addEventListener("click", (event) => event.target === sheet && task.value === opened && sheet.close());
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
