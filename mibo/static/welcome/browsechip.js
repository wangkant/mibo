"use strict";
// The turn's card for the app's browser. While a reply's turn works in a page of the app's browser, a card in the
// waiting row says so (“{name} is working in the browser”, browse.chip.live) with the page as it stands, its title and site, taken anew at each look
// at the chat (/api/browser/turn). The pane stays as the person left it: a press on the card brings the page the turn
// works in to the front, beside the chat (browser.Pane.front). Once the reply is in, the card stays under it as the
// turn's record and still brings that page up; with its tab gone, as after a restart, it names the page and site
// alone. As ChatGPT agent and Claude in Chrome show the browser at work in the conversation, and Manus shows its
// computer when its line is clicked. One card a turn, drawn from the turn's record (lookups.ChatLookups.browsed); the
// title and site come as text alone. `opts`: what the chat's links take (chat.js), for the site's icon.
window.paBrowseChip = (() => {
  const { el, button, fill, hostOf, pressHeaders } = window.paKit;
  const words = () => paI18n.words("browse").chip;

  // A tab since closed, or a turn of an earlier run of the app: the card stays as a record that brings nothing up.
  function gone(card) {
    card.setAttribute("aria-disabled", "true");
    card.title = words().gone;
    card.querySelector(".browse-card-picture").hidden = true;
  }

  // A press: the page comes up. A failed request leaves the card as it was.
  async function bring(card) {
    if (card.getAttribute("aria-disabled") === "true") return;
    const response = await fetch("/api/browser/turn", {
      method: "POST",
      credentials: "same-origin",
      headers: pressHeaders(),
      body: JSON.stringify({ turn: card.dataset.turn }),
    }).catch(() => null);
    const value = response?.ok ? await response.json().catch(() => ({})) : {};
    if (value.ok === false) gone(card);
  }

  // The page's line: its site's icon, its title, its site. A page with no title, or one that is only the site's name
  // (opened and not yet read, engine/resolve.py), is named by its site alone.
  function name(card, title, host, opts) {
    const site = host.replace(/^www\./, "");
    const own = title.replace(/^www\./, "") === site ? "" : title;
    const page = card.querySelector(".browse-card-page");
    if (page.dataset.host !== site) {
      page.dataset.host = site;
      page.firstElementChild.replaceWith(window.paActivity.siteMark(site, opts));
    }
    page.querySelector(".browse-card-title").textContent = own || site;
    page.querySelector(".browse-card-host").textContent = own ? site : "";
  }

  // What the page shows now: its picture, title and site. A request that fails, or one not from the app window,
  // leaves the card as it was.
  async function look(card, opts) {
    const response = await fetch(`/api/browser/turn?turn=${encodeURIComponent(card.dataset.turn)}`,
      { credentials: "same-origin", headers: pressHeaders() }).catch(() => null);
    const value = response?.ok ? await response.json().catch(() => ({})) : {};
    if (value.ok === false) return gone(card);
    if (!value.ok) return;
    card.removeAttribute("aria-disabled");
    card.title = words().show;
    name(card, value.title, hostOf(value.url) || card.dataset.host, opts);
    if (!value.picture) return;
    const picture = card.querySelector(".browse-card-picture");
    picture.src = `data:image/jpeg;base64,${value.picture}`;
    picture.hidden = false;
  }

  // The card of turn `turn`, its words and the page it works in last, drawn again only when they change.
  function paint(holder, turn, host, title, said, opts) {
    const card = holder.firstElementChild;
    if (card.dataset.turn === turn && card.dataset.host === host && card.dataset.said === said) return;
    if (card.dataset.host !== host) card.removeAttribute("aria-disabled");
    Object.assign(card.dataset, { turn, host, said });
    card.title = card.getAttribute("aria-disabled") === "true" ? words().gone : words().show;
    card.querySelector(".browse-card-said").textContent = said;
    name(card, title, host, opts);
  }

  function make() {
    const holder = el("div", "browse-cards");
    const card = button("browse-card", "", () => bring(card));
    const picture = el("img", "browse-card-picture");
    picture.alt = words().picture;
    picture.hidden = true;
    const page = el("span", "browse-card-page");
    page.append(el("span", "act-fav"), el("span", "browse-card-title"), el("span", "browse-card-host"));
    card.append(el("span", "browse-card-said"), picture, page);
    holder.append(card);
    return holder;
  }

  // While the turn runs: the card in the waiting row (chatthread.js typingRow), from the chat's record of the turn
  // under way ({ turn, host }, workspace.history `browsing`); none before the turn works in the browser. `name`: the
  // character's.
  function live(row, browsing, character, opts) {
    if (!row || !browsing?.turn) return;
    let holder = row.querySelector(":scope > .browse-cards");
    if (!holder) {
      holder = make();
      holder.firstElementChild.classList.add("is-live");
      row.append(holder);
    }
    const card = holder.firstElementChild;
    paint(holder, browsing.turn, browsing.host || "", "", fill(words().live, { name: character }), opts);
    // The picture anew while the page is on screen, one request at a time.
    if (document.hidden || card.dataset.looking) return;
    card.dataset.looking = "1";
    look(card, opts).finally(() => delete card.dataset.looking);
  }

  // Under the reply: from the turn's record of the browser in its trace ({ tool: "browser", what: the site, title,
  // turn }); null for a turn that did not work in it. The page is looked at once the card comes into view.
  function done(item, character, opts) {
    const step = (item.trace || []).find((one) => one?.tool === "browser");
    if (!step?.turn) return null;
    const holder = make();
    paint(holder, step.turn, step.what || "", step.title || "", fill(words().done, { name: character }), opts);
    const watch = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      watch.disconnect();
      look(holder.firstElementChild, opts);
    });
    watch.observe(holder);
    return holder;
  }

  return { live, done };
})();
