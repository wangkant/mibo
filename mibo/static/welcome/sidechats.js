"use strict";
// What was talked about, under Today / Previous 7 days / Earlier, the newest first: the conversations held in the main chat
// (engine/pagechat.py talks), each by the message it began with, which a press brings into view; the plain chats earlier
// versions made, kept and opened as before; and the temporary chat of this run. Each has a menu: rename in place, delete
// after one question; a deleted conversation stands in its place for a moment with its undo, as Gmail's does. app.js mounts
// it with the lists it keeps and draws it with the rest of the sidebar. `openTalk(seq)`: the main chat at a message; `at`,
// `folded` and `remove` are sideagents.js's, `confirm` app.js's question.
window.paSideChats = ({ api, chats, talks, openTalk, at, folded, open, reload, rerender, remove, confirm, railMark }) => {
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
  // How long a deleted conversation stands in its place with its undo, as a deleted task does (sidetasks.js).
  const TOLD_MS = 8000;
  const GROUPS = ["today", "week", "earlier"];
  // The one chat opened before it has a name is a temporary chat not written in yet (app.js privateChat).
  const titleOf = (chat) => chat.title || say("privateChat");
  const find = (id) => chats().find((chat) => chat.id === id);
  const isTalk = (id) => id.startsWith("talk-");
  const talkId = (talk) => `talk-${talk.id}`;
  const findTalk = (id) => talks().find((talk) => talkId(talk) === id);
  // One begun by “New topic” has no name until something is said in it.
  const talkTitle = (talk) => talk.title || say("newTalk");
  // The conversation just deleted, which stands in its place until TOLD_MS have passed: {talk, text, undo, timer}.
  let told = null;
  function ending() {
    told.timer = setTimeout(() => {
      // An undo that holds the keys stays until they go elsewhere.
      if (told.undo && told.undo === document.activeElement) return ending();
      told = null;
      rerender();
    }, TOLD_MS);
  }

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
    const listed = talks();
    const gone = told && !listed.some((talk) => talk.id === told.talk.id) ? [told.talk] : [];
    const all = [...chats().filter((chat) => chat.title), ...[...listed, ...gone].map((talk) => ({ ...talk, talk, id: talkId(talk) }))]
      .sort((a, b) => new Date(b.at) - new Date(a.at));
    for (const key of GROUPS) {
      const members = all.filter((chat) => groupOf(chat) === key);
      const box = groupNode(key);
      box.querySelector(".side-group-label").textContent = say(key);
      place(box.querySelector("ul"), members, (id) => (isTalk(id) ? talkRow(id) : chatRow(id)),
        (row, chat) => (chat.talk ? paintTalk(row, chat.talk) : paintRow(row, chat, current === chat.id)));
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
    const opener = button("side-chat-open", "", () => openTalk(findTalk(id).seq));
    const state = el("span", "side-when");
    state.setAttribute("role", "status");
    opener.append(el("span", "side-chat-title"), state);
    row.append(opener, more(id));
    return row;
  }
  function paintTalk(row, talk) {
    const held = row.contains(document.activeElement);
    const mine = told?.talk.id === talk.id ? told : null;
    const gone = Boolean(mine) && !talks().some((one) => one.id === talk.id);
    const title = talkTitle(talk);
    row.classList.toggle("gone", gone);
    row.querySelector(".side-chat-title").textContent = title;
    const state = row.querySelector(".side-when");
    const line = gone ? mine.text : "";
    if (state.textContent !== line) state.textContent = line;
    const opener = row.querySelector(".side-chat-open");
    opener.title = folded() ? "" : title;
    opener.disabled = gone;
    const more = row.querySelector(".side-chat-more");
    more.hidden = gone;
    more.setAttribute("aria-label", say("more").replace("{title}", title));
    if (!(gone && mine.undo)) row.querySelector(".pa-btn")?.remove();
    else if (mine.undo.parentElement !== row) row.append(mine.undo);
    // What had the keys went out of sight.
    const now = document.activeElement;
    if (held && !(row.contains(now) && now.checkVisibility())) ((gone && mine.undo) || opener).focus();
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
    if (isTalk(id)) return deleteTalk(id);
    remove(rows.get(id), "chats/delete", id, { title: say("deleteAsk"), text: say("deleteNote"), ok: say("delete") });
  }
  // A conversation of the main chat: what was saved to memory stays, as ChatGPT says when one of its chats is deleted;
  // its row stands there a moment with the undo.
  async function deleteTalk(id) {
    const talk = findTalk(id);
    if (!(await confirm({ title: say("deleteAsk"), text: say("deleteTalkNote"), ok: say("delete"), danger: true }))) return;
    let token;
    try {
      ({ token } = await api("talks/delete", { id: talk.id }));
    } catch {
      // Not deleted: the list shows it as it is.
      return reload();
    }
    const undo = button("pa-btn pa-btn-sm", say("undo"), async () => {
      try {
        await api("talks/undo", { token });
        clearTimeout(told.timer);
        told = null;
      } catch {
        told.text = say("undoGone");
        told.undo = null;
      }
      await reload();
    });
    clearTimeout(told?.timer);
    told = { talk, text: say("deleted"), undo };
    ending();
    await reload();
    undo.focus();
  }

  // Its name changed in place: in its row, or in the title bar (`bar`, app.js).
  function rename(id = menu.id, bar = null) {
    if (isTalk(id)) return renameTalk(id);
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

  // A name given by hand stays whatever the model would call it.
  function renameTalk(id) {
    const talk = findTalk(id);
    if (!talk || !rows.has(id)) return closeMenu();
    renameRow(id, null, {
      name: talk.title,
      placeholder: talkTitle(talk),
      label: say("renameLabel"),
      max: TITLE_MAX,
      async save(title) {
        try {
          await api("talks/rename", { id: talk.id, title });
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
