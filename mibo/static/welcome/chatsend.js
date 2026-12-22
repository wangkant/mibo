"use strict";
// A message on its way in a chat: what is typed sent or queued behind the reply on its way, the wait for the reply
// with its typing row, the stop, and a message that went unanswered with the way to send it again. The chat
// (chat.js) makes one of these per chat view; the box it reads is chatcompose.js's, a question the reply waits on is
// chatask.js's, the looks while it waits are chatpoll.js's.
window.paChatSend = (() => {
  const { I, el, button, svg, iconButton, files: { LIMITS, charsOf } } = window.paKit;
  // Failures that the settings page can fix get a way there.
  const SETTINGS_FIXES = new Set(["key_required", "chat_failed", "model_no_balance", "model_window_small",
    "key_rejected", "model_not_found", "model_limited", "model_context"]);
  // A plain chat is named after the first message sent in it, cut to this many characters.
  const TITLE_CLIP = 40;

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), id (the chat's), main, ctx (the
  // shell's), hooks (the shell's), parts (the chat's named nodes), thread (chatthread.js); of the chat: say(key),
  // visible(), free(), history(after), turnMs(), settingsButton(className), keepEnd(), toBottom(), showMessage(item),
  // reveal(items), stopReveal(), showHistory(value), renderSetup(), refreshState(), lost(error); of the composer:
  // suggestion, attached, plus, bar,
  // typed(), grow(), syncSend(), setReply(card), restore(message); of the questions: answer(text), asked(ask); and poll().
  function create(env) {
    const { view, id, main, ctx, hooks, parts, thread, say, visible, free, history, turnMs, settingsButton,
      keepEnd, toBottom, showMessage, reveal, stopReveal, showHistory, renderSetup, refreshState, lost,
      suggestion, attached, plus, bar, typed, grow, syncSend, setReply, restore, answer, asked, poll } = env;
    // Ends the wait for the reply (the stop button, or past turnMs), and the stop's own request.
    let cut = null,
      stopping = null,
      // The reasoning of the reply under way as last heard (activity.js), for whichever typing row waits.
      reasoning = null,
      // Its stream, while one is open.
      following = null,
      // Whether the message on its way still waited for its turn at the last look; ends the wait for that (`turnComes`).
      behind = false,
      turnCame = null,
      // The last reply was stopped or failed: the rows wait for the person, and a message they send goes first.
      paused = false,
      // Send now stopped the reply: the stop does not hold the queue, and the stopped words stay out of the box.
      jumping = false;

    // Under a message that went unanswered: why, and a way to send it again.
    // `held`: an answer that was not a yes ({seq, node}), sent again where it stands.
    function failed(mine, code, text, retrySeq = null, quote = null, files = [], choices = [], held = {}) {
      // Stopped by the person: said quietly, with only the way to send it again.
      const quiet = code === "stopped";
      mine.classList.add("unanswered");
      mine.classList.toggle("stopped", quiet);
      const mark = el("small", "msg-mark");
      if (quiet) mark.append(el("span", "", say("stopped")));
      else mark.append(svg(I.alert), el("span", "", say("unanswered")));
      mine.append(mark);
      const note = el("div", quiet ? "notice quiet" : "notice");
      if (!quiet) note.append(bar.problem(code) || el("p", "", say(code)));
      const actions = el("div", "notice-actions");
      actions.append(
        button("pa-btn pa-btn-secondary pa-btn-sm msg-again", say("retry"), () => {
          note.remove();
          if (held.seq) {
            mark.remove();
            mine.classList.remove("unanswered", "stopped");
          } else mine.remove();
          parts.input.focus();
          send(text, retrySeq, quote, files, choices, held);
        }),
      );
      if (SETTINGS_FIXES.has(code)) actions.append(settingsButton("pa-btn pa-btn-ghost pa-btn-sm"));
      note.append(actions);
      mine.after(note);
      syncSend();
      toBottom();
    }
    // A message sent as the chat kept it, by its number `seq` or as their newest message with these words numbered
    // after `after`: "pending" while the service still answers it or it waits for its turn, "failed" when it kept it
    // unanswered, "answered" once settled otherwise, "missing" when the service has nothing of it.
    function keptAs(value, text, after, seq) {
      if (value.waiting) return "pending";
      const item = value.messages.findLast((one) => one.role === "user"
        && (seq ? one.seq === seq : !one.answers && one.seq > after && one.text === text));
      return !item ? "missing" : item.failed ? "failed" : item.pending ? "pending" : "answered";
    }
    // The chat's end, from that message on, read again at the poll's pace until the service has settled it, for one
    // turn's wait at most (turnMs); then the chat whole, null once the service cannot be reached.
    async function settled(text, after, seq) {
      let until = Date.now() + turnMs();
      let value = null;
      do {
        await new Promise((done) => setTimeout(done, window.paChatPoll.POLL_MS));
        value = await history((seq || after) - 1, view.mark).catch(() => null);
        if (value?.waiting) until = Date.now() + turnMs();
      } while (value && keptAs(value, text, after, seq) === "pending" && Date.now() < until);
      return value && history().catch(() => null);
    }
    // The typing row of the reply under way, with its reasoning so far.
    function typing() {
      const row = thread.typingRow();
      window.paActivity.liveThinking(row, reasoning);
      return row;
    }
    // The reasoning of the reply under way, followed as it comes and shown on the typing row `row()` gives then, while
    // this chat is in view: a stream is held open for it, and a browser gives the app six connections in all. Asked at
    // each look, so it is followed again once back in view. Where it cannot be followed the row keeps its dots.
    function follow(row) {
      if (!visible()) return unfollow();
      if (following) return;
      const mine = (following = new AbortController());
      window.paActivity.followThinking(id, mine.signal, (state) => {
        reasoning = state;
        window.paActivity.liveThinking(row(), state);
        keepEnd();
      }).catch(() => {}).finally(() => {
        if (following === mine) following = null;
      });
    }
    function unfollow() {
      following?.abort();
      following = null;
    }
    // The message waits for a turn elsewhere to end (workspace._holder): the typing row says for which, with a press that
    // stops that one; null once its own turn has come. Drawn again only when it changes, so a press is not lost.
    function waits(turn) {
      behind = Boolean(turn);
      if (turn) unfollow();
      else turnCame?.();
      const row = view.waiting;
      const key = turn ? JSON.stringify([turn, paI18n.lang]) : "";
      if (!row || (row.dataset.waits || "") === key) return;
      row.dataset.waits = key;
      const label = row.querySelector(".doing");
      const was = row.querySelector(".chat-waits-stop");
      if (was?.contains(document.activeElement)) parts.input.focus();
      was?.remove();
      label.replaceChildren();
      if (!turn) return;
      const name = turn.chat === "main" ? ctx.name || say("someone") : turn.name || paI18n.t("app.privateChat");
      label.append(el("span", "chat-waits", say(turn.turn ? "waitsFor" : "queued", name)));
      if (!turn.turn) return;
      const stop = button("pa-btn pa-btn-ghost pa-btn-sm chat-waits-stop", say("stopOther", name), () => {
        parts.input.focus();
        stop.disabled = true;
        ctx.api("chat/stop", { chat: turn.chat, turn: turn.turn }).catch(() => (stop.disabled = false));
      });
      label.after(stop);
    }
    // Once the looks find that the message's turn has come; refused as `signal` ends the wait.
    const turnComes = (signal) => new Promise((done, refuse) => {
      turnCame = done;
      signal.addEventListener("abort", () => refuse(signal.reason), { once: true });
    });
    // The messages the service has on their way here besides this page's own (sent before the page was loaded again, or in
    // another window): in the queue, to be waited for and stopped as ones sent here. `value` is the whole chat as just
    // drawn, with what the service says of them (workspace._on_way).
    function onWay({ messages, sent = [] }) {
      const known = sent.filter((one) => one.mark !== view.mark).map((one) => {
        const { mark, seq = null, retry = null } = one;
        const kept = messages.find((item) => item.seq === (seq ?? retry));
        const node = kept && parts.messages.querySelector(`[data-seq="${kept.seq}"]`);
        // The chat numbers it anew when its turn comes.
        if (node && !seq) node.dataset.seq = "";
        const { text, quote, answers, choices = [] } = seq ? kept : one;
        const files = kept ? kept.attachments || [] : one.attachments.map(window.paAttach.asTaken);
        return { text, quote, files, choices, mark, node, ...(answers ? { seq } : { own: seq, retry: seq ?? retry }) };
      });
      view.queue = [...known, ...view.queue.filter((entry) => !entry.mark)];
      paintQueue();
    }

    // ---- Sending
    function submit() {
      // Refused by the service whatever is done (workspace.chat): said before it goes, with the words still in the box.
      if (charsOf(parts.input.value) > LIMITS.text) return attached.refuse(say("invalid_message"));
      if (view.question && parts.input.value.trim()) {
        attached.refuse("");
        answer(parts.input.value);
        return;
      }
      const text = parts.input.value;
      if (!view.state?.configured || !attached.ready()) return;
      if (!typed()) return parts.input.focus();
      if (!bar.allow(submit)) return;
      // Beside a page in the app's browser, the page it is about goes with it (browse.js).
      const message = { text, quote: view.replying, files: attached.take(),
        choices: [...plus.take(), ...(window.paBeside?.take() || [])] };
      parts.input.value = "";
      setReply(null);
      grow();
      // While a reply is on its way it waits in a row above the box.
      if (view.sending) queue(message);
      else send(message.text, null, message.quote, message.files, message.choices);
    }
    function queue(message) {
      view.queue.push(message);
      paintQueue();
      parts.queue.scrollTop = parts.queue.scrollHeight;
    }
    // A message a button in the thread sends: queued as a typed one is while a reply is on its way.
    function ask(text) {
      parts.input.focus();
      if (view.sending) queue({ text, quote: null, files: [], choices: [] });
      else send(text);
    }
    // Their queued messages, a row each: the words on one line, how many attachments go with them, Send now and Remove.
    function paintQueue() {
      const rows = view.queue.filter((entry) => !entry.node);
      parts.queue.hidden = !rows.length;
      parts.queue.replaceChildren(...rows.map((entry) => {
        const row = el("div", "chat-queue-row");
        row.setAttribute("role", "listitem");
        row.append(el("span", "chat-queue-mark", say("queued")),
          el("span", "chat-queue-text", entry.text.replace(/\s+/g, " ").trim()));
        if (entry.files.length) {
          const files = el("span", "chat-queue-files");
          files.append(svg(I.file), el("span", "", say("queuedFiles").replace("{n}", entry.files.length)));
          row.append(files);
        }
        row.append(button("pa-btn pa-btn-ghost pa-btn-sm chat-queue-now", say("sendNow"), () => sendNow(entry)),
          iconButton("chat-quote-x", I.x, say("unqueue"), () => unqueue(entry)));
        return row;
      }));
    }
    // Send now: the reply on its way stops as the stop button stops it, and this message goes next, the rest behind it.
    function sendNow(entry) {
      view.queue = [entry, ...view.queue.filter((other) => other !== entry)];
      parts.input.focus();
      if (view.sending) {
        jumping = true;
        stopReply("stopped");
      } else {
        paused = false;
        sendQueued();
      }
    }
    // A row taken away goes back to an empty composer whole; else its pictures are let go.
    function unqueue(entry) {
      view.queue = view.queue.filter((other) => other !== entry);
      // One the service has already (onWay) is not carried out.
      if (entry.mark) ctx.api("chat/stop", { chat: id, mark: entry.mark }).catch(() => null);
      if (!restore(entry))
        for (const item of entry.files) if (item.url && item.kind !== "page") URL.revokeObjectURL(item.url);
      paintQueue();
      parts.input.focus();
    }
    // `held`: words drawn already, {node}; with `seq`, an answer that was not a yes, answered where it stands
    // (workspace.chat `answering`); with `mark`, a message sent before (onWay), which the chat may hold already as
    // number `own`.
    async function send(text, retrySeq = null, quote = null, files = [], choices = [], held = {}) {
      view.sending = true;
      suggestion.clear();
      syncSend();
      // What the character was sending on its own comes back in order with the answer.
      stopReveal();
      view.mine = held.node || showMessage({ role: "user", text, quote, attachments: files, choices, at: new Date().toISOString() });
      renderSetup();
      // The looks for what it sends on its own say meanwhile what it is looking up.
      view.waiting = held.mark && view.question ? null : thread.typingRow();
      reasoning = null;
      // A question waiting already is of a turn this message waits behind.
      behind = Boolean(view.question);
      view.mark = held.mark || `${Date.now()}-${Math.random()}`;
      cut = new AbortController();
      view.turnLimit = setTimeout(() => stopReply("timeout"), turnMs());
      poll();
      // The first message of a plain chat names it: shown at once, and as kept once the list is read again.
      const naming = text.trim() || files.find((item) => item.kind === "file")?.file || "";
      if (!main && !view.title && naming) hooks.changed(id, Array.from(naming.replace(/\s+/g, " ")).slice(0, TITLE_CLIP).join(""));
      // The reply came: only then does the queue go on by itself.
      let ended = false;
      // This message is numbered after everything the chat held when it was sent.
      const after = view.seen;
      const outcome = () => ctx.api(`chat/answer?mark=${view.mark}`, undefined, { signal: cut.signal });
      try {
        // A message sent again after a reload has only its stored attachments: the chat sends those again.
        const attachments = files.filter((item) => item.data).map(({ kind, file, data, url, seconds, frames }) =>
          kind === "page" ? { kind, url, title: file } : kind === "video" ? { kind, name: file, seconds, frames } : { kind, name: file, data });
        let value = await (held.mark ? outcome() : ctx.api("chat", { text, after: view.seen, retry: retrySeq, chat: id, reply_to: quote?.id || "", attachments, choices, mark: view.mark,
          wait: false, ...(held.seq ? { answering: held.seq } : {}) }, { signal: cut.signal }));
        // In line behind another turn, it holds no connection: its answer is asked for once its turn has come.
        while (value.waiting) {
          waits(value.waiting);
          await turnComes(cut.signal);
          value = await outcome();
        }
        // Stopped from another window or the sidebar: marked as the chat keeps it, and the queue waits for the person.
        ended = !value.stopped;
        for (const item of files) if (item.url) URL.revokeObjectURL(item.url);
        // The chat as recorded: anything sent meanwhile, this message and the reply. Words the chat numbered
        // already stay where they are.
        if (!view.mine.dataset.seq) view.mine.remove();
        if (view.waiting) thread.unline(view.waiting);
        if (value.forgotLines || value.stopped || value.chat !== view.tag) {
          const whole = await history();
          showHistory(whole);
          onWay(whole);
        } else {
          reveal(value.messages);
          thread.mark(value.summary);
        }
      } catch (error) {
        if (view.waiting) thread.unline(view.waiting);
        if (lost(error)) return;
        const why = cut.signal.aborted ? String(cut.signal.reason) : "";
        // The service marks the message stopped once its reply has ended; a page process that hangs is not waited for.
        if (why) await Promise.race([stopping, new Promise((done) => setTimeout(done, 5000))]);
        // The message as the chat kept it (not reachable: null, and the notice below still offers to send it again).
        // One the service still answers, its answer lost on the way or not yet come, is read again until it is
        // settled: sent again meanwhile, it would be asked for and acted on twice.
        const seq = held.seq || held.own;
        let kept = await history(undefined, view.mark).catch(() => null);
        if (kept && keptAs(kept, text, after, seq) === "pending") {
          view.waiting = typing();
          kept = await settled(text, after, seq);
          if (view.waiting) thread.unline(view.waiting);
        }
        const as = kept ? keptAs(kept, text, after, seq) : "missing";
        // Stopped: the words go back in the box, to edit and send again. Only now, with nothing left to wait for
        // before this send ends: put back sooner, an Enter on them would queue them behind the reply that was
        // stopped, and a stopped reply holds the queue.
        if (why === "stopped" && !held.seq && !jumping) restore({ text, quote, files, choices });
        // Kept unanswered, it shows as kept, so it can be sent again after a reload too; answered, it shows with its
        // reply and is not marked.
        if (as === "failed" || as === "answered") {
          showHistory(kept);
          ended = as === "answered" && why !== "stopped";
        } else {
          if (kept) reveal(kept.messages);
          failed(view.mine, as === "pending" ? "timeout" : why || (error instanceof TypeError ? "network" : error.message),
            text, retrySeq, quote, files, choices, held.seq ? { seq: held.seq, node: held.node } : {});
        }
        if (kept) onWay(kept);
        if (error.message === "chat_failed") refreshState();
      } finally {
        unfollow();
        clearTimeout(view.turnLimit);
        window.paToolCard.show(null, null);
        // A question of this reply no longer waits once the reply has ended; that of a turn it waited behind still does.
        if (view.question && (ended || !behind)) asked({ ...view.question, state: "unanswered" });
        cut = stopping = turnCame = null;
        hooks.doing(id, "");
        view.sending = false;
        view.waiting = view.mine = null;
        view.mark = "";
        paused = !ended && !jumping;
        jumping = false;
        syncSend();
        if (visible() && free()) parts.input.focus({ preventScroll: true });
        // The banner is of the state as last read, and the reply found the model again.
        if (ended && view.state?.modelUnreachable) refreshState();
        hooks.changed();
        poll();
        bar.refresh();
        sendQueued();
        // The reply came and nothing goes next: the message they would likely send now (feed/suggest.py).
        if (ended && !view.sending) suggestion.ask((signal) => {
          // An aborted fetch leaves the model call running on the server: the stop ends it.
          signal.addEventListener("abort", () => {
            ctx.api("chat/suggest/stop", { chat: id }, { keepalive: true }).catch(() => {});
          });
          return ctx.api("chat/suggest", { chat: id }, { signal });
        });
      }
    }
    // Once a reply has ended: words under its question that were not a yes, answered as the message they are, or a message
    // the service has already; else, unless the reply was stopped or failed, the first queued message.
    function sendQueued() {
      if (view.sending) return;
      const next = view.queue.find((entry) => entry.node || entry.mark) || (!paused && view.queue[0]);
      if (!next) return;
      view.queue = view.queue.filter((entry) => entry !== next);
      paintQueue();
      send(next.text, next.retry, next.quote, next.files, next.choices, next);
    }
    // The stop button, Esc, or the wait running past turnMs: the service cancels the reply, the page stops waiting.
    function stopReply(why) {
      if (!cut || cut.signal.aborted) return;
      stopping = ctx.api("chat/stop", { chat: id, why, mark: view.mark }).catch(() => null);
      cut.abort(why);
    }

    return { failed, onWay, typing, submit, paintQueue, ask, sendQueued, stopReply, follow, waits };
  }

  return { create };
})();
