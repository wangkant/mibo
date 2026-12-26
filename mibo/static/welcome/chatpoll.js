"use strict";
// A chat's looks at what the service keeps of it, while the chat is on screen: what the character sent on its own,
// and while a reply is on its way, the step under way and a question it waits on. The chat (chat.js) makes one of
// these per chat view.
window.paChatPoll = (() => {
  const { fault } = window.paKit;
  // What the character sends on its own is looked for this often while the chat is on screen; in
  // the app's own window it is looked for when the window says a chat changed ("pa-chats"), and
  // only now and then besides.
  const POLL_MS = 3000;
  const TOLD_POLL_MS = 60000;
  // Steps that may wait on the person, the reply's own limit drawn out meanwhile: a page or a program worked in
  // (desk/panel.py), a place shown until they did the step (engine/showtool.py), a command (shell/panel.py), turning a
  // switched-off ability on (engine/turnon.py), one of their MCP servers (connectors/mcp_hub.py) and a setting (engine/appmap.py).
  const ASKING_TOOLS = new Set(["operate", "desk", "look", "shell", "turn_on", "mcp", "settings"]);

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), id (the chat's), parts (the chat's named
  // nodes), ctx (the shell's), hooks (the shell's), thread (chatthread.js); of the chat: history(after), asking(), turnMs(),
  // keepEnd(), showWhole(value), reveal(items), coming(value), renderSetup(), refreshState(), lost(error), tell(line); of the
  // questions: during(items, own), syncAsk(), stand; of sending: stopReply(why), follow(row), waits(turn), stopOf(turn, name).
  function create(env) {
    const { view, id, parts, ctx, hooks, thread, history, asking, turnMs, keepEnd, showWhole, reveal,
      coming, renderSetup, refreshState, lost, tell, during, syncAsk, stand, stopReply, follow, waits, stopOf } = env;

    // ---- Looking for what the character sent on its own, and while a reply is on its way, what it is doing
    // While it works: the step under way, and a question it waits on, which joins the chat. Working in the browser
    // takes its time, and a question waits on the person for as long as safety/cardwait.py lets it.
    // From the question that waits on, else from what came after the last look: a question over by itself, or answered in
    // another window, is over here too.
    const since = () => (view.question ? view.question.seq - 1 : view.seen);
    // When the reply on its way was first looked for, its turn having come.
    let began = 0;
    async function pollStep() {
      const value = await history(since(), view.mark).catch(() => null);
      if (!view.sending) return;
      // Not reached, the waiting row keeps its dots; a message in line asks for its answer, which says whether it is still there.
      if (!value) return waits(null);
      // Before anything is drawn: they are waited for whatever becomes of that.
      if (view.question || ASKING_TOOLS.has(value.doing?.tool)) {
        clearTimeout(view.turnLimit);
        view.turnLimit = setTimeout(() => stopReply("timeout"), turnMs());
      }
      during(value.messages, !value.waiting);
      syncAsk();
      waits(value.waiting);
      began = value.waiting ? 0 : began || Date.now();
      if (value.waiting) {
        hooks.doing(id, "");
        // Its time starts with its turn.
        clearTimeout(view.turnLimit);
        view.turnLimit = setTimeout(() => stopReply("timeout"), turnMs());
        return;
      }
      follow(() => view.waiting);
      const step = value.doing;
      // A form one of their MCP servers asks them to fill in stands at the box, as a question does (toolcard.js).
      if (step?.tool === "mcp" || stand.form?.up) {
        const held = await ctx.api("mcp/card").catch(() => null);
        if (held && view.sending) window.paToolCard.show(stand, held.card?.typed === false ? held.card : null);
      }
      const asks = Boolean(view.question || stand.form?.up);
      // Its words stand in the row as they are written: no longer thinking.
      const written = step?.tool === "write" && view.waiting?.querySelector(":scope > .say");
      const line = window.paActivity.live(view.waiting, asks || written ? null : step);
      if (stand.form?.up) view.waiting?.querySelector(".doing").append(thread.waits(paI18n.t("toolcard.waiting")));
      tell(line);
      // The turn's steps done, a line each, and the command running (codeview.js); on the question's line while one waits.
      window.paCode.live(view.waiting || (view.question && thread.askLine(view.question)), step,
        { api: ctx.api, grew: keepEnd, again: poll, began });
      // The chat's line in the sidebar says it too (app.js); while something waits on the person, that it does.
      if (view.sending) hooks.doing(id, asks ? paI18n.words("activity").status.asked : line || paI18n.words("app").now.answering);
    }
    // The run of a scheduled task they watch (workspace.history `trying`): its steps on a row at the chat's end as a
    // reply's are, with the press that stops it; none while a question of it waits.
    let watching = null;
    function unwatch() {
      if (watching?.isConnected) thread.unline(watching);
      watching = null;
    }
    function watch({ trying, doing }) {
      if (!trying || view.question) return unwatch();
      if (!watching?.isConnected) {
        watching = thread.typingRow();
        watching.querySelector(".doing").after(stopOf(trying, trying.name));
      }
      tell(window.paActivity.live(watching, doing));
      window.paCode.live(watching, doing, { api: ctx.api, grew: keepEnd, again: poll });
    }
    // Otherwise: what the character sent on its own.
    async function pollMessages() {
      view.polling = true;
      began = 0;
      try {
        // Not reached, the next look tries again; a lasting problem shows when a message is sent.
        const value = await history(since()).catch((error) => void lost(error));
        if (!value) return;
        // A reply that started meanwhile brings these messages itself.
        if (!view.sending) {
          const was = parts.empty.hidden;
          const came = coming(value);
          if (value.chat !== view.tag) showWhole(await history());
          else {
            // What the run said comes before the row of what it does.
            if (value.messages.some((item) => item.seq > view.seen)) unwatch();
            reveal(value.messages);
            thread.mark(value.summary);
          }
          watch(value);
          if (was !== parts.empty.hidden || !parts.empty.hidden) renderSetup();
          came();
          // The model is asked once the page is up: out of reach, or in reach again, is said over the box.
          if (Boolean(value.unreachable) !== Boolean(view.state.modelUnreachable)) refreshState();
        }
      } finally {
        view.polling = false;
      }
    }
    async function poll() {
      clearTimeout(view.pollTimer);
      if (!asking() || !view.state?.configured) return;
      if (view.sending) {
        unwatch();
        try {
          await pollStep();
        } catch (error) {
          fault(error);
        }
      } else if (!view.sending && !view.polling) {
        try {
          await pollMessages();
        } catch (error) {
          fault(error);
        }
      }
      clearTimeout(view.pollTimer);
      if (asking()) view.pollTimer = setTimeout(poll, ctx.told && !view.sending && !watching ? TOLD_POLL_MS : POLL_MS);
    }

    return { poll };
  }

  return { create, POLL_MS };
})();
