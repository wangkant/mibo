"use strict";
// The files a reply's turn gave the person (present_files, shell/library.py), shown in the app before they go
// anywhere (shell/made.py). Under the reply, a picture as it is (madepictures.js) and a line for each other file: its first
// page or the sign of its kind (filetile.js), its name, and its pages, or its type and size. A press opens the
// file in the panel beside the chat (replypanel.js), as chat apps open a file beside the conversation; at the line's end
// two more put it into the Downloads folder and show it in its folder. The panel shows the file's text (a page's markup
// as its text), a document's words, a PDF's pages where the webview has a PDF viewer and its words where not, or a picture; its header holds the same two, opens the file in its own
// program, and has the rest in a menu. A file made here is in no folder of theirs until one of these takes it there: it
// is put into Downloads first, so that what they change in a program is never a copy they cannot find. What a press did
// is said for a moment beside the file's name. Nothing of a file goes into the page as markup.
window.paMade = (() => {
  const { I, el, button, svg, iconButton, pressHeaders, outRow, placeBelow, rove, toBox, file: fetched, files: { sizeOf } } = window.paKit;
  // How long a press's result stays [own choice].
  const TOLD_MS = 4000;
  // As many files as a reply shows at first, and how many more than these are worth folding [own choice].
  const SHOWN = 4;
  const SPARE = 1;
  // What a refused press says beyond that it could not finish, by its code (panels/pdfcopy.py).
  const REFUSED = { pdf_parts: "pdfParts", pdf_browser: "pdfBrowser" };
  const words = () => paI18n.words("made");
  const query = (turn, n) => `turn=${encodeURIComponent(turn)}&n=${n}`;
  const picturePath = (turn, file) => `/api/shell/made/picture?${query(turn, file.n)}`;
  const deckBytes = (turn, file) => fetched(`/api/shell/made/deck?${query(turn, file.n)}`, "arrayBuffer");
  const pdfBytes = (turn, file) => fetched(`/api/shell/made/pages?${query(turn, file.n)}`, "arrayBuffer");
  // What the ways to a file's bytes say of one that is no longer there (app.js picture, kit.js file).
  const GONE = /^(picture|file)_gone$/;
  const inFinder = /Mac/.test(navigator.platform);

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

  // What `path` does with `file`; the word for it where that put the file into the Downloads folder, with its name there
  // where another file had its own. One that was kept here alone is theirs there from then on (`folder`), by that name.
  async function take(path, turn, file) {
    const { saved, name, folder } = await press(`shell/made/${path}`, { turn, n: file.n });
    if (!saved) return "";
    const told = name === file.name ? words().downloaded : paI18n.t("made.downloadedAs", { name });
    if (folder) Object.assign(file, { place: folder, name });
    return told;
  }

  // A press that says what came of it through `told(word, stays)`; a file gone meanwhile goes to `gone()`.
  function doing(run, { told, gone }) {
    return async (event) => {
      const pressed = event.currentTarget;
      if (pressed.getAttribute("aria-disabled") === "true") return;
      pressed.setAttribute("aria-disabled", "true");
      try {
        told((await run()) || "");
      } catch (error) {
        if (error.message === "gone") gone();
        else told(words()[REFUSED[error.message] || "failed"], error.message in REFUSED);
      } finally {
        pressed.removeAttribute("aria-disabled");
      }
    };
  }
  // Words put in a place for a moment, by `put(word)`; "" takes them away.
  function saying(put) {
    let timer = 0;
    return (word, stays = false) => {
      clearTimeout(timer);
      put(word);
      if (word && !stays) timer = setTimeout(() => put(""), TOLD_MS);
    };
  }

  // The two a row and the panel both have.
  function takes(turn, file, ends) {
    const w = words();
    const one = (cls, icon, label, run) => {
      const node = iconButton(`icon-btn made-do ${cls}`, icon, label, doing(run, ends));
      node.setAttribute("aria-label", `${label}: ${file.name}`);
      return node;
    };
    return [
      one("made-get", I.download, w.download, () => take("download", turn, file)),
      one("made-show", I.folder, inFinder ? w.revealMac : w.reveal, () => take("reveal", turn, file)),
    ];
  }

  let menu = null;
  function closeMenu(focusBack = false) {
    if (!menu) return;
    const { node, from } = menu;
    menu = null;
    node.remove();
    from.setAttribute("aria-expanded", "false");
    if (focusBack) from.focus();
  }
  // The panel's quieter presses, [icon, label, press] each, under its "more" button.
  function openMenu(from, entries) {
    const node = el("div", "side-menu made-menu");
    node.setAttribute("role", "menu");
    for (const [icon, label, run] of entries) {
      const item = button("side-menu-item", "", () => {
        closeMenu(true);
        run({ currentTarget: from });
      });
      item.setAttribute("role", "menuitem");
      item.append(svg(icon, ""), el("span", "", label));
      node.append(item);
    }
    document.body.append(node);
    menu = { node, from };
    from.setAttribute("aria-expanded", "true");
    rove(node, () => [...node.children]);
    node.addEventListener("keydown", (event) => {
      if (event.key === "Tab") closeMenu(true);
      if (event.key !== "Escape") return;
      event.stopPropagation();
      closeMenu(true);
    });
    placeBelow(node, from);
    node.firstChild.focus();
  }
  document.addEventListener("click", (event) => {
    if (menu && !menu.node.contains(event.target) && !menu.from.contains(event.target)) closeMenu();
  });
  window.addEventListener("resize", () => closeMenu());

  // The file `file` of turn `turn` drawn in `panel` (replypanel.js), while `mine` is what the panel shows.
  function draw(panel, mine, view, turn, file, links, left) {
    const w = words();
    const row = { turn, n: file.n };
    const note = (text) => panel.body.replaceChildren(el("p", "made-note", text));
    function gone() {
      left();
      if (!panel.showing(mine)) return;
      note(w.gone);
      panel.meta.textContent = "";
      panel.tools.replaceChildren();
      panel.focusClose();
    }
    if (view.failed) return view.failed === "gone" ? gone() : note(w.failed);
    // The header: its name, its folder on hover, and how many slides or pages, or its size; what a press did in the place
    // of that.
    let fact = sizeOf(view.size);
    const told = saying((word) => {
      if (!panel.showing(mine)) return;
      panel.name.textContent = file.name;
      panel.name.title = file.place || w.keptHere;
      panel.meta.textContent = word || fact;
      panel.meta.classList.toggle("said", Boolean(word));
    });
    const facts = (count) => {
      fact = count;
      told("");
    };
    Object.assign(file, { place: view.folder, name: view.name });
    told("");
    const drawn = view.preview && window.paFileView;
    // A PDF's pages are drawn by the webview's own viewer (HTML's navigator.pdfViewerEnabled): Qt's on Linux has it once
    // plugins are on (qtwindow.pdf_viewer).
    const pages = view.shows === "pdf" && navigator.pdfViewerEnabled;
    let cut = view.cut && !pages;
    if (drawn) cut = view.preview.cut;
    if (drawn && view.shows === "deck") {
      const words = () => panel.body.replaceChildren(el("pre", "made-text", (view.lines || []).join("\n")));
      panel.body.replaceChildren();
      deckBytes(turn, file).then((bytes) => {
        if (!panel.showing(mine)) return;
        panel.body.replaceChildren(window.paFileView.deck(bytes, file.name, { failed: words, counted: (count, long) => {
          facts(paI18n.t("made.slides", { count }));
          if (long) panel.body.append(el("p", "made-cut", w.cut));
        } }));
      }).catch(() => panel.showing(mine) && words());
    } else if (drawn && view.shows === "pages") {
      panel.body.replaceChildren();
      window.paFileView.pages(view.preview, panel.body, (count) => facts(paI18n.t("made.pages", { count })));
    } else if (drawn && view.shows === "sheets") panel.body.replaceChildren(window.paFileView.sheets(view.preview));
    else if (pages) {
      const words = () => panel.body.replaceChildren(view.lines ? el("pre", "made-text", view.lines.join("\n")) : el("p", "made-note", w.noPreview));
      panel.body.replaceChildren();
      pdfBytes(turn, file).then((bytes) => panel.showing(mine) && panel.body.replaceChildren(window.paFileView.pdf(bytes, file.name)))
        .catch(() => panel.showing(mine) && words());
    }
    // Drawn as it reads or looks, and its source a press away, as editors show a Markdown file.
    function twoWays(drawing) {
      const shown = el("div");
      const bar = el("div", "fv-bar");
      const choice = el("div", "fv-switch");
      choice.setAttribute("role", "group");
      const asRendered = button("", w.rendered, () => pick(true));
      const asSource = button("", w.source, () => pick(false));
      function pick(rendered) {
        asRendered.setAttribute("aria-pressed", String(rendered));
        asSource.setAttribute("aria-pressed", String(!rendered));
        shown.replaceChildren(rendered ? drawing() : el("pre", "made-text", view.lines.join("\n")));
      }
      choice.append(asRendered, asSource);
      bar.append(choice);
      panel.body.replaceChildren(bar, shown);
      pick(true);
    }
    const picture = () => window.paMadePictures.large({ ...file, picture: view.picture }, picturePath(turn, file), links,
      panel.body.closest(".chat"), (error) => {
        if (!panel.showing(mine)) return;
        if (GONE.test(error.message)) gone();
        else note(paI18n.words("pictures").broken);
      });
    if (view.picture) {
      facts(`${Math.round(view.picture.w)} × ${Math.round(view.picture.h)}`);
      if (view.lines) twoWays(picture);
      else panel.body.replaceChildren(picture());
    } else if (view.shows === "markdown" && view.lines) twoWays(() => window.paFileView.markdown(view.lines.join("\n")));
    else if (!drawn && !pages && view.lines) panel.body.replaceChildren(el("pre", "made-text", view.lines.join("\n")));
    else if (!drawn && !pages) note(view.kind === "picture" ? paI18n.words("pictures").large : w.noPreview);
    if (cut) panel.body.append(el("p", "made-cut", w.cut));
    const ends = { told, gone };
    // A dialog or a printing takes a while: the panel says so meanwhile.
    const saves = (path, meanwhile = "") => doing(async () => {
      told(meanwhile, true);
      return (await press(path, row)).saved ? w.saved : "";
    }, ends);
    const [get, show] = takes(turn, file, ends);
    const rest = [[I.save, w.saveAs, saves("shell/made/save")]];
    if (drawn && (view.shows === "deck" || view.shows === "pages")) rest.push([I.file, w.pdf, saves("shell/made/pdf", w.saving)]);
    if (view.copies)
      rest.push([I.copy, w.copy, doing(async () => ((await press("shell/made/copy", row)).copied ? w.copied : ""), ends)]);
    const more = iconButton("icon-btn made-more", I.more, w.more, () => {
      if (menu) closeMenu();
      else if (more.getAttribute("aria-disabled") !== "true") openMenu(more, rest);
    });
    more.setAttribute("aria-haspopup", "menu");
    more.setAttribute("aria-expanded", "false");
    const tools = [get, show, more];
    if (view.opens) {
      tools.unshift(iconButton("icon-btn made-open", I.open,
        view.program ? paI18n.t("made.openIn", { program: view.program }) : w.open,
        doing(() => take("open", turn, file), ends)));
    }
    panel.tools.replaceChildren(...tools);
  }

  // A card's press: the file in the panel beside its chat, or the panel shut where it showed this file already.
  // `left()` draws the card as one whose file is gone.
  async function open(card, turn, file, links, left) {
    closeMenu();
    const panel = window.paPanel.near(card);
    const mine = panel?.open(card, words().panel, true);
    if (!mine) return;
    panel.name.textContent = file.name;
    panel.name.title = file.path || file.name;
    const view = await links.api(`shell/made?${query(turn, file.n)}`).catch((error) => ({ failed: error.message }));
    if (panel.showing(mine)) draw(panel, mine, view, turn, file, links, left);
  }

  // What the card says beside the name, until its pages are counted: the type its name gives ("PPTX") and its size, and of
  // a picture that cannot be seen why.
  function about(file) {
    const ext = /\.([^.\s]+)$/.exec(file.name)?.[1] || "";
    return [ext.toUpperCase(), sizeOf(file.size), file.unseen && paI18n.words("pictures")[file.unseen]].filter(Boolean).join(" · ");
  }

  const thumb = (tile) => (tile.classList.add("out-thumb"), tile);
  // One file's row: the press that opens it beside the chat, and the two that take it further. One moved or deleted
  // since keeps its name and says so.
  function fileRow(turn, file, links, heard) {
    const node = el("div", "made-row");
    function left() {
      if (node.contains(document.activeElement)) toBox(node);
      node.replaceChildren(outRow(el("div", "made-gone"), { tile: thumb(window.paFileTile(file.name)), name: file.name, about: words().gone }));
    }
    if (file.gone) {
      left();
      return node;
    }
    const card = button("made-card", "", () => open(card, turn, file, links, left));
    card.title = file.path || file.name;
    card.setAttribute("aria-expanded", "false");
    outRow(card, { tile: thumb(window.paFileTile(file.name)), name: file.name, about: about(file) });
    card.classList.toggle("wraps", Boolean(file.unseen));
    const line = card.querySelector(".out-about");
    let pages = "";
    const told = saying((word) => {
      card.querySelector(".out-name").textContent = file.name;
      line.classList.toggle("said", Boolean(word));
      heard.textContent = word;
      line.textContent = word || pages || about(file);
    });
    if (/\.(pptx|docx)$/i.test(file.name))
      window.paMadePictures.first(card, () => links.api(`shell/made/first?${query(turn, file.n)}`), (count) => {
        pages = count;
        told("");
      }, () => deckBytes(turn, file));
    node.append(card, ...takes(turn, file, { told, gone: () => (heard.textContent = words().gone, left()) }));
    return node;
  }

  // Under a picture its name, which gives way to what a press did, and the two presses.
  function pictureFoot(turn, file, heard, gone) {
    const foot = el("figcaption", "made-pic-foot");
    const name = el("span", "made-pic-name", file.name);
    name.title = file.path || file.name;
    const told = saying((word) => {
      heard.textContent = word;
      name.textContent = word || file.name;
    });
    foot.append(name, ...takes(turn, file, { told, gone }));
    return foot;
  }

  // Under a reply whose turn gave the person files: its pictures as they are, a row for each other one, the first few
  // where there are many. Shown once the list has come; null for a reply that gave none. `given`: when the list has come,
  // and what takes it away once the turn is undone (activity.js changes).
  function cards(item, links = {}) {
    const turn = (item.trace || []).find((step) => step?.tool === "presented")?.what;
    if (!turn || !links.api) return null;
    const list = el("div", "out made-files");
    list.hidden = true;
    list.given = { away: () => void (list.hidden = true) };
    list.given.come = links.api(`shell/made/list?turn=${encodeURIComponent(turn)}`).then((view) => {
      const files = view.files || [];
      if (!files.length) return;
      const heard = el("p", "chat-sr");
      heard.setAttribute("role", "status");
      const pictures = files.filter((file) => file.picture);
      const row = (file, why) => fileRow(turn, { ...file, ...why }, links, heard);
      if (pictures.length) list.append(window.paMadePictures.gallery(pictures, links, (file) => {
        let node = null;
        // A row in the place of a picture that is not to be seen.
        const instead = (why) => {
          const put = row(file, why);
          if (node.contains(document.activeElement)) toBox(node);
          node.replaceWith(put);
        };
        const left = () => {
          heard.textContent = words().gone;
          instead({ gone: true });
        };
        return {
          path: picturePath(turn, file),
          open: (press) => open(press, turn, file, links, left),
          failed: (error) => instead(GONE.test(error.message) ? { gone: true } : { unseen: "broken" }),
          foot: (figure) => ((node = figure), pictureFoot(turn, file, heard, left)),
        };
      }));
      const rows = files.filter((file) => !file.picture).map((file) => row(file));
      const box = el("div", "made-list");
      box.append(...rows);
      if (rows.length) list.append(box);
      if (rows.length > SHOWN + SPARE) {
        const rest = rows.slice(SHOWN);
        for (const row of rest) row.hidden = true;
        const all = button("pa-btn pa-btn-sm made-all", paI18n.t("made.showAll", { count: rows.length }), () => {
          for (const row of rest) row.hidden = false;
          all.remove();
          rest[0].querySelector("button")?.focus({ preventScroll: true });
          links.grew?.();
        });
        box.append(all);
      }
      list.append(heard);
      list.hidden = false;
      links.grew?.();
    }).catch(() => {});
    return list;
  }

  return { cards };
})();
