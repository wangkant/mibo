"use strict";
// A chat's looks at what the service keeps of it, while the chat is on screen: what the character sent on its own,
// and while a reply is on its way, the step under way and a question it waits on. The chat (chat.js) makes one of
// these per chat view.
window.paChatPoll = (() => {
  // What the character sends on its own is looked for this often while the chat is on screen; in
  // the app's own window it is looked for when the window says a chat changed ("pa-chats"), and
  // only now and then besides.
  const POLL_MS = 3000;
  const TOLD_POLL_MS = 60000;
  // Steps that may wait on the person's answer, the reply's own limit drawn out meanwhile: the browser (web/gate.py),
  // a command (shell/panel.py), turning a switched-off ability on (engine/turnon.py), a task in another program
  // (desk/panel.py), one of their MCP servers (connectors/mcp_hub.py) and a setting (engine/appmap.py).
  const ASKING_TOOLS = new Set(["operate", "shell", "turn_on", "desk", "mcp", "settings"]);

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), parts (the chat's named nodes), ctx
  // (the shell's), hooks (the shell's), thread (chatthread.js), links (what the link cards and the steps take from the
  // chat); of the chat: history(after), asking(), turnMs(), displayName(), keepEnd(), showHistory(value),
  // reveal(items), renderSetup(), lost(error); of the questions: during(items, own); of sending: stopReply(why),
  // follow(row), waits(turn).
  function create(env) {
    const { view, parts, ctx, hooks, thread, links, history, asking, turnMs, displayName, keepEnd, showHistory, reveal,
      renderSetup, lost, during, stopReply, follow, waits } = env;

    // ---- Looking for what the character sent on its own, and while a reply is on its way, what it is doing
    // While it works: the step under way, and a question it waits on, which joins the chat. Working in the browser
    // takes its time, and a question waits on the person for as long as safety/cardwait.py lets it.
    async function pollStep() {
      const value = await history(view.seen, view.mark);
      if (!view.sending) return;
      during(value.messages, !value.waiting);
      waits(value.waiting);
      if (value.waiting) {
        // Its time starts with its turn.
        clearTimeout(view.turnLimit);
        view.turnLimit = setTimeout(() => stopReply("timeout"), turnMs());
        return;
      }
      follow(() => view.waiting);
      const step = value.doing;
      const line = window.paActivity.live(view.waiting, step);
      // The turn's commands and file steps under it: those done folded, the one running open (codeview.js).
      window.paCode.live(view.waiting, step, { api: ctx.api, grew: keepEnd, again: poll });
      // Working in the app's browser: the turn's card under the step, which brings that page up (browsechip.js).
      window.paBrowseChip.live(view.waiting, value.browsing, displayName(), links);
      if (view.question || ASKING_TOOLS.has(step?.tool)) {
        clearTimeout(view.turnLimit);
        view.turnLimit = setTimeout(() => stopReply("timeout"), turnMs());
      }
      // A form one of their MCP servers asks them to fill in is filled in under the typing row (toolcard.js).
      if (step?.tool === "mcp") {
        const card = (await ctx.api("mcp/card")).card;
        window.paToolCard.show(view.waiting, card?.typed === false ? card : null, keepEnd);
      }
      // The sidebar's line under the character's name says it too (app.js); while a question waits on the person,
      // that it does.
      if (view.sending) hooks.doing(view.question ? paI18n.words("activity").status.asked : line);
    }
    // Otherwise: what the character sent on its own.
    async function pollMessages() {
      view.polling = true;
      try {
        const value = await history(view.seen);
        // A reply that started meanwhile brings these messages itself.
        if (!view.sending) {
          const was = parts.empty.hidden;
          if (value.chat !== view.tag) showHistory(await history());
          else {
            const fresh = value.messages.filter((item) => item.seq > view.seen);
            // The answer to a message sent before the page opened is among them: its waiting row goes as it comes.
            if (fresh.length && !value.doing && view.kept) view.kept = thread.unline(view.kept);
            reveal(fresh);
            thread.mark(value.summary);
          }
          if (was !== parts.empty.hidden || !parts.empty.hidden) renderSetup();
        }
      } finally {
        view.polling = false;
      }
    }
    async function poll() {
      clearTimeout(view.pollTimer);
      if (!asking() || !view.state?.configured) return;
      if (view.sending) {
        try {
          await pollStep();
        } catch {
          // The waiting row keeps its dots.
        }
      } else if (!view.sending && !view.polling) {
        try {
          await pollMessages();
        } catch (error) {
          // The next look tries again; a lasting problem shows when a message is sent.
          if (lost(error)) return;
        }
      }
      clearTimeout(view.pollTimer);
      if (asking()) view.pollTimer = setTimeout(poll, ctx.told && !view.sending ? TOLD_POLL_MS : POLL_MS);
    }

    return { poll };
  }

  return { create, POLL_MS };
})();
