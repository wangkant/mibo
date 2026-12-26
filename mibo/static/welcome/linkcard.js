"use strict";
// Web addresses in a message. Each stays a link where it stands, one with no words of its own named by its site. A message
// that is one address alone is said by its card: the page's own title, its site, and its picture or its site's icon, read once by the app (panels/links.py), or a clean card with its host where the page cannot be read. A video
// from a site whose player the app allows plays in place under the words, in the player card a find uses. Every card
// opens the way every link in the app opens. The app reads a page or an icon only for an address given in the chat
// (safety/given.py): one the character composed after the chat read outside material stays its host, with no icon, and a
// click on it shows the whole address under its line, opened only on Open (`guard`).
window.paLinks = (() => {
  const { I, el, svg, anchor, hostOf, outRow } = window.paKit;
  // An address ends at white space, <>"' or any non-ASCII punctuation, separator or control (linkify-it's
  // src_ZPCc, in the vendored markdown-it); safety/given.py cuts at the same place.
  const URL_RE = /https?:\/\/(?:[^\s<>"'\u0080-\u{10FFFF}]|(?![\u0000-\u007F])[^\p{P}\p{Z}\p{Cc}])+/gu;
  const MOST = 6;
  // How many pages and icons are asked for at once: the browser keeps six connections to the app, and a message, a
  // stop and the chat's own looks need theirs (each page may take links.FETCH_S).
  const AT_ONCE = 2;
  const previews = new Map();
  const icons = new Map();

  let asking = 0;
  const queue = [];
  function next() {
    if (asking >= AT_ONCE || !queue.length) return;
    asking += 1;
    queue.shift()().finally(() => {
      asking -= 1;
      next();
    });
  }
  // `api(path)` once its turn comes.
  function inTurn(api, path) {
    return new Promise((done, fail) => {
      queue.push(() => api(path).then(done, fail));
      next();
    });
  }
  // Called once each node comes within a screen's edge of the view: only what is read of a chat asks.
  // scrollMargin is the same edge inside the chat's own scroller (Chromium 120).
  const NEAR = "300px";
  const nears = new WeakMap();
  const watch = new IntersectionObserver((entries) => {
    for (const { target, isIntersecting } of entries) {
      if (!isIntersecting) continue;
      watch.unobserve(target);
      nears.get(target)();
    }
  }, { rootMargin: NEAR, scrollMargin: NEAR });
  // At once where the answer is already kept, so a chat drawn again shows what it did.
  const near = (node, kept) => (kept ? Promise.resolve() : new Promise((done) => {
    nears.set(node, done);
    watch.observe(node);
  }));

  const clean = (url) => url.replace(/[.,;:!?)\]]+$/, "");
  // The address without its scheme, for a page that could not be read.
  const shortOf = (url) => url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");

  function urls(text, skip = []) {
    const found = [];
    for (const match of String(text || "").matchAll(URL_RE)) {
      const url = clean(match[0]);
      if (!found.includes(url) && !skip.includes(url)) found.push(url);
    }
    return found.slice(0, MOST);
  }
  // Whether a message is one address and nothing else but marks around it.
  function lone(text) {
    const [url, more] = urls(text);
    return Boolean(url && !more && !/[^\s\p{P}]/u.test(text.replace(url, "")));
  }

  // What the app said of an address or a host in this chat (opts.chat names it), kept by both.
  const keyOf = (opts, what) => `${opts.chat}
${what}`;
  function preview(url, opts) {
    const key = keyOf(opts, url);
    if (!previews.has(key)) {
      const asked = inTurn(opts.api, `link/preview?url=${encodeURIComponent(url)}&chat=${encodeURIComponent(opts.chat)}`)
        .catch(() => ({ url, ok: false }));
      previews.set(key, asked);
      // One that failed to arrive, or one not given yet (their message on its way to the chat), is asked again next
      // time it is drawn.
      asked.then((value) => ((value.ok === false && !value.host) || value.given === false) && previews.delete(key));
    }
    return previews.get(key);
  }
  // A site's icon as a blob address, or "" when it has none; asked once per host.
  function icon(host, opts) {
    if (!host || !opts?.api) return Promise.resolve("");
    const key = keyOf(opts, host);
    if (!icons.has(key)) {
      const asked = inTurn(opts.api, `link/icon?host=${encodeURIComponent(host)}&chat=${encodeURIComponent(opts.chat)}`);
      icons.set(key, asked.then((value) => (value.icon ? opts.picture(value.icon) : "")).catch(() => ""));
      asked.then((value) => value.given === false && icons.delete(key)).catch(() => {});
    }
    return icons.get(key);
  }
  // `asks` false: an address the app reads nothing for, a globe alone.
  function mark(host, opts, known = "", asks = true) {
    const box = el("span");
    box.setAttribute("aria-hidden", "true");
    box.append(svg(I.globe));
    const show = (url) => {
      if (!url) return;
      const img = el("img");
      img.alt = "";
      img.src = url;
      box.classList.add("has-img");
      box.replaceChildren(img);
    };
    if (known && !icons.has(keyOf(opts, host))) icons.set(keyOf(opts, host), opts.picture(known).catch(() => ""));
    if (asks) near(box, icons.has(keyOf(opts, host))).then(() => icon(host, opts)).then(show);
    return box;
  }

  // An address inside the words: named by its site once it is in view and the page is read, its host until then.
  function inline(url, opts) {
    const node = anchor(url, "say-link lk-inline");
    node.textContent = hostOf(url) || url;
    node.title = url;
    near(node, previews.has(keyOf(opts, url))).then(() => preview(url, opts)).then((value) => {
      if (value.site) node.textContent = value.site;
    });
    return guard(node, url, opts);
  }

  // The address as the app reads it: its percent-encoding read, so the words it carries show.
  function whole(url) {
    const read = url.replace(/(?:%[0-9a-f]{2})+/gi, (run) => {
      try {
        return decodeURIComponent(run);
      } catch {
        return run;
      }
    });
    return read.split(/\s+/).join(" ");
  }
  // The address, what it is and Open / Cancel, under the line or the cards the link stands in; one at a time.
  function ask(node, url) {
    document.querySelector(".lk-ask")?.remove();
    const t = paI18n.words("chat").linkAsk;
    const box = el("div", "lk-ask");
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", t.title);
    const words = el("div", "lk-ask-words");
    words.append(el("p", "", t.title), el("p", "lk-ask-address", whole(url)), el("p", "lk-ask-note", t.note));
    const row = el("div", "ask-buttons");
    for (const [key, look] of [["cancel", ""], ["open", "pa-btn-primary"]]) {
      const button = el("button", `pa-btn ${look}`.trim(), t[key]);
      button.type = "button";
      button.dataset.act = key;
      button.addEventListener("click", () => {
        box.remove();
        node.focus();
        if (key === "open") go(node);
      });
      row.append(button);
    }
    box.append(words, row);
    const at = node.closest(".links") || node.closest("p, li, td, th, h3, h4, h5, h6, blockquote") || node;
    if (at.matches("li, td, th")) at.append(box);
    else at.after(box);
    // Clear of the box that floats over the foot of the chat, which a focus alone leaves it under.
    row.lastElementChild.focus({ preventScroll: true });
    box.scrollIntoView({ block: "center" });
  }
  // The link opened as every link in the app opens, past its guard.
  function go(node) {
    node.dataset.sure = "1";
    node.click();
  }
  // A click on `node` opens `url` at once when it is given in the chat, else shows it whole first.
  function guard(node, url, opts) {
    if (!opts?.api) return node;
    node.addEventListener("click", (event) => {
      if (node.dataset.sure) {
        delete node.dataset.sure;
        return;
      }
      event.preventDefault();
      opts.api(`link/given?url=${encodeURIComponent(url)}&chat=${encodeURIComponent(opts.chat)}`)
        .then((value) => value.given === true, () => false)
        .then((given) => (given ? go(node) : ask(node, url)));
    });
    return node;
  }

  function fillCard(card, url, value, opts) {
    const host = value.host || hostOf(url);
    const short = shortOf(url);
    const site = mark(host, opts, value.icon, Boolean(value.title) || value.given !== false);
    // Not read: the host as its name, the address beside it when it says more.
    const row = { tile: site, name: value.title || host, about: value.title ? value.site || host : short === host ? "" : short };
    card.replaceChildren();
    if (value.picture) {
      const picture = el("img", "pa-shimmer");
      picture.alt = "";
      picture.decoding = "async";
      row.tile = el("span");
      row.tile.append(picture);
      opts.picture(value.picture).then((src) => {
        picture.src = src;
        picture.classList.remove("pa-shimmer");
      }).catch(() => {
        site.classList.add("out-tile");
        card.firstChild.replaceWith(site);
      });
    }
    outRow(card, row);
    card.firstChild.classList.toggle("out-thumb", Boolean(value.picture));
    card.classList.remove("loading");
    card.classList.toggle("unread", !value.title);
    card.setAttribute("aria-label", value.title || host);
  }

  function waitingCard(url, opts) {
    const card = guard(anchor(url, "lk loading"), url, opts);
    outRow(card, { tile: mark(hostOf(url), opts), name: "", about: hostOf(url) });
    card.querySelector(".out-name").classList.add("lk-wait");
    return card;
  }

  // Under a message: its card, where it is one address alone, else the videos it links to; `opts.findCard` draws a
  // video as a find is drawn. `skip`: an address said there already.
  function cards(text, opts, skip = "") {
    const list = urls(text, [skip]);
    if (!list.length) return null;
    const alone = lone(text);
    const box = el("div", alone ? "out links" : "");
    for (const url of list) {
      // Nothing is seen of a link in the words until its page turns out to be a video.
      const place = alone ? waitingCard(url, opts) : el("span");
      box.append(place);
      near(place, previews.has(keyOf(opts, url))).then(() => {
        // Only a card that is read shimmers: one out of sight would for as long as the chat is open.
        place.querySelector(".lk-wait")?.classList.add("pa-shimmer");
        return preview(url, opts);
      }).then((value) => {
        if (value.embed && opts.findCard) {
          const find = opts.findCard({ kind: "video", url, embed: value.embed, title: value.title || value.site || hostOf(url),
            site: value.site || hostOf(url), picture: value.picture || "", length: value.length || 0,
            excerpt: value.description || "" });
          find.classList.add("lk-find");
          box.className = "out links";
          place.replaceWith(find);
        } else if (alone) fillCard(place, url, value, opts);
        else place.remove();
        opts.grew?.();
      });
    }
    return box;
  }

  // Rows for pages the app itself gives ([{ url, title }]), with nothing read of them and nothing asked.
  function rows(pages, opts) {
    const box = el("div", "out links");
    for (const { url, title } of pages) {
      const host = hostOf(url);
      const row = anchor(url, "lk");
      outRow(row, { tone: "web", tile: mark(host, opts, "", false), name: title || host, about: title ? host : "" });
      box.append(row);
    }
    return box;
  }

  return { urls, lone, inline, cards, rows, icon, preview, guard };
})();
