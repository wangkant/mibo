"use strict";
// What a chat shows while no model is connected (chat.js): where the message box will stand, a block that connects
// one (setup/modelpick.js). The main chat with nothing said in it is the start screen, with the display language at the top
// right. The small chat beside the pet (compact.js) has no room for it and leads to the whole window.
window.paStart = (() => {
  const { I, el, button, svg } = window.paKit;
  const small = location.pathname === "/compact";

  // env: {ctx (the shell's), whole (the start screen, with the language), connected(),
  // redraw() (something shown here changed)}
  function create(env) {
    const { ctx } = env;
    const whole = env.whole && !small;
    const node = el("div", "start-connect");
    const offline = el("p", "start-offline");
    offline.setAttribute("role", "status");
    const place = el("div");
    node.append(offline, place);
    // The services offered, and whether the language was changed here.
    let catalog = null;
    let spoke = false;
    let chooser = null;
    let round = 0;
    const failed = el("div", "setup-error start-failed");
    failed.setAttribute("role", "alert");

    // Who the model is connected for: the character there is, in the language it speaks, else in the one of the screens.
    const who = () => ({
      lang: (!spoke && ctx.state.lang) || paI18n.lang,
      character: ctx.state.character,
      ...(ctx.state.name ? { name: ctx.state.name } : {}),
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
      language,
      notes: [failed],
      whole,
      lang: "",
      ready: false,
      // "" while the services were not read.
      service: (id) => (catalog ? window.paModelPick.naming(catalog.providers).name(id) : ""),
      // Read and drawn in the page's language, or drawn again in another with what was chosen and typed kept.
      async load() {
        const mine = ++round;
        self.lang = paI18n.lang;
        try {
          if (small) {
            place.replaceChildren(button("pa-btn pa-btn-primary start-whole", paI18n.t("compact.full"), () => window.paCompact.full()));
            catalog = await ctx.api("catalog");
            self.ready = true;
            return env.redraw();
          }
          const offered = await ctx.api("catalog");
          if (mine !== round) return;
          catalog = offered;
          const kept = chooser?.kept();
          chooser?.drop();
          chooser = window.paModelPick.chooser({
            api: ctx.api,
            catalog: catalog.providers,
            kept,
            state: () => ctx.state,
            who,
            done: env.connected,
          });
          place.replaceChildren(chooser.node);
          online();
          if (whole) drawLanguage();
        } catch {
          if (mine !== round) return;
          place.replaceChildren(el("p", "setup-error", paI18n.t("setup_model.errors.offline")),
            button("pa-btn pa-btn-primary start-whole", paI18n.t("chat.reload"), () => self.load()));
        }
        self.ready = true;
        env.redraw();
      },
      drop() {
        round += 1;
        chooser?.drop();
        for (const type of ["online", "offline"]) removeEventListener(type, online);
        for (const part of [node, language, failed]) part.remove();
      },
    };
    return self;
  }

  return { create };
})();
