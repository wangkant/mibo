"use strict";
// The app's own pages in the pane, over the page's space: a new tab, which has no address yet (the chat, and the pages
// read lately, are offered; the focus stays in the address), and a page that did not open, with the reason
// window/browser.py tells. browse.js mounts it and hands it the page in front.
window.paBrowseNew = ({ area, post, beside, siteOf, name, figure }) => {
  const { I, el, svg, button, fill, hostOf, api } = window.paKit;
  const node = el("section", "browse-own");
  node.hidden = true;
  area.append(node);
  let drawn = "";
  let stand = null;

  function top(title, text, standing) {
    const head = el("div", "browse-own-top");
    const words = el("div", "browse-own-words");
    words.append(el("h1", "", title));
    if (text) words.append(el("p", "", text));
    head.append(words);
    if (standing) head.append(standing);
    node.setAttribute("aria-label", title);
    return head;
  }
  function row(mark, title, host, run) {
    const made = button("browse-own-row", "", run);
    made.append(mark, el("span", "browse-own-title", title));
    if (host) made.append(el("span", "browse-own-host", host));
    return made;
  }
  // A private tab shows nothing of what was read before, and nobody.
  function start(secret) {
    const words = paI18n.words("browse");
    stand = secret ? null : figure("browse-own-figure");
    const panel = el("div", "browse-own-panel");
    panel.append(row(svg(I.talk), fill(words.start.ask, { name: name() }), "", () => beside(true)));
    node.replaceChildren(secret ? top(words.privateTab, words.start.private) : top(words.start.title, words.start.text, stand), panel);
    if (!secret) recent(panel);
  }
  async function recent(panel) {
    const { pages } = await api("compose/recent", undefined, { own: true }).catch(() => ({ pages: [] }));
    if (!pages.length) return;
    panel.append(el("h2", "", paI18n.t("plus.recent")), ...pages.map((page) =>
      row(siteOf(page.url), page.title || hostOf(page.url), page.title && hostOf(page.url),
        () => post("browser/go", { text: page.url }))));
  }
  function failed(why, url) {
    const words = paI18n.words("browse");
    stand = null;
    const panel = el("div", "browse-own-panel");
    const buttons = el("div", "browse-own-buttons");
    buttons.append(button("pa-btn pa-btn-primary", words.reload, () => post("browser/do", { action: "reload" })),
      button("pa-btn pa-btn-secondary", words.system, () => post("browser/do", { action: "system" })));
    panel.append(el("p", "", fill(words.failed[navigator.onLine ? why : "offline"], { host: hostOf(url) })), buttons);
    node.replaceChildren(top(words.failed.title), panel);
  }
  return {
    // `page`: the one in front ({url, failed}); `alone`: whether the figure stands here, no other being in sight.
    draw(page, tab, secret, alone) {
      const what = page.failed ? "failed" : page.url ? "" : "start";
      const key = what && JSON.stringify([what, tab, page.url, page.failed, secret, name(), paI18n.lang]);
      node.hidden = !what;
      // The site's view is cut away under what did not open (browse.js place()); a new tab has none.
      node.classList.toggle("browse-over", what === "failed");
      node.classList.toggle("browse-failed", what === "failed");
      if (key !== drawn) {
        drawn = key;
        if (what === "failed") failed(page.failed, page.url);
        else if (what) start(secret);
        else node.replaceChildren();
      }
      if (stand) stand.hidden = !alone;
    },
    // The keyboard comes here where there is no site to take it.
    focus() {
      if (!node.hidden) node.querySelector("button").focus();
      return !node.hidden;
    },
  };
};
