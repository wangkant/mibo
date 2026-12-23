"use strict";
// A chat's thread as it is drawn: a line for each new day, the character's words in runs with its face, name and
// time once at the start of each, the questions a step waits on among them, the person's words in soft bubbles with
// what they attached, the quiet remarks, the line where older turns became a checkpoint, and the typing row while a
// reply is on its way. The chat (chat.js) makes one of these per chat view and keeps what was sent and seen.
window.paThread = (() => {
  const { I, el, button, svg, fill, outRow, goes } = window.paKit;
  // The character's messages further apart than this start a new run, with its name and time again.
  const RUN_GAP_MS = 10 * 60 * 1000;
  // How a question ended: its tile.
  const ENDS = { yes: ["done", I.seen], no: ["not", I.x], unanswered: ["not", I.x] };

  // An ISO time, or epoch seconds (remarks keep those) or milliseconds.
  const when = (at) => {
    const time = typeof at === "number" ? (at < 1e12 ? at * 1000 : at) : at ? new Date(at).getTime() : NaN;
    return Number.isFinite(time) && time > 0 ? time : 0;
  };
  const dayKey = (time) => {
    const d = new Date(time);
    return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
  };
  const timeOf = (time) =>
    new Date(time).toLocaleTimeString(paI18n.locale, { hour: "numeric", minute: "2-digit" });
  const stamp = (time, className = "") => {
    const node = el("time", className, timeOf(time));
    node.dateTime = new Date(time).toISOString();
    return node;
  };
  const isRemark = (item) => item.remark === true || item.kind === "remark";
  // A thing brought with no sentence of its own is said by its title: not twice.
  function saysTitle(text, card) {
    const words = String(text || "").replace(/[…\s.]+$/, "");
    return !words || (card.title || "").startsWith(words) || text === card.url;
  }

  // `env`: messages (the thread's box), id (the chat's), say(key), words() (the chat's words), displayName(), face(),
  // picture(path) giving a blob address, attachedText(path), links (what the link cards and the steps
  // take from the chat), findCard(card), choices(list) for a message's choices, ask(text) to send a message from
  // under a reply, grew() when something grew after it was drawn.
  function create(env) {
    const { messages, say, links } = env;
    // Where the thread was last drawn to: the day, and the character's open run of messages; and when the
    // checkpoint or the cleared mark the thread shows was written (app/welcome.py PageChat.summary).
    let lastDay = "",
      run = null,
      marked = 0;
    const linkCards = (text, skip = "") => window.paLinks.cards(window.paLinks.urls(text, [skip]), links);

    function reset() {
      messages.replaceChildren();
      lastDay = "";
      run = null;
      marked = 0;
    }
    // A new day gets its line before its first message.
    function separate(time) {
      if (!time || dayKey(time) === lastDay) return;
      lastDay = dayKey(time);
      const line = el("div", "day", window.paKit.dayLabel(time, env.words()));
      line.setAttribute("role", "separator");
      messages.append(line);
    }
    // The open run of the character's messages, or a new one with its face, name and time.
    function botRun(time) {
      const open =
        run && run.node === messages.lastElementChild &&
        (!time || !run.last || (dayKey(time) === dayKey(run.last) && time - run.last < RUN_GAP_MS));
      if (open) {
        if (time) run.last = time;
        return run.body;
      }
      const node = el("section", "ai");
      const body = el("div", "ai-body");
      const meta = el("div", "ai-meta");
      meta.append(el("span", "ai-name", env.displayName()));
      if (time) meta.append(stamp(time, "ai-time"));
      body.append(meta);
      node.append(env.face("ai-face"), body);
      messages.append(node);
      run = { node, body, last: time };
      return body;
    }
    // A line taken out of a run: a run left with nothing in it goes too.
    function unline(node) {
      const section = node.closest(".ai");
      node.remove();
      if (section && !section.querySelector(".line")) {
        section.remove();
        if (run?.node === section) run = null;
      }
    }

    function pictureGone(holder) {
      holder.classList.remove("loading", "pa-shimmer");
      holder.classList.add("gone");
      holder.textContent = say("pictureGone");
    }
    async function showPicture(holder, name, alt = say("picture")) {
      try {
        const url = name.startsWith("blob:") ? name : await env.picture(`/api/chat/picture/${encodeURIComponent(name)}`);
        const image = el("img");
        image.alt = alt;
        image.addEventListener("load", env.grew, { once: true });
        image.src = url;
        holder.classList.remove("loading", "pa-shimmer");
        holder.replaceChildren(image);
      } catch {
        pictureGone(holder);
      }
    }
    function pictureNode(item) {
      const holder = el("div", "pic loading pa-shimmer");
      if (item.picture) showPicture(holder, item.picture);
      else pictureGone(holder);
      return holder;
    }
    // What the person attached, above their words: pictures as they are, files as chips that open.
    function attachedNode(list) {
      const box = el("div", "me-att");
      for (const item of list) {
        if (item.kind === "picture") {
          const holder = el("div", "pic loading pa-shimmer");
          showPicture(holder, item.url || item.name, say("myPicture"));
          box.append(holder);
          continue;
        }
        // A video by its first picture, and what of it went: how many pictures, and no sound.
        if (item.kind === "video") {
          const node = el("figure", "att-sent-video");
          const holder = el("div", "pic loading pa-shimmer");
          showPicture(holder, item.url || item.name, say("myVideo"));
          node.append(holder, el("figcaption", "att-size", say("videoNote")
            .replace("{time}", window.paAttach.lengthOf(item.seconds)).replace("{n}", item.frames.length)));
          node.title = item.file;
          box.append(node);
          continue;
        }
        // A page from the app's browser opens the way every link opens.
        if (item.kind === "page") {
          const link = window.paPlus.pageChip(item, "a");
          link.href = item.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          box.append(link);
          continue;
        }
        const node = el("div", "att-sent");
        // Stored ones open: those of a message still on its way have no name yet.
        const head = item.name ? button("att att-file", "", () => showFile(node, head, item.name)) : el("div", "att att-file");
        head.append(window.paAttach.fileWords(item, say));
        if (item.name) {
          head.setAttribute("aria-expanded", "false");
          head.setAttribute("aria-label", `${say("showFile")}: ${item.file}`);
        }
        node.append(head);
        box.append(node);
      }
      return box;
    }
    async function showFile(node, head, name) {
      const open = head.getAttribute("aria-expanded") !== "true";
      head.setAttribute("aria-expanded", String(open));
      node.querySelector(".att-text")?.remove();
      if (!open) return;
      const text = el("pre", "att-text pa-shimmer");
      node.append(text);
      try {
        text.textContent = await env.attachedText(`/api/chat/file/${encodeURIComponent(name)}`);
      } catch {
        text.classList.add("gone");
        text.textContent = say("fileGone");
      }
      text.classList.remove("pa-shimmer");
    }
    // A find quoted at the head of the person's bubble: a rule, its picture, its title.
    function quoteNode(quote) {
      const node = el("div", "quote");
      if (quote.picture) {
        const thumb = el("span", "quote-thumb");
        const img = el("img");
        img.alt = "";
        env.picture(quote.picture)
          .then((url) => {
            img.src = url;
          })
          .catch(() => thumb.remove());
        thumb.append(img);
        node.append(thumb);
      }
      node.append(el("span", "quote-title", quote.title || quote.site || ""));
      return node;
    }

    function userNode(item) {
      const node = el("section", "me");
      // What their side of the page says to the eye.
      node.append(el("span", "chat-sr", say("youSaid").replace("{time}", timeOf(when(item.at) || Date.now()))));
      if (item.attachments?.length) node.append(attachedNode(item.attachments));
      const bubble = el("div", "bubble");
      if (item.quote) {
        bubble.classList.add("has-quote");
        bubble.append(quoteNode(item.quote));
      }
      if (item.picture !== undefined) bubble.append(pictureNode(item));
      else if (item.text) bubble.append(window.paChatText.linked(el("span", "bubble-text"), item.text, links));
      // Attachments alone need no empty bubble under them.
      if (bubble.firstChild) node.append(bubble);
      const sent = item.picture === undefined && linkCards(item.text);
      if (sent) node.append(sent);
      if (item.choices?.length) node.append(env.choices(item.choices));
      // Longer than the model reads at once: it read the head and the tail (dm._cut_message).
      if (item.cut) node.append(el("small", "msg-mark msg-cut", say("cut")));
      node.dataset.at = item.at || "";
      return node;
    }
    // It waits, or the answer is on its way.
    const isOpen = (ask) => ask.state === "waiting" || ask.state === "answering";
    // The person's turn: the mark, and the line that says it.
    function turnMark() {
      const mark = el("span", "asks-mark");
      mark.append(svg(I.bang));
      return mark;
    }
    function waits(words) {
      const node = el("p", "run-step asks");
      node.append(turnMark(), el("span", "run-said", words));
      return node;
    }
    // A question in the thread (its words and buttons stand at the message box while it waits, chatask.js): that it
    // waits; once it is over a row that says how and when, open to what it was decided on.
    function askNode({ text, ask }) {
      const asked = paI18n.words("activity").status.asked;
      if (isOpen(ask)) return waits(asked);
      const w = paI18n.words("ask");
      const time = when(ask.at);
      // One about a page may still be answered by the next message beside it ("left").
      const left = ask.state === "left";
      const mark = el("span");
      if (left) mark.append(turnMark());
      const [tone, tile] = left ? ["time", mark] : ENDS[ask.state];
      const about = left ? asked : fill(w[ask.state], { time: time ? timeOf(time) : "" });
      const { question, cost } = window.paActivity.saidOf(text, ask);
      const facts = [...(cost ? [el("p", "", cost)] : []), ...askFacts(ask)];
      const row = { tone, tile, name: question, about };
      const box = el("div", "out");
      if (!facts.length) {
        box.append(outRow(el("div", "wraps"), row));
        return box;
      }
      const fold = el("details", "ask-kept");
      const held = el("div", "out-in");
      held.append(...facts);
      fold.append(outRow(el("summary"), row, goes()), held);
      fold.addEventListener("toggle", env.grew);
      box.append(fold);
      return box;
    }
    // What an answered question was decided on: every line of the step, the words it quoted, the page or window as it
    // was, and the rest under its fold.
    function askFacts(ask) {
      const { lines, quote, picture, ...rest } = ask.detail || {};
      return [lines?.length && window.paActivity.askLines(lines), quote && el("blockquote", "ask-quote", quote),
        picture && pictureNode({ picture }), window.paActivity.asked({ ...ask, detail: rest }, { grew: env.grew })].filter(Boolean);
    }
    const askLine = (ask) => messages.querySelector(`.line[data-ask="${CSS.escape(ask.id)}"]`);
    // A question that no longer waits, drawn again in its place; one that waits again keeps its line and the steps on it.
    function settle(text, ask) {
      const line = askLine(ask);
      if (line && !(isOpen(ask) && line.querySelector(":scope > .asks"))) line.replaceChildren(askNode({ text, ask }));
    }

    // One of the character's messages, a line in `body` (its run).
    function replyLine(item, body) {
      const node = el("div", "line");
      // Its reasoning and what it did for the reply, above its words (activity.js): above the first of them when it
      // said several.
      const above = [window.paActivity.thought(item), window.paActivity.summary(item, links)].filter(Boolean);
      const first = above.length && body.querySelector(":scope > .line:not(.typing)");
      if (first) first.before(...above);
      else node.append(...above);
      if (item.ask) {
        node.dataset.ask = item.ask.id;
        // Announced where it is asked (chatask.js), once.
        node.setAttribute("aria-live", "off");
        node.append(askNode(item));
        body.append(node);
        return node;
      }
      // A line that is only an address is said by its card.
      const said = window.paChatText.wordsOf(item.text);
      const words = item.stopped ? window.paChatText.whole(said) : said;
      if (item.picture !== undefined) node.append(pictureNode(item));
      else if (!(item.card && saysTitle(item.text, item.card)) && words) node.append(window.paChatText.sayNode(words, links, say));
      const cards = item.picture === undefined && linkCards(item.text, item.card?.url);
      if (cards) node.append(cards);
      if (item.stopped) node.append(el("small", "msg-mark msg-stopped", say("stopped")));
      // The turn worked in the app's browser: a row for the page, which brings it up (browsechip.js).
      const browsed = window.paBrowseChip.done(item, env.displayName(), links);
      if (browsed) node.append(browsed);
      // The files it made or changed, a row each that opens it in the panel beside the chat (madefiles.js).
      const made = window.paMade.cards(item, links);
      if (made) node.append(made);
      // The files the reply changed, with Undo these changes (activity.js).
      const changed = window.paActivity.changes(item, links);
      if (changed) node.append(changed);
      // A scheduled task's mark, what the reply did to tasks, and what a run left for them (schedulechat.js).
      window.paScheduleChat.decorate(node, item, env.ask);
      const from = window.paActivity.sources(item.sources, links);
      if (from) node.append(from);
      if (item.card) {
        node.classList.add("has-find");
        node.append(env.findCard(item.card));
        if (item.card.id) node.dataset.item = item.card.id;
      }
      body.append(node);
      return node;
    }
    // A message drawn at the thread's end, after its day's line if it starts a day; the node drawn.
    function draw(item) {
      const time = when(item.at);
      separate(time);
      if (item.role === "user") {
        const node = userNode(item);
        messages.append(node);
        return node;
      }
      if (item.role === "memory") {
        // What memory kept or changed stays in the chat's record, where forgetting an item still removes it, and is
        // not shown; memory makes its own room and is never full (recall/person.py).
        const unseen = el("div", "chat-unseen");
        unseen.hidden = true;
        messages.append(unseen);
        return unseen;
      }
      if (isRemark(item)) {
        // A passing remark: no face, quieter, on the text's edge.
        const node = el("p", "aside");
        node.append(el("span", "", item.text));
        if (time) node.append(stamp(time));
        messages.append(node);
        return node;
      }
      return replyLine(item, botRun(time));
    }

    function typingRow() {
      const body = botRun(Date.now());
      const node = el("div", "line typing");
      // Its clock and its lines change by the second: what a screen reader hears of them is chat.js's status line.
      node.setAttribute("aria-live", "off");
      const dots = el("span", "dots");
      dots.append(el("i"), el("i"), el("i"));
      // While a reply is on its way: what the character is looking up for it.
      node.append(dots, el("span", "doing"));
      body.append(node);
      env.grew();
      return node;
    }

    // The words of the reply on its way as they are written, in the place of the row's dots; words the reply does not
    // keep (a step follows them) go again. Written anew they may be shorter: the row keeps its height, so the thread
    // does not jump.
    function liveWords(row, text) {
      const words = window.paChatText.wordsOf(text);
      let node = row.querySelector(":scope > .say");
      if (!words) return node?.remove();
      if (!node) {
        node = el("div", "say rich");
        // Read out once the reply is whole.
        node.setAttribute("aria-busy", "true");
        row.querySelector(":scope > .dots").before(node);
      }
      const high = node.offsetHeight;
      window.paChatText.write(node, words, say);
      if (node.offsetHeight < high) node.style.minHeight = `${high}px`;
    }

    // Where the chat's older turns became its checkpoint, one quiet line before the first message the model still
    // reads whole, with the checkpoint's text under it on request; where its context was cleared, the line it left.
    // Drawn again only when a new one was written.
    function mark(summary) {
      if ((summary?.at || 0) === marked) return;
      marked = summary?.at || 0;
      messages.querySelector(":scope > .chat-compacted")?.remove();
      if (!summary) return;
      const node = el("div", "chat-compacted");
      const line = el("p", "chat-compacted-line");
      line.append(el("span", "", say(summary.cleared ? "contextCleared" : "compacted")));
      node.append(line);
      if (!summary.cleared) {
        const text = el("div", "chat-summary", summary.text);
        text.hidden = true;
        text.id = `chat-summary-${env.id}`;
        const open = button("pa-btn pa-btn-link", say("showSummary"), () => {
          text.hidden = !text.hidden;
          open.textContent = say(text.hidden ? "showSummary" : "collapse");
          open.setAttribute("aria-expanded", String(!text.hidden));
          if (!text.hidden) env.grew();
        });
        open.setAttribute("aria-expanded", "false");
        open.setAttribute("aria-controls", text.id);
        line.append(open);
        node.append(text);
      }
      // The first turn the model still reads whole was heard at "from" (engine/dm.py), and the page keeps its messages'
      // times to the second: after a checkpoint, the last of their messages sent by then; after a clear, the first
      // sent after it.
      const mine = [...messages.querySelectorAll(":scope > .me[data-at]")];
      const from = summary.from * 1000;
      const first = summary.cleared ? mine.find((one) => Date.parse(one.dataset.at) > from)
        : mine.findLast((one) => Date.parse(one.dataset.at) <= from);
      if (first) first.before(node);
      else {
        messages.append(node);
        env.grew();
      }
    }

    // What became of a server's form (toolcard.js), over the row `waiting` of the reply that goes on.
    function told(waiting, { yes, name, about }) {
      const [tone, tile] = ENDS[yes ? "yes" : "no"];
      const node = el("div", "line");
      const box = el("div", "out");
      box.append(outRow(el("div", "wraps"), { tone, tile, name, about }));
      node.append(box);
      waiting.before(node);
      env.grew();
    }

    return { reset, draw, unline, typingRow, liveWords, quoteNode, mark, settle, askLine, waits, told, pictureNode };
  }

  return { create };
})();
