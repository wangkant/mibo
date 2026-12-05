"use strict";
// What a reply's turn made or changed, shown in the app before it goes anywhere (shell/made.py). Under the reply, a
// quiet chip for each file, its icon and its name; a chip opens the file in a panel beside the chat: a column of its
// own where the chat is wide and over the chat where it is narrow, as chat apps open a file beside the conversation.
// The panel shows the file's text (a page's markup as its text), a document's or a PDF's words, or a picture, and
// holds what can be done with it: a copy saved where the person picks, the file shown in its folder, opened in its
// own program, or put on the clipboard to be pasted into a mail or another chat. Nothing of a file goes into the page
// as markup.
window.paMade = (() => {
  const { I, el, svg, button, iconButton, pressHeaders } = window.paKit;
  // How long a press's result stays beside its button [own choice].
  const TOLD_MS = 4000;
  const UNITS = ["byte", "kilobyte", "megabyte", "gigabyte"];
  const words = () => paI18n.words("made");
  const query = (turn, n) => `turn=${encodeURIComponent(turn)}&n=${n}`;
  // Each chat view's panel, made the first time a chip there opens one.
  const panels = new WeakMap();
  let made = 0;

  // A press from the app's own page with its window's key, as the fold's presses are (activity.js).
  async function press(path, body) {
    const response = await fetch(`/api/${path}`, {
      method: "POST",
      credentials: "same-origin",
      headers: pressHeaders(),
      body: JSON.stringify(body),
    });
    const value = await response.json().catch(() => ({}));
    if (!response.ok || value.error) throw new Error(value.error || "generic");
    return value;
  }

  // 1.2 MB, in the page's language.
  function sizeOf(bytes) {
    let n = bytes,
      unit = 0;
    while (n >= 1024 && unit < UNITS.length - 1) {
      n /= 1024;
      unit += 1;
    }
    return new Intl.NumberFormat(paI18n.locale, { style: "unit", unit: UNITS[unit], unitDisplay: "short",
      maximumFractionDigits: unit ? 1 : 0 }).format(n);
  }

  // The panel of one chat view (`root`, the .chat holding the thread and the composer).
  function panelOf(root) {
    if (panels.has(root)) return panels.get(root);
    const node = el("aside", "made-panel");
    node.setAttribute("role", "complementary");
    node.id = `made-panel-${++made}`;
    node.hidden = true;
    const head = el("header", "made-head");
    const title = el("div", "made-title");
    const name = el("h2", "made-name");
    const meta = el("p", "made-meta");
    title.append(name, meta);
    const close = iconButton("made-close", I.x, "", () => shut());
    head.append(title, close);
    const box = el("div", "made-body");
    const foot = el("footer", "made-actions");
    node.append(head, box, foot);
    root.append(node);
    // The chip the panel shows, and a count that leaves an answer for a file no longer shown unused.
    let shown = null,
      asked = 0;

    function shut() {
      const chip = shown?.chip;
      shown = null;
      asked += 1;
      node.hidden = true;
      root.classList.remove("made-open");
      chip?.setAttribute("aria-expanded", "false");
      if (chip?.isConnected) chip.focus({ preventScroll: true });
    }
    function note(text) {
      box.replaceChildren(el("p", "made-note", text));
    }
    function gone() {
      note(words().gone);
      foot.hidden = true;
    }

    // One of the panel's buttons, with the word its result leaves beside it.
    function action(label, run, className = "pa-btn-secondary") {
      const wrap = el("span", "made-act");
      const told = el("span", "made-told");
      told.setAttribute("role", "status");
      const pressed = button(`pa-btn ${className} pa-btn-sm`, label, async () => {
        pressed.disabled = true;
        const mine = asked;
        try {
          const word = (await run()) || "";
          if (mine !== asked) return;
          told.textContent = word;
          setTimeout(() => {
            if (told.textContent === word) told.textContent = "";
          }, TOLD_MS);
        } catch (error) {
          if (mine !== asked) return;
          if (error.message === "gone") gone();
          else told.textContent = words().failed;
        } finally {
          pressed.disabled = false;
        }
      });
      wrap.append(pressed, told);
      return wrap;
    }
    function actions(view, row) {
      const w = words();
      foot.replaceChildren(
        action(w.save, async () => ((await press("shell/made/save", row)).saved ? w.saved : ""), "pa-btn-primary"),
        action(w.reveal, async () => void (await press("shell/reveal", row))));
      if (view.opens) foot.append(action(w.open, async () => void (await press("shell/made/open", row))));
      if (view.copies) foot.append(action(w.copy, async () => ((await press("shell/made/copy", row)).copied ? w.copied : "")));
      foot.hidden = false;
    }

    function draw(view, row, file, links, mine) {
      const w = words();
      if (!view) return gone();
      meta.textContent = `${w.kinds[view.kind] || w.kinds.other} · ${sizeOf(view.size)}`;
      if (view.lines) box.replaceChildren(el("pre", "made-text", view.lines.join("\n")));
      else if (view.picture) {
        const image = el("img", "made-picture");
        image.alt = file.name;
        box.replaceChildren(image);
        links.picture(`/api/shell/made/picture?${query(row.turn, row.n)}`).then((url) => {
          if (mine === asked) image.src = url;
        }).catch(() => mine === asked && gone());
      } else note(w.noPreview);
      if (view.cut) box.append(el("p", "made-cut", w.cut));
      actions(view, row);
    }

    async function open(chip, turn, file, links) {
      if (shown?.chip === chip) return shut();
      shown?.chip.setAttribute("aria-expanded", "false");
      shown = { chip };
      const mine = ++asked;
      const w = words();
      chip.setAttribute("aria-expanded", "true");
      chip.setAttribute("aria-controls", node.id);
      node.setAttribute("aria-label", w.panel);
      close.setAttribute("aria-label", w.close);
      close.title = w.close;
      name.textContent = file.name;
      name.title = file.path;
      meta.textContent = "";
      box.replaceChildren();
      foot.replaceChildren();
      foot.hidden = true;
      node.hidden = false;
      root.classList.add("made-open");
      close.focus({ preventScroll: true });
      const row = { turn, n: file.n };
      const view = await links.api(`shell/made?${query(turn, file.n)}`).catch(() => null);
      if (mine === asked) draw(view, row, file, links, mine);
    }

    const panel = { open, shut };
    panels.set(root, panel);
    return panel;
  }

  // Esc closes the panel of the chat on screen from anywhere in that chat, or with nothing focused (a click on the
  // file's text focuses nothing); not while the sidebar's drawer is open or a control outside the chat has the focus.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.isComposing || document.body.classList.contains("side-open")) return;
    const root = [...document.querySelectorAll(".chat.made-open")].find((one) => !one.closest("[hidden]"));
    if (root && (event.target === document.body || root.contains(event.target))) panels.get(root).shut();
  });

  // Under a reply whose turn made or changed files: a chip for each one still there, opening it beside the chat.
  // Shown once the list has come; null for a reply that changed no file.
  function chips(item, links = {}) {
    const turn = (item.trace || []).find((step) => step?.tool === "changes")?.what;
    if (!turn || !links.api) return null;
    const row = el("div", "made-chips");
    row.hidden = true;
    links.api(`shell/made/list?turn=${encodeURIComponent(turn)}`).then((view) => {
      for (const file of view.files || []) {
        const chip = button("made-chip", "", () => {
          const root = chip.closest(".chat");
          if (root) panelOf(root).open(chip, turn, file, links);
        });
        chip.title = file.path;
        chip.setAttribute("aria-expanded", "false");
        chip.append(svg(I.file, "i made-chip-icon"), el("span", "made-chip-name", file.name));
        row.append(chip);
      }
      row.hidden = !row.childElementCount;
      if (!row.hidden) links.grew?.();
    }).catch(() => {});
    return row;
  }

  return { chips };
})();
