"use strict";
// A chat's thread as it is drawn: a line for each new day, the character's words in runs with its face once at the
// start of each, a line for each question a step asked among them, the person's words in soft bubbles with
// what they attached, the quiet remarks, the line where older turns became a checkpoint, and the typing row while a
// reply is on its way. The chat (chat.js) makes one of these per chat view and keeps what was sent and seen.
window.paThread = (() => {
  const { I, el, button, svg, iconButton, outRow, scrolls, orPlain } = window.paKit;
  // The character's messages further apart than this start a new run, with its face again.
  const RUN_GAP_MS = 10 * 60 * 1000;
  // How long a copy just made is said on its button [own choice].
  const COPIED_MS = 1500;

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
  // As much of an attached file's text as the panel draws of a file (shell/made.py): a workbook's can be many megabytes.
  const SHOWN_CHARS = 200000;
  const isRemark = (item) => item.remark === true || item.kind === "remark";
  // A thing brought with no sentence of its own is said by its title: not twice.
  function saysTitle(text, card) {
    const words = String(text || "").replace(/[…\s.]+$/, "");
    return !words || (card.title || "").startsWith(words) || text === card.url;
  }

  // `env`: messages (the thread's box), id (the chat's), say(key), problem(code) (a reason with a link of its own, or
  // null) and act(code) (the first things to do about it, modelbar.js), words() (the chat's words), displayName(), face(),
  // picture(path) giving a blob address, attachedText(path), links (what the link cards and the steps
  // take from the chat), findCard(card), choices(list) for a message's choices, ask(text) to send a message from
  // under a reply, confirm(question) to ask before something goes for good, more() whether messages older than the first drawn are left to read, grew() when something grew
  // after it was drawn, edit(item) to edit one of theirs and send it again.
  function create(env) {
    const { say, links } = env;
    // Where a message is drawn: the thread's box, or beside it while older ones are (`before`).
    let { messages } = env;
    // Where the thread was last drawn to: the day, and the character's open run of messages; and when the
    // checkpoint or the cleared mark the thread shows was written (app/welcome.py PageChat.summary).
    let lastDay = "",
      run = null,
      marked = 0;
    // The questions drawn, by id.
    const asks = new Map();

    function reset() {
      messages.replaceChildren();
      lastDay = "";
      run = null;
      marked = 0;
      asks.clear();
    }
    // A new day gets its line before its first message.
    function separate(time) {
      if (!time || dayKey(time) === lastDay) return;
      lastDay = dayKey(time);
      const line = el("div", "day", window.paKit.dayLabel(time, env.words()));
      line.dataset.day = lastDay;
      line.classList.toggle("today", lastDay === dayKey(Date.now()));
      line.setAttribute("role", "separator");
      messages.append(line);
    }
    // The open run of the character's messages, or a new one with its face.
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
      // A heading a run and a message, so a screen reader's keys go from one to the next.
      body.append(el("h2", "ai-name chat-sr", env.displayName()));
      node.append(env.face("ai-face"), body);
      messages.append(node);
      run = { node, body, last: time };
      return body;
    }
    // What `node`, one of the character's messages, begins with: its run's face when it opens the run.
    const head = (node) => (node === node.closest(".ai")?.querySelector(".line") ? node.closest(".ai") : node);
    // The line that says what follows is new, over `node`, or on the day's line where that stands there; the one before
    // it goes.
    function fresh(node) {
      messages.querySelector(".chat-new")?.remove();
      if (!node) return null;
      const first = head(node);
      const day = first.previousElementSibling;
      if (day?.matches(".day")) {
        day.append(el("span", "chat-new", say("newHere")));
        return day;
      }
      const line = el("div", "day chat-new", say("newHere"));
      line.setAttribute("role", "separator");
      first.before(line);
      return line;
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
        // A page attached by a version before 0.6.0.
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
        const head = item.name ? button("att att-file", "", () => showFile(node, head, item)) : el("div", "att att-file");
        head.append(window.paAttach.fileWords(item, say));
        if (item.name) {
          head.setAttribute("aria-expanded", "false");
          head.title = say("showFile");
        }
        node.append(head);
        box.append(node);
      }
      return box;
    }
    async function showFile(node, head, item) {
      const open = head.getAttribute("aria-expanded") !== "true";
      head.setAttribute("aria-expanded", String(open));
      for (const shown of node.querySelectorAll(".att-text, .att-pages, .made-cut")) shown.remove();
      if (!open) return;
      // A scanned PDF's pages, as they went; one with no text at all has only them.
      if (item.frames) {
        const pages = el("div", "att-pages");
        for (const [k, name] of item.frames.entries()) {
          const holder = el("div", "pic loading pa-shimmer");
          showPicture(holder, name, paI18n.t("made.page", { n: item.pages[k] }));
          pages.append(holder);
        }
        node.append(pages);
      }
      if (item.count) return;
      const text = scrolls(el("pre", "att-text pa-shimmer"));
      node.append(text);
      try {
        const whole = await env.attachedText(`/api/chat/file/${encodeURIComponent(item.name)}`);
        text.textContent = whole.slice(0, SHOWN_CHARS);
        if (whole.length > SHOWN_CHARS && text.isConnected) text.after(el("p", "made-cut", paI18n.words("made").cut));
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
      node.append(el("h2", "chat-sr", say("youSaid").replace("{time}", timeOf(when(item.at) || Date.now()))));
      if (item.attachments?.length) node.append(attachedNode(item.attachments));
      // What it pointed at (chatrefer.js).
      if (item.refs?.length) {
        const refs = el("div", "me-att me-refs");
        refs.append(...item.refs.map(window.paAttach.refChip));
        node.append(refs);
      }
      // Edit, on their latest message once answered (chat.css), as Claude Code's rewind and Codex's backtrack offer;
      // drawn under the words, it comes before them, as the words are read last.
      if (item.seq && !item.answers && !item.assigned && !item.pending)
        node.append(iconButton("icon-btn msg-edit", I.pencil, say("edit"), () => env.edit(item)));
      const bubble = el("div", "bubble");
      if (item.quote) {
        bubble.classList.add("has-quote");
        bubble.append(quoteNode(item.quote));
      }
      const words = window.paChatText.wordsOf(item.text);
      if (item.picture !== undefined) bubble.append(pictureNode(item));
      else if (words) bubble.append(window.paChatText.linked(el("span", "bubble-text"), words, links));
      // Attachments alone, or an address, need no empty bubble.
      if (bubble.firstChild) node.append(bubble);
      const cards = item.picture === undefined && window.paLinks.cards(item.text, links);
      if (cards) node.append(cards);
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
    // A question that is over, as one quiet line: what it asked about, the time, and that it was not done where it was not;
    // the line opens to what it was decided on. While it waits it stands at the message box alone (chatask.js).
    function askNode({ text, ask }) {
      const w = paI18n.words("activity").status;
      // One about a page may still be answered by the next message beside it ("left").
      const left = ask.state === "left";
      const time = !left && when(ask.at);
      const ended = { yes: "", no: w.declined, unanswered: w.unanswered, left: w.asked }[ask.state];
      const { question, cost } = window.paActivity.saidOf(text, ask);
      return window.paCode.line([left ? turnMark() : svg(ask.state === "yes" ? I.seen : I.skip),
        el("span", "run-said", window.paActivity.actOf(question)), ...(ended ? [el("span", "act-status", ended)] : []),
        ...(time ? [stamp(time, "run-took")] : [])], [...(cost ? cost.split("\n").map((line) => el("p", "", line)) : []), ...askFacts(ask)], env.grew);
    }
    // What an answered question was decided on: every line of the step, the words it quoted, the page or window as it
    // was, and the rest.
    function askFacts(ask) {
      const { lines, quote, picture, ...rest } = ask.detail || {};
      const more = el("div");
      // The question's line is the fold here.
      more.append(...[...window.paActivity.asked({ ...ask, detail: rest })?.children || []].slice(1));
      return [lines?.length && window.paActivity.askLines(lines), ...window.paActivity.command({ ...ask, detail: rest }), quote && el("blockquote", "ask-quote", quote),
        picture && pictureNode({ picture }), more.firstChild && more].filter(Boolean);
    }
    const askLine = (id) => messages.querySelector(`.line[data-ask="${CSS.escape(id)}"]`);
    // A question over, drawn in its place, their answer with it.
    function settle(text, ask) {
      const line = askLine(ask.id);
      if (!line || isOpen(ask)) return;
      asks.set(ask.id, ask);
      line.replaceChildren(orPlain(() => askNode({ text, ask }), () => wordsAlone(text)));
      const answer = line.closest(".ai").nextElementSibling;
      if (answer?.matches(".me") && isTold(ask, answer.querySelector(".bubble-text")?.textContent)) hold(answer, line, when(ask.at));
    }
    // An answer the question's line says already: a yes, but for a press that allows more than this once, or its own words
    // for a no. Any other words are a message.
    const isTold = (ask, words) =>
      ask?.state === "yes" ? words !== ask.always && words !== ask.once : ask?.state === "no" && words === ask.decline;
    // Held out of sight on that line, so the reply goes on under it in the same run, however long the answer took.
    function hold(answer, line, time) {
      answer.hidden = true;
      line.append(answer);
      if (time && run?.node === line.closest(".ai")) run.last = time;
    }
    // A message's words alone, where the rest of it could not be drawn.
    function wordsAlone(text) {
      const node = el("div", "say");
      node.append(el("p", "", text), el("small", "msg-mark", say("notWhole")));
      return node;
    }
    function plainly(item) {
      if (item.role !== "user") {
        const node = el("div", "line");
        if (item.ask) node.dataset.ask = item.ask.id;
        node.append(wordsAlone(item.text));
        botRun(when(item.at)).append(node);
        return node;
      }
      const node = el("section", "me");
      const bubble = el("div", "bubble");
      bubble.append(wordsAlone(item.text));
      node.append(bubble);
      messages.append(node);
      return node;
    }

    // Why a reply did not come or is not whole, and what to do: `code`, a word of the chat's, and what the provider said
    // with it (workspace._why), when it takes requests again, and its own sentence on a press.
    function reason(code, { until = 0, said = "" } = {}) {
      const node = el("span", "why");
      const at = new Date(until * 1000);
      const day = dayKey(at) === dayKey(Date.now()) ? {} : { month: "short", day: "numeric" };
      const time = at > Date.now() && at.toLocaleString(paI18n.locale, { ...day, hour: "numeric", minute: "2-digit" });
      if (time && code === "model_limited") node.append(paI18n.t("chat.limitedUntil", { time }));
      else node.append(env.problem(code) || say(code), ...(time ? [" ", paI18n.t("chat.retryAt", { time })] : []));
      if (!said) return node;
      const words = el("span", "why-said", paI18n.t("chat.providerSaid", { said }));
      words.hidden = true;
      const more = button("why-more", paI18n.t("activity.more"), () => {
        words.hidden = !words.hidden;
        more.setAttribute("aria-expanded", String(!words.hidden));
        env.grew();
      });
      more.setAttribute("aria-expanded", "false");
      node.append(" ", more, words);
      return node;
    }

    // One of the character's messages, a line in `body` (its run).
    function replyLine(item, body) {
      const node = el("div", "line");
      if (item.ask) {
        node.dataset.ask = item.ask.id;
        // Announced where it is asked (chatask.js), once.
        node.setAttribute("aria-live", "off");
        asks.set(item.ask.id, item.ask);
        if (!isOpen(item.ask)) node.append(askNode(item));
        body.append(node);
        return node;
      }
      // What it did for the reply, or its reasoning alone, above its words (activity.js): above the first of them when it
      // said several, under the last question of the turn.
      const above = window.paActivity.summary(item, links) || window.paActivity.thought(item);
      const lines = [...body.querySelectorAll(":scope > .line:not(.typing)")];
      const first = above && lines[lines.findLastIndex((one) => one.dataset.ask) + 1];
      if (first) first.before(above);
      else if (above) node.append(above);
      const said = window.paChatText.wordsOf(item.text);
      const words = item.stopped ? window.paChatText.whole(said) : said;
      if (item.picture !== undefined) node.append(pictureNode(item));
      else if (!(item.card && saysTitle(item.text, item.card)) && words) node.append(window.paChatText.sayNode(words, links, say));
      const cards = item.picture === undefined && window.paLinks.cards(item.text, links, item.card?.url);
      if (cards) node.append(cards);
      if (item.stopped) node.append(el("small", "msg-mark msg-stopped", say("stopped")));
      // Cut off at the model's limit, or ended by a failure after its steps (engine/dm.py).
      if (item.short || item.why) {
        const mark = el("div", "msg-stopped line-note");
        mark.append(reason(item.why?.code || "short", item.why), ...env.act(item.why?.code), window.paActivity.goOn(links));
        node.append(mark);
      }
      // The browser of versions before 0.6.0 (app/pastbrowser.py): the tabs left open in it, and its data to delete.
      if (item.tabs) node.append(window.paLinks.rows(item.tabs, links));
      if (item.pastBrowser) node.append(pastRow());
      // The files it gives: a picture as it is, any other a row that opens it in the panel beside the chat (madefiles.js).
      const made = window.paMade.cards(item, links);
      if (made) node.append(made);
      // Under it all: a copy of it, its sources, the way to take its changes back, and when it came.
      const foot = el("div", "act-src");
      // The files the reply changed (activity.js).
      const changed = window.paActivity.changes(item, links, foot, made?.given);
      if (changed) node.append(changed);
      if (item.retold) node.append(retoldRow(item.seq));
      if (item.settings?.length) node.append(settingRows(item.settings));
      // A scheduled task's mark, what the reply did to tasks, and what a run left for them (schedulechat.js).
      window.paScheduleChat.decorate(node, item, env.ask);
      // A character the reply added (packchat.js).
      window.paPackChat.decorate(node, item);
      foot.prepend(...[!(item.short || item.why) && window.paActivity.unanswered(item) && window.paActivity.goOn(links),
        item.text && item.picture === undefined && !item.card && copier(item.text),
        window.paActivity.sources(item.sources, links)].filter(Boolean));
      if (foot.firstChild && when(item.at)) foot.append(stamp(when(item.at), "ai-time"));
      node.append(foot);
      if (item.card) {
        node.classList.add("has-find");
        node.append(env.findCard(item.card));
        if (item.card.id) node.dataset.item = item.card.id;
      }
      body.append(node);
      return node;
    }
    // Copy the reply, as it was written: on hover, and under the latest always (activity.css).
    function copier(text) {
      let back = 0;
      const copy = iconButton("icon-btn msg-copy", I.copy, say("copy"), async () => {
        await navigator.clipboard.writeText(text);
        paint(I.seen, say("copied"));
        clearTimeout(back);
        back = setTimeout(() => paint(I.copy, say("copy")), COPIED_MS);
      });
      const paint = (icon, words) => {
        copy.replaceChildren(svg(icon));
        copy.title = words;
        copy.setAttribute("aria-label", words);
      };
      return copy;
    }
    // What they said changed the agent's instructions (engine/agentchats.py KEEPS): the row that takes it back.
    function retoldRow(seq) {
      const about = el("span");
      about.setAttribute("role", "status");
      const undo = button("pa-btn pa-btn-sm out-act", paI18n.t("agents.undo"), async () => {
        undo.disabled = true;
        about.textContent = await links.api("agents/undo", { chat: env.id, seq })
          .then(() => paI18n.t("agents.undone"), () => paI18n.t("agents.errors.agent_changed"));
        undo.remove();
      });
      const list = el("div", "out");
      list.append(outRow(el("div", "wraps"), { tile: I.pencil, name: paI18n.t("agents.retold"), about }, undo));
      return list;
    }
    // The app's settings and the agents the reply changed at their word (panels/appsettings.py): a row each, with its undo.
    function settingRows(rows) {
      const list = el("div", "out");
      const t = paI18n.words("schedulechat");
      for (const { id, name, about, undo, undone } of rows) {
        const told = el("span", "", undone ? t.undone : about);
        told.setAttribute("role", "status");
        const back = undo && !undone && button("pa-btn pa-btn-sm out-act", t.undo, async () => {
          paKit.toBox(back);
          back.disabled = true;
          told.textContent = await links.api("settings/undo", { id }).then(() => t.undone, () => paI18n.t("appmap.undoGone"));
          back.remove();
        });
        list.append(outRow(el("div", "wraps"), { tile: I.tune, name, about: told }, ...(back ? [back] : [])));
      }
      return list;
    }
    function pastRow() {
      const { press, about } = window.paPastBrowser.create("pa-btn pa-btn-sm out-act", env.confirm, (pressed) => {
        paKit.toBox(pressed);
        pressed.remove();
      });
      const list = el("div", "out");
      list.append(outRow(el("div", "wraps past-row"), { tile: I.globe, name: paI18n.t("pastbrowser.title"), about }, press));
      return list;
    }
    // A message drawn at the thread's end, after its day's line if it starts a day; the node drawn.
    const draw = (item) => orPlain(() => whole(item), () => plainly(item));
    function whole(item) {
      const time = when(item.at);
      const line = item.answers && askLine(item.answers);
      if (line && isTold(asks.get(item.answers), item.text)) {
        const node = el("div", "me");
        hold(node, line, time);
        return node;
      }
      separate(time);
      if (item.role === "talk") {
        // “New topic”: one quiet line where the model began again (engine/pagechat.py TALK).
        const node = el("div", "chat-compacted chat-talk");
        node.append(el("p", "chat-compacted-line", paI18n.t("app.newTalk")));
        messages.append(node);
        return node;
      }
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

    // Older messages, drawn by `show(item)`, over the first there is; a day both share keeps one line.
    function before(items, show) {
      const [box, day, open] = [messages, lastDay, run];
      messages = el("div");
      lastDay = "";
      run = null;
      for (const item of items) show(item);
      if (box.firstElementChild?.dataset.day === lastDay) box.firstElementChild.remove();
      box.prepend(...messages.childNodes);
      [messages, lastDay, run] = [box, day, open];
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
    // Drawn again only when a new one was written, and only once the messages it stands among are drawn.
    function mark(summary) {
      if ((summary?.at || 0) === marked) return;
      // The first turn the model still reads whole was heard at "from" (engine/dm.py), and the page keeps its messages'
      // times to the second.
      const mine = summary ? [...messages.querySelectorAll(":scope > .me[data-at]")] : [];
      const heard = (one) => Date.parse(one.dataset.at) <= summary.from * 1000;
      if (summary && env.more() && !mine.some(heard)) return;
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
      // After a checkpoint, the last of their messages sent by then; after a clear, the first sent after it.
      const first = summary.cleared ? mine.find((one) => !heard(one)) : mine.findLast(heard);
      if (first) first.before(node);
      else {
        messages.append(node);
        env.grew();
      }
    }

    // What became of a server's form (toolcard.js), over the row `waiting` of the reply that goes on.
    function told(waiting, { yes, name, about }) {
      const node = el("div", "line");
      node.append(window.paCode.line([svg(yes ? I.seen : I.skip), el("span", "run-said", name), el("span", "act-status", about)], []));
      waiting.before(node);
      env.grew();
    }

    return { reset, draw, before, unline, head, fresh, typingRow, liveWords, quoteNode, mark, settle, askLine: (ask) => askLine(ask.id), waits, told,
      pictureNode, reason };
  }

  return { create };
})();
