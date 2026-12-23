"use strict";
// The sidebar's other chats under Today / Previous 7 days / Earlier: the plain chats earlier versions made, kept and opened as
// before, and the temporary chat of this run; each one's menu: rename in place, delete after one question. app.js mounts
// it with the list it keeps and draws it with the rest of the sidebar. `at`, `folded` and `remove` are sideagents.js's.
window.paSideChats = ({ api, chats, at, folded, open, reload, rerender, remove }) => {
  const $ = (id) => document.getElementById(id);
  const { I, el, button, svg, badge, renaming, placeBelow, rove } = window.paKit;
  const say = (key) => paI18n.t(`app.${key}`);
  const TITLE_MAX = 60;
  const DAY_MS = 86400000;
  const GROUPS = ["today", "week", "earlier"];
  // The one chat opened before it has a name is a temporary chat not written in yet (app.js privateChat).
  const titleOf = (chat) => chat.title || say("privateChat");
  const find = (id) => chats().find((chat) => chat.id === id);

  // By when each was last written in.
  function groupOf(chat) {
    const at = new Date(chat.at || 0);
    if (Number.isNaN(at.getTime())) return "earlier";
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    if (at >= today) return "today";
    return at >= today.getTime() - 7 * DAY_MS ? "week" : "earlier";
  }
  // Rows are kept by id, so one being renamed or with its menu open is not rebuilt under the pointer.
  const rows = new Map();
  const groups = new Map();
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

  // The chats with a title, `current` marked as the one on screen.
  function draw(current) {
    const list = $("side-chats");
    const placed = new Set();
    for (const key of GROUPS) {
      const members = chats().filter((chat) => chat.title && groupOf(chat) === key);
      const box = groupNode(key);
      box.querySelector(".side-group-label").textContent = say(key);
      const ul = box.querySelector("ul");
      members.forEach((chat, index) => {
        const row = rows.get(chat.id) || chatRow(chat.id);
        rows.set(chat.id, row);
        placed.add(chat.id);
        paintRow(row, chat, current === chat.id);
        if (ul.children[index] !== row) ul.insertBefore(row, ul.children[index] || null);
      });
      if (members.length && box.parentElement !== list) list.append(box);
      if (!members.length) box.remove();
    }
    for (const [id, row] of rows)
      if (!placed.has(id)) {
        row.remove();
        rows.delete(id);
      }
    // Today first, then the week, then earlier.
    for (const key of GROUPS) if (groups.get(key)?.parentElement === list) list.append(groups.get(key));
  }

  function chatRow(id) {
    const row = el("li", "side-chat");
    row.dataset.id = id;
    const opener = button("side-chat-open", "", () => open(id));
    const words = el("span", "side-words");
    const state = el("span", "side-state");
    state.setAttribute("aria-live", "polite");
    // A chat has no mark: what it is at stands before its words.
    const line = el("span", "side-state-line");
    line.append(el("span", "run-badge"), state);
    words.append(el("span", "side-chat-title"), line);
    opener.append(words);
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

  function paintRow(row, chat, on) {
    const title = titleOf(chat);
    const opener = row.querySelector(".side-chat-open");
    row.querySelector(".side-chat-title").textContent = title;
    // A question in it waits for the person's answer, or the reply there is at a step, as an agent's row says it
    // (sideagents.js).
    const { run, line } = at(chat.id, chat.asking);
    const state = row.querySelector(".side-state");
    state.setAttribute("aria-live", run === "running" ? "off" : "polite");
    if (state.textContent !== line) state.textContent = line;
    badge(row.querySelector(".run-badge"), run);
    if (run) row.dataset.run = run;
    else delete row.dataset.run;
    row.classList.toggle("active", on);
    // A temporary chat wears its mark in the list too (app.css).
    row.classList.toggle("private", Boolean(chat.private));
    opener.title = folded() ? "" : [title, chat.private && say("privateChat"), line].filter(Boolean).join(" · ");
    if (on) opener.setAttribute("aria-current", "page");
    else opener.removeAttribute("aria-current");
    row.querySelector(".side-chat-more").setAttribute("aria-label", say("more").replace("{title}", title));
  }

  // ---- A chat's menu: rename, delete
  const menu = { id: "", from: null };
  function openMenu(id, from) {
    closeMenu();
    menu.id = id;
    menu.from = from;
    from.setAttribute("aria-expanded", "true");
    from.closest(".side-chat").classList.add("menu-open");
    $("side-delete").querySelector("span").textContent = say("delete");
    $("side-menu").hidden = false;
    // Under the button, so it stays over the sidebar.
    placeBelow($("side-menu"), from);
    window.paOver?.();
    $("side-rename").focus();
  }
  function closeMenu(focusBack = false) {
    if (!menu.id) return;
    $("side-menu").hidden = true;
    window.paOver?.();
    menu.from.setAttribute("aria-expanded", "false");
    menu.from.closest(".side-chat")?.classList.remove("menu-open");
    if (focusBack) menu.from.focus();
    menu.id = "";
    menu.from = null;
  }

  // Delete asks once, in the middle of the window, then goes.
  function deleteChat() {
    const { id } = menu;
    closeMenu(true);
    remove(rows.get(id), "chats/delete", id, { title: say("deleteAsk"), text: say("deleteNote"), ok: say("delete") });
  }

  // Its name changed in place: in its row, or in the title bar (`bar`, app.js).
  function rename(id = menu.id, bar = null) {
    closeMenu();
    const row = rows.get(id);
    const chat = find(id);
    if (!chat || !row) return;
    const { box, start } = renaming({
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
      done() {
        row.classList.remove("renaming");
        rerender();
        if (document.activeElement === document.body)
          (bar ? bar.querySelector("button") : row.querySelector(".side-chat-open"))?.focus();
      },
    });
    if (bar) bar.replaceChildren(box);
    else {
      row.classList.add("renaming");
      row.prepend(box);
    }
    start();
  }

  $("side-rename").addEventListener("click", () => rename());
  $("side-delete").addEventListener("click", deleteChat);
  rove($("side-menu"), () => [$("side-rename"), $("side-delete")]);
  document.addEventListener("click", (event) => {
    if (menu.id && !event.target.closest("#side-menu")) closeMenu();
  });
  $("side-chats").addEventListener("scroll", () => closeMenu());
  window.addEventListener("resize", () => closeMenu());

  return { draw, rename, closeMenu, menuOpen: () => Boolean(menu.id), titleOf };
};
