"use strict";
// The panel beside the chat that a card under a reply opens: a file the turn made (madefiles.js) or the pages the
// reply drew on (activity.js), one at a time, as ChatGPT opens an answer's sources in a sidebar beside it and
// Claude.ai a file or an artifact. A column of its own where the chat is wide and over the chat where it is narrow
// (replypanel.css). Its header, one line, names what it shows and holds what can be done with it; its close button, Esc or a second
// press of the card shuts it and gives that card the focus again.
window.paPanel = (() => {
  const { I, el, iconButton, composing, toBox } = window.paKit;
  // Each chat view's panel, made the first time a card there opens one.
  const panels = new WeakMap();
  let made = 0;

  // The panel of one chat view (`root`, the .chat holding the thread and the composer).
  function of(root) {
    if (panels.has(root)) return panels.get(root);
    const node = el("aside", "reply-panel");
    node.setAttribute("role", "complementary");
    node.id = `reply-panel-${++made}`;
    node.hidden = true;
    const head = el("header", "reply-panel-head");
    const name = el("h2", "reply-panel-name");
    // How long a file is (madefiles.js), and in its place for a moment what a press did.
    const meta = el("p", "reply-panel-meta");
    meta.setAttribute("role", "status");
    const close = iconButton("reply-panel-close", I.x, "", () => shut());
    const tools = el("div", "reply-panel-tools");
    head.append(name, meta, tools, close);
    const body = el("div", "reply-panel-body");
    node.append(head, body);
    root.append(node);
    // The card the panel shows for, and a count that leaves an answer for what is no longer shown unused.
    let card = null,
      shown = 0;

    function away() {
      card?.setAttribute("aria-expanded", "false");
      card = null;
      shown += 1;
      node.hidden = true;
      root.classList.remove("panel-open", "panel-whole");
    }
    function shut() {
      const was = card;
      away();
      if (was?.isConnected) was.focus({ preventScroll: true });
      else if (was) toBox(node);
    }
    // Something is asked at the box, which cannot be seen where the panel lies over the conversation (replypanel.css): the
    // panel goes, and the box takes the keys that were in it.
    function giveWay() {
      if (node.hidden || getComputedStyle(root.querySelector(".chat-dock")).visibility !== "hidden") return;
      const held = node.contains(document.activeElement) || document.activeElement === document.body;
      away();
      if (held) toBox(node);
    }
    // The panel emptied for `opener`, named `label`, a `wide` one for what is drawn to scale: the count that stays current
    // while it shows what `opener` opened, or 0 where `opener` had it open and the press shut it.
    function open(opener, label, wide = false) {
      if (card === opener) {
        shut();
        return 0;
      }
      card?.setAttribute("aria-expanded", "false");
      card = opener;
      const closing = paI18n.t("made.close");
      opener.setAttribute("aria-expanded", "true");
      opener.setAttribute("aria-controls", node.id);
      node.setAttribute("aria-label", label);
      close.setAttribute("aria-label", closing);
      close.title = closing;
      name.textContent = "";
      name.removeAttribute("title");
      meta.textContent = "";
      meta.classList.remove("said");
      body.replaceChildren();
      body.scrollTop = node.scrollTop = 0;
      tools.replaceChildren();
      node.hidden = false;
      root.classList.toggle("panel-wide", wide);
      root.classList.add("panel-open");
      close.focus({ preventScroll: true });
      return ++shown;
    }

    const panel = { name, meta, body, tools, open, shut, giveWay,
      focusClose: () => close.focus({ preventScroll: true }), showing: (mine) => mine === shown };
    panels.set(root, panel);
    return panel;
  }

  // Esc closes the panel of the chat on screen from anywhere in that chat, or with nothing focused (a click on the
  // panel's text focuses nothing); not while the sidebar's drawer is open or a control outside the chat has the focus.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || composing(event) || document.body.classList.contains("side-open")) return;
    const root = [...document.querySelectorAll(".chat.panel-open")].find((one) => !one.closest("[hidden]"));
    if (!root || (event.target !== document.body && !root.contains(event.target))) return;
    panels.get(root).shut();
    event.preventDefault();
  });

  // The panel of the chat view a card under a reply is in; null for a card no longer in one.
  function near(card) {
    const root = card.closest(".chat");
    return root ? of(root) : null;
  }

  return { near };
})();
