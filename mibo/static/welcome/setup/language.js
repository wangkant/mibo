"use strict";
// Settings › Language: the language of the screens, menus and messages (POST /api/look/ui; this window and
// every other open one start again in it), the one language setting. The languages the person reads are the
// character's to keep from what they say and open (engine/appmap.py, recs/readable; store/situation.py infer), as Claude's
// settings hold the interface language and no languages the person reads.
(() => {
  window.paSetup.part("language", (kit) => {
    const { el } = kit;
    const t = kit.words("setup_language");
    const ctx = kit.ctx;
    const node = kit.section("language");

    const shown = kit.card();
    const pick = el("select", "setup-input setup-select setup-input-sm");
    for (const [code, name] of paI18n.languages) {
      const option = el("option", "", name);
      option.value = code;
      option.lang = code;
      pick.append(option);
    }
    pick.value = paI18n.lang;
    pick.setAttribute("aria-label", t.display);
    const shownError = kit.errorLine();
    shown.append(kit.item("display", kit.optionRow(t.display, t.displayText, pick).row), shownError);
    node.append(shown);
    pick.addEventListener("change", async () => {
      pick.disabled = true;
      shownError.hidden = true;
      try {
        await ctx.api("look/ui", { lang: pick.value });
      } catch (failure) {
        pick.value = paI18n.lang;
        pick.disabled = false;
        kit.failed(shownError, failure, t);
        return;
      }
      ctx.relang();
    });

    return { node, show() {} };
  });
})();
