"use strict";
// What is typed in a chat and not sent, and the messages waiting there behind a reply, kept with the chat
// (workspace.keep_draft): closing the app, or an update that closes it, loses none of it, as Slack's drafts and VS Code's
// hot exit do. Put back as the chat is first drawn. Files are not kept; the box names those that were attached. The
// chat (chat.js) makes one of these per chat view.
window.paChatDraft = (() => {
  // How long after a change it is written [own choice].
  const KEEP_MS = 500;
  // The small chat's box holds words of its own (compact.js, engine/pagechat.py DRAFTS).
  const box = location.pathname === "/compact" ? "small" : "window";

  // `env`: view (what the chat's files share of the chat as it stands, chat.js), id (the chat's), ctx (the shell's),
  // parts (the chat's named nodes); of the composer: attached, pasted, plus, restore(message); of the sending:
  // paintQueue().
  function create(env) {
    const { view, id, ctx, parts, attached, pasted, plus, restore, paintQueue } = env;
    let kept = "[]",
      timer = null,
      // Nothing is written before what was kept is back, or it would be written over.
      back = false;

    function now() {
      const row = (text, spans, quote, choices, files, queued, steer = "") =>
        ({ text, pasted: spans, reply_to: quote?.id || "", choices, files, queued, ...(steer ? { steer } : {}) });
      const typed = parts.input.value.trim() || attached.names.length
        ? [{ ...row(parts.input.value, pasted.kept().map(([from, to]) => [from, to]), view.replying, plus.chosen, attached.names, false),
          loose: pasted.loose() }] : [];
      // One the service has already (chatsend.js onWay), or drawn in the thread, is not of the box.
      return [...typed, ...view.queue.filter((entry) => !entry.mark && !entry.node).map((entry) =>
        row(entry.text, entry.pasted || [], entry.quote, entry.choices, entry.files.map((file) => file.file), true,
          entry.steer))];
    }
    async function write() {
      timer = null;
      const said = now();
      const words = JSON.stringify(said);
      if (words === kept) return;
      kept = words;
      try {
        await ctx.api("chat/draft", { chat: id, box, said }, { keepalive: !said.length });
      } catch {
        // Written again with the next change.
        kept = "";
      }
    }
    function changed() {
      if (!back) return;
      // What was sent leaves the draft at once, so that a page loaded again right after does not bring it back.
      const empty = !now().length;
      if (empty) clearTimeout(timer);
      if (empty || !timer) timer = setTimeout(write, empty ? 0 : KEEP_MS);
    }
    async function bring() {
      const { said } = await ctx.api(`chat/draft?chat=${encodeURIComponent(id)}&box=${box}`).catch(() => ({ said: [] }));
      back = true;
      if (said.length) kept = "";
      // Of one that was attachments alone nothing is left to put back.
      for (const { files, queued, loose = [], steer, ...message } of said.filter(({ text }) => text.trim())) {
        const entry = { ...message, files: [] },
          spans = message.pasted || [];
        // What waited behind a reply waits for the person now, and so does what was typed where something is typed
        // already; words given to the reply still on its way keep their steer, so the row leaves once that reply reads
        // them and Remove or Send now takes them back from it (chatsend.js steerInto).
        if (queued || !restore({ ...entry, pasted: spans.map(([from, to], n) => [from, to, !loose.includes(n)]) }))
          view.queue.push({ ...entry, pasted: spans.filter((_, n) => !loose.includes(n)), held: true,
            ...(steer && view.sending ? { steer } : {}) });
      }
      paintQueue();
      const lost = said.flatMap((message) => message.files);
      if (lost.length) attached.refuse(paI18n.t("chat.filesNotKept", { files: paI18n.list(lost) }));
    }
    return { changed, bring, drop: () => clearTimeout(timer) };
  }

  return { create };
})();
