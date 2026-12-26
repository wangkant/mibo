"use strict";
// What the sidebar's two lists of chats (sidechats.js, sideagents.js) share: their rows, kept by id, so one being
// renamed or with its menu open is not rebuilt under the pointer; what a row is at; the menu on each; and a name
// changed in place.
// `box` is the list's menu, `items()` what it offers now, `first()` the one the keys start from, `across` where some stand
// side by side, and `opening(id)` words it for a row before it shows.
window.paSideRows = ({ box, items, first = () => items()[0], across = false, opening, rerender }) => {
  const { I, button, svg, badge, renaming, placeBelow, rove } = window.paKit;
  const rows = new Map();
  const menu = { id: "", from: null };

  // `members` in `list` in their order, a new one's row made by `make`, each painted by `paint`.
  function place(list, members, make, paint) {
    members.forEach((member, index) => {
      const row = rows.get(member.id) || make(member.id);
      rows.set(member.id, row);
      paint(row, member);
      if (list.children[index] !== row) list.insertBefore(row, list.children[index] || null);
    });
  }
  // The rows of what is no longer among `ids` go.
  function keep(ids) {
    for (const [id, row] of rows)
      if (!ids.has(id)) {
        row.remove();
        rows.delete(id);
      }
  }
  function more(id) {
    const node = button("side-chat-more", "", (event) => {
      event.stopPropagation();
      if (menu.id === id) closeMenu();
      else openMenu(id, node);
    });
    node.setAttribute("aria-haspopup", "menu");
    node.setAttribute("aria-expanded", "false");
    node.append(svg(I.more));
    return node;
  }
  // What the chat is at (`at`, app.js), and whether it is the one on screen.
  function show(row, { run, word }, on) {
    const state = row.querySelector(".side-when");
    // The list polls even when nothing changed. Announce each transition only once.
    if (state.textContent !== word) state.textContent = word;
    const sign = row.querySelector(".run-badge");
    if (sign) badge(sign, run);
    if (run) row.dataset.run = run;
    else delete row.dataset.run;
    row.classList.toggle("active", on);
    const opener = row.querySelector(".side-chat-open");
    if (on) opener.setAttribute("aria-current", "page");
    else opener.removeAttribute("aria-current");
  }

  function openMenu(id, from) {
    closeMenu();
    menu.id = id;
    menu.from = from;
    from.setAttribute("aria-expanded", "true");
    from.closest(".side-chat").classList.add("menu-open");
    opening(id);
    box.hidden = false;
    // Under the button, so it stays over the sidebar.
    placeBelow(box, from);
    first().focus();
  }
  function closeMenu(focusBack = false) {
    if (!menu.id) return;
    box.hidden = true;
    menu.from.setAttribute("aria-expanded", "false");
    menu.from.closest(".side-chat")?.classList.remove("menu-open");
    if (focusBack) menu.from.focus();
    menu.id = "";
    menu.from = null;
  }

  // A name changed in place, `mark` beside the field: in its row, or in the title bar (`bar`, app.js).
  function rename(id, bar, naming, mark = null) {
    closeMenu();
    const row = rows.get(id);
    const { box: field, start } = renaming({
      ...naming,
      done() {
        row.classList.remove("renaming");
        rerender();
        if (document.activeElement === document.body)
          (bar ? bar.querySelector("button") : row.querySelector(".side-chat-open"))?.focus();
      },
    });
    if (mark) field.prepend(mark);
    if (bar) bar.replaceChildren(field);
    else {
      row.classList.add("renaming");
      row.prepend(field);
    }
    start();
  }

  rove(box, items, across);
  document.addEventListener("click", (event) => {
    if (menu.id && !box.contains(event.target)) closeMenu();
  });
  document.getElementById("side-chats").addEventListener("scroll", () => closeMenu());
  window.addEventListener("resize", () => closeMenu());

  return { rows, menu, place, keep, more, show, closeMenu, rename };
};
