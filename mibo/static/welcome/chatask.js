"use strict";
// The question a step of a reply waits on (safety/cardwait.py), in a chat: how it now stands, the person's answer to
// it, and the question and the answer joining the chat as it keeps them while the reply is on its way. The question
// stands on top of the message box, in it, where it is answered: its sentence and what it costs, with the word that opens
// the rest, its buttons, and what it is decided on; the thread keeps a line that it waits and later what
// became of it (chatthread.js). A server's form (toolcard.js) stands in the same place. The chat (chat.js) makes one of
// these per chat view.
window.paChatAsk = (() => {
  const { el, button, fill, pressHeaders, toBox, scrolls, orPlain } = window.paKit;
  // This many of the step's lines stand in sight; the rest are under the fold.
  const LINES = 5;

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), parts (the chat's named nodes),
  // thread (chatthread.js), picture(path) a blob address; of the chat: visible(), atBox(), keepEnd(), showMessage(item); of the composer: pasted, plus, attached, grow(),
  // paintPlaceholder(empty), syncSend(); of sending: typing(), sendQueued().
  function create(env) {
    const { view, parts, thread, picture, visible, atBox, keepEnd, showMessage, pasted, plus, attached, grow, paintPlaceholder,
      syncSend, typing, sendQueued } = env;
    // The person's answers drawn before the chat kept them, by the question's id.
    const answers = new Map();
    // The question at the box: the one that waits (view.question), or the one whose answer is on its way.
    let up = null;
    // Whether the box says why an answer did not reach the question.
    let refused = false;

    // ---- What stands at the box
    // `title` and under it `about`, each of its lines on its own; `facts` and `buttons`, and `foot` between them, in sight
    // however long the facts; `fold`, the last of the facts, shut until a word at the end of the lines opens it.
    function put({ id, title, about = "", facts, fold = null, foot = [], buttons }) {
      const words = el("h2", "", title);
      words.id = `ask-title-${id}`;
      const more = about.split("\n").filter(Boolean).map((line, n) => Object.assign(el("p", "", line), { id: `ask-about-${id}-${n}` }));
      parts.askLead.replaceChildren(scrolls(words), ...more);
      const held = scrolls(el("div", "askfacts"));
      held.append(...facts, ...(fold ? [fold] : []));
      if (fold) {
        const press = button("pa-btn pa-btn-link ask-more", paI18n.t("ask.more"), () => {
          fold.open = !fold.open;
          press.setAttribute("aria-expanded", String(fold.open));
        });
        press.setAttribute("aria-expanded", "false");
        parts.askLead.append(press);
      }
      const under = el("div", "ask-foot");
      under.append(...foot);
      const row = el("div", "ask-buttons");
      row.append(...buttons);
      empty();
      parts.askBody.append(...[held, under, row].filter((node) => node.childElementCount));
      parts.askBody.setAttribute("role", "group");
      parts.askBody.setAttribute("aria-labelledby", words.id);
      parts.input.setAttribute("aria-describedby", [words, ...more].map((node) => node.id).join(" "));
      parts.dock.classList.add("asking");
      keepEnd();
      inSight();
    }
    const empty = () => [...parts.askBody.children].slice(1).forEach((node) => node.remove());
    function clear() {
      if (!parts.dock.classList.contains("asking")) return;
      if (parts.askBody.contains(document.activeElement)) toBox(parts.input);
      parts.dock.classList.remove("asking");
      parts.askLead.replaceChildren();
      empty();
      parts.askBody.removeAttribute("role");
      parts.input.removeAttribute("aria-describedby");
    }
    // No file over it, and where the chat is too low for all of it (chat.css), from its first words: as it comes, and in a
    // chat of another size, as it is shown again.
    function inSight() {
      if (!parts.dock.classList.contains("asking")) return;
      window.paPanel.near(parts.dock).giveWay();
      parts.dock.scrollIntoView({ block: "start" });
    }
    new ResizeObserver(inSight).observe(parts.dock.parentNode);

    // The page as it was when it asked.
    function pageNode(name) {
      const image = el("img");
      image.alt = paI18n.t("ask.picture");
      const shown = el("span", "askpic");
      shown.append(image);
      picture(`/api/chat/picture/${encodeURIComponent(name)}`).then((url) => (image.src = url), () => shown.remove());
      return shown;
    }
    function putQuestion() {
      const { quote, button: pressed, picture: page, lines = [], review, ...rest } = up.detail || {};
      const { question, cost } = window.paActivity.saidOf(up.text, up);
      const card = up.tier === "card";
      const onPage = up.kind === "page";
      // What a scheduled task is stands over it whole; its lines are the details.
      const seen = card && up.kind !== "schedule" ? LINES : 0;
      const facts = [];
      let fold = null;
      if (seen && lines.length) facts.push(window.paActivity.askLines(lines.slice(0, seen)));
      facts.push(...window.paActivity.command(up));
      const words = quote ? el("blockquote", "", quote)
        : onPage && pressed ? el("p", "", fill(paI18n.t("ask.ring"), { button: pressed })) : null;
      if (onPage && page) {
        const box = el("div", "askpage");
        box.append(pageNode(page), ...(words ? [words] : []));
        facts.push(box);
      } else if (words) facts.push(words);
      if (onPage && review) facts.push(el("p", "act-ask-note", review));
      // A character is seen before it is added: its figure and its whole text (packchat.js).
      if (up.kind === "character") facts.push(window.paPackChat.shown(lines, page && picture(`/api/chat/picture/${encodeURIComponent(page)}`)));
      else {
        fold = window.paActivity.asked({ ...up, detail: { ...rest, lines: lines.slice(seen),
          ...(onPage ? {} : { button: pressed, picture: page, review }) } },
        { picture: (name) => thread.pictureNode({ picture: name }), grew: () => fold.open && fold.scrollIntoView({ block: "nearest" }) });
      }
      put({ id: up.id, title: question, about: cost, facts, fold, buttons: replies() });
    }
    // An ordinary question is answered by words, but for the one reply a press gives (safety/asked.py "always").
    function replies() {
      const id = up.id;
      const press = (className, label, choice) =>
        button(`pa-btn ${className}`, label, () => view.question?.id === id && answer("", choice));
      if (up.tier !== "card") {
        const always = up.always ? [press("", up.always, "always")] : [];
        if (always.length && up.kind === "mcp_tool") always[0].title = paI18n.t("always.toolHint");
        return always;
      }
      // A task that acts may be run once first, with them there (schedulechat.js).
      const once = up.once && press("", up.once, "once");
      if (once) once.title = paI18n.t("schedulechat.onceHint");
      return [press("", up.decline, "no"), ...(once ? [once] : []),
        press(up.risk === "delete" ? "pa-btn-primary loses" : "pa-btn-primary", up.act, "yes")];
    }
    // Its sentence and its answers, where what it is decided on could not be drawn.
    const putPlainly = () => put({ id: up.id, title: up.text, facts: [el("p", "act-ask-note", paI18n.t("ask.notWhole"))],
      buttons: replies() });
    // The question as it now stands at the box, drawn anew only for another one: a press, the focus and the scroll stay
    // where they are, and it is told once.
    let drawn = "";
    function drawAsk() {
      const id = up?.id || "";
      if (id !== drawn) {
        if (up) orPlain(putQuestion, putPlainly);
        else clear();
      }
      drawn = id;
      if (!up) return;
      const busy = up.state === "answering";
      for (const press of parts.askBody.querySelectorAll(".ask-buttons button")) {
        press.disabled = busy;
        press.setAttribute("aria-busy", String(busy));
      }
    }

    // ---- Answering the question a step waits on (safety/cardwait.py): the person's own words typed in the box, or on a
    // card a press of its buttons, or a press of a tool question's "Always allow" reply, drawn at once as their message.
    // A plain yes runs the step and the reply goes on after it; anything else is a no for that step, and their words are
    // then answered as the message they are. Only this window's page can pass it on (POST /api/confirm, the window's
    // key), by the question's id.
    async function answer(text, choice = null) {
      const asking = view.question;
      const spans = choice ? [] : pasted.spans();
      const words = choice ? asking[{ yes: "act", no: "decline" }[choice] || choice] : text;
      if (choice) toBox(parts.input);
      else {
        parts.input.value = "";
        grow();
      }
      asked({ ...asking, state: "answering" });
      const said = showMessage({ role: "user", text: words, at: new Date().toISOString() });
      answers.set(asking.id, said);
      let told = {};
      try {
        const response = await fetch("/api/confirm", { method: "POST", credentials: "same-origin", headers: pressHeaders(),
          body: JSON.stringify(choice ? { id: asking.id, choice } : { id: asking.id, text, pasted: spans }) });
        told = await response.json().catch(() => ({}));
      } catch {
        told = { error: "network" };
      }
      // Not taken by the app (another page, nothing reached): the question still waits, their words back in the box.
      if (!("ok" in told)) return held(asking, said, told.error, choice ? "" : text, spans);
      if (told.ok) {
        if (told.seq) adopt({ answers: asking.id, seq: told.seq });
        asked({ ...asking, state: told.yes ? "yes" : "no", at: new Date().toISOString() });
        // The reply goes on after their words.
        if (view.sending && !view.waiting && !view.question) {
          view.waiting = typing();
          keepEnd();
        }
        // Typed words that were not a yes are a message of their own; a press of Don't (ask.decline) is only the answer.
        if (!told.yes && !choice)
          view.queue.unshift({ text: words, node: said, seq: told.seq, choices: plus.take() });
      } else {
        // The question no longer waits: typed words are the ordinary message they are; a press goes.
        answers.delete(asking.id);
        asked({ ...asking, state: "unanswered" });
        if (choice) said.remove();
        else view.queue.unshift({ text: words, pasted: spans, node: said, choices: plus.take() });
      }
      sendQueued();
    }
    function held(asking, said, code, text, spans) {
      const words = paI18n.words("chat");
      said.remove();
      attached.refuse(code === "local_only" ? paI18n.t("setup.errors.local_only") : words[code] || words.generic);
      refused = true;
      answers.delete(asking.id);
      if (text) {
        // Before what they typed meanwhile: the words stand nowhere else.
        const since = pasted.spans().map((span) => span.map((at) => at + Array.from(text).length + 1));
        parts.input.value = [text, parts.input.value].filter(Boolean).join("\n");
        pasted.put([...spans, ...since]);
        grow();
      }
      asked({ ...asking, state: "waiting" });
      keepEnd();
    }
    // A question as it now stands, drawn so unless `drawn` just now: one waiting on the person is what their next
    // message answers.
    function asked(ask, drawn = false) {
      if (!drawn) thread.settle(ask.text, ask);
      // A question new to the chat in view is answered by typing: the composer takes the keys.
      if (ask.state === "waiting" && view.question?.id !== ask.id && visible() && atBox())
        parts.input.focus({ preventScroll: true });
      if (ask.state === "waiting") view.question = ask;
      else if (view.question?.id === ask.id) view.question = null;
      if (ask.state === "waiting" || (ask.state === "answering" && up?.id === ask.id)) up = ask;
      else if (up?.id === ask.id) up = null;
      syncAsk();
    }
    function syncAsk() {
      // The chat drawn anew holds no question that waits.
      if (up?.state === "waiting" && !view.question) up = null;
      if (!up && refused) attached.refuse("");
      refused &&= Boolean(up);
      drawAsk();
      paintPlaceholder(!parts.empty.hidden);
      syncSend();
    }
    // Their answer drawn at once is the one the chat kept as number `seq`: drawn once.
    function adopt(item) {
      const node = item.answers && answers.get(item.answers);
      if (!node) return false;
      answers.delete(item.answers);
      node.dataset.seq = item.seq;
      view.seen = Math.max(view.seen, item.seq);
      return true;
    }
    // Mid-reply, a question a step waits on and the person's answer join the chat as it keeps them: their request
    // takes its kept place, the line that the question waits follows it in place of the typing row until it is answered.
    // `own`: whether the turn under way answers their message; one it waits behind asks here too (a scheduled run, an agent).
    function during(items, own) {
      const over = view.question && items.find((item) => item.ask?.id === view.question.id && item.ask.state !== "waiting");
      if (over) asked({ ...over.ask, text: over.text, seq: over.seq });
      const fresh = items.filter((item) => item.seq > view.seen);
      if (!over && !fresh.some((item) => (item.ask && item.ask.state === "waiting") || item.answers || item.meanwhile)) return;
      if (view.waiting) thread.unline(view.waiting);
      view.waiting = null;
      for (const item of fresh) {
        if (adopt(item)) continue;
        const request = own && item.role === "user" && !item.answers && item.pending;
        if (request && view.mine && !view.mine.dataset.seq) view.mine.remove();
        const node = showMessage(item);
        if (request) view.mine = node;
      }
      if (!view.question) view.waiting = typing();
    }

    // The place at the box for a server's form (toolcard.js), kept while one is up as `form`.
    const stand = { form: null, put, clear, told: (row) => {
      if (!view.waiting) return;
      window.paActivity.live(view.waiting, null);
      thread.told(view.waiting, row);
    } };

    return { answer, asked, syncAsk, adopt, during, stand };
  }

  return { create };
})();
