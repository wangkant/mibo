"use strict";
// What was talked about, under Today / Previous 7 days / Earlier, the newest first: the conversations held in the main chat
// (engine/pagechat.py talks), each by the message it began with, which a press brings into view; the plain chats earlier
// versions made, kept and opened as before; and the temporary chat of this run. A chat has a menu: rename in place, delete
// after one question. app.js mounts it with the lists it keeps and draws it with the rest of the sidebar. `openTalk(seq)`:
// the main chat at a message; `at`, `folded` and `remove` are sideagents.js's.
window.paSideChats = ({ api, chats, talks, openTalk, at, folded, open, reload, rerender, remove, railMark }) => {
  const $ = (id) => document.getElementById(id);
  const { I, el, button } = window.paKit;
  const say = (key) => paI18n.t(`app.${key}`);
  const { rows, menu, place, keep, more, show, closeMenu, rename: renameRow } = window.paSideRows({
    box: $("side-menu"),
    items: () => [$("side-rename"), $("side-delete")],
    opening: () => ($("side-delete").querySelector("span").textContent = say("delete")),
    rerender,
  });
  const TITLE_MAX = 60;
  const DAY_MS = 86400000;
  const GROUPS = ["today", "week", "earlier"];
  // The one chat opened before it has a name is a temporary chat not written in yet (app.js privateChat).
  const titleOf = (chat) => chat.title || say("privateChat");
  const find = (id) => chats().find((chat) => chat.id === id);

  // By when a chat was last written in, and a conversation begun.
  function groupOf(chat) {
    const at = new Date(chat.at || 0);
    if (Number.isNaN(at.getTime())) return "earlier";
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    if (at >= today) return "today";
    return at >= today.getTime() - 7 * DAY_MS ? "week" : "earlier";
  }
  const groups = new Map();
  const rail = railMark(I.talk);
  function groupNode(key) {
    if (!groups.has(key)) {
      const box = el("section", "side-group");
      const label = el("h2", "side-group-label");
      label.id = `side-group-${key}`;
      const list = el("ul");
      list.setAttribute("aria-labelledby", label.id);
      box.append(label, list);
      groups.set(key, box);
    }
    return groups.get(key);
  }

  // The chats with a title, `current` marked as the one on screen, and the conversations.
  function draw(current) {
    const list = $("side-chats");
    const all = [...chats().filter((chat) => chat.title), ...talks().map((talk) => ({ ...talk, id: `talk-${talk.seq}` }))]
      .sort((a, b) => new Date(b.at) - new Date(a.at));
    for (const key of GROUPS) {
      const members = all.filter((chat) => groupOf(chat) === key);
      const box = groupNode(key);
      box.querySelector(".side-group-label").textContent = say(key);
      place(box.querySelector("ul"), members, (id) => (id.startsWith("talk-") ? talkRow(id) : chatRow(id)),
        (row, chat) => (chat.seq ? paintTalk(row, chat) : paintRow(row, chat, current === chat.id)));
      if (members.length && box.parentElement !== list) list.append(box);
      if (!members.length) box.remove();
    }
    keep(new Set(all.map((chat) => chat.id)));
    // Today first, then the week, then earlier; one in its place is not moved, which would take the keys from it.
    let after = null;
    for (const box of [...GROUPS].reverse().map((key) => groups.get(key)).filter((one) => one?.parentElement === list)) {
      if (box.nextElementSibling !== after) list.insertBefore(box, after);
      after = box;
    }
    if (!all.length) return rail.node.remove();
    if (after.previousElementSibling !== rail.node) after.before(rail.node);
    const runs = chats().map((chat) => at(chat.id, chat.asking));
    rail.draw(say("nav"), runs.find(({ run }) => run === "asking") || runs.find(({ run }) => run) || { run: "", line: "" });
  }

  function talkRow(id) {
    const row = el("li", "side-chat side-talk");
    row.dataset.id = id;
    const opener = button("side-chat-open", "", () => openTalk(Number(id.slice("talk-".length))));
    opener.append(el("span", "side-chat-title"));
    row.append(opener);
    return row;
  }
  function paintTalk(row, talk) {
    row.querySelector(".side-chat-title").textContent = talk.title;
    row.querySelector(".side-chat-open").title = folded() ? "" : talk.title;
  }

  function chatRow(id) {
    const row = el("li", "side-chat");
    row.dataset.id = id;
    const opener = button("side-chat-open", "", () => open(id));
    const state = el("span", "side-when");
    state.setAttribute("aria-live", "polite");
    opener.append(el("span", "side-chat-title"), state);
    row.append(opener, more(id));
    return row;
  }

  function paintRow(row, chat, on) {
    const title = titleOf(chat);
    const opener = row.querySelector(".side-chat-open");
    row.querySelector(".side-chat-title").textContent = title;
    // A question in it waits for the person's answer, or the reply there is at a step, as an agent's row says it
    // (sideagents.js).
    const now = at(chat.id, chat.asking);
    show(row, now, on);
    // A temporary chat wears its mark in the list too (app.css).
    row.classList.toggle("private", Boolean(chat.private));
    opener.title = folded() ? "" : [title, chat.private && say("privateChat"), now.line].filter(Boolean).join(" · ");
    row.querySelector(".side-chat-more").setAttribute("aria-label", say("more").replace("{title}", title));
  }

  // Delete asks once, in the middle of the window, then goes.
  function deleteChat() {
    const { id } = menu;
    closeMenu(true);
    remove(rows.get(id), "chats/delete", id, { title: say("deleteAsk"), text: say("deleteNote"), ok: say("delete") });
  }

  // Its name changed in place: in its row, or in the title bar (`bar`, app.js).
  function rename(id = menu.id, bar = null) {
    const chat = find(id);
    if (!chat || !rows.has(id)) return closeMenu();
    renameRow(id, bar, {
      name: chat.title,
      placeholder: titleOf(chat),
      label: say("renameLabel"),
      max: TITLE_MAX,
      async save(title) {
        try {
          await api("chats/rename", { id, title });
        } catch {
          // Refused: the list read below still has the old name.
        }
        await reload();
        return "";
      },
    });
  }

  $("side-rename").addEventListener("click", () => rename());
  $("side-delete").addEventListener("click", deleteChat);

  return { draw, rename, closeMenu, menuOpen: () => Boolean(menu.id), titleOf };
};
