"use strict";
// The character picker of Settings: Mibo, GPT, DeepSeek and Claude, and a fifth of the person's own. A character is
// its name, its personality and its figure at once: choosing one sets all three (POST /api/character) and the sidebar
// follows.
// The fifth opens a small form: a name, the personality in the person's own words, a
// picture that is its face in the chat, and a 3D model from a VRM file (POST /api/vrm, panels/vrm.py), shown with
// what its file says of it; without one, on the desktop it is Mibo.
//
//   const picker = paCharacters.mount(node, ctx);
//   picker.value     the GET /api/characters answer as last read ({ chosen, set, name, figure, characters, custom, ... })
// It needs characters.css and app.js's ctx (api, bodyOf, picture, bytes, setFigure, refreshFigure, changed).
window.paCharacters = (() => {
  const CUSTOM = "custom";
  const TICK = "M5 12.5l4.2 4.2L19 7";
  const PLUS = "M12 5v14M5 12h14";
  const PENCIL = "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z";
  // VRMC_vrm-1.0 meta.md: the terms a model's file leaves out are these.
  const VRM_ONE = { commercialUsage: "personalNonProfit", modification: "prohibited", creditNotation: "required" };

  const { el, strokes } = paKit;

  function mount(node, ctx) {
    const t = paI18n.words("characters");
    const say = (error) => t.errors[error?.message] || t.errors.generic;
    const root = el("div", "pac");
    // Every character on the page's bright surface, one's own at the end, and its form under them there.
    const cast = el("div", "pac-cast");
    const formBox = el("div", "pac-form-box");
    cast.append(formBox);
    const error = el("div", "setup-note");
    error.setAttribute("role", "alert");
    error.hidden = true;
    root.append(cast, error);
    node.replaceChildren(root);
    // Each card by its key, kept while its character is drawn, so it keeps the focus and grows as it is chosen.
    const cards = new Map();

    let value = null;
    let busy = "";
    // The form while open: what is typed, and a picture and a model picked but not yet sent
    // (a File), or "remove" for the one there to go.
    let form = null;
    let pictureUrl = "";
    // How many models were imported or removed here: the figure is drawn anew after each.
    let figures = 0;

    async function load() {
      try {
        value = await ctx.api("characters");
      } catch (failure) {
        return fail(failure);
      }
      await loadPicture();
      draw();
    }

    // The picture there is, as a blob: it is behind the page's token.
    async function loadPicture() {
      if (pictureUrl) URL.revokeObjectURL(pictureUrl);
      pictureUrl = "";
      if (value?.picture) pictureUrl = await ctx.picture("/api/avatar").catch(() => "");
    }

    function fail(failure) {
      error.textContent = say(failure);
      error.hidden = false;
    }

    // The answer of a change: the sidebar and the pet follow, then whoever mounted this.
    async function changed(answer) {
      value = answer;
      ctx.setFigure?.(answer.figure);
      await ctx.changed?.();
    }

    async function choose(key) {
      if (busy) return;
      error.hidden = true;
      busy = key;
      draw();
      try {
        await changed(await ctx.api("character", { key }));
        form = null;
      } catch (failure) {
        fail(failure);
      } finally {
        busy = "";
        draw();
      }
    }

    // One button: the figure standing on the surface's edge, its name and a line about it. Drawn anew only when what it
    // shows has changed.
    function card(key, name, stand, press) {
      let made = cards.get(key);
      const shows = `${name}\n${stand.key}`;
      if (made?.shows === shows) return made;
      const button = el("button", "pac-card");
      button.type = "button";
      const place = el("span", "pac-stand");
      place.append(stand.draw());
      const called = el("span", "pac-name", name);
      called.append(strokes(TICK, "pac-tick"));
      const line = el("span", "pac-line");
      button.append(place, called, line);
      button.addEventListener("click", press);
      const wrap = el("div", "pac-wrap");
      wrap.append(button);
      if (made) made.wrap.replaceWith(wrap);
      else formBox.before(wrap);
      made = { shows, wrap, button, line };
      cards.set(key, made);
      return made;
    }
    function paint(key, made, line) {
      const chosen = value.chosen === key;
      made.wrap.classList.toggle("pac-chosen", chosen);
      made.button.setAttribute("aria-pressed", String(chosen));
      made.button.setAttribute("aria-busy", String(busy === key));
      made.line.textContent = busy === key ? t.choosing : line;
    }

    // One's own shows its own: its model's figure, else the picture it was given, else the first letter of its name, else
    // a plus before there is one. Never a built-in figure, which would read as that one.
    function ownStand(own) {
      if (!own) return { key: "+", draw: () => strokes(PLUS, "pac-plus") };
      if (own.figure === CUSTOM) return { key: `figure ${figures}`, draw: () => ctx.bodyOf(CUSTOM, "pac-figure") };
      if (pictureUrl) return { key: pictureUrl, draw: () => Object.assign(el("img", "pac-face"), { src: pictureUrl, alt: "" }) };
      const letter = [...own.name][0] || "";
      return { key: letter, draw: () => el("span", "pac-face pac-initial", letter) };
    }

    function draw() {
      if (!value) return;
      for (const row of value.characters) {
        const made = card(row.key, row.name, { key: row.figure, draw: () => ctx.bodyOf(row.figure, "pac-figure") }, () => {
          if (value.chosen !== row.key || !value.set) choose(row.key);
        });
        paint(row.key, made, row.line);
      }
      const own = value.custom;
      // A press chooses it like any other; with none yet, or on the one in use, it opens the form.
      const made = card(CUSTOM, own?.name || t.own, ownStand(own), () => {
        if (busy) return;
        if (value.custom && value.chosen !== CUSTOM) choose(CUSTOM);
        else if (!form) open();
      });
      made.button.classList.add("pac-own");
      made.button.setAttribute("aria-expanded", String(Boolean(form)));
      paint(CUSTOM, made, own?.about ? own.about.replace(/\s+/g, " ") : t.ownLine);
      if (own && !made.pencil) {
        made.pencil = paKit.iconButton("pac-edit", "", t.edit, () => !busy && open());
        made.pencil.replaceChildren(strokes(PENCIL, "pac-edit-icon"));
        made.wrap.append(made.pencil);
      }
      if (made.pencil) made.pencil.hidden = Boolean(form);
      drawForm();
    }

    function open() {
      const own = value.custom;
      form = { name: own?.name || "", about: own?.about || "", picture: null, model: null };
      error.hidden = true;
      draw();
      formBox.querySelector(".pac-input").focus();
    }
    // The form closed, the keys go back to the card it belongs to.
    function close() {
      form = null;
      draw();
      cards.get(CUSTOM).button.focus();
    }

    // A model just imported gets its round face here: a still of its head, drawn once from the file as kept and
    // closed (vrmview.js). A computer that cannot draw it keeps Mibo's face, and nothing is said.
    async function modelFace() {
      try {
        const { open } = await import("/assets/vrmview.js");
        const view = await open(await ctx.bytes("/api/vrm/model.vrm"), { slow() {}, lost() {} });
        try {
          await ctx.api("vrm/face", await view.still());
        } finally {
          view.close();
        }
      } catch {
        // No WebGL 2 here, or nothing three-vrm can draw: the face stays Mibo's.
      }
    }

    // What a kept model's file says of it, as plain text: its title, its authors, its licence (a link only when the
    // server found a web address), its terms of commercial use and modification, the credit it asks for, and that
    // it is kept. A term is shown for each value the VRM specification names; any other value is left out.
    function modelAbout(meta) {
      const about = el("div", "pac-model");
      about.append(el("span", "pac-model-title", meta.title || t.modelUntitled));
      const authors = (meta.authors || []).filter(Boolean);
      if (authors.length) {
        const list = new Intl.ListFormat(document.documentElement.lang || "en", { type: "unit" });
        about.append(el("span", "pac-help", paI18n.fill(t.modelBy, { authors: list.format(authors) })));
      }
      if (meta.license) {
        const licence = el("span", "pac-help", `${t.modelLicence} `);
        if (meta.licenseLink) {
          const link = paKit.anchor(meta.licenseLink, "pac-link");
          link.textContent = meta.license;
          licence.append(link);
        } else licence.append(meta.license);
        about.append(licence);
      }
      const one = meta.spec === "1.0";
      const terms = one ? { ...VRM_ONE, ...meta.permissions } : meta.permissions || {};
      for (const [term, lines] of Object.entries(paI18n.words("licences").vrm)) {
        if (Object.hasOwn(lines, terms[term] ?? "")) about.append(el("div", "pac-help", lines[terms[term]]));
      }
      if (one ? terms.creditNotation === "required" : meta.credit) about.append(el("span", "pac-help", t.modelCredit));
      about.append(el("span", "pac-help", t.modelKept));
      return about;
    }

    // `held`: the row whose button was pressed, which has the keys again in the form drawn anew.
    function drawForm(held = "") {
      if (!form) return formBox.replaceChildren();
      const box = el("form", "pac-form");
      const row = (label, field, help) => {
        const line = el("label", "pac-row");
        line.append(el("span", "pac-label", label), field);
        if (help) line.append(el("span", "pac-help", help));
        return line;
      };
      const name = el("input", "pac-input");
      name.maxLength = value.limits.name;
      name.placeholder = t.namePlaceholder;
      name.value = form.name;
      // Said under the first field left empty; a word typed answers it.
      const missing = el("p", "setup-error pac-missing");
      missing.id = "pac-missing";
      missing.setAttribute("role", "alert");
      missing.hidden = true;
      const said = (empty) => {
        missing.textContent = empty ? t.errors.custom_empty : "";
        missing.hidden = !empty;
        for (const one of [name, about]) {
          one.setAttribute("aria-invalid", String(one === empty));
          if (one === empty) one.setAttribute("aria-describedby", missing.id);
          else one.removeAttribute("aria-describedby");
        }
        empty?.closest("label").after(missing);
      };
      name.addEventListener("input", () => {
        form.name = name.value;
        if (!shown) thumb.textContent = [...form.name.trim()][0] || "";
        said();
      });
      const about = el("textarea", "pac-input pac-about");
      about.maxLength = value.limits.about;
      about.placeholder = t.aboutPlaceholder;
      about.value = form.about;
      about.addEventListener("input", () => {
        form.about = about.value;
        said();
      });

      const pictureRow = el("div", "pac-row pac-row-picture");
      const pictureLine = el("div", "pac-picture-line");
      const shown = form.picture === "remove" ? "" : form.picture ? URL.createObjectURL(form.picture) : pictureUrl;
      const thumb = el("span", "pac-thumb");
      if (shown) thumb.append(Object.assign(el("img"), { src: shown, alt: "" }));
      else thumb.textContent = [...form.name.trim()][0] || "";
      const file = el("input");
      file.type = "file";
      file.accept = "image/png,image/jpeg,image/webp";
      file.hidden = true;
      file.addEventListener("change", () => {
        const picked = file.files[0];
        if (!picked) return;
        if (picked.size > value.limits.picture) return fail(new Error("avatar_too_large"));
        error.hidden = true;
        form.picture = picked;
        drawForm("picture");
      });
      const pick = el("button", "pac-button", t.pickPicture);
      pick.type = "button";
      pick.addEventListener("click", () => file.click());
      pictureLine.append(thumb, pick, file);
      if (shown) {
        const remove = el("button", "pac-button pac-quiet", t.removePicture);
        remove.type = "button";
        remove.addEventListener("click", () => {
          form.picture = pictureUrl ? "remove" : null;
          drawForm("picture");
        });
        pictureLine.append(remove);
      }
      pictureRow.append(el("span", "pac-label", t.picture), pictureLine, el("span", "pac-help", t.pictureHelp));

      // The 3D model: one .vrm file, which the server reads and checks. The one kept is shown by what its file
      // says of itself, as text: its title, authors and licence, and the credit it asks for.
      const modelRow = el("div", "pac-row pac-row-model");
      const modelLine = el("div", "pac-model-line");
      const modelFile = el("input");
      modelFile.type = "file";
      modelFile.accept = ".vrm";
      modelFile.hidden = true;
      modelFile.addEventListener("change", () => {
        const picked = modelFile.files[0];
        modelFile.value = "";
        if (!picked) return;
        if (picked.size > value.limits.model) return fail(new Error("model_too_large"));
        error.hidden = true;
        form.model = picked;
        drawForm("model");
      });
      const pickModel = el("button", "pac-button", t.pickModel);
      pickModel.type = "button";
      pickModel.addEventListener("click", () => modelFile.click());
      modelLine.append(modelFile, pickModel);
      const kept = form.model === null && value.model?.kept ? value.model : null;
      if (form.model instanceof Blob) modelLine.append(el("span", "pac-help", form.model.name));
      if (kept || form.model instanceof Blob) {
        const remove = el("button", "pac-button pac-quiet pac-model-remove", t.removePicture);
        remove.type = "button";
        remove.addEventListener("click", () => {
          form.model = value.model?.kept ? "remove" : null;
          drawForm("model");
        });
        modelLine.append(remove);
      }
      const modelWords = el("div", "pac-model-words");
      modelWords.append(el("span", "pac-label", t.model), el("span", "pac-help", t.modelHelp));
      if (kept) modelWords.append(modelAbout(kept.meta || {}));
      modelRow.append(modelWords, modelLine);

      const foot = el("div", "pac-foot");
      const cancel = el("button", "pac-button pac-quiet", t.cancel);
      cancel.type = "button";
      cancel.addEventListener("click", () => {
        error.hidden = true;
        close();
      });
      const save = el("button", "pac-button pac-primary", t.save);
      save.type = "submit";
      foot.append(cancel, save);
      const [called, words] = [row(t.name, name), row(t.about, about)].map((line) => {
        const under = el("div", "pac-row");
        under.append(line);
        return under;
      });
      const top = el("div", "pac-two");
      top.append(called, pictureRow);
      box.append(top, words, modelRow, foot);
      box.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (busy) return;
        const empty = [name, about].find((one) => !one.value.trim());
        if (empty) {
          said(empty);
          return empty.focus();
        }
        error.hidden = true;
        busy = CUSTOM;
        for (const one of [save, cancel]) window.paSetup.kit.hold(one, true);
        save.textContent = t.saving;
        try {
          let answer = await ctx.api("character", {
            key: CUSTOM, name: form.name.trim(), about: form.about.trim(),
          });
          // The picture after: it is the face of the character now in use.
          if (form.picture === "remove") await ctx.api("avatar/remove", {});
          else if (form.picture) await ctx.api("avatar", form.picture);
          if (form.picture) answer = await ctx.api("characters");
          // The model last: its answer is the list as it is then.
          if (form.model === "remove") answer = await ctx.api("vrm/remove", {});
          else if (form.model) {
            await ctx.api("vrm", form.model);
            await modelFace();
            answer = await ctx.api("characters");
          }
          if (form.model) {
            ctx.refreshFigure?.();
            figures++;
          }
          value = answer;
          await loadPicture();
          await changed(answer);
          busy = "";
          close();
        } catch (failure) {
          fail(failure);
          busy = "";
          drawForm();
          window.paSetup.kit.onward(formBox.querySelector(".pac-primary"));
        }
      });
      formBox.replaceChildren(box);
      if (held) box.querySelector(`.pac-row-${held} button`).focus();
    }

    load();
    return {
      get value() {
        return value;
      },
      reload: load,
    };
  }

  return { mount };
})();
