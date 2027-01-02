"use strict";
// A chat's composer: over the box a notice; the box, which grows with the text; over the text in it a question
// (chatask.js), the messages that wait for the reply on its way, the message being edited, the thing being answered and
// what is attached; below it "+", the model's control, the microphone and the button that sends or stops; under the box
// the hint. The chat (chat.js) makes one of these per chat view and gives its keys their work; what is typed is sent by
// chatsend.js.
window.paChatCompose = (() => {
  const { I, el, svg, iconButton, fill } = window.paKit;
  // The box grows with the text up to this height, then scrolls.
  const INPUT_MAX = 220;
  // How long a passing word stays under the box [own choice].
  const FLASH_MS = 6000;

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), parts (the chat's named nodes; the
  // composer adds its own), ctx (the shell's), main, id (the chat's), say(key), displayName(), begins(),
  // quoteNode(card) of the thread, keepEnd(), poll(), setPrivate(on),
  // learned({tools, computer}: what can be asked of it), limited(): the month's limit has something to say, or no longer;
  // changed(): what is typed, attached or answered did.
  function create(env) {
    const { view, parts, ctx, main, id, say, displayName, begins, quoteNode, keepEnd, poll, setPrivate, learned, limited,
      changed } = env;

    // The composer: one line at rest, growing with the text; + and send on a row below.
    parts.compose = el("div", "chat-compose");
    // A question a step waits on (chatask.js). The words' place is always here, so a screen reader says what comes into it.
    parts.askBody = el("div", "askbody");
    parts.askLead = el("div", "asklead");
    parts.askLead.setAttribute("aria-live", "polite");
    parts.askBody.append(parts.askLead);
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
    // Their latest message being edited, to send again in its place.
    parts.editing = el("div", "chat-composer-edit");
    parts.editing.hidden = true;
    // What is attached, above the text.
    parts.tray = el("div", "chat-tray");
    parts.tray.hidden = true;
    parts.input = el("textarea", "chat-input");
    parts.input.rows = 1;
    // Beside Send, as dsh places it: what is said goes into the box (voice.js).
    const voice = window.paVoice.create({ ctx, input: parts.input, speech: () => view.state?.speech, tell: (text) => flash(text) });
    // Which stretches of it were pasted (pasted.js).
    const pasted = window.paPasted.attach(parts.input);
    // The message they would likely send next, which came with the reply (suggest.js); attached before the box's
    // own keys, so its Tab, Right Arrow and Esc come first.
    // The "/" menu of skills and their servers' prompts (slashmenu.js), whose keys come first while it is open.
    const commands = window.paSlash.attach(parts.input, { grow: () => grow() });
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
    // Words put into the box as a Markdown quote where the caret is, material they did not type (pasted.js): the
    // clipboard's (plus.js) or a reply's selected (chatquote.js).
    function quote(text) {
      const block = `${text.trim().split(/\r?\n/).map((line) => `> ${line}`).join("\n")}\n\n`;
      const at = parts.input.selectionStart ?? parts.input.value.length;
      parts.input.setRangeText(block, at, parts.input.selectionEnd ?? at, "end");
      pasted.follow("quote");
      grow();
      parts.input.focus();
    }
    // "+": a menu of what can go with a message and what to ask for (plus.js).
    const plus = window.paPlus.create({
      ctx, main, input: parts.input,
      name: () => displayName(),
      configured: () => Boolean(view.state?.configured),
      pick: () => parts.picker.click(),
      attach: attached.add, refuse: attached.refuse, flash,
      refresh: () => poll(),
      private: () => view.privateChat,
      setPrivate,
      told: (facts) => learned({ computer: facts.files }),
      quote,
    });
    parts.plus = plus.button;
    // “New topic”, in the main chat alone: the model begins again and the chat goes on, the next conversation in the
    // sidebar at once (engine/pagechat.py TALK).
    parts.newTalk = iconButton("icon-btn chat-new-talk", I.newTalk, paI18n.t("app.newTalk"), async () => {
      parts.newTalk.disabled = true;
      try {
        await ctx.newTalk();
      } catch {
        // Not begun: the chat shows it as it is.
      }
      parts.newTalk.disabled = view.sending;
      poll();
      parts.input.focus();
    });
    parts.newTalk.hidden = !main;
    // Beside it, the model's short name, its thinking level and the usage (modelbar.js).
    const bar = window.paModelBar.create({
      ctx, refuse: attached.refuse, limited,
      told: (info) => learned({ tools: info.checking ? "" : info.abilities?.tools || "" }),
      pictures: () => Boolean(parts.messages.querySelector(".me-att .pic")),
      tools: () => Boolean(parts.messages.querySelector(".act, .me-choice")),
      // Its context gauge is this chat's.
      chat: id,
    });
    parts.send = el("button", "chat-send");
    parts.send.type = "submit";
    tools.append(parts.plus, parts.newTalk, bar.node, plus.chips, parts.picker, voice.node, parts.send);
    parts.form.append(parts.askBody, parts.refused, parts.queue, plus.offers, commands.node, parts.editing, parts.quote, parts.tray,
      parts.input, tools);
    // "@": what the message can point at (chatrefer.js).
    const refer = window.paChatRefer.create({ input: parts.input, form: parts.form, ctx, id, say, pick: attached.refer,
      grow: () => grow() });
    // Said by a screen reader too.
    parts.hint = el("p", "chat-hint");
    parts.hint.setAttribute("role", "status");
    parts.compose.append(parts.banner, parts.form, parts.hint);
    // A click on the box's padding still puts the caret in the text.
    parts.form.addEventListener("mousedown", (event) => {
      if (event.target === parts.form || event.target === tools) {
        event.preventDefault();
        parts.input.focus();
      }
    });

    // The box's words at rest: while a question waits on the person that no button says yes to, that their reply answers it.
    function paintPlaceholder(empty) {
      parts.input.placeholder = view.question && view.question.tier !== "card" ? say("confirmAsk")
        : empty && begins() ? paI18n.t("agents.example")
          : fill(paI18n.words("chat")[empty ? "placeholderEmpty" : "placeholder"], { name: displayName() });
      parts.input.setAttribute("aria-label", empty && begins() ? paI18n.t("agents.ask") : parts.input.placeholder);
      if (parts.form.clientWidth) grow();
    }
    // While a reply is on its way the send button is the stop button with nothing in the box; with a message in it,
    // it queues the message, or sends the answer to a question waiting on the person.
    const typed = () => Boolean(parts.input.value.trim() || attached.count);
    const sends = () => Boolean(view.question ? parts.input.value.trim() : typed());
    const stops = () => view.sending && !sends();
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
      parts.send.classList.toggle("idle", !stopping && !sends());
      // A message is sent again or edited only between replies: which place in the chat it takes is not kept by the queue.
      for (const again of parts.messages.querySelectorAll(".msg-again, .msg-edit")) again.disabled = view.sending;
      // Nor is a topic begun while a reply is on its way.
      parts.newTalk.disabled = view.sending;
      voice.sync();
      changed();
    }
    // The box is as high as the words in it, its own words at rest too, which wrap where the window is narrow.
    let wide = 0;
    new ResizeObserver(() => {
      if (parts.form.clientWidth === wide) return;
      wide = parts.form.clientWidth;
      grow();
    }).observe(parts.form);
    function grow() {
      pasted.follow();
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
      changed();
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
    function restore({ text, pasted: spans, quote, files, choices }) {
      if (parts.input.value || attached.count) return false;
      parts.input.value = text;
      pasted.put(spans);
      attached.put(files.filter((item) => item.data));
      plus.put(choices);
      if (quote) {
        view.replying = quote;
        paintQuote();
      }
      grow();
      return true;
    }

    // ---- Editing their latest message (chat.js edit): its words, what was pasted, the thing answered, its choices and what it
    // pointed at go in the box in place of what was there, which comes back if the edit is let go. Sent, it takes the place
    // of the message and its reply (workspace._take_edited); its attachments go with it.
    function edit(item) {
      const kept = view.editing?.draft || { text: parts.input.value, spans: pasted.spans(), quote: view.replying };
      view.editing = { seq: item.seq, files: item.attachments?.length || 0, draft: kept };
      parts.input.value = item.text || "";
      pasted.put(item.pasted || []);
      plus.put(item.choices || []);
      attached.put([...attached.take().filter((one) => one.kind !== "ref"), ...(item.refs || []).map(window.paAttach.asRef)]);
      view.replying = item.quote || null;
      paintQuote();
      paintEdit();
      grow();
      parts.input.focus();
      parts.input.setSelectionRange(parts.input.value.length, parts.input.value.length);
    }
    function cancelEdit() {
      const draft = view.editing.draft;
      view.editing = null;
      parts.input.value = draft.text;
      pasted.put(draft.spans);
      attached.put(attached.take().filter((one) => one.kind !== "ref"));
      view.replying = draft.quote;
      paintQuote();
      paintEdit();
      grow();
      parts.input.focus();
    }
    // The number of the message being edited, as it is sent; the box is no longer editing it.
    function takeEdit() {
      const seq = view.editing?.seq ?? null;
      view.editing = null;
      paintEdit();
      return seq;
    }
    function paintEdit() {
      changed();
      parts.editing.hidden = !view.editing;
      if (!view.editing) return parts.editing.replaceChildren();
      const line = el("div", "quote");
      const files = view.editing.files;
      line.append(svg(I.pencil), el("span", "quote-title", files ? `${say("editing")} ${fill(say("editingFiles"), { n: files })}` : say("editing")));
      parts.editing.replaceChildren(line, iconButton("chat-quote-x", I.x, say("cancelEdit"), cancelEdit));
    }

    let flashTimer = null;
    function flash(text) {
      parts.hint.textContent = text;
      parts.hint.classList.add("flash");
      clearTimeout(flashTimer);
      flashTimer = setTimeout(() => {
        parts.hint.classList.remove("flash");
        parts.hint.textContent = "";
      }, FLASH_MS);
    }

    return { suggestion, attached, pasted, plus, bar, refer, voice, paintPlaceholder, typed, stops, syncSend, grow, setReply,
      paintQuote, restore, quote, edit, cancelEdit, takeEdit };
  }

  return { create };
})();
