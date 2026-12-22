"use strict";
// A chat's composer: the box, which grows with the text; above it the notices, the messages that wait for the reply
// on its way, the thing being answered and what is attached; below it "+", the model's control and the button that
// sends or stops; under it the hint. The chat (chat.js) makes one of these per chat view and gives its keys their
// work; what is typed is sent by chatsend.js.
window.paChatCompose = (() => {
  const { I, el, svg, iconButton } = window.paKit;
  // The box grows with the text up to this height, then scrolls.
  const INPUT_MAX = 220;

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), parts (the chat's named nodes; the
  // composer adds its own), ctx (the shell's), main, id (the chat's), say(key), displayName(),
  // quoteNode(card) of the thread, keepEnd(), poll(), setPrivate(on), learned({tools, computer}: what can be asked of it).
  function create(env) {
    const { view, parts, ctx, main, id, say, displayName, quoteNode, keepEnd, poll, setPrivate, learned } = env;

    // The composer: two rows at rest, growing with the text; + and send on a row below.
    parts.compose = el("div", "chat-compose");
    parts.banner = el("div", "chat-banner");
    parts.banner.setAttribute("role", "status");
    parts.banner.hidden = true;
    // A file that could not be added, and why: until the next thing is added or it is closed.
    parts.refused = el("div", "chat-refused");
    parts.refused.setAttribute("role", "alert");
    parts.refused.hidden = true;
    // What waits for the reply on its way, a row each.
    parts.queue = el("div", "chat-queue");
    parts.queue.setAttribute("role", "list");
    parts.queue.hidden = true;
    parts.form = el("form", "chat-composer");
    parts.quote = el("div", "chat-composer-quote");
    parts.quote.hidden = true;
    // What is attached, above the text.
    parts.tray = el("div", "chat-tray");
    parts.tray.hidden = true;
    parts.input = el("textarea", "chat-input");
    parts.input.rows = 2;
    // The message they would likely send next, guessed once a reply has come (suggest.js); attached before the box's
    // own keys, so its Tab, Right Arrow and Esc come first.
    const suggestion = window.paSuggest.attach(parts.input, { grow: () => grow() });
    const tools = el("div", "chat-tools");
    const attached = window.paAttach.create({ tray: parts.tray, form: parts.form, refused: parts.refused, input: parts.input,
      say, configured: () => Boolean(view.state?.configured), changed: () => syncSend() });
    parts.picker = el("input");
    parts.picker.type = "file";
    parts.picker.multiple = true;
    parts.picker.hidden = true;
    parts.picker.accept = window.paAttach.ACCEPT;
    parts.picker.addEventListener("change", () => {
      attached.add([...parts.picker.files]);
      parts.picker.value = "";
    });
    // "+": a menu of what can go with a message and what to ask for (plus.js).
    const plus = window.paPlus.create({
      ctx, main, input: parts.input,
      name: () => displayName(),
      configured: () => Boolean(view.state?.configured),
      pick: () => parts.picker.click(),
      attach: attached.add, refuse: attached.refuse, flash, attachItem: attached.addItem,
      refresh: () => poll(),
      private: () => view.privateChat,
      setPrivate,
      told: (facts) => learned({ computer: facts.files }),
      quote(text) {
        const block = `${text.trim().split(/\r?\n/).map((line) => `> ${line}`).join("\n")}\n\n`;
        const at = parts.input.selectionStart ?? parts.input.value.length;
        parts.input.setRangeText(block, at, parts.input.selectionEnd ?? at, "end");
        grow();
        parts.input.focus();
      },
    });
    parts.plus = plus.button;
    // Beside it, the model's short name, its thinking level and the usage (modelbar.js).
    const bar = window.paModelBar.create({
      ctx, flash,
      told: (info) => learned({ tools: info.checking ? "" : info.abilities?.tools || "" }),
      pictures: () => Boolean(parts.messages.querySelector(".me-att .pic")),
      tools: () => Boolean(parts.messages.querySelector(".act, .me-choice")),
      // Its context gauge is this chat's.
      chat: id,
    });
    parts.send = el("button", "chat-send");
    parts.send.type = "submit";
    tools.append(parts.plus, bar.node, plus.chips, parts.picker, parts.send);
    parts.form.append(parts.quote, parts.tray, parts.input, tools);
    parts.hint = el("p", "chat-hint");
    parts.compose.append(parts.banner, parts.refused, parts.queue, parts.form, parts.hint);
    // A click on the box's padding still puts the caret in the text.
    parts.form.addEventListener("mousedown", (event) => {
      if (event.target === parts.form || event.target === tools) {
        event.preventDefault();
        parts.input.focus();
      }
    });

    // The box's words at rest: while a question waits on the person, that their reply answers it.
    function paintPlaceholder(empty) {
      parts.input.placeholder = view.question ? say("confirmAsk") : say(empty ? "placeholderEmpty" : "placeholder");
      parts.input.setAttribute("aria-label", parts.input.placeholder);
    }
    // While a reply is on its way the send button is the stop button with nothing in the box; with a message in it,
    // it queues the message, or sends the answer to a question waiting on the person.
    const typed = () => Boolean(parts.input.value.trim() || attached.count);
    const stops = () => view.sending && !(view.question ? parts.input.value.trim() : typed());
    function syncSend() {
      const stopping = stops();
      if (parts.send.classList.contains("stopping") !== stopping || !parts.send.firstChild) {
        parts.send.classList.toggle("stopping", stopping);
        parts.send.replaceChildren(svg(stopping ? I.stop : I.up));
      }
      const label = say(stopping ? "stop" : view.sending && !view.question ? "queue" : "send");
      parts.send.setAttribute("aria-label", label);
      parts.send.title = label;
      // Only while a file is being read: with nothing to send, a press gives the box the keys (chatsend.js submit).
      parts.send.disabled = !stopping && !view.question && !attached.ready();
      // A message is sent again only between replies: which place in the chat it takes is not kept by the queue.
      for (const again of parts.messages.querySelectorAll(".msg-again")) again.disabled = view.sending;
    }
    function grow() {
      suggestion.sync();
      parts.input.style.height = "auto";
      parts.input.style.height = `${Math.min(Math.max(parts.input.scrollHeight, suggestion.height()), INPUT_MAX)}px`;
      parts.input.classList.toggle("scrolls", parts.input.scrollHeight > INPUT_MAX);
      syncSend();
    }

    // ---- Answering one thing it brought: the thing rides on the composer until sent
    function setReply(card) {
      view.replying = card ? { id: card.id, title: card.title || "", kind: card.kind || "", site: card.site || "", picture: card.picture || "" } : null;
      paintQuote();
      if (card) {
        parts.input.focus();
        keepEnd();
      }
    }
    function paintQuote() {
      parts.quote.hidden = !view.replying;
      parts.form.classList.toggle("has-quote", Boolean(view.replying));
      if (!view.replying) return parts.quote.replaceChildren();
      const line = quoteNode(view.replying);
      line.setAttribute("aria-label", say("replyTo").replace("{title}", view.replying.title));
      parts.quote.replaceChildren(line, iconButton("chat-quote-x", I.x, say("cancelReply"), () => {
        setReply(null);
        parts.input.focus();
      }));
    }

    // A message's words back in the composer with what went with them, unless something is there already; whether it was
    // done. Files a reload left without their bytes stay with the message in the thread, which still sends them.
    function restore({ text, quote, files, choices }) {
      if (parts.input.value || attached.count) return false;
      parts.input.value = text;
      attached.put(files.filter((item) => item.data));
      plus.put(choices);
      if (quote) {
        view.replying = quote;
        paintQuote();
      }
      grow();
      return true;
    }

    let flashTimer = null;
    function flash(text) {
      parts.hint.textContent = text;
      parts.hint.classList.add("flash");
      clearTimeout(flashTimer);
      flashTimer = setTimeout(() => {
        parts.hint.classList.remove("flash");
        parts.hint.textContent = "";
      }, 2500);
    }

    return { suggestion, attached, plus, bar, paintPlaceholder, typed, stops, syncSend, grow, setReply, paintQuote, restore };
  }

  return { create };
})();
