"use strict";
// Settings › Character: the character in use with its face, its name and what it is like, and under a fold the others: Mibo, the packs added (skills/characters.py) and the character a person wrote here before 0.6.0, each
// to put on or take away, the packs Mibo offers, each a press to download, and a pack of one's own from a file, shown whole
// before it is added. Anything else is asked for in the chat (engine/packtool.py).
(() => {
  const KIT = "https://github.com/wangkant/mibo/tree/main/docs/character-kit";
  const MIBO = "mibo";
  const OWN = "custom";
  // VRMC_vrm-1.0 meta.md: the terms a model's file leaves out are these.
  const VRM_ONE = { commercialUsage: "personalNonProfit", modification: "prohibited", creditNotation: "required" };

  window.paSetup.part("character", (kit) => {
    const { el, fill, ctx } = kit;
    const t = kit.words("characters");
    const node = kit.section("character");
    const now = el("div", "setup-option pack-now");
    const more = kit.fold(t.more);
    const list = el("div", "setup-options pack-list");
    const error = kit.errorLine();
    const found = el("div", "pack-found");
    const picker = el("input");
    picker.type = "file";
    picker.accept = ".zip";
    picker.hidden = true;
    const links = el("div", "setup-acts pack-links");
    const pick = kit.button("setup-button-sm", t.fromFile, () => picker.click());
    links.append(pick, picker, kit.link(t.design, KIT, true));
    more.body.append(list, error, found, el("p", "setup-help", t.tell), links);
    node.append(kit.item("characters", kit.group("", now, more.node)));

    let value = null;
    const lang = () => encodeURIComponent(paI18n.lang);

    function draw() {
      const own = value.custom && { ...value.custom, key: OWN, line: value.custom.about.replace(/\s+/g, " ") };
      const all = [...value.characters, ...(own ? [own] : [])];
      const worn = all.find((one) => one.key === value.chosen);
      const words = el("div", "setup-option-words");
      words.append(el("p", "setup-option-name", worn.name));
      if (worn.key !== OWN) words.append(el("p", "setup-option-text", worn.line));
      now.replaceChildren(faceOf(worn), words, kit.icon("check", "setup-icon setup-choice-tick"));
      // Mibo in use stands over the list alone.
      list.replaceChildren(...all.filter((one) => one.key !== MIBO || one !== worn).map(kept), ...value.offered.map(offered));
    }

    const faceOf = (one) => window.paShown.face(one.key === OWN && value.picture ? `own:${value.picture}` : one.figure || one.key, "pack-face");
    // One character's row: its face, its name and line, what it is licensed as, and what can be done with it.
    function row(one, ...tools) {
      const { row: node, words: said, about } = kit.optionRow(one.name, one.line);
      node.classList.add("pack-row");
      node.dataset.key = one.key;
      about.classList.add("pack-line");
      about.hidden = false;
      node.prepend(faceOf(one));
      node.append(...tools);
      if (one.key !== MIBO && one.key !== OWN) {
        const from = el("p", "setup-option-text pack-origin", window.paPackChat.origin(one, t));
        from.title = from.textContent;
        said.append(from);
      }
      return { node, said };
    }

    function kept(one) {
      const worn = one.key === value.chosen;
      const use = worn ? el("span", "pack-using", t.using)
        : kit.button("setup-button-sm", t.use, () => change(use, t.switching, () => ctx.api("character", { key: one.key, lang: paI18n.lang })));
      const off = one.key !== MIBO && kit.iconButton("setup-word-off", "cross", fill(t.remove, one), () => remove(one, off));
      const out = one.key === OWN && kit.button("setup-button-sm", t.export, () => exported(out));
      const made = row(one, ...[out, use, off].filter(Boolean));
      const model = one.key === OWN ? value.model?.meta : one.model;
      if (model) made.said.append(modelAbout(model));
      return made.node;
    }

    function offered(one) {
      const size = fill(t.size, { size: (one.size / 1048576).toLocaleString(paI18n.locale, { maximumFractionDigits: 1 }) });
      const add = kit.button("setup-button-sm", t.add, () =>
        change(add, t.adding, () => ctx.api("characters/add", { key: one.key, lang: paI18n.lang })));
      add.setAttribute("aria-label", `${t.add} ${one.name}`);
      add.title = size;
      return row(one, add).node;
    }

    // A press that changes the characters: its button waits, and the list is drawn as it is then.
    async function change(button, busy, send) {
      error.hidden = true;
      kit.busy(button, true, busy);
      kit.hold(list, true);
      const [at, was] = [[...list.children].findIndex((one) => one.contains(button)), button.textContent];
      try {
        value = window.paShown.worn(await send());
        draw();
        kit.onward(list.children[Math.min(at, list.children.length - 1)]?.querySelector("button"));
        return true;
      } catch (failure) {
        kit.failed(error, failure, t);
        kit.busy(button, false, was);
        return false;
      } finally {
        kit.hold(list, false);
      }
    }

    async function remove(one, off) {
      const sure = await ctx.confirm({ title: fill(t.removeAsk, one), text: one.key === OWN ? t.removeOwn : one.ours ? t.removeOurs : t.removeText,
        ok: t.removeOk, danger: true });
      if (!sure) return off.focus();
      await change(off, undefined, () => ctx.api("characters/remove", { key: one.key, lang: paI18n.lang }));
    }

    async function exported(button) {
      error.hidden = true;
      kit.busy(button, true);
      try {
        const { name: file } = await ctx.api("characters/export", {});
        button.closest(".pack-row").querySelector(".pack-line").textContent = fill(t.exported, { file });
      } catch (failure) {
        kit.failed(error, failure, t);
      }
      kit.busy(button, false);
    }

    // What a 3D model's file says of itself, as plain text: its title, its authors, its licence (a link only when the server
    // found a web address), its terms of commercial use and modification, and the credit it asks for. A term is shown for
    // each value the VRM specification names; any other value is left out.
    function modelAbout(meta) {
      const about = el("div", "pack-model");
      about.append(el("span", "pack-model-title", meta.title || t.modelUntitled));
      const authors = (meta.authors || []).filter(Boolean);
      if (authors.length) {
        const list = new Intl.ListFormat(document.documentElement.lang || "en", { type: "unit" });
        about.append(el("span", "", fill(t.modelBy, { authors: list.format(authors) })));
      }
      if (meta.license) {
        const licence = el("span", "", `${t.modelLicence} `);
        licence.append(meta.licenseLink ? kit.link(meta.license, meta.licenseLink) : meta.license);
        about.append(licence);
      }
      const one = meta.spec === "1.0";
      const terms = one ? { ...VRM_ONE, ...meta.permissions } : meta.permissions || {};
      for (const [term, lines] of Object.entries(paI18n.words("licences").vrm))
        if (Object.hasOwn(lines, terms[term] ?? "")) about.append(el("div", "", lines[terms[term]]));
      if (one ? terms.creditNotation === "required" : meta.credit) about.append(el("span", "", t.modelCredit));
      return about;
    }

    // ---- A pack from a file: read by the app, shown as it is, and added on a press.
    picker.addEventListener("change", async () => {
      const [file] = picker.files;
      picker.value = "";
      if (!file) return;
      error.hidden = true;
      found.replaceChildren();
      kit.busy(pick, true, t.reading);
      try {
        shown(await ctx.api(`characters/read?name=${encodeURIComponent(file.name)}&lang=${lang()}`, file));
      } catch (failure) {
        kit.failed(error, failure, t);
      }
      kit.busy(pick, false, t.fromFile);
    });

    function shown(pack) {
      const box = el("section", "pack-new");
      box.setAttribute("aria-label", pack.name || t.fromFile);
      const head = el("div", "pack-new-head");
      if (pack.picture) head.append(Object.assign(el("img", "pack-new-figure"), { src: pack.picture, alt: "" }));
      const said = el("div", "setup-option-words");
      const title = el("p", "pack-new-name", pack.name);
      title.tabIndex = -1;
      said.append(title, el("p", "setup-option-text", pack.line || ""), el("p", "pack-origin", window.paPackChat.origin(pack, t)));
      head.append(said);
      box.append(head);
      // With something that does not fit, that is what there is to read.
      if (pack.text && !pack.problems.length) box.append(paKit.scrolls(el("p", "pack-text", pack.text)));
      if (pack.problems.length) {
        const wrong = el("ul", "pack-wrong");
        wrong.append(...pack.problems.map((problem) => el("li", "", problem)));
        box.append(el("p", "setup-option-name", t.unfit), wrong);
      }
      if (pack.left.length) box.append(el("p", "setup-option-text", fill(t.left, { files: pack.left.slice(0, 5).join(", ") })));
      const failed = kit.errorLine();
      const acts = el("div", "pack-acts");
      const close = () => {
        found.replaceChildren();
        pick.focus();
      };
      const add = kit.button("setup-button-primary", t.add, async () => {
        failed.hidden = true;
        kit.busy(add, true, t.checking);
        try {
          value = window.paShown.worn(await ctx.api("characters/keep", { token: pack.token, lang: paI18n.lang }));
          draw();
          found.replaceChildren();
          list.querySelector(`[data-key="${CSS.escape(pack.key)}"] button`).focus();
        } catch (failure) {
          kit.failed(failed, failure, t);
          kit.busy(add, false, t.add);
        }
      });
      acts.append(...(pack.problems.length ? [] : [add]), kit.button("", t.cancel, close));
      box.append(failed, acts);
      found.replaceChildren(box);
      title.focus({ preventScroll: true });
      box.scrollIntoView({ block: "nearest" });
    }

    async function show() {
      error.hidden = true;
      try {
        value = await ctx.api(`characters?lang=${lang()}`);
        draw();
      } catch (failure) {
        more.node.open = true;
        kit.failed(error, failure, t);
      }
    }

    return { node, show };
  });
})();
