"use strict";
// What a chat shows while no model is connected (chat.js): where the message box will stand, a block that connects
// one (setup/modelpick.js). The main chat with nothing said in it is the start screen: over the block the characters
// to choose from, at the top right the display language, under it first tasks for the box. The small chat beside the
// pet (compact.js) has no room for it and leads to the whole window.
window.paStart = (() => {
  const { I, el, button, svg, radios } = window.paKit;
  const small = location.pathname === "/compact";

  // env: {ctx (the shell's), whole (the start screen, with the characters and the language), connected(),
  // redraw() (something shown here changed)}
  function create(env) {
    const { ctx } = env;
    const whole = env.whole && !small;
    const node = el("div", "start-connect");
    const offline = el("p", "start-line start-offline");
    offline.setAttribute("role", "status");
    const place = el("div");
    node.append(offline, place);
    // The characters as last read (GET /api/characters), the services offered, and whether the language was changed
    // here: a character's own name then follows it.
    let people = null;
    let catalog = null;
    let spoke = false;
    let chooser = null;
    let round = 0;

    // ---- The characters, chosen at a press as one is in Settings.
    const faces = el("div", "start-faces");
    const group = el("div", "start-figures");
    group.setAttribute("role", "radiogroup");
    const add = button("start-face start-own", "", () => ctx.go("setup/character"));
    add.append(svg(I.plus));
    const says = el("div", "start-sr");
    says.setAttribute("role", "status");
    const failed = el("div", "setup-error start-failed");
    failed.setAttribute("role", "alert");
    faces.append(group, add);
    let wanted = "";
    let switching = false;
    const figures = () => [...group.children];
    radios(group, figures, (face) => {
      face.focus();
      choose(face.dataset.key);
    });

    // The built-in ones, then the person's own once there is one; before that a plus leads to its form.
    function drawFaces() {
      group.setAttribute("aria-label", paI18n.t("setup.names.character"));
      add.title = paI18n.t("characters.own");
      add.setAttribute("aria-label", add.title);
      add.hidden = Boolean(people.custom);
      const own = people.custom && { key: "custom", figure: people.custom.figure === "custom" ? "custom" : "",
        name: people.custom.name, line: people.custom.about.replace(/\s+/g, " ") };
      group.replaceChildren(...[...people.characters, ...(own ? [own] : [])].map((row) => {
        const face = button("start-face", "", () => choose(row.key));
        face.dataset.key = row.key;
        face.setAttribute("role", "radio");
        const name = row.key === people.chosen ? nameNow() : row.name;
        face.title = `${name}\n${row.line}`;
        face.setAttribute("aria-label", `${name}, ${row.line}`);
        face.append(row.figure ? ctx.faceOf(row.figure) : ownFace(name), svg(I.seen, "i start-face-tick"));
        return face;
      }));
      mark();
    }
    // One's own without a 3D model: its picture, else the first letter of its name.
    function ownFace(name) {
      const face = el("span", "pa-face start-initial", [...name][0] || "");
      if (people.picture)
        ctx.picture("/api/avatar").then((src) => face.replaceChildren(Object.assign(el("img", "ready"), { src, alt: "" })), () => {});
      return face;
    }
    function mark() {
      for (const face of figures()) {
        const on = face.dataset.key === (wanted || people.chosen);
        face.setAttribute("aria-checked", String(on));
        face.setAttribute("aria-busy", String(on && switching));
        face.tabIndex = on ? 0 : -1;
      }
      says.textContent = switching ? paI18n.t("characters.choosing") : "";
    }
    async function choose(key) {
      if (!switching && key === people.chosen && people.set) return;
      wanted = key;
      mark();
      if (switching) return;
      switching = true;
      failed.textContent = "";
      mark();
      try {
        let asked;
        do {
          asked = wanted;
          people = await ctx.api("character", { key: asked, lang: paI18n.lang });
          ctx.setFigure(people.figure);
          // One pressed meanwhile is wanted too, so it is looked for after this.
          await ctx.changed();
        } while (wanted !== asked);
      } catch (error) {
        fail(error);
      }
      switching = false;
      wanted = "";
      chooser.tell();
      mark();
      env.redraw();
    }
    // The name it goes by: its own in the language of the screens, unless the person gave it another.
    const ownName = () => {
      const known = catalog.characters.find((one) => one.id === people.chosen);
      return known && (!people.name || (spoke && known.ownNames.includes(people.name))) ? known.defaultNames[paI18n.lang] : "";
    };
    const nameNow = () => ownName() || people.name;
    // Who the model is connected for, as chosen here: a character still being put on, a language just picked.
    const who = () => ({
      lang: (!spoke && ctx.state.lang) || paI18n.lang,
      character: wanted || ctx.state.character,
      ...(!wanted && ctx.state.name && !ownName() ? { name: ctx.state.name } : {}),
    });

    function fail(error) {
      const { errors } = paI18n.words("characters");
      failed.textContent = errors[error instanceof TypeError ? "offline" : error.message] || errors.generic;
    }

    // ---- The display language, each in its own words, so a wrong guess can be put right by who cannot read it.
    const language = el("label", "start-language");
    const code = el("span", "start-language-code");
    code.setAttribute("aria-hidden", "true");
    const select = paKit.chooseOpen(el("select"));
    select.append(...paI18n.languages.map(([value, name]) => new Option(name, value)));
    language.append(svg(I.globe), code, select, svg(I.down, "i start-language-down"));
    select.addEventListener("change", async () => {
      failed.textContent = "";
      try {
        await ctx.api("look/lang", { lang: select.value });
        spoke = true;
        // Every other window of the app starts again in it; this one is drawn again where it stands (load).
        await ctx.setLang(select.value);
        paI18n.told();
        await ctx.changed();
        chooser.tell();
        env.redraw();
      } catch (error) {
        fail(error);
        drawLanguage();
      }
    });
    function drawLanguage() {
      select.value = paI18n.lang;
      select.setAttribute("aria-label", paI18n.t("setup_language.display"));
      code.textContent = paI18n.lang.slice(0, 2).toUpperCase();
    }

    // ---- The block
    const online = () => {
      const text = navigator.onLine ? "" : paI18n.t("start_screen.offline");
      if (offline.textContent !== text) offline.textContent = text;
    };
    if (!small) for (const type of ["online", "offline"]) addEventListener(type, online);

    const self = {
      node,
      faces,
      language,
      notes: [failed, says],
      whole,
      lang: "",
      ready: false,
      name: () => (people ? nameNow() : ""),
      // "" while the services were not read.
      service: (id) => (catalog ? window.paModelPick.naming(catalog.providers).name(id) : ""),
      // Read and drawn in the page's language, or drawn again in another with what was chosen and typed kept.
      async load() {
        const mine = ++round;
        self.lang = paI18n.lang;
        try {
          if (small) {
            place.replaceChildren(button("pa-btn pa-btn-primary start-main", paI18n.t("compact.full"), () => window.paCompact.full()));
            [catalog, people] = await Promise.all([ctx.api("catalog"), ctx.api("characters")]);
            self.ready = true;
            return env.redraw();
          }
          const [offered, chosen] = await Promise.all([ctx.api("catalog"), ctx.api(`characters?lang=${encodeURIComponent(paI18n.lang)}`)]);
          if (mine !== round) return;
          [catalog, people] = [offered, chosen];
          const kept = chooser?.kept();
          chooser?.drop();
          chooser = window.paModelPick.chooser({
            api: ctx.api,
            catalog: catalog.providers,
            start: catalog.start,
            kept,
            state: () => ctx.state,
            who,
            done: env.connected,
          });
          place.replaceChildren(chooser.node);
          online();
          if (whole) {
            drawFaces();
            drawLanguage();
          }
        } catch {
          if (mine !== round) return;
          place.replaceChildren(el("p", "setup-error", paI18n.t("setup_model.errors.offline")),
            button("pa-btn pa-btn-primary start-main", paI18n.t("chat.reload"), () => self.load()));
        }
        self.ready = true;
        env.redraw();
      },
      drop() {
        round += 1;
        chooser?.drop();
        for (const type of ["online", "offline"]) removeEventListener(type, online);
        for (const part of [node, faces, language, failed, says]) part.remove();
      },
    };
    return self;
  }

  return { create };
})();
