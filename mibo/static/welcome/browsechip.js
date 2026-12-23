"use strict";
// The turn's card for the app's browser. While a reply's turn works in a page of the app's browser, a card in the
// waiting row says so (“{name} is working in the browser”, browse.chip.live) with the page's site and title and the page
// as it stands, taken anew at each look at the chat (/api/browser/turn). It has the look of the pane's own strip, small.
// The pane stays as the person left it: a press on the card brings the page the turn works in to the front, beside the
// chat (browser.Pane.front). Once the reply is in, a row under it is the turn's record and still brings that page up;
// with its tab gone, as after a restart, it names the page and site alone. As ChatGPT agent and Claude in Chrome show
// the browser at work in the conversation, and Manus shows its computer when its line is clicked. One a turn, drawn
// from the turn's record (lookups.ChatLookups.browsed); the title and site come as text alone. `opts`: what the chat's
// links take (chat.js), for the site's icon.
window.paBrowseChip = (() => {
  const { I, el, svg, button, fill, hostOf, pressHeaders, outRow } = window.paKit;
  const words = () => paI18n.words("browse").chip;

  // A tab since closed, or a turn of an earlier run of the app: the card stays as a record that brings nothing up.
  function gone(card) {
    card.setAttribute("aria-disabled", "true");
    card.title = words().gone;
    card.querySelector(".browse-card-picture").hidden = true;
  }

  // Turn `turn`'s page brought to the front; false when it is gone. A failed request says nothing of it. The small chat
  // has no browser of its own: the whole window opens at the same place (compact.js).
  async function front(turn) {
    if (window.paCompact.full) return window.paCompact.full(), true;
    const response = await fetch("/api/browser/turn", {
      method: "POST",
      credentials: "same-origin",
      headers: pressHeaders(),
      body: JSON.stringify({ turn }),
    }).catch(() => null);
    const value = response?.ok ? await response.json().catch(() => ({})) : {};
    return value.ok !== false;
  }
  async function bring(card) {
    if (card.getAttribute("aria-disabled") !== "true" && !(await front(card.dataset.turn))) gone(card);
  }

  // A page's title and site. One with no title, or a title that is only the site's name (opened and not yet read,
  // engine/resolve.py), is named by its site alone.
  function namesOf(title, host) {
    const site = host.replace(/^www\./, "");
    return { site, own: title.replace(/^www\./, "") === site ? "" : title };
  }
  // The page's line on the card of the turn under way: its site, its title.
  function name(card, title, host) {
    const { site, own } = namesOf(title, host);
    card.querySelector(".browse-card-title").textContent = own || site;
    card.querySelector(".browse-card-host").textContent = own ? site : "";
  }

  // What the page shows now: its picture on the card, its title and site to `named`. A request that fails, or one not
  // from the app window, leaves the card as it was.
  async function look(card, named) {
    const response = await fetch(`/api/browser/turn?turn=${encodeURIComponent(card.dataset.turn)}`,
      { credentials: "same-origin", headers: pressHeaders() }).catch(() => null);
    const value = response?.ok ? await response.json().catch(() => ({})) : {};
    if (value.ok === false) return gone(card);
    if (!value.ok) return;
    card.removeAttribute("aria-disabled");
    card.title = words().show;
    named(value.title, hostOf(value.url) || card.dataset.host);
    if (!value.picture) return;
    const picture = card.querySelector(".browse-card-picture");
    picture.src = `data:image/jpeg;base64,${value.picture}`;
    picture.hidden = false;
  }

  // The card of turn `turn`, its words and the page it works in last, drawn again only when they change.
  function paint(holder, turn, host, said) {
    const card = holder.firstElementChild;
    if (card.dataset.turn === turn && card.dataset.host === host && card.dataset.said === said) return;
    if (card.dataset.host !== host) card.removeAttribute("aria-disabled");
    Object.assign(card.dataset, { turn, host, said });
    card.title = card.getAttribute("aria-disabled") === "true" ? words().gone : words().show;
    card.querySelector(".browse-card-said").textContent = said;
    name(card, "", host);
  }

  function make() {
    const holder = el("div", "browse-cards");
    const card = button("browse-card is-live", "", () => bring(card));
    const picture = el("img", "browse-card-picture");
    picture.alt = words().picture;
    picture.hidden = true;
    const head = el("span", "browse-card-head");
    const said = el("span", "browse-card-words");
    const page = el("span", "browse-card-page");
    page.append(el("span", "browse-card-host"), el("span", "browse-card-title"));
    said.append(el("span", "browse-card-said"), page);
    head.append(el("span", "browse-ring"), said, svg(I.chevron));
    card.append(head, picture);
    holder.append(card);
    return holder;
  }

  // While the turn runs: the card in the waiting row (chatthread.js typingRow), from the chat's record of the turn
  // under way ({ turn, host }, workspace.history `browsing`); none before the turn works in the browser. `name`: the
  // character's.
  function live(row, browsing, character) {
    if (!row || !browsing?.turn) return;
    let holder = row.querySelector(":scope > .browse-cards");
    if (!holder) {
      holder = make();
      row.append(holder);
    }
    const card = holder.firstElementChild;
    paint(holder, browsing.turn, browsing.host || "", fill(words().live, { name: character }));
    // The picture anew while the page is on screen, one request at a time.
    if (document.hidden || card.dataset.looking) return;
    card.dataset.looking = "1";
    look(card, (title, host) => name(card, title, host)).finally(() => delete card.dataset.looking);
  }

  // Under the reply: from the turn's record of the browser in its trace ({ tool: "browser", what: the site, title,
  // turn }); null for a turn that did not work in it. The page is looked at once the row comes into view.
  function done(item, character, opts) {
    const step = (item.trace || []).find((one) => one?.tool === "browser");
    if (!step?.turn) return null;
    const holder = el("div", "out browse-cards");
    const row = button("browse-card", "", () => bring(row));
    Object.assign(row.dataset, { turn: step.turn, host: step.what || "" });
    row.title = words().show;
    const picture = el("img", "out-pic browse-card-picture");
    picture.alt = words().picture;
    picture.hidden = true;
    outRow(row, { tone: "web", tile: window.paActivity.siteMark(row.dataset.host, opts, ""), name: "" }, picture);
    const named = (title, host) => {
      const { site, own } = namesOf(title, host);
      row.querySelector(".out-name").textContent = own || site;
      row.querySelector(".out-about").textContent =
        [own && site, fill(words().done, { name: character })].filter(Boolean).join(" · ");
    };
    named(step.title || "", row.dataset.host);
    holder.append(row);
    const watch = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      watch.disconnect();
      look(row, named);
    });
    watch.observe(holder);
    return holder;
  }

  return { live, done, front };
})();
