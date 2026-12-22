"use strict";
// The question a step of a reply waits on (safety/cardwait.py), in a chat: how it now stands, the person's answer to
// it, and the question and the answer joining the chat as it keeps them while the reply is on its way. The question
// itself is drawn by chatthread.js. The chat (chat.js) makes one of these per chat view.
window.paChatAsk = (() => {
  const { el, pressHeaders, toBox } = window.paKit;

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), parts (the chat's named nodes),
  // thread (chatthread.js); of the chat: visible(), free(), keepEnd(), showMessage(item); of the
  // composer: plus, grow(), paintPlaceholder(empty), syncSend(); of sending: typing(), sendQueued().
  function create(env) {
    const { view, parts, thread, visible, free, keepEnd, showMessage, plus, grow, paintPlaceholder, syncSend,
      typing, sendQueued } = env;
    // The person's answers drawn before the chat kept them, by the question's id.
    const answers = new Map();
    // Why an answer did not reach the question, under it while it waits.
    let refused = null;

    // ---- Answering the question a step waits on (safety/cardwait.py): the person's own words typed in the box, or on a
    // card a press of its buttons, or a press of a tool question's "Always allow" reply, drawn at once as their message. A plain yes runs the step and the reply goes on
    // after it; anything else is a no for that step, and their words are then answered as the message they are. Only
    // this window's page can pass it on (POST /api/confirm, the window's key), by the question's id.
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
      refused = el("div", "notice");
      refused.append(el("p", "", code === "local_only" ? paI18n.t("setup.errors.local_only") : words[code] || words.generic));
      said.replaceWith(refused);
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
      if (ask.state === "waiting" && view.question?.id !== ask.id && visible() && free())
        parts.input.focus({ preventScroll: true });
      if (ask.state === "waiting") view.question = ask;
      else if (view.question?.id === ask.id) {
        view.question = null;
        refused?.remove();
      }
      syncAsk();
    }
    function syncAsk() {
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
    // takes its kept place, the question follows it, and the typing row goes until the question is answered. `own`:
    // whether the turn under way answers their message; one it waits behind asks here too (a scheduled run, an agent).
    function during(items, own) {
      const fresh = items.filter((item) => item.seq > view.seen);
      if (!fresh.some((item) => (item.ask && item.ask.state === "waiting") || item.answers)) return;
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

    return { answer, asked, syncAsk, adopt, during };
  }

  return { create };
})();
