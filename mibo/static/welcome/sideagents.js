"use strict";
// The agents of theirs under the character's card (engine/agentchats.py): a row each that opens its own chat, kept like the
// other chats; a menu on each row (another avatar, agentpick.js; rename in place, edit its instructions in a dialog, delete
// after one question, as a chat is deleted); the row that begins one: a press opens a chat of its own (`begin`, app.js), and the first message there
// says what it is for; and the row that brings in the agents Claude Code and Codex keep (`agents/import`). Each agent may
// run on a model of its own and keep to some of the connectors and skills, as Claude Code's subagent files say. Claude Code's custom subagents (/agents: a name and instructions of their own), ChatGPT's GPTs (made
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
  const importing = el("li");
  const bring = button("side-item", "", () => openImport());
  bring.id = "side-agent-import";
  bring.append(svg(I.download), el("span", "side-name"));
  importing.append(bring);
  box.append(label, list, refused);

  function draw() {
    const side = $("side-chats");
    if (side.firstChild !== box) side.prepend(box);
    box.hidden = !connected() && !agents().length;
    label.textContent = say("title");
    add.querySelector("span").textContent = add.dataset.tip = say("new");
    bring.querySelector("span").textContent = bring.dataset.tip = say("import");
    place(list, agents(), agentRow,
      (row, agent) => paintRow(row, agent, Boolean(agent.chat) && current === agent.chat));
    keep(new Set(agents().map((agent) => agent.id)));
    list.append(adding, importing);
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
  // Its model, blank for the chat's.
  const modelField = el("div", "agent-field");
  const modelLabel = el("label");
  modelLabel.htmlFor = "agent-model";
  const model = el("input", "pa-input");
  model.id = "agent-model";
  model.type = "text";
  model.autocomplete = "off";
  model.spellcheck = false;
  modelField.append(modelLabel, model);
  const connectors = choices("agent-connectors");
  const skills = choices("agent-skills");
  const actions = el("div", "agent-actions");
  const cancel = button("pa-btn", "", () => sheet.close());
  const saveButton = el("button", "pa-btn pa-btn-primary");
  saveButton.type = "submit";
  actions.append(cancel, saveButton);
  form.append(heading, who, field, modelField, connectors.node, skills.node, actions);
  sheet.append(form);
  document.body.append(sheet);

  // Which connectors or skills it keeps to: all of them, else those ticked. `lay(names, kept, words)`: the names the app
  // has and those the agent keeps to (null for all); `value()`: null for all, else the names ticked.
  function choices(id) {
    const node = el("div", "agent-field agent-choices");
    node.id = id;
    node.setAttribute("role", "group");
    const label = el("span", "agent-choices-label");
    label.id = `${id}-label`;
    node.setAttribute("aria-labelledby", label.id);
    const list = el("div", "agent-choice-list");
    const none = el("p", "agent-choices-none");
    node.append(label, list, none);
    let all = null,
      boxes = [];
    const tick = (text, checked) => {
      const one = el("label", "agent-choice");
      const box = el("input", "pa-check");
      box.type = "checkbox";
      box.checked = checked;
      one.append(box, el("span", "", text));
      list.append(one);
      return box;
    };
    return {
      node,
      lay(names, kept, words) {
        label.textContent = words.title;
        list.replaceChildren();
        // A name it keeps to that the app no longer has stays, so saving drops nothing unseen.
        const shown = [...new Set([...names, ...(kept || [])])].sort();
        none.textContent = shown.length ? "" : words.none;
        // With none to tick, "all" stays while it keeps to none, so it can be given all again.
        all = shown.length || kept !== null ? tick(words.all, kept === null) : null;
        boxes = shown.map((name) => Object.assign(tick(name, kept === null || kept.includes(name)), { value: name }));
        const follow = () => boxes.forEach((box) => {
          box.disabled = all.checked;
          if (all.checked) box.checked = true;
        });
        all?.addEventListener("change", follow);
        if (all) follow();
      },
      value: () => (!all || all.checked ? null : boxes.filter((box) => box.checked).map((box) => box.value)),
    };
  }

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
    modelLabel.textContent = say("model");
    model.placeholder = say("modelHint");
    model.value = agent.model || "";
    connectors.lay([], agent.connectors, { title: say("connectors"), all: say("allConnectors"), none: say("noneInstalled") });
    skills.lay([], agent.skills, { title: say("skills"), all: say("allSkills"), none: say("noneInstalled") });
    showError("");
    sheet.showModal();
    try {
      // The lengths the app keeps to (engine/kepthelpers.py): the fields take no more, and the app still refuses.
      const view = await api("agents");
      task.maxLength = view.taskMax + limit.length + 1;
      model.maxLength = view.modelMax;
      connectors.lay(view.connectors, agent.connectors, { title: say("connectors"), all: say("allConnectors"), none: say("noneInstalled") });
      skills.lay(view.skills, agent.skills, { title: say("skills"), all: say("allSkills"), none: say("noneInstalled") });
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
      await api("agents/edit", { id: editing.id, task: limited ? task.value.replace(limit, "") : task.value, readsOnly: limited,
        model: model.value.trim(), connectors: connectors.value(), skills: skills.value() });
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

  // ---- The dialog that brings in the agents other apps keep: read on the press only, a tick each.
  const bringing = el("dialog", "agent-form agent-import");
  bringing.id = "agent-import";
  bringing.setAttribute("aria-labelledby", "agent-import-title");
  const bringForm = el("form");
  bringForm.noValidate = true;
  const bringTitle = el("h2", "agent-form-title");
  bringTitle.id = "agent-import-title";
  const bringHelp = el("p", "agent-import-help");
  const found = el("div", "agent-choice-list agent-import-list");
  const bringError = el("p", "agent-error");
  bringError.setAttribute("role", "alert");
  const bringActions = el("div", "agent-actions");
  const bringCancel = button("pa-btn", "", () => bringing.close());
  const bringGo = el("button", "pa-btn pa-btn-primary");
  bringGo.type = "submit";
  bringActions.append(bringCancel, bringGo);
  bringForm.append(bringTitle, bringHelp, found, bringError, bringActions);
  bringing.append(bringForm);
  document.body.append(bringing);
  const chosen = new Set();
  const goWords = () => paI18n.t("agents.importGo", { count: chosen.size });

  async function openImport() {
    chosen.clear();
    bringTitle.textContent = say("importTitle");
    bringCancel.textContent = paI18n.t("app.cancel");
    bringGo.textContent = goWords();
    bringHelp.textContent = say("importLooking");
    bringError.textContent = "";
    found.replaceChildren();
    bringGo.disabled = true;
    bringing.showModal();
    let rows = [];
    try {
      rows = (await api("agents/import", { list: true })).found;
    } catch (failed) {
      bringError.textContent = refusal(failed.message);
    }
    bringHelp.textContent = rows.length ? say("importHelp") : say("importNone");
    found.append(...rows.map((row) => {
      const one = el("label", "agent-choice agent-import-row");
      const box = el("input", "pa-check");
      box.type = "checkbox";
      box.disabled = row.have || Boolean(row.problem);
      box.addEventListener("change", () => {
        chosen[box.checked ? "add" : "delete"](row.key);
        bringGo.textContent = goWords();
        bringGo.disabled = !chosen.size;
      });
      const words = el("span", "agent-import-words");
      const note = row.have ? say("importHave") : row.problem ? refusal(row.problem) : row.description;
      words.append(el("strong", "", row.name), el("small", "", [row.app, note].filter(Boolean).join(" · ")));
      words.title = row.path;
      one.append(box, words);
      return one;
    }));
  }
  bringForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!chosen.size) return;
    importBusy(true);
    try {
      await api("agents/import", { import: [...chosen] });
      bringing.close();
      await reload();
    } catch (failed) {
      bringError.textContent = refusal(failed.message);
    } finally {
      importBusy(false);
    }
  });
  function importBusy(busy) {
    bringGo.disabled = busy || !chosen.size;
    bringGo.setAttribute("aria-busy", String(busy));
  }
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
