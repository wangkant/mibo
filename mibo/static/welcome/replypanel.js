"use strict";
// The panel beside the chat that a card under a reply opens: a file the turn made (madefiles.js) or the pages the
// reply drew on (activity.js), one at a time, as ChatGPT opens an answer's sources in a sidebar beside it and
// Claude.ai a file or an artifact. A column of its own where the chat is wide and over the chat where it is narrow
// (replypanel.css). Its header names what it shows; its close button, Esc or a second press of the card shuts it and
// gives that card the focus again.
window.paPanel = (() => {
  const { I, el, iconButton, composing } = window.paKit;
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
    const title = el("div", "reply-panel-title");
    const name = el("h2", "reply-panel-name");
    const meta = el("p", "reply-panel-meta");
    // Where a file is kept (madefiles.js); empty for what has no place.
    const where = el("p", "reply-panel-place");
    title.append(name, meta, where);
    const close = iconButton("reply-panel-close", I.x, "", () => shut());
    head.append(title, close);
    const body = el("div", "reply-panel-body");
    const foot = el("footer", "reply-panel-actions");
    node.append(head, body, foot);
    root.append(node);
    // The card the panel shows for, and a count that leaves an answer for what is no longer shown unused.
    let card = null,
      shown = 0;

    function shut() {
      const was = card;
      card = null;
      shown += 1;
      node.hidden = true;
      root.classList.remove("panel-open");
      was?.setAttribute("aria-expanded", "false");
      if (was?.isConnected) was.focus({ preventScroll: true });
    }
    // The panel emptied for `opener`, named `label`: the count that stays current while it shows what `opener` opened,
    // or 0 where `opener` had it open and the press shut it.
    function open(opener, label) {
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
      where.textContent = "";
      where.removeAttribute("title");
      body.replaceChildren();
      body.scrollTop = 0;
      foot.replaceChildren();
      foot.hidden = true;
      node.hidden = false;
      root.classList.add("panel-open");
      close.focus({ preventScroll: true });
      return ++shown;
    }

    const panel = { name, meta, where, body, foot, open, shut, showing: (mine) => mine === shown };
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
