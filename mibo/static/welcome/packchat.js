"use strict";
// A character a reply added (engine/packtool.py), in a row under it: its face, its name and what it is like, its licence and
// where it came from, a button that puts it on and one that takes it away again, with the character before it back.
window.paPackChat = (() => {
  const { el, button, outRow, toBox, api, fill } = window.paKit;

  // Its licence, who made it and where it was added from, in a line (Settings › Character too).
  const origin = (one, t) => [one.license ? fill(t.licence, one) : t.noLicence, one.author,
    one.origin && fill(t.from, { address: one.origin })].filter(Boolean).join(" · ");

  // `there`: it was added before this reply, so there is nothing here to undo.
  function row({ id: key, status }) {
    const there = status === "there";
    const t = paI18n.words("characters");
    const node = el("div", "wraps");
    outRow(node, { tile: window.paShown.face(key), name: "" });
    const [name, about] = node.querySelectorAll(".out-name, .out-about");
    const facts = el("span", "out-about");
    about.setAttribute("role", "status");
    about.after(facts);
    const read = () => api(`characters?lang=${encodeURIComponent(paI18n.lang)}`);
    const press = (path, busy) => async (event) => {
      toBox(event.currentTarget);
      for (const one of [use, undo]) one.disabled = true;
      about.textContent = busy;
      try {
        draw(window.paShown.worn(await api(path, { key, lang: paI18n.lang })));
      } catch (error) {
        for (const one of [use, undo]) one.disabled = false;
        about.textContent = t.errors[error.message] || t.errors.generic;
      }
    };
    const use = button("pa-btn pa-btn-sm out-act", t.use, press("character", t.switching));
    const undo = button("pa-btn pa-btn-sm out-act", t.undo, press("characters/remove", t.removing));
    function draw(value) {
      const here = value.characters.find((one) => one.key === key);
      const worn = value.chosen === key;
      if (here) name.textContent = here.name;
      about.textContent = !here ? t.removed : worn ? t.using : here.line;
      facts.textContent = here ? origin(here, t) : "";
      for (const one of [use, undo]) one.disabled = false;
      use.remove();
      undo.remove();
      if (here) node.append(...[!worn && use, !there && undo].filter(Boolean));
    }
    read().then(draw, () => (about.textContent = t.errors.offline));
    return node;
  }

  // In the question before one from an address is added (chatask.js): `lines` as panels/packs.py card() gives them, its text
  // the last; `figure`, the address of its picture to come.
  function shown(lines, figure) {
    const node = el("div", "pack-asked");
    const head = el("div", "pack-new-head");
    const said = el("div", "pack-new-words");
    said.append(...lines.slice(0, -1).map((line) => el("p", "", line)));
    if (figure) {
      const image = Object.assign(el("img", "pack-new-figure"), { alt: "" });
      figure.then((src) => (image.src = src), () => image.remove());
      head.append(image);
    }
    head.append(said);
    node.append(head, paKit.scrolls(el("p", "pack-text", lines.at(-1))));
    return node;
  }

  function decorate(node, item) {
    // One row a character, by its first step: added here, it can be undone however often it was asked for again.
    const added = new Map();
    for (const step of item.trace || []) if (step.tool === "character" && !added.has(step.id)) added.set(step.id, step);
    if (!added.size) return;
    const list = el("div", "out");
    list.append(...[...added.values()].map(row));
    node.append(list);
  }

  return { decorate, origin, shown };
})();
