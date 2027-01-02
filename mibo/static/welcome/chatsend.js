"use strict";
// A message on its way in a chat: what is typed sent, or queued behind the reply on its way and given to that reply
// after its current step, the wait for the reply with its typing row, the stop, and a message that went unanswered with
// the way to send it again. The chat (chat.js) makes one of these per chat view; the box it reads is chatcompose.js's,
// a question the reply waits on is chatask.js's, the looks while it waits are chatpoll.js's.
window.paChatSend = (() => {
  const { I, el, button, svg, iconButton, mark, files: { LIMITS, charsOf } } = window.paKit;
  // Failures that the settings page can fix get a way there.
  const SETTINGS_FIXES = new Set(["key_required", "chat_failed", "model_no_balance", "model_window_small",
    "key_rejected", "model_not_found", "model_limited", "model_context", "model_region", "model_rejected", "model_unreached",
    "model_inactive", "model_privacy", "model_plan_limit", "model_plan_off", "model_signed_out"]);
  // A plain chat is named after the first message sent in it, cut to this many characters.
  const TITLE_CLIP = 40;

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), id (the chat's), main, ctx (the
  // shell's), hooks (the shell's), parts (the chat's named nodes), thread (chatthread.js); of the chat: say(key),
  // tell(line), visible(), atBox(), history(after, mark, reach), turnMs(), settingsButton(className), keepEnd(),
  // keepPlace(by), toBottom(), showMessage(item), reveal(items), stopReveal(), showHistory(value), renderSetup(),
  // refreshState(), lost(error); of the composer: suggestion, attached, pasted, plus, bar, typed(), grow(), syncSend(),
  // setReply(card), restore(message), takeEdit(); of the questions: answer(text), asked(ask), stand; poll(); and changed(): what
  // waits did.
  function create(env) {
    const { view, id, main, ctx, hooks, parts, thread, say, tell, visible, atBox, history, turnMs, settingsButton,
      keepEnd, keepPlace, toBottom, showMessage, reveal, stopReveal, showHistory, renderSetup, refreshState, lost,
      suggestion, attached, pasted, plus, bar, typed, grow, syncSend, setReply, restore, takeEdit, answer, asked, stand, poll,
      changed } = env;
    // Ends the wait for the reply (the stop button, or past turnMs), and the stop's own request.
    let cut = null,
      stopping = null,
      // The reply under way as last heard, its reasoning and its words (activity.js), for whichever typing row waits.
      heard = null,
      // Its stream, while one is open.
      following = null,
      // Whether the message on its way still waited for its turn at the last look; ends the wait for that (`turnComes`).
      behind = false,
      turnCame = null,
      // The last reply was stopped or failed: the rows wait for the person, and a message they send goes first.
      paused = false,
      // Send now stopped the reply: the stop does not hold the queue, and the stopped words stay out of the box.
      jumping = false,
      // The message drawn last as stopped, with its nodes {mine, note} and its number `seq`; and it once its words are back
      // in the box.
      lastStopped = null,
      returned = null;

    // Under a message that went unanswered: why, and a way to send it again; under one the person stopped only that.
    // `held`: an answer that was not a yes ({seq, node}), sent again where it stands; `why`: what came with the reason
    // (chatthread.js reason).
    function failed(mine, code, text, retrySeq = null, quote = null, files = [], choices = [], held = {}, why = {}) {
      const quiet = code === "stopped";
      const again = button("pa-btn pa-btn-sm msg-again", say("retry"), () => {
        note.remove();
        if (held.seq) mine.classList.remove("unanswered", "stopped");
        else mine.remove();
        parts.input.focus();
        send(text, retrySeq, quote, files, choices, held);
      });
      mine.classList.add("unanswered");
      mine.classList.toggle("stopped", quiet);
      const note = el("div", `notice line-note${quiet ? "" : " failed"}`);
      if (quiet) note.append(el("span", "msg-mark", say("stopped")), again);
      else note.append(thread.reason(code, why), ...bar.act(code), ...(SETTINGS_FIXES.has(code) ? [settingsButton()] : []), again);
      mine.after(note);
      if (quiet && !held.seq) lastStopped = { mine, note, text, files, choices, pasted: held.pasted, seq: retrySeq };
      syncSend();
    }
    // Stopped words that stand in the box again, with their files, stand there alone.
    function takenBack() {
      const { mine, note, text, files } = lastStopped || {};
      if (!note?.isConnected || note.nextElementSibling || attached.count !== files.length || parts.input.value !== text
        || !(text || files.length)) return;
      mine.remove();
      note.remove();
      returned = lastStopped;
      renderSetup();
    }
    // The number of the stopped message that `message` takes the place of in the chat. One that had more than words (what
    // was pasted, files, a choice of the "+" menu) keeps them there (workspace._take_retried): only its like does.
    function placeOf(message) {
      const old = returned;
      returned = null;
      const same = old?.text === message.text && old.files.length === message.files.length;
      return old && (same || !(old.pasted?.length || old.files.length || old.choices.length)) ? old.seq : null;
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
    // turn's wait at most (turnMs); then the end as it now stands, null once the service cannot be reached.
    async function settled(text, after, seq) {
      let until = Date.now() + turnMs();
      let value = null;
      do {
        await new Promise((done) => setTimeout(done, window.paChatPoll.POLL_MS));
        value = await history((seq || after) - 1, view.mark).catch(() => null);
        if (value?.waiting) until = Date.now() + turnMs();
      } while (value && keptAs(value, text, after, seq) === "pending" && Date.now() < until);
      return value && history(undefined, "", seq).catch(() => null);
    }
    // The typing row of the reply under way, with what was heard of it so far.
    function typing() {
      const row = thread.typingRow();
      tell(say("typing"));
      // Its line in the sidebar goes with the row: a look at what it does is up to POLL_MS away.
      if (!view.question) hooks.doing(id, paI18n.words("app").now.answering);
      paintHeard(row);
      return row;
    }
    function paintHeard(row) {
      if (!row || !heard) return;
      window.paActivity.liveThinking(row, heard);
      thread.liveWords(row, heard.words);
    }
    // What came drawn (`draw`) in place of the typing row: words read as they were written stay where the reader has
    // them, or glide there when the steps above them became one line, and do not come in anew. Reasoning they opened
    // stays open.
    function settle(draw) {
      const read = view.waiting?.querySelector(":scope > .say");
      const opened = view.waiting?.querySelector(":scope > .think")?.open;
      const top = read?.getBoundingClientRect().top;
      if (view.waiting) thread.unline(view.waiting);
      const last = () => [...parts.messages.querySelectorAll(".line > .say")].at(-1);
      const before = last();
      draw();
      const said = last();
      if (!read || said === before) return;
      const line = said.closest(".line");
      line.classList.remove("arrived");
      // Alone over the words, or the first of the steps.
      const thought = line.querySelector(":scope > .think, .act-thought");
      if (thought && opened) {
        for (const fold of [thought, thought.closest(".act")]) if (fold) fold.open = true;
        keepEnd();
      }
      keepPlace(said.getBoundingClientRect().top - top);
      const moved = Math.round(top - said.getBoundingClientRect().top);
      if (!moved) return;
      line.style.setProperty("--moved", `${moved}px`);
      line.classList.add("moved");
    }
    // The chat as recorded: anything sent meanwhile, this message and the reply. Words the chat numbered already stay
    // where they are.
    function recorded(value) {
      if (!view.mine.dataset.seq) view.mine.remove();
      reveal(value.messages);
    }
    // The reply under way, followed as it is written and shown on the typing row `row()` gives then, while this chat is
    // in view: a stream is held open for it, and a browser gives the app six connections in all. Asked at each look, so
    // it is followed again once back in view. Where it cannot be followed the row keeps its dots.
    function follow(row) {
      if (!visible()) return unfollow();
      if (following) return;
      const mine = (following = new AbortController());
      window.paActivity.followReply(id, mine.signal, (state) => {
        heard = state;
        if (state.words) hooks.doing(id, paI18n.words("app").now.answering);
        paintHeard(row());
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
      label.append(el("span", "chat-waits", say(turn.turn ? "waitsFor" : turn.reading ? "readingFiles" : "queued", name)));
      const agent = hooks.agent(turn.chat);
      if (agent) label.prepend(mark(agent));
      if (!turn.turn) return;
      label.after(stopOf(turn, name));
    }
    // The press that stops a turn which is not this message's: one it waits for, or a task's run they watch (chatpoll.js).
    function stopOf(turn, name) {
      const stop = button("pa-btn pa-btn-sm chat-waits-stop", say("stopOther", name), () => {
        parts.input.focus();
        stop.disabled = true;
        ctx.api("chat/stop", { chat: turn.chat, turn: turn.turn }).catch(() => (stop.disabled = false));
      });
      return stop;
    }
    // Once the looks find that the message's turn has come; refused as `signal` ends the wait.
    const turnComes = (signal) => new Promise((done, refuse) => {
      turnCame = done;
      signal.addEventListener("abort", () => refuse(signal.reason), { once: true });
    });
    // The messages the service has on their way here besides this page's own (sent before the page was loaded again, or in
    // another window): in the queue, to be waited for and stopped as ones sent here. `value` is the chat's end as just
    // drawn, with what the service says of them (workspace._on_way).
    function onWay({ messages, sent = [] }) {
      const known = sent.filter((one) => one.mark !== view.mark).map((one) => {
        const { mark, seq = null, retry = null } = one;
        const kept = messages.find((item) => item.seq === (seq ?? retry));
        const node = kept && parts.messages.querySelector(`[data-seq="${kept.seq}"]`);
        // The chat numbers it anew when its turn comes.
        if (node && !seq) node.dataset.seq = "";
        const { text, pasted: spans, quote, answers, choices = [] } = seq ? kept : one;
        const files = kept ? kept.attachments || [] : one.attachments.map(window.paAttach.asTaken);
        return { text, pasted: spans, quote, files, choices, mark, node, ...(answers ? { seq } : { own: seq, retry: seq ?? retry }) };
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
      const message = { text, pasted: pasted.spans(), quote: view.replying, files: attached.take(),
        choices: plus.take() };
      const edit = takeEdit();
      message.retry = edit ? null : placeOf(message);
      parts.input.value = "";
      setReply(null);
      grow();
      // While a reply is on its way it waits in a row of the box, and words alone go to that reply after its current step.
      if (view.sending) queue(message, !message.files.length && !message.choices.length && !message.quote && !edit);
      else send(message.text, message.retry, message.quote, message.files, message.choices, { pasted: message.pasted, edit });
    }
    function queue(message, steer = false) {
      view.queue.push(message);
      paintQueue();
      parts.queue.scrollTop = parts.queue.scrollHeight;
      if (steer) steerInto(message);
    }
    // Words given to the reply on its way, which reads them once its current calls end (workspace.steer), as Claude Code
    // passes a message queued while tools run and Codex keeps pending steers apart from queued messages. Their row says so
    // until the reply takes them (`taken`); a reply that ends first leaves them queued behind it (`unsteered`).
    async function steerInto(entry) {
      entry.steer = `${Date.now()}-${Math.random()}`;
      paintQueue();
      const told = await ctx.api("chat/steer", { chat: id, mark: view.mark, id: entry.steer, text: entry.text,
        pasted: entry.pasted }).catch(() => null);
      if (!told?.ok && entry.steer) {
        delete entry.steer;
        paintQueue();
      }
    }
    // Taken back from the reply before it read them: false once it has.
    async function withdrawn(entry) {
      const told = await ctx.api("chat/steer", { chat: id, mark: view.mark, id: entry.steer, withdraw: true }).catch(() => null);
      if (told?.ok) delete entry.steer;
      return Boolean(told?.ok);
    }
    // The reply took the words whose steer is `ident`: they stand in the thread now.
    function taken(ident) {
      view.queue = view.queue.filter((entry) => entry.steer !== ident);
      paintQueue();
    }
    // The reply ended: words it did not read wait behind it as any queued message.
    function unsteered() {
      for (const entry of view.queue) delete entry.steer;
      paintQueue();
    }
    // “After this reply”: words not read yet are kept for the message after it.
    async function afterReply(entry) {
      if (await withdrawn(entry)) paintQueue();
    }
    // A message a button in the thread sends: queued as a typed one is while a reply is on its way.
    function ask(text) {
      parts.input.focus();
      if (view.sending) queue({ text, quote: null, files: [], choices: [] });
      else send(text);
    }
    // Their queued messages, a row each: the words on one line, how many attachments go with them, After this reply for
    // those given to the reply on its way, Send now and Remove.
    function paintQueue() {
      changed();
      const rows = view.queue.filter((entry) => !entry.node);
      parts.queue.hidden = !rows.length;
      parts.queue.replaceChildren(...rows.map((entry) => {
        const row = el("div", "chat-queue-row");
        row.setAttribute("role", "listitem");
        row.append(el("span", "chat-queue-text", entry.text.replace(/\s+/g, " ").trim()));
        if (entry.files.length) {
          const files = el("span", "chat-queue-files");
          files.append(svg(I.file), el("span", "", say("queuedFiles").replace("{n}", entry.files.length)));
          row.append(files);
        }
        row.append(el("span", "chat-queue-mark", say(entry.held ? "notSent" : entry.steer ? "steering" : "queued")),
          ...(entry.steer && !entry.held ? [button("pa-btn pa-btn-sm chat-queue-after", say("afterReply"),
            () => afterReply(entry))] : []),
          button("pa-btn pa-btn-sm chat-queue-now", say("sendNow"), () => sendNow(entry)),
          iconButton("chat-quote-x", I.x, say("unqueue"), () => unqueue(entry)));
        return row;
      }));
    }
    // Send now: the reply on its way stops as the stop button stops it, and this message goes next, the rest behind it. Words
    // the reply has read already are its own.
    async function sendNow(entry) {
      if (entry.steer && !(await withdrawn(entry))) return;
      entry.held = false;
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
    async function unqueue(entry) {
      if (entry.steer && !(await withdrawn(entry))) return;
      view.queue = view.queue.filter((other) => other !== entry);
      // One the service has already (onWay) is not carried out.
      if (entry.mark) ctx.api("chat/stop", { chat: id, mark: entry.mark }).catch(() => null);
      if (!restore(entry))
        for (const item of entry.files) if (item.url) URL.revokeObjectURL(item.url);
      paintQueue();
      parts.input.focus();
    }
    // `held`: the stretches of it that were `pasted`; `edit`, the number of their latest message it takes the place of, with
    // its reply; words drawn already, {node}; with `seq`, an answer that was not a yes, answered where it stands
    // (workspace.chat `answering`); with `mark`, a message sent before (onWay), which the chat may hold already as
    // number `own`.
    async function send(text, retrySeq = null, quote = null, files = [], choices = [], held = {}) {
      view.sending = true;
      suggestion.clear();
      syncSend();
      // What the character was sending on its own comes back in order with the answer.
      stopReveal();
      // What an edit takes the place of leaves the thread at once.
      for (let node = held.edit && parts.messages.querySelector(`:scope > .me[data-seq="${held.edit}"]`); node;) {
        const next = node.nextElementSibling;
        node.remove();
        node = next;
      }
      // What it points at goes apart from what it carries (attach.js refer).
      const refs = files.filter((item) => item.kind === "ref");
      const carried = files.filter((item) => item.kind !== "ref");
      view.said = { role: "user", text, quote, attachments: carried, refs: refs.map((item) => item.ref), choices,
        at: new Date().toISOString() };
      view.mine = held.node || showMessage(view.said);
      renderSetup();
      // The looks for what it sends on its own say meanwhile what it is looking up.
      heard = null;
      view.waiting = held.mark && view.question ? null : typing();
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
        const attachments = carried.filter((item) => item.data).map(({ kind, file, data, seconds, frames }) =>
          kind === "video" ? { kind, name: file, seconds, frames } : { kind, name: file, data });
        let value = await (held.mark ? outcome() : ctx.api("chat", { text, pasted: held.pasted, after: view.seen, retry: retrySeq, chat: id, reply_to: quote?.id || "", attachments, choices, mark: view.mark,
          wait: false, ...(held.seq ? { answering: held.seq } : {}), ...(held.edit ? { edit: held.edit } : {}),
          ...(refs.length ? { refs: refs.map(({ ref }) => ({ kind: ref.kind, ...(ref.path ? { path: ref.path } : { id: ref.id }) })) } : {}) },
        { signal: cut.signal }));
        // In line behind another turn, it holds no connection: its answer is asked for once its turn has come.
        while (value.waiting) {
          waits(value.waiting);
          await turnComes(cut.signal);
          value = await outcome();
        }
        // Stopped from another window or the sidebar: marked as the chat keeps it, or as far as it was answered, and the
        // queue waits for the person.
        ended = !value.stopped;
        for (const item of files) if (item.url) URL.revokeObjectURL(item.url);
        if (value.forgotLines || (value.stopped && !value.reply) || value.chat !== view.tag) {
          const whole = await history();
          showHistory(whole);
          onWay(whole);
        } else {
          settle(() => recorded(value));
          thread.mark(value.summary);
        }
      } catch (error) {
        if (lost(error)) return;
        const why = cut.signal.aborted ? String(cut.signal.reason) : "";
        // The service marks the message stopped once its reply has ended; a page process that hangs is not waited for.
        if (why) await Promise.race([stopping, new Promise((done) => setTimeout(done, 5000))]);
        // The message as the chat kept it (not reachable: null, and the notice below still offers to send it again).
        // One the service still answers, its answer lost on the way or not yet come, is read again until it is
        // settled: sent again meanwhile, it would be asked for and acted on twice.
        const seq = held.seq || held.own;
        let kept = await history(undefined, view.mark, seq).catch(() => null);
        if (kept && keptAs(kept, text, after, seq) === "pending") {
          view.waiting ??= typing();
          kept = await settled(text, after, seq);
        }
        const as = kept ? keptAs(kept, text, after, seq) : "missing";
        // Stopped: the words go back in the box, to edit and send again. Only now, with nothing left to wait for
        // before this send ends: put back sooner, an Enter on them would queue them behind the reply that was
        // stopped, and a stopped reply holds the queue.
        // One stopped part way through its words answered them: what was read of it stays.
        const read = why && as === "answered" && heard?.words && kept.chat === view.tag;
        if (why === "stopped" && !held.seq && !jumping && !read) restore({ text, pasted: held.pasted, quote, files, choices });
        // Kept unanswered, it shows as kept, so it can be sent again after a reload too; answered, it shows with its
        // reply and is not marked.
        if (as === "failed" || as === "answered") {
          if (read) {
            settle(() => recorded(kept));
          } else showHistory(kept);
          ended = as === "answered" && why !== "stopped";
        } else {
          settle(() => kept && reveal(kept.messages));
          // An edit the chat did not take goes again as the edit.
          failed(view.mine, as === "pending" ? "timeout" : why || (error instanceof TypeError ? "network" : error.message),
            text, retrySeq, quote, files, choices, held.seq ? { seq: held.seq, node: held.node } : { pasted: held.pasted, edit: held.edit });
          toBottom();
        }
        if (why === "stopped") takenBack();
        if (kept) onWay(kept);
        // The banner says whether the model can be reached.
        if (!why) refreshState();
      } finally {
        unfollow();
        clearTimeout(view.turnLimit);
        window.paToolCard.show(stand, null);
        // A question of this reply no longer waits once the reply has ended; that of a turn it waited behind still does.
        if (view.question && (ended || !behind)) asked({ ...view.question, state: "unanswered" });
        cut = stopping = turnCame = null;
        hooks.doing(id, "");
        view.sending = false;
        unsteered();
        view.waiting = view.mine = null;
        tell("");
        view.mark = "";
        paused = !ended && !jumping;
        jumping = false;
        renderSetup();
        if (visible() && atBox()) parts.input.focus({ preventScroll: true });
        // The banner is of the state as last read, and the reply found the model again.
        if (ended && view.state?.modelUnreachable) refreshState();
        hooks.changed();
        poll();
        bar.refresh();
        sendQueued();
        // The reply came and nothing goes next: the message they would likely send now came with it (feed/suggest.py).
        if (ended && !view.sending) suggestion.ask((signal) => ctx.api("chat/suggest", { chat: id }, { signal }));
      }
    }
    // Once a reply has ended: words under its question that were not a yes, answered as the message they are, or a message
    // the service has already; else, unless the reply was stopped or failed, the first queued message. One left from
    // before the app closed (chatdraft.js, `held`) goes on their press alone.
    function sendQueued() {
      if (view.sending) return;
      const next = view.queue.find((entry) => entry.node || entry.mark) || (!paused && view.queue.find((entry) => !entry.held));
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

    return { failed, takenBack, onWay, typing, submit, paintQueue, ask, sendQueued, stopReply, follow, waits, stopOf, taken };
  }

  return { create };
})();
