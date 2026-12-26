"use strict";
// What the browser of versions before 0.6.0 left on this device (app/pastbrowser.py): deleted by one press and one question,
// under the line in the chat that says it is there and in Settings › General, for as long as any of it is.
window.paPastBrowser = (() => {
  const { el, button, api } = window.paKit;

  // The button, out of sight until there is something, and the words beside it on how it went; `gone(press)` once all of it
  // is deleted.
  function create(className, confirm, gone) {
    const t = paI18n.words("pastbrowser");
    const about = el("span");
    about.setAttribute("role", "status");
    const press = button(className, t.delete, async () => {
      if (!(await confirm({ title: t.ask, text: t.askText, ok: t.delete, danger: true }))) return;
      press.disabled = true;
      about.textContent = "";
      const { left } = await api("pastbrowser/delete", {}).catch(() => ({ left: true }));
      press.disabled = false;
      about.textContent = left ? t.failed : t.deleted;
      if (!left) gone(press);
    });
    press.hidden = true;
    const there = api("pastbrowser").then(({ left }) => !(press.hidden = !left), () => false);
    return { press, about, there };
  }
  return { create };
})();
