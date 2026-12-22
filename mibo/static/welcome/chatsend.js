"use strict";
// A message on its way in a chat: what is typed sent or queued behind the reply on its way, the wait for the reply
// with its typing row, the stop, and a message that went unanswered with the way to send it again. The chat
// (chat.js) makes one of these per chat view; the box it reads is chatcompose.js's, a question the reply waits on is
// chatask.js's, the looks while it waits are chatpoll.js's.
window.paChatSend = (() => {
  const { I, el, button, svg, iconButton } = window.paKit;
  // Failures that the settings page can fix get a way there.
  const SETTINGS_FIXES = new Set(["key_required", "chat_failed", "model_no_balance", "model_window_small",
    "key_rejected", "model_not_found", "model_limited", "model_context"]);
  // A plain chat is named after the first message sent in it, cut to this many characters.
  const TITLE_CLIP = 40;

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), id (the chat's), main, ctx (the
  // shell's), hooks (the shell's), parts (the chat's named nodes), thread (chatthread.js), links (what the link cards
  // and the steps take from the chat); of the chat: say(key), visible(), history(after), turnMs(), displayName(),
  // settingsButton(className), keepEnd(), toBottom(), showMessage(item), reveal(items), stopReveal(),
  // showHistory(value), renderSetup(), refreshState(), lost(error); of the composer: suggestion, attached, plus, bar,
  // typed(), grow(), syncSend(), setReply(card); of the questions: answer(text), asked(ask); and poll().
  function create(env) {
    const { view, id, main, ctx, hooks, parts, thread, links, say, visible, history, turnMs, displayName, settingsButton,
      keepEnd, toBottom, showMessage, reveal, stopReveal, showHistory, renderSetup, refreshState, lost,
      suggestion, attached, plus, bar, typed, grow, syncSend, setReply, answer, asked, poll } = env;
    // Ends the wait for the reply (the stop button, or past turnMs), and the stop's own request.
    let cut = null,
      stopping = null,
      // The reasoning of the reply under way as last heard (activity.js), for whichever typing row waits.
      reasoning = null,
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
        button("pa-btn pa-btn-secondary pa-btn-sm", say("retry"), () => {
          if (view.sending) return;
          note.remove();
          if (held.seq) {
            mark.remove();
            mine.classList.remove("unanswered", "stopped");
          } else mine.remove();
          send(text, retrySeq, quote, files, choices, held);
        }),
      );
      if (SETTINGS_FIXES.has(code)) actions.append(settingsButton("pa-btn pa-btn-ghost pa-btn-sm"));
      note.append(actions);
      mine.after(note);
      toBottom();
    }
    // A message sent as the chat kept it, by its number `seq` or as their newest message with these words numbered
    // after `after`: "pending" while the service still answers it, "failed" when it kept it unanswered, "answered"
    // once settled otherwise, "missing" when the service never had it.
    function keptAs(value, text, after, seq) {
      const item = value.messages.findLast((one) => one.role === "user"
        && (seq ? one.seq === seq : !one.answers && one.seq > after && one.text === text));
      return !item ? "missing" : item.failed ? "failed" : item.pending ? "pending" : "answered";
    }
    // The chat read again at the poll's pace until the service has settled that message, for one turn's wait at
    // most (turnMs); null once the service cannot be reached. A waiting `row` shows the turn's card for the app's
    // browser meanwhile (browsechip.js).
    async function settled(text, after, seq, row = null) {
      const until = Date.now() + turnMs();
      let value = null;
      do {
        await new Promise((done) => setTimeout(done, window.paChatPoll.POLL_MS));
        value = await history().catch(() => null);
        if (value) window.paBrowseChip.live(row, value.browsing, displayName(), links);
      } while (value && keptAs(value, text, after, seq) === "pending" && Date.now() < until);
      return value;
    }
    // The typing row of the reply under way, with its reasoning so far.
    function typing() {
      const row = thread.typingRow();
      window.paActivity.liveThinking(row, reasoning);
      return row;
    }
    // The reasoning of the reply under way, followed as it comes and shown on the typing row `row()` gives then; the
    // function returned ends the following. Where it cannot be followed the row keeps its dots.
    function followThinking(row) {
      const end = new AbortController();
      reasoning = null;
      window.paActivity.followThinking(id, end.signal, (state) => {
        reasoning = state;
        window.paActivity.liveThinking(row(), state);
        keepEnd();
      }).catch(() => {});
      return () => end.abort();
    }
    // After a reload, a message of theirs the service still answers: the typing row until it is settled, then the
    // chat as kept.
    async function awaitKept(value) {
      const item = value.messages.findLast((one) => one.role === "user" && !one.answers);
      if (!item?.pending || view.sending) return;
      const row = thread.typingRow();
      window.paBrowseChip.live(row, value.browsing, displayName(), links);
      const unfollow = followThinking(() => row);
      const kept = await settled(item.text, 0, item.seq, row);
      unfollow();
      thread.unline(row);
      if (kept && !view.sending) showHistory(kept);
    }

    // ---- Sending
    function submit() {
      if (view.question && parts.input.value.trim()) {
        answer(parts.input.value);
        return;
      }
      const text = parts.input.value;
      if (!typed() || !view.state?.configured || !attached.ready()) return;
      if (!bar.allow(submit)) return;
      // Beside a page in the app's browser, the page it is about goes with it (browse.js).
      const message = { text, quote: view.replying, files: attached.take(),
        choices: [...plus.take(), ...(window.paBeside?.take() || [])] };
      parts.input.value = "";
      setReply(null);
      grow();
      // While a reply is on its way it waits in a row above the box.
      if (view.sending) {
        view.queue.push(message);
        paintQueue();
        parts.queue.scrollTop = parts.queue.scrollHeight;
      } else send(message.text, null, message.quote, message.files, message.choices);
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
    // A row taken away: its words go back to an empty box, its pictures are let go.
    function unqueue(entry) {
      view.queue = view.queue.filter((other) => other !== entry);
      for (const item of entry.files) if (item.url && item.kind !== "page") URL.revokeObjectURL(item.url);
      if (!parts.input.value) {
        parts.input.value = entry.text;
        grow();
      }
      paintQueue();
      parts.input.focus();
    }
    // `held`: words drawn already, {node}; with `seq`, an answer that was not a yes, answered where it stands
    // (workspace.chat `answering`).
    async function send(text, retrySeq = null, quote = null, files = [], choices = [], held = {}) {
      view.sending = true;
      suggestion.clear();
      syncSend();
      // What the character was sending on its own comes back in order with the answer.
      stopReveal();
      view.mine = held.node || showMessage({ role: "user", text, quote, attachments: files, choices, at: new Date().toISOString() });
      renderSetup();
      // The looks for what it sends on its own say meanwhile what it is looking up.
      view.waiting = thread.typingRow();
      const unfollow = followThinking(() => view.waiting);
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
      try {
        // A message sent again after a reload has only its stored attachments: the chat sends those again.
        const attachments = files.filter((item) => item.data).map(({ kind, file, data, url, seconds, frames }) =>
          kind === "page" ? { kind, url, title: file } : kind === "video" ? { kind, name: file, seconds, frames } : { kind, name: file, data });
        const value = await ctx.api("chat", { text, after: view.seen, retry: retrySeq, chat: id, reply_to: quote?.id || "", attachments, choices,
          ...(held.seq ? { answering: held.seq } : {}) }, { signal: cut.signal });
        ended = true;
        for (const item of files) if (item.url) URL.revokeObjectURL(item.url);
        // The chat as recorded: anything sent meanwhile, this message and the reply. Words the chat numbered
        // already stay where they are.
        if (!view.mine.dataset.seq) view.mine.remove();
        if (view.waiting) thread.unline(view.waiting);
        if (value.forgotLines || value.chat !== view.tag) showHistory(value.forgotLines ? value : await history());
        else {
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
        let kept = await history().catch(() => null);
        if (kept && keptAs(kept, text, after, held.seq) === "pending") {
          view.waiting = typing();
          kept = await settled(text, after, held.seq);
          if (view.waiting) thread.unline(view.waiting);
        }
        const as = kept ? keptAs(kept, text, after, held.seq) : "missing";
        // Stopped: the words go back in the box, to edit and send again. Only now, with nothing left to wait for
        // before this send ends: put back sooner, an Enter on them would queue them behind the reply that was
        // stopped, and a stopped reply holds the queue.
        if (why === "stopped" && !parts.input.value && !held.seq && !jumping) {
          parts.input.value = text;
          grow();
        }
        // Kept unanswered, it shows as kept, so it can be sent again after a reload too; answered, it shows with its
        // reply and is not marked.
        if (as === "failed" || as === "answered") {
          showHistory(kept);
          ended = as === "answered" && why !== "stopped";
        } else {
          if (kept) reveal(kept.messages);
          failed(view.mine, as === "pending" ? "timeout" : why || (error instanceof TypeError ? "network" : error.message),
            text, retrySeq, quote, files, choices, held);
        }
        if (error.message === "chat_failed") refreshState();
      } finally {
        unfollow();
        clearTimeout(view.turnLimit);
        window.paToolCard.show(null, null);
        // A question of this reply no longer waits once the reply has ended.
        if (view.question) asked({ ...view.question, state: "unanswered" });
        cut = stopping = null;
        hooks.doing("");
        view.sending = false;
        view.waiting = view.mine = null;
        paused = !ended && !jumping;
        jumping = false;
        syncSend();
        if (visible()) parts.input.focus();
        if (!main) hooks.changed();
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
    // Once a reply has ended: words under its question that were not a yes, answered as the message they are; else,
    // unless the reply was stopped or failed, the first queued message.
    function sendQueued() {
      if (view.sending) return;
      const next = view.queue.find((entry) => entry.node) || (!paused && view.queue[0]);
      if (!next) return;
      view.queue = view.queue.filter((entry) => entry !== next);
      paintQueue();
      send(next.text, null, next.quote, next.files, next.choices, next);
    }
    // The stop button, Esc, or the wait running past turnMs: the service cancels the reply, the page stops waiting.
    function stopReply(why) {
      if (!cut || cut.signal.aborted) return;
      stopping = ctx.api("chat/stop", { chat: id, why }).catch(() => null);
      cut.abort(why);
    }

    return { failed, awaitKept, typing, submit, paintQueue, send, sendQueued, stopReply };
  }

  return { create };
})();
