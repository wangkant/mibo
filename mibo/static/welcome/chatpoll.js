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

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), id (the chat's), parts (the chat's named
  // nodes), ctx (the shell's), hooks (the shell's), thread (chatthread.js), links (what the link cards and the steps take
  // from the chat); of the chat: history(after), asking(), turnMs(), displayName(), keepEnd(), showWhole(value),
  // reveal(items), renderSetup(), lost(error), tell(line); of the questions: during(items, own), syncAsk(), stand; of
  // sending: stopReply(why), follow(row), waits(turn).
  function create(env) {
    const { view, id, parts, ctx, hooks, thread, links, history, asking, turnMs, displayName, keepEnd, showWhole, reveal,
      renderSetup, lost, tell, during, syncAsk, stand, stopReply, follow, waits } = env;

    // ---- Looking for what the character sent on its own, and while a reply is on its way, what it is doing
    // While it works: the step under way, and a question it waits on, which joins the chat. Working in the browser
    // takes its time, and a question waits on the person for as long as safety/cardwait.py lets it.
    // From the question that waits on, else from what came after the last look: a question over by itself, or answered in
    // another window, is over here too.
    const since = () => (view.question ? view.question.seq - 1 : view.seen);
    async function pollStep() {
      const value = await history(since(), view.mark);
      if (!view.sending) return;
      // The page the turn works in, which a question about it can bring up.
      view.browsing = value.browsing;
      during(value.messages, !value.waiting);
      syncAsk();
      waits(value.waiting);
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
        const { card } = await ctx.api("mcp/card");
        if (view.sending) window.paToolCard.show(stand, card?.typed === false ? card : null);
      }
      const asks = Boolean(view.question || stand.form?.up);
      // Its words stand in the row as they are written: no longer thinking.
      const written = step?.tool === "write" && view.waiting?.querySelector(":scope > .say");
      const line = window.paActivity.live(view.waiting, asks || written ? null : step);
      if (stand.form?.up) view.waiting?.querySelector(".doing").append(thread.waits(paI18n.t("toolcard.waiting")));
      tell(line);
      // The turn's steps done, a line each, and the command running (codeview.js); on the question's line while one waits.
      window.paCode.live(view.waiting || (view.question && thread.askLine(view.question)), step,
        { api: ctx.api, grew: keepEnd, again: poll });
      // Working in the app's browser: the turn's card under the step, which brings that page up (browsechip.js).
      window.paBrowseChip.live(view.waiting, value.browsing, displayName());
      if (view.question || ASKING_TOOLS.has(step?.tool)) {
        clearTimeout(view.turnLimit);
        view.turnLimit = setTimeout(() => stopReply("timeout"), turnMs());
      }
      // The chat's line in the sidebar says it too (app.js); while something waits on the person, that it does.
      if (view.sending) hooks.doing(id, asks ? paI18n.words("activity").status.asked : line || paI18n.words("app").now.answering);
    }
    // Otherwise: what the character sent on its own.
    async function pollMessages() {
      view.polling = true;
      try {
        const value = await history(since());
        // A reply that started meanwhile brings these messages itself.
        if (!view.sending) {
          const was = parts.empty.hidden;
          if (value.chat !== view.tag) showWhole(await history());
          else {
            reveal(value.messages);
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
          // The waiting row keeps its dots; a message in line asks for its answer, which says whether it is still there.
          waits(null);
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
