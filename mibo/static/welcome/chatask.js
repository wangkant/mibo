"use strict";
// The question a step of a reply waits on (safety/cardwait.py), in a chat: how it now stands, the person's answer to
// it, and the question and the answer joining the chat as it keeps them while the reply is on its way. The question
// stands at the message box, where it is answered: its sentence and what it costs over the box with the character
// beside them, what it is decided on and its buttons in the box; the thread keeps a line that it waits and later what
// became of it (chatthread.js). A server's form (toolcard.js) stands in the same place. The chat (chat.js) makes one of
// these per chat view.
window.paChatAsk = (() => {
  const { el, button, fill, pressHeaders, toBox } = window.paKit;
  // This many of the step's lines stand in sight; the rest are under the fold.
  const LINES = 5;
  // A question taller than this many of its own lines is a sentence to read, not a headline [own choice].
  const HEADLINE = 2.5;

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), parts (the chat's named nodes),
  // thread (chatthread.js), body(className) giving the character's whole figure, picture(path) a blob address; of the
  // chat: visible(), atBox(), keepEnd(), showMessage(item); of the composer: plus, attached, grow(),
  // paintPlaceholder(empty), syncSend(); of sending: typing(), sendQueued().
  function create(env) {
    const { view, parts, thread, body, picture, visible, atBox, keepEnd, showMessage, plus, attached, grow, paintPlaceholder,
      syncSend, typing, sendQueued } = env;
    // The person's answers drawn before the chat kept them, by the question's id.
    const answers = new Map();
    // The question at the box: the one that waits (view.question), or the one whose answer is on its way.
    let up = null;
    // Whether the box says why an answer did not reach the question.
    let refused = false;

    // ---- What stands at the box
    // A question too long for one line breaks between its sentences before it breaks inside one (fit).
    const sentences = (text) =>
      [...new Intl.Segmenter(paI18n.locale, { granularity: "sentence" }).segment(text)].flatMap(({ segment }) => {
        const said = segment.trimEnd();
        return [el("span", "ask-sentence", said), segment.slice(said.length)];
      });
    // `title` and `about` over it, `facts` and `buttons` in it, and `foot` between them, in sight however long the facts.
    function put({ id, title, about, facts, foot = [], buttons }) {
      const words = el("h2");
      words.append(...sentences(title));
      words.id = `ask-title-${id}`;
      const more = el("p", "", about);
      more.id = `ask-about-${id}`;
      parts.askLead.replaceChildren(words, ...(about ? [more] : []));
      parts.ask.querySelector(".askfig")?.remove();
      parts.ask.append(body("askfig"));
      const held = el("div", "askfacts");
      held.append(...facts);
      const under = el("div", "ask-foot");
      under.append(...foot);
      const row = el("div", "ask-buttons");
      row.append(...buttons);
      const inside = [held, under, row].filter((node) => node.childElementCount);
      parts.askBody.replaceChildren(...inside);
      parts.askBody.hidden = !inside.length;
      parts.askBody.setAttribute("aria-labelledby", words.id);
      parts.input.setAttribute("aria-describedby", about ? `${words.id} ${more.id}` : words.id);
      parts.dock.classList.add("asking");
      fit();
      keepEnd();
    }
    function clear() {
      if (!parts.dock.classList.contains("asking")) return;
      if (parts.askBody.contains(document.activeElement)) toBox(parts.input);
      parts.dock.classList.remove("asking");
      parts.askLead.replaceChildren();
      parts.ask.querySelector(".askfig").remove();
      parts.askBody.replaceChildren();
      parts.askBody.hidden = true;
      parts.input.removeAttribute("aria-describedby");
    }
    function fit() {
      const words = parts.askLead.querySelector("h2");
      parts.ask.classList.remove("long", "apart");
      if (!words) return;
      const tall = words.scrollHeight;
      const long = tall > HEADLINE * parseFloat(getComputedStyle(words).lineHeight);
      parts.ask.classList.toggle("long", long);
      // Its sentences each from a new line, where that takes no line more.
      if (long) return;
      parts.ask.classList.add("apart");
      if (words.scrollHeight > tall) parts.ask.classList.remove("apart");
    }
    // Measured again when the box is given another width, or first shown.
    let wide = 0;
    new ResizeObserver(([entry]) => {
      if (entry.contentRect.width === wide) return;
      wide = entry.contentRect.width;
      fit();
    }).observe(parts.ask);

    // The page as it was when it asked. While the turn's page can be brought up (browsechip.js), a press does.
    function pageNode(name) {
      const turn = view.browsing?.turn;
      const image = el("img");
      image.alt = paI18n.t("browse.chip.picture");
      const shown = turn ? button("askpic", "", () => window.paBrowseChip.front(turn)) : el("span", "askpic");
      if (turn) shown.title = paI18n.t("browse.chip.show");
      shown.append(image);
      picture(`/api/chat/picture/${encodeURIComponent(name)}`).then((url) => (image.src = url), () => shown.remove());
      return shown;
    }
    function putQuestion() {
      const { quote, button: pressed, picture: page, lines = [], ...rest } = up.detail || {};
      const { question, cost } = window.paActivity.saidOf(up.text, up);
      const card = up.tier === "card";
      const onPage = up.kind === "page";
      const facts = [];
      if (card && lines.length) facts.push(window.paActivity.askLines(lines.slice(0, LINES)));
      const words = quote ? el("blockquote", "", quote)
        : onPage && pressed ? el("p", "", fill(paI18n.t("ask.ring"), { button: pressed })) : null;
      if (onPage && page) {
        const box = el("div", "askpage");
        box.append(pageNode(page), ...(words ? [words] : []));
        facts.push(box);
      } else if (words) facts.push(words);
      const fold = window.paActivity.asked({ ...up, detail: { ...rest, lines: card ? lines.slice(LINES) : lines,
        ...(onPage ? {} : { button: pressed, picture: page }) } },
      { picture: (name) => thread.pictureNode({ picture: name }), grew: () => fold.open && fold.scrollIntoView({ block: "nearest" }) });
      if (fold) facts.push(fold);
      // An ordinary question is answered by words, but for the one reply a press gives (safety/asked.py "always").
      const id = up.id;
      const press = (className, label, choice) =>
        button(`pa-btn ${className}`, label, () => view.question?.id === id && answer("", choice));
      const buttons = card ? [press(up.risk === "delete" ? "pa-btn-primary loses" : "pa-btn-primary", up.act, "yes"),
        press("pa-btn-ghost", up.decline, "no")] : up.always ? [press("pa-btn-secondary", up.always, "always")] : [];
      if (up.always) buttons[0].title = paI18n.t("always.toolHint");
      put({ id, title: question, about: cost, facts, buttons });
    }
    // The question as it now stands at the box, drawn anew only for another one: a press, the focus and the scroll stay
    // where they are, and it is told once. Its page may be found a look later, to be brought up.
    let drawn = "",
      turn = "";
    function drawAsk() {
      const [id, now] = [up?.id || "", view.browsing?.turn || ""];
      if (id !== drawn) {
        if (up) putQuestion();
        else clear();
      } else if (now !== turn) parts.askBody.querySelector(".askpic")?.replaceWith(pageNode(up.detail.picture));
      [drawn, turn] = [id, now];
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
      const words = choice ? asking[choice === "always" ? "always" : choice === "yes" ? "act" : "decline"] : text;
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
          body: JSON.stringify(choice ? { id: asking.id, choice } : { id: asking.id, text }) });
        told = await response.json().catch(() => ({}));
      } catch {
        told = { error: "network" };
      }
      // Not taken by the app (another page, nothing reached): the question still waits, their words back in the box.
      if (!("ok" in told)) return held(asking, said, told.error, choice ? "" : text);
      if (told.ok) {
        if (told.seq) adopt({ answers: asking.id, seq: told.seq });
        asked({ ...asking, state: told.yes ? "yes" : "no", at: new Date().toISOString() });
        // The reply goes on after their words.
        if (view.sending && !view.waiting && !view.question) {
          view.waiting = typing();
          keepEnd();
        }
        // Typed words that were not a yes are a message of their own; a press of Don't (ask.decline) is only the answer.
        // Beside a page, the page it is about goes with it, as with any message.
        if (!told.yes && !choice)
          view.queue.unshift({ text: words, node: said, seq: told.seq, choices: [...plus.take(), ...(window.paBeside?.take() || [])] });
      } else {
        // The question no longer waits: typed words are the ordinary message they are; a press goes.
        answers.delete(asking.id);
        asked({ ...asking, state: "unanswered" });
        if (choice) said.remove();
        else view.queue.unshift({ text: words, node: said, choices: [...plus.take(), ...(window.paBeside?.take() || [])] });
      }
      sendQueued();
    }
    function held(asking, said, code, text) {
      const words = paI18n.words("chat");
      said.remove();
      attached.refuse(code === "local_only" ? paI18n.t("setup.errors.local_only") : words[code] || words.generic);
      refused = true;
      answers.delete(asking.id);
      if (text) {
        // Before what they typed meanwhile: the words stand nowhere else.
        parts.input.value = [text, parts.input.value].filter(Boolean).join("\n");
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
      if (!over && !fresh.some((item) => (item.ask && item.ask.state === "waiting") || item.answers)) return;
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
