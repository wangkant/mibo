"use strict";
// The files a reply's turn gave the person (present_files, shell/library.py), shown in the app before they go
// anywhere (shell/made.py). Under the reply, a
// card for each file across the reply's width: an icon block, the file's name, and its type and size under it, as
// Claude.ai draws a file or an artifact under a message. A press opens the file in the panel beside the chat
// (replypanel.js), as chat apps open a file beside the conversation. The panel shows the file's text (a page's markup
// as its text), a document's or a PDF's words, or a picture, and holds what can be done with it: a copy saved where
// the person picks, the file shown in its folder, opened in its own program, or put on the clipboard to be pasted
// into a mail or another chat. Nothing of a file goes into the page as markup.
window.paMade = (() => {
  const { I, el, svg, button, pressHeaders } = window.paKit;
  // How long a press's result stays beside its button [own choice].
  const TOLD_MS = 4000;
  const UNITS = ["byte", "kilobyte", "megabyte", "gigabyte"];
  const words = () => paI18n.words("made");
  const query = (turn, n) => `turn=${encodeURIComponent(turn)}&n=${n}`;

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

  // The file `file` of turn `turn` drawn in `panel` (replypanel.js), while `mine` is what the panel shows.
  function draw(panel, mine, view, turn, file, links) {
    const w = words();
    const row = { turn, n: file.n };
    const note = (text) => panel.body.replaceChildren(el("p", "made-note", text));
    function gone() {
      note(w.gone);
      panel.foot.hidden = true;
    }
    // One of the panel's buttons, with the word its result leaves beside it.
    function action(label, run, className = "pa-btn-secondary") {
      const wrap = el("span", "made-act");
      const told = el("span", "made-told");
      told.setAttribute("role", "status");
      const pressed = button(`pa-btn ${className} pa-btn-sm`, label, async () => {
        pressed.disabled = true;
        try {
          const word = (await run()) || "";
          if (!panel.showing(mine)) return;
          told.textContent = word;
          setTimeout(() => {
            if (told.textContent === word) told.textContent = "";
          }, TOLD_MS);
        } catch (error) {
          if (!panel.showing(mine)) return;
          if (error.message === "gone") gone();
          else told.textContent = w.failed;
        } finally {
          pressed.disabled = false;
        }
      });
      wrap.append(pressed, told);
      return wrap;
    }

    if (!view) return gone();
    // The header: what kind of file, how many slides or pages, its size and when it was last written; under it, the
    // folder it is kept in (the whole path on hover).
    const kind = (view.shows && w.kinds[view.shows]) || w.kinds[view.kind] || w.kinds.other;
    const when = view.modified ? paI18n.t("made.updated", { time: new Intl.DateTimeFormat(paI18n.locale,
      { dateStyle: "medium", timeStyle: "short" }).format(new Date(view.modified * 1000)) }) : "";
    const facts = (count = "") => {
      panel.meta.textContent = [kind, count, sizeOf(view.size), when].filter(Boolean).join(" · ");
    };
    facts();
    if (view.folder) {
      panel.where.textContent = view.folder;
      panel.where.title = file.path;
    }
    const drawn = view.preview && window.paFileView;
    let cut = view.cut;
    if (drawn) cut = view.preview.cut;
    if (drawn && view.shows === "deck") {
      panel.body.replaceChildren(window.paFileView.deck(view.preview));
      facts(paI18n.t("made.slides", { count: view.preview.count }));
    } else if (drawn && view.shows === "pages") {
      panel.body.replaceChildren();
      window.paFileView.pages(view.preview, panel.body, (count) => facts(paI18n.t("made.pages", { count })));
    } else if (drawn && view.shows === "sheets") panel.body.replaceChildren(window.paFileView.sheets(view.preview));
    else if (view.shows === "markdown" && view.lines) {
      // Markdown rendered, and its source a press away, as editors show a Markdown file.
      const shown = el("div");
      const bar = el("div", "fv-bar");
      const choice = el("div", "fv-switch");
      choice.setAttribute("role", "group");
      const asRendered = button("", w.rendered, () => pick(true));
      const asSource = button("", w.source, () => pick(false));
      function pick(rendered) {
        asRendered.setAttribute("aria-pressed", String(rendered));
        asSource.setAttribute("aria-pressed", String(!rendered));
        shown.replaceChildren(rendered ? window.paFileView.markdown(view.lines.join("\n"))
          : el("pre", "made-text", view.lines.join("\n")));
      }
      choice.append(asRendered, asSource);
      bar.append(choice);
      panel.body.replaceChildren(bar, shown);
      pick(true);
    } else if (view.lines) panel.body.replaceChildren(el("pre", "made-text", view.lines.join("\n")));
    else if (view.picture) {
      const image = el("img", "made-picture");
      image.alt = file.name;
      panel.body.replaceChildren(image);
      links.picture(`/api/shell/made/picture?${query(turn, file.n)}`).then((url) => {
        if (panel.showing(mine)) image.src = url;
      }).catch(() => panel.showing(mine) && gone());
    } else note(w.noPreview);
    if (cut) panel.body.append(el("p", "made-cut", w.cut));
    panel.foot.replaceChildren(
      action(w.save, async () => ((await press("shell/made/save", row)).saved ? w.saved : ""), "pa-btn-primary"));
    // A file in the person's own folder can be shown there; the library's copy has no folder of theirs.
    if (view.folder) panel.foot.append(action(w.reveal, async () => void (await press("shell/made/reveal", row))));
    if (view.opens) panel.foot.append(action(w.open, async () => void (await press("shell/made/open", row))));
    if (view.copies) panel.foot.append(action(w.copy, async () => ((await press("shell/made/copy", row)).copied ? w.copied : "")));
    panel.foot.hidden = false;
  }

  // A card's press: the file in the panel beside its chat, or the panel shut where it showed this file already.
  async function open(card, turn, file, links) {
    const panel = window.paPanel.near(card);
    const mine = panel?.open(card, words().panel);
    if (!mine) return;
    panel.name.textContent = file.name;
    panel.name.title = file.path;
    const view = await links.api(`shell/made?${query(turn, file.n)}`).catch(() => null);
    if (panel.showing(mine)) draw(panel, mine, view, turn, file, links);
  }

  // What the card says under the name: the type its name gives ("PPTX") and its size.
  function about(file) {
    const ext = /\.([^.\s]+)$/.exec(file.name)?.[1] || "";
    return [ext.toUpperCase(), sizeOf(file.size)].filter(Boolean).join(" · ");
  }

  // Under a reply whose turn gave the person files: a card for each one still there, opening it beside the chat.
  // Shown once the list has come; null for a reply that gave none.
  function cards(item, links = {}) {
    const turn = (item.trace || []).find((step) => step?.tool === "presented")?.what;
    if (!turn || !links.api) return null;
    const list = el("div", "made-files");
    list.hidden = true;
    links.api(`shell/made/list?turn=${encodeURIComponent(turn)}`).then((view) => {
      for (const file of view.files || []) {
        const card = button("made-card", "", () => open(card, turn, file, links));
        card.title = file.path;
        card.setAttribute("aria-expanded", "false");
        const icon = el("span", "made-card-icon");
        icon.append(svg(I.file));
        const text = el("span", "made-card-text");
        text.append(el("span", "made-card-name", file.name), el("span", "made-card-about", about(file)));
        card.append(icon, text);
        list.append(card);
      }
      list.hidden = !list.childElementCount;
      if (!list.hidden) links.grew?.();
    }).catch(() => {});
    return list;
  }

  return { cards };
})();
