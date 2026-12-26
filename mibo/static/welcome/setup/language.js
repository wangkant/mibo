"use strict";
// Settings › Language: the language of the screens, menus and messages (POST /api/look/ui; this window and
// every other open one start again in it), the one language setting. The languages the person reads are the
// character's to keep from what they say and open (engine/appmap.py, recs/readable; store/situation.py infer), as Claude's
// settings hold the interface language and no languages the person reads.
(() => {
  window.paSetup.part("language", (kit) => {
    const { el, ctx } = kit;
    const t = kit.words("setup_language");
    const node = kit.section("language");
    // Every language in its own name, so it is found by who cannot read the present one.
    const names = kit.among(el("div", "setup-options"), t.display, paI18n.languages, choose, {
      cls: "setup-option setup-choice",
      draw(one, text, code) {
        one.lang = code;
        one.append(el("span", "setup-option-words", text), kit.icon("check", "setup-icon setup-choice-tick"));
      },
    });
    const error = kit.errorLine();
    node.append(kit.item("display", names.group), error);
    names.set(paI18n.lang);

    async function choose(code) {
      if (code === paI18n.lang) return;
      error.hidden = true;
      names.set(code, true);
      try {
        await ctx.api("look/ui", { lang: code });
      } catch (failure) {
        names.set(paI18n.lang);
        return kit.failed(error, failure, t);
      }
      ctx.relang();
    }

    // Back in the new language, the keys are on it.
    function show(asked) {
      if (asked) names.group.querySelector('[aria-checked="true"]').focus({ preventScroll: true });
    }

    return { node, show };
  });
})();
