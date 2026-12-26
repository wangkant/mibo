"use strict";
// The composer's "+": a menu, opening upward, of what can go with a message (pictures and files, a
// screenshot, the window that was in front as the keys brought the small chat up, the clipboard), and a temporary chat. An
// entry shows only when it can work (GET /api/compose, panels/compose.py); what the message needs, the web or this computer,
// the character decides from its words. The composer
// (chatcompose.js) makes one of these per chat view.
window.paPlus = (() => {
  // Clipboard text up to this long goes into the box as a quote; longer, it is attached as a text file.
  const QUOTE_MAX = 600;
  // Facts asked when the menu opens: drawn from the last ones if the answer is slower than this.
  const FACTS_WAIT_MS = 300;
  const { el, svg, iconButton, hostOf, placeAbove, rove, composing } = window.paKit;
  const I = {
    plus: window.paKit.I.plus,
    clip: '<path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/>',
    shot: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><rect x="7" y="8" width="10" height="8" rx="1"/>',
    front: '<rect x="8" y="8" width="13" height="12" rx="2"/><path d="M8 12h13"/><path d="M4.5 16H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v.5"/>',
    page: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M2 9h20M6 6.5h.01M9 6.5h.01"/>',
    board: '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>',
    globe: window.paKit.I.globe,
    monitor: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
    check: window.paKit.I.seen,
    x: window.paKit.I.x,
    ghost: window.paKit.I.ghost,
  };
  // What a choice for a message is called, and its icon: those a draft or a message kept by a version before 0.6.0 holds.
  const CHOICES = { search_off: ["searchOff", "globe"], computer: ["computer", "monitor"] };

  const fileOf = (base64, name, type) => {
    const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    return new File([bytes], name, { type });
  };

  // A page a version before 0.6.0 attached: its title and site, as a chip like a file's.
  function pageChip(item, tag = "div") {
    const chip = el(tag, "att att-file att-page");
    const icon = el("span", "att-icon");
    icon.append(svg(I.page));
    const words = el("span", "att-words");
    words.append(el("span", "att-name", item.title || hostOf(item.url)), el("span", "att-size", hostOf(item.url)));
    chip.append(icon, words);
    chip.title = item.url;
    return chip;
  }

  // Each box's, by the box (compact.js).
  const boxes = new WeakMap();

  function create(env) {
    const { ctx } = env;
    const words = () => paI18n.words("plus");
    const say = (key) => words()[key];
    // The choices a draft kept them in brought back.
    const chosen = new Set();
    let facts = {};
    let open = false;

    const wrap = el("div", "plus-wrap");
    const button = el("button", "chat-attach");
    button.type = "button";
    button.append(svg(I.plus));
    button.setAttribute("aria-haspopup", "menu");
    button.setAttribute("aria-expanded", "false");
    const menu = el("div", "side-menu plus-menu");
    menu.setAttribute("role", "menu");
    menu.hidden = true;
    wrap.append(button, menu);
    const chips = el("div", "plus-chips");
    const offers = el("div", "plus-offers");
    offers.hidden = true;

    // ---- What can work now
    // As the menu opens, the screenshot is got ready too (it takes seconds to start).
    async function readFacts(opening = false) {
      try {
        facts = await ctx.api(opening ? "compose?warm=1" : "compose");
        env.told(facts);
      } catch {
        // Not answering: the menu offers what needs nothing from the app.
      }
      return facts;
    }
    readFacts();

    function entry(icon, label, run, { checked = null } = {}) {
      const node = el("button", "side-menu-item plus-item");
      node.type = "button";
      node.setAttribute("role", checked === null ? "menuitem" : "menuitemcheckbox");
      if (checked !== null) node.setAttribute("aria-checked", String(checked));
      const text = el("span", "plus-text");
      text.append(el("span", "plus-label", label));
      node.append(svg(icon), text);
      if (checked) node.append(svg(I.check));
      node.classList.toggle("on", Boolean(checked));
      node.addEventListener("click", (event) => {
        event.stopPropagation();
        run();
      });
      return node;
    }

    function entries() {
      if (!env.configured()) return [];
      const list = [entry(I.clip, say("files"), () => (close(true), env.pick()))];
      if (facts.capture) list.push(entry(I.shot, say("shot"), () => (close(true), shoot())));
      if (facts.window) list.push(entry(I.front, say("window"), () => (close(true), takeWindow())));
      if (facts.clipboard) list.push(entry(I.board, say("clip"), () => (close(true), paste())));
      // A chat that neither reads nor keeps memory, opened in this one's place; ticked in one, it goes back to the
      // main chat (chat.js).
      list.push(entry(I.ghost, say("private"), () => (close(), env.setPrivate(!env.private())), { checked: env.private() }));
      return list;
    }

    function draw(list) {
      menu.replaceChildren(...list);
      place();
    }
    // From the "+", its left edge on the button's (kit.js placeAbove); only a window shorter than the menu makes it
    // scroll.
    const place = () => {
      placeAbove(menu, button, wrap);
    };
    const items = () => [...menu.querySelectorAll(".plus-item")];

    async function show(fromKeys = false) {
      if (open) return;
      open = true;
      button.setAttribute("aria-expanded", "true");
      wrap.classList.add("open");
      const asked = readFacts(true);
      await Promise.race([asked, new Promise((done) => setTimeout(done, FACTS_WAIT_MS))]);
      if (!open) return;
      menu.hidden = false;
      const shown = JSON.stringify(facts);
      draw(entries());
      if (fromKeys) items()[0]?.focus();
      // On a slow computer what can work now comes later than that: the same list is drawn again with it.
      const top = menu.firstElementChild;
      await asked;
      if (!open || JSON.stringify(facts) === shown || menu.firstElementChild !== top) return;
      const held = menu.contains(document.activeElement) && document.activeElement.textContent;
      draw(entries());
      if (held) (items().find((one) => one.textContent === held) || items()[0])?.focus();
    }
    function close(focusBack = false) {
      if (!open) return;
      open = false;
      menu.hidden = true;
      wrap.classList.remove("open");
      button.setAttribute("aria-expanded", "false");
      if (focusBack) button.focus();
    }


    // Opened from the keyboard (a click with no pointer), the first entry takes the focus.
    button.addEventListener("click", (event) => (open ? close() : show(event.detail === 0)));
    button.addEventListener("keydown", (event) => {
      if ((event.key === "ArrowUp" || event.key === "ArrowDown") && !open) {
        event.preventDefault();
        show(true);
      }
    });
    rove(menu, items);
    menu.addEventListener("keydown", (event) => {
      if (event.key === "Tab") close();
    });
    const outside = (event) => {
      if (open && !wrap.contains(event.target)) close();
    };
    const keys = (event) => {
      if (event.key === "Escape" && open && !composing(event)) {
        event.preventDefault();
        event.stopPropagation();
        close(true);
      }
    };
    const resized = () => close();
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("keydown", keys, true);
    addEventListener("resize", resized);

    // ---- The entries
    async function shoot(from = "compose/capture") {
      try {
        const value = await ctx.api(from, { lang: ctx.lang });
        if (value.picture) env.attach([fileOf(value.picture, say("shotName"), "image/png")]);
        else env.input.focus();
      } catch {
        env.refuse(say("shotFailed"));
      }
    }
    const takeWindow = () => shoot("compose/window");
    async function paste() {
      try {
        const value = await ctx.api("compose/clipboard");
        if (value.kind === "picture") env.attach([fileOf(value.picture, say("clipPictureName"), "image/png")]);
        else if (value.kind === "text" && value.text.trim()) {
          if (value.text.length > QUOTE_MAX) env.attach([new File([value.text], say("clipName"), { type: "text/plain" })]);
          else env.quote(value.text);
        } else env.refuse(say("clipEmpty"));
      } catch {
        env.refuse(say("failed"));
      }
    }
    async function bringFind() {
      // A first find waits for the sources to be read.
      const looking = setTimeout(() => env.flash(paI18n.t("activity.live.pick")), 700);
      try {
        const value = await ctx.api("compose/recommend", {});
        clearTimeout(looking);
        if (!value.count) env.flash(say("noFind"));
        env.refresh();
      } catch {
        clearTimeout(looking);
        env.refuse(say("failed"));
      }
    }
    // ---- Over the text, as the keys brought the small chat up: the window that was in front and what is on the
    // clipboard. Each goes with a press, which reads it, and all with the message.
    async function offer(on) {
      if (on) await readFacts();
      const one = (label, run) => {
        const node = el("button", "plus-offer");
        node.type = "button";
        node.title = say("offer").replace("{what}", label);
        node.setAttribute("aria-label", node.title);
        node.append(svg(I.plus), el("span", "", label));
        node.addEventListener("click", () => {
          node.remove();
          offers.hidden = !offers.firstChild;
          env.input.focus();
          run();
        });
        return node;
      };
      const ready = on && env.configured();
      offers.replaceChildren(
        ...(ready && facts.window ? [one(say("window"), takeWindow)] : []),
        ...(ready && facts.clipboard ? [one(say(facts.clipboard === "text" ? "clipText" : "clipPicture"), paste)] : []),
      );
      offers.hidden = !offers.firstChild;
    }
    // ---- The chips beside the "+": one row, each with its cross
    function chip(icon, label, remove) {
      const node = el("span", "plus-chip");
      node.append(svg(icon), el("span", "plus-chip-text", label));
      node.append(iconButton("plus-chip-x", I.x, say("remove").replace("{what}", label), () => {
        remove();
        paint();
        env.input.focus();
      }));
      return node;
    }
    function paint() {
      const list = [];
      for (const [choice, [key, icon]] of Object.entries(CHOICES))
        if (chosen.has(choice)) list.push(chip(I[icon], say(key), () => chosen.delete(choice)));
      chips.replaceChildren(...list);
      chips.hidden = !list.length;
    }

    const made = {
      button: wrap,
      chips,
      offers,
      offer,
      render() {
        button.setAttribute("aria-label", say("open"));
        button.title = say("open");
        paint();
        if (open) draw(entries());
      },
      find: bringFind,
      // Read again: Settings may have changed the permission mode.
      refresh: readFacts,
      get chosen() {
        return [...chosen];
      },
      // The choices for the message being sent; the chips go with it.
      take() {
        const list = [...chosen];
        chosen.clear();
        paint();
        offer(false);
        return list;
      },
      // A message's choices back for the next one (chatcompose.js restore).
      put(list) {
        for (const choice of list) if (CHOICES[choice]) chosen.add(choice);
        paint();
      },
      // A sent message's choices, quietly under it.
      sent(list) {
        const row = el("div", "me-choices");
        for (const choice of list) {
          const [key, icon] = CHOICES[choice] || [];
          if (!key) continue;
          const tag = el("span", "me-choice");
          tag.append(svg(I[icon]), el("span", "", say(key)));
          row.append(tag);
        }
        return row;
      },
      drop() {
        document.removeEventListener("pointerdown", outside, true);
        document.removeEventListener("keydown", keys, true);
        removeEventListener("resize", resized);
      },
    };
    boxes.set(env.input, made);
    return made;
  }

  return { create, pageChip, of: (input) => boxes.get(input) };
})();
