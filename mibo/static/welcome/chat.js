"use strict";
// The chats with the character. The main chat is also where it brings what it found: its
// sentence about the thing, the thing's card under it. A plain chat is only talk. The shell
// makes one view per chat. The column reads quietly: the character's words without bubbles,
// its face, name and time once at the start of each run; the person's words in soft bubbles.
// This file is the view: the page, the messages it has drawn and counted as seen, and its pieces set to work
// together. The composer is chatcompose.js, sending chatsend.js, the answers to the questions a reply waits on
// chatask.js, the looks at what came chatpoll.js; the thread (the questions among it) is drawn by chatthread.js, a
// find by findcard.js, what rides on a message by attach.js, the way to a model while none is connected by start.js.
window.paChat = (() => {
  const { I, el, button, svg, mark, instructionsOf, iconButton, anchor, fill, motion, composing, files: { LIMITS, charsOf } } = window.paKit;
  const MAIN = "main";
  // Past the service's own wait for a reply (state.turnS, workspace.turn_s) and this margin, a reply is not
  // coming: the wait ends [own choice].
  const TURN_MARGIN_S = 30;
  // Closer to the end than this, the chat counts as read to the end and stays there as it grows.
  const END_PX = 80;
  // How much of what is in sight Page Up and Page Down move it by [own choice: the rest leads on].
  const TURN = 0.85;
  // A chat opens on this many of its messages, the newest; the older ones are read as many at a time, once the reader is
  // two screens from the first drawn [own choices].
  const PAGE = 60;
  const NEAR = "200% 0px 0px";
  // Older messages that could not be read are asked for again this much later [own choice].
  const AGAIN_MS = 3000;
  // A screen reader is told the next step of a reply under way no sooner than this, and nothing of a history as it is
  // drawn, whose changes a browser tells a little after they are made [own choices].
  const TELL_MS = 5000;
  const QUIET_MS = 500;
  // The main chat's examples in the order of their words (chat.ideas): an icon, and whether one needs a model that calls
  // tools (`tools`) and a permission mode that lets it use this computer (`computer`). A model without tools does the web
  // one too: the app searches for it.
  const IDEAS = [
    { icon: '<path d="M10.7 20H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H20a2 2 0 0 1 2 2v4.1"/><path d="m21 21-1.9-1.9"/><circle cx="17" cy="17" r="3"/>', tools: true, computer: true },
    { icon: '<path d="M15 18h-5M18 14h-8"/><path d="M4 22h16a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v16a2 2 0 0 1-4 0v-9a2 2 0 0 1 2-2h2"/><rect x="10" y="6" width="8" height="4" rx="1"/>' },
    { icon: I.alarm, tools: true },
    { icon: '<path d="M12 7v14"/><path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/>' },
    { icon: '<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>' },
  ];
  const PLAIN_ICONS = [I.talk, I.calendar, I.help];
  // The first of them that can be done stand there.
  const IDEAS_SHOWN = 3;
  // Over the first message of a conversation opened at its start: its day's line [own choice].
  const DAY_LINE = 72;
  // Over the first of what is new, as it is brought to the top [own choice].
  const NEW_GAP = 16;
  // [own choice] How long a drop in the app's window waits for the paths of what was dropped (window/app.py _dropped).
  const PATHS_MS = 500;

  function create(id, ctx, hooks) {
    const main = id === MAIN;
    const words = () => paI18n.words("chat");
    // What the chat's files share of the chat as it now stands. Each reads it here as it uses it and keeps no copy:
    // a copy would not see the next change.
    const view = {
      // As the shell last read it, so a new chat can be typed in at once; read again on show.
      state: ctx.state,
      seen: 0,
      // The number of the first message drawn, and whether older ones are left to read (older).
      first: 0,
      more: false,
      tag: "",
      sending: false,
      // The page's own mark of the message being sent, by which the service finds it while it waits for its turn
      // (workspace.InLine).
      mark: "",
      // The typing row of the reply being waited for, none while a question waits on the person; their message
      // the reply answers, as drawn.
      waiting: null,
      mine: null,
      // That message as it was sent ({text, quote, attachments, choices}).
      said: null,
      // The wait's own limit, drawn out while a step may wait on the person.
      turnLimit: null,
      // The question in the chat waiting on the person (safety/cardwait.py): its ask, with its sentence as `text` and its
      // number in the chat as `seq`. Their next message answers it (answer).
      question: null,
      // Messages waiting for the reply on its way to end, in order: {text, quote, files, choices} typed meanwhile, each
      // a row in the box; or their words under a question that were not a yes, drawn already as `node` (with the
      // chat's `seq`), which go first and have no row; or ones the service has already, by their `mark` (chatsend.js
      // onWay).
      queue: [],
      polling: false,
      pollTimer: null,
      title: "",
      replying: null,
      // Their latest message being edited ({seq, files, draft}: chatcompose.js edit).
      editing: null,
      // A temporary chat: it reads no memory and leaves none (app/welcome.py PageChat.private).
      privateChat: false,
    };
    // How long a reply is waited for, from what the service says it waits (/api/state).
    const turnMs = () => (view.state.turnS + TURN_MARGIN_S) * 1000;
    let loaded = false,
      atEnd = true,
      // Out of sight since the last look: what came meanwhile is marked as new (`coming`).
      away = true,
      // Where what came last begins, until they send; and the same held in sight as its cards and pictures are drawn, until
      // they scroll or send.
      last = null,
      from = null,
      dragDepth = 0,
      // What was dropped on the app's window while its paths are on their way ({files, timer}).
      dropped = null;
    // What a request can do here, as the model's check (modelbar.js) and the permission mode (plus.js) have it; until
    // they are known nothing is held against it.
    let can = { tools: "", computer: true };
    // While no model is connected: what connects one, and the characters and the language on the start screen (start.js).
    let start = null;
    // Pictures behind the page's token, fetched once per view.
    const blobs = new Map();
    const parts = {};

    // The agent whose own chat this is (sideagents.js), else none: its name stands for the character's here.
    const agent = () => (main ? null : hooks.agent(id));
    // A chat where an agent begins with their first message (engine/agentchats.py NEW).
    const begins = () => !main && hooks.begins(id);
    const displayName = () => agent()?.name || view.state?.name || ctx.name || words().someone;
    const say = (key, name = displayName()) => String(words()[key] ?? words().generic).replaceAll("{name}", name);
    // settings.json does not read (settingsfile.broken).
    const brokenLine = ({ line, kept }) => paI18n.t(kept ? "setup_device.keptBroken" : "setup_device.keptLost", { line });
    const settingsButton = (className = "pa-btn pa-btn-sm", page = "model") =>
      button(className, say("settings"), () => ctx.go(`setup/${page}`));
    const visible = () => root.isConnected && !root.closest("[hidden]") && !document.hidden;
    // A reply under way keeps asking out of sight too: a question it waits on stays (safety/cardwait.py) and is there
    // when they come back, and the wait for the reply goes on.
    const asking = () => root.isConnected && (view.sending || visible());
    // Whether a box here may take the keys: the person is in no other part of the app (a rename in the sidebar, a
    // form).
    const free = () => {
      const held = document.activeElement;
      return !held || held === document.body || root.contains(held);
    };
    // Whether the box may take the keys back as a reply ends or asks: nothing else has them, not a menu of the box, a
    // card of the thread or a line being read in it.
    const atBox = () => {
      const held = document.activeElement;
      return !held || held === document.body || (parts.form.contains(held) && !held.closest('[role="menu"]')
        && !parts.form.querySelector('[aria-expanded="true"]'));
    };
    // What came after number `after`; without it the chat's end, back to number `reach` at least.
    const history = (after, mark = "", reach) =>
      ctx.api(`chat/history?chat=${encodeURIComponent(id)}${after === undefined ? `&most=${PAGE}` : `&after=${after}`}${
        mark && `&mark=${mark}`}${reach ? `&reach=${reach}` : ""}`);
    const blob = (path) => {
      if (!blobs.has(path)) {
        // A picture that failed is not kept as failed: the next ask goes to the server again.
        blobs.set(path, ctx.picture(path).catch((error) => {
          blobs.delete(path);
          throw error;
        }));
      }
      return blobs.get(path);
    };
    // What the link cards and the steps above a reply take from the chat (linkcard.js, activity.js), and the chat
    // they are in, which the app reads their pages for (panels/links.py).
    const links = { chat: id, api: ctx.api, picture: blob, findCard: (card) => finds.card(card), grew: () => keepEnd(),
      goOn: (text) => ask(text), go: ctx.go };

    // ---- The page: the thread or the empty start, and the composer or, with no model, the way to one
    const root = el("div", `chat ${main ? "chat-main" : "chat-plain"}`);
    parts.scroll = el("div", "chat-scroll");
    const column = el("div", "chat-col chat-thread");
    parts.messages = el("div", "chat-messages");
    parts.messages.setAttribute("role", "log");
    // Whose chat it is, for a screen reader: the sidebar and the window's bar say it to the eye.
    parts.heading = el("h1", "chat-sr");
    parts.heading.id = `chat-heading-${id}`;
    parts.messages.setAttribute("aria-labelledby", parts.heading.id);
    parts.older = el("div");
    column.append(parts.heading, parts.older, parts.messages);
    parts.scroll.append(column);
    // The step of a reply under way, for a screen reader: the thread's own row changes by the second and is silent.
    parts.status = el("span", "chat-sr");
    parts.status.setAttribute("role", "status");
    let toldAt = 0;
    function tell(line) {
      if (line === parts.status.textContent || (line && Date.now() - toldAt < TELL_MS)) return;
      if (line) toldAt = Date.now();
      parts.status.textContent = line;
    }
    // Only the person scrolling up leaves the end, as use-stick-to-bottom has it (isScrollingUp). A scroll the
    // browser makes itself when the thread is laid out anew (scroll anchoring, as the panel opens beside it and
    // its text wraps taller) comes before the ResizeObserver below and moves down, away from the end, not up.
    let lastTop = 0;
    parts.scroll.addEventListener("scroll", () => {
      const box = parts.scroll;
      const left = box.scrollHeight - box.scrollTop - box.clientHeight;
      // Not a move the chat made itself (toStart, toBottom), nor one that is only about to begin (flashOn).
      if (box.scrollTop !== lastTop) {
        from = null;
        // The least move up leaves it, or a reply that grows as it is written would pull them back.
        if (box.scrollTop < lastTop && left > 1) atEnd = false;
        else if (left < END_PX) atEnd = true;
      }
      lastTop = box.scrollTop;
      paintLatest();
    });

    // No messages yet: the character, a greeting under it, the composer, a few ideas.
    parts.empty = el("div", "chat-empty");
    const emptyCol = el("div", "chat-col");
    const hello = el("div", "chat-hello");
    parts.greet = el("h1");
    parts.emptyText = el("p");
    const figure = ctx.body("chat-figure");
    hello.append(figure, parts.greet, parts.emptyText);
    parts.ideas = el("div", "chat-ideas");
    parts.ideas.setAttribute("role", "group");
    parts.emptySlot = el("div", "chat-empty-slot");
    // A temporary chat's mark heads the chat; its empty start has the way back to the main chat.
    parts.privateToggle = button("chat-private-toggle", "", () => setPrivate(false));
    parts.mark = el("div", "chat-private");
    parts.mark.hidden = true;
    column.prepend(parts.mark);
    emptyCol.append(hello, parts.emptySlot, parts.ideas, parts.privateToggle);
    parts.empty.append(emptyCol);
    parts.empty.hidden = true;

    // The composer (chatcompose.js), its nodes named in `parts` with the page's. The thread and the looks are made
    // after it: what it takes of them is called through here.
    const { suggestion, attached, pasted, plus, bar, refer, paintPlaceholder, typed, stops, syncSend, grow, setReply, paintQuote,
      restore, quote, edit, cancelEdit, takeEdit } =
      window.paChatCompose.create({ view, parts, ctx, main, id, say, displayName,
        begins, quoteNode: (card) => thread.quoteNode(card),
        keepEnd: () => keepEnd(), poll: () => poll(), setPrivate, learned, limited: () => paintBanner(),
        changed: () => draft.changed() });
    // Which model was just connected, over the box that takes the place of what connected it.
    parts.connected = el("p", "chat-connected");
    parts.connected.setAttribute("role", "status");
    parts.form.before(parts.connected);
    parts.dock = el("div", "chat-dock");
    // Away from the chat's end, over the box: the way there.
    parts.latest = iconButton("chat-latest", I.down, "", () => {
      toBottom();
      parts.input.focus({ preventScroll: true });
    });
    parts.latest.hidden = true;
    const dockCol = el("div", "chat-col");
    // No model, under messages already there: said, with the way to one in the box's place.
    parts.off = el("div", "chat-off");
    parts.offText = el("p", "chat-off-text");
    parts.off.append(parts.offText);
    parts.off.hidden = true;
    parts.dock.append(parts.latest, dockCol);
    // The commands running in the background, over the box while any does (jobs.js).
    dockCol.append(parts.off, window.paJobs.line(ctx.api), parts.compose);
    // Files dragged over the chat: a frame saying they can be let go here.
    parts.dropZone = el("div", "chat-drop");
    root.append(parts.scroll, parts.status, parts.empty, parts.dock, parts.dropZone);

    // A find as this chat draws one (findcard.js); its reply rides on this chat's composer.
    const finds = window.paFindCard.create({ api: ctx.api, picture: blob, say, reply: (card) => setReply(card),
      grew: () => keepEnd(), root });
    const thread = window.paThread.create({ messages: parts.messages, id, say, words, displayName, problem: (code) => bar.problem(code),
      act: (code) => bar.act(code),
      face: (cls) => (agent() ? mark(agent(), el("span", `agent-mark ${cls}`)) : ctx.face(cls)),
      picture: blob, attachedText: ctx.attachedText, links, findCard: finds.card,
      choices: (list) => plus.sent(list), ask: (text) => ask(text), confirm: ctx.confirm, more: () => view.more, grew: () => keepEnd(),
      edit: (item) => {
        if (!view.sending && view.state?.configured) edit(item);
      } });

    // Words selected in a reply, quoted into the box or copied (chatquote.js).
    window.paChatQuote.attach({ scroll: parts.scroll, messages: parts.messages, quote, say });

    const carriesFiles = (event) => Boolean(view.state?.configured) && [...(event.dataTransfer?.types || [])].includes("Files");
    root.addEventListener("dragenter", (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      dragDepth += 1;
      root.classList.add("dropping");
    });
    root.addEventListener("dragover", (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
    });
    root.addEventListener("dragleave", (event) => {
      if (!carriesFiles(event)) return;
      dragDepth = Math.max(0, dragDepth - 1);
      if (!dragDepth) root.classList.remove("dropping");
    });
    root.addEventListener("drop", (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      dragDepth = 0;
      root.classList.remove("dropping");
      const files = [...event.dataTransfer.files];
      // In the app's window the paths come after ("pa-dropped"): what cannot be attached is pointed at by its path.
      if (!window.pywebview) return attached.add(files);
      if (dropped) landed([]);
      dropped = { files, timer: setTimeout(() => landed([]), PATHS_MS) };
    });
    // The files dropped, with the paths told for them: one that could not go as it is (a folder, one too large or of a kind
    // not read) goes as its path; the rest as they are.
    function landed(pairs) {
      const { files, timer } = dropped;
      dropped = null;
      clearTimeout(timer);
      const paths = new Map(pairs);
      const fit = [];
      for (const file of files) {
        const path = paths.get(file.name);
        if (path && !attached.fits(file)) attached.refer({ kind: "path", path, ...(file.type || /\.[^.]+$/.test(file.name) ? {} : { dir: true }) });
        else fit.push(file);
      }
      if (fit.length) attached.add(fit);
    }
    // A picture pasted from the clipboard; text that comes with it is pasted as text instead, and text that takes the
    // message past what one can hold is attached as a file, as the "+" menu's clipboard entry does (plus.js).
    parts.input.addEventListener("paste", (event) => {
      let files = [...event.clipboardData.files];
      if (event.clipboardData.types.includes("text/plain")) {
        const { value, selectionStart, selectionEnd } = parts.input;
        const text = event.clipboardData.getData("text/plain").replace(/\r\n?/g, "\n");
        if (charsOf(value.slice(0, selectionStart) + text + value.slice(selectionEnd)) <= LIMITS.text) return;
        files = [new File([text], paI18n.t("plus.clipName"), { type: "text/plain" })];
      }
      if (!files.length) return;
      event.preventDefault();
      attached.add(files);
    });

    parts.input.addEventListener("input", grow);
    parts.input.addEventListener("keydown", (event) => {
      // A key an input method took picks or drops the word: it neither sends nor stops a reply.
      if (composing(event) || refer.key(event)) return;
      const bare = !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey;
      if (event.key === "ArrowUp" && bare && !parts.input.value && !attached.count && !view.sending && !view.question) {
        // Up in an empty box edits their latest message, as Up in Slack's does, where it has Edit (chatthread.js).
        const latest = [...parts.messages.querySelectorAll(":scope > .me > .msg-edit")].at(-1);
        if (latest?.checkVisibility()) {
          event.preventDefault();
          latest.click();
        }
      } else if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        submit();
      } else if (["PageUp", "PageDown"].includes(event.key) && !event.shiftKey && parts.input.scrollHeight <= parts.input.clientHeight + 1) {
        // A box with no pages of its own: the keys turn the conversation's, as chat apps have it, and before it the chat
        // whole where a question is taller than the window (chat.css).
        event.preventDefault();
        const way = event.key === "PageUp" ? -1 : 1;
        const more = (page) => (way < 0 ? page.scrollTop : page.scrollHeight - page.clientHeight - page.scrollTop) >= 1;
        const page = [root, parts.scroll, parts.empty].find((one) => getComputedStyle(one).overflowY === "auto" && more(one));
        page?.scrollBy({ top: way * page.clientHeight * TURN, behavior: motion() });
      } else if (event.key === "Escape" && view.sending) {
        event.stopPropagation();
        stopReply("stopped");
      } else if (event.key === "Escape" && view.editing) {
        event.stopPropagation();
        cancelEdit();
      } else if (event.key === "Escape" && view.replying) {
        event.stopPropagation();
        setReply(null);
      }
    });
    // Enter sends from the box itself: a submit here is the button, which stops a reply on its way when the box is
    // empty, and otherwise sends, queues or answers as Enter does.
    parts.form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (stops()) stopReply("stopped");
      else submit();
    });
    // The page's own listeners, taken off again when the chat is deleted.
    const listeners = {
      // The paths of what was dropped, as [name, path] pairs the app's window tells, for the chat the drop landed on.
      "pa-dropped": (event) => dropped && landed(event.detail),
      visibilitychange: () => {
        // One back while a reply is on its way sees it come.
        away = document.hidden || (away && !view.sending);
        if (!asking()) clearTimeout(view.pollTimer);
        else if (visible()) poll();
        lookAgain();
      },
      // A look under way may have asked before this change: one more once it is done.
      "pa-chats": function told() {
        if (!visible()) return;
        if (view.polling || view.sending) setTimeout(told, 500);
        else poll();
      },
      // A card's own menu closes on any click elsewhere.
      click: (event) => {
        if (!event.target.closest(".find-more-wrap")) finds.closeMenus();
      },
      keydown: (event) => {
        if (event.key === "Escape" && !composing(event) && root.querySelector(".find-more-wrap.open")) {
          event.stopPropagation();
          finds.closeMenus();
        }
      },
    };
    for (const [type, run] of Object.entries(listeners)) document.addEventListener(type, run);
    addEventListener("focus", lookAgain);

    function greeting() {
      const hour = new Date().getHours();
      const part = hour < 5 ? "night" : hour < 11 ? "morning" : hour < 13 ? "noon" : hour < 18 ? "afternoon" : hour < 23 ? "evening" : "night";
      return words().greet[part];
    }

    // A heading too long for one line breaks after its first clause before it breaks inside one.
    const clauses = (text) => text.split(/(?<=[.,，、。])( ?)(?=.)/).map((part, i) => (i % 2 ? part : el("span", "chat-clause", part)));

    // No model is connected, as the state read last says.
    const off = () => Boolean(view.state) && !view.state.configured;
    // The words under the heading: an agent's task, what a temporary chat is, or that this model does less.
    function paintAbout(own) {
      const about = parts.emptyText;
      const less = main && !off() && can.computer && can.tools === "no";
      about.textContent = own ? instructionsOf(own) : view.privateChat ? say("privateNote") : less ? paI18n.t("modelbar.missing.tools") : "";
      if (less)
        about.append(paI18n.t("setup_device.join"),
          button("pa-btn pa-btn-link", paI18n.t("setup_model.changeModel"), () => ctx.go("setup/model")));
      about.hidden = !about.textContent;
    }
    // Things to ask for. A press fills the box, and the person sends it. The main chat's use what it can do on the
    // computer, a plain chat's are only talk, an agent's chat has none: it has a job of its own.
    // The examples the model connected and the permission mode can do: {icon, ask}.
    const ideas = () => (main ? IDEAS : PLAIN_ICONS.map((icon) => ({ icon }))).flatMap(({ icon, tools, computer }, n) =>
      (tools && can.tools === "no") || (computer && !can.computer) ? [] : [{ icon, ask: words()[main ? "ideas" : "ideasPlain"][n] }]);
    // As typed, so the box's undo brings back what was in it.
    function fillBox(text) {
      parts.input.focus();
      parts.input.select();
      document.execCommand("insertText", false, text);
    }
    function paintIdeas(own) {
      const shown = own || begins() || off() ? [] : ideas().slice(0, IDEAS_SHOWN);
      parts.ideas.replaceChildren(...shown.map(({ icon, ask: idea }) => {
        const row = button("chat-idea", "", () => fillBox(idea));
        row.append(svg(icon), el("span", "", idea));
        return row;
      }));
      parts.ideas.setAttribute("aria-label", paI18n.t("plus.examples"));
    }
    // The model's check or the permission mode told something new of what it can do.
    function learned(told) {
      if (Object.keys(told).every((key) => can[key] === told[key])) return;
      can = { ...can, ...told };
      paintHello();
    }
    function paintHello() {
      const own = agent();
      root.classList.toggle("chat-agent", Boolean(own) || begins());
      hello.querySelector(".agent-mark")?.remove();
      figure.hidden = Boolean(own);
      if (own) hello.prepend(mark(own));
      parts.greet.replaceChildren(...(own ? [own.name] : clauses(begins() ? paI18n.t("agents.ask")
        : off() && main ? paI18n.t("start_screen.title") : view.privateChat ? say("privateMark") : greeting())));
      paintAbout(own);
      paintIdeas(own);
    }

    const nameHeading = () => (parts.heading.textContent = main ? displayName() : agent()?.name || view.title || (begins() ? paI18n.t("agents.new") : say("privateMark")));
    function renderText() {
      root.lang = paI18n.locale;
      nameHeading();
      wantStart();
      if (start && start.lang !== paI18n.lang) start.load();
      paintHello();
      parts.offText.textContent = view.state?.broken ? brokenLine(view.state.broken) : paI18n.t("start_screen.dockText");
      paintPlaceholder(!parts.empty.hidden);
      parts.queue.setAttribute("aria-label", say("queuedList"));
      syncSend();
      paintQueue();
      plus.render();
      bar.render();
      parts.dropZone.textContent = say("dropHere");
      parts.latest.title = say("latest");
      parts.latest.setAttribute("aria-label", say("latest"));
      attached.paint();
      for (const name of parts.messages.querySelectorAll(".ai-name")) name.textContent = displayName();
      // One begun a moment ago takes the place of the character's face over its first reply.
      if (agent()) for (const face of parts.messages.querySelectorAll(".ai-face")) face.replaceWith(mark(agent(), el("span", "agent-mark ai-face")));
      paintQuote();
      parts.mark.replaceChildren(el("span", "", say("privateMark")), el("span", "", say("privateNote")));
      parts.privateToggle.replaceChildren(svg(I.ghost), el("span", "", say("privateLeave")));
    }

    // What connects a model, made when the state first says there is none and gone once there is one.
    function wantStart() {
      if (!off()) {
        start?.drop();
        start = null;
        return;
      }
      if (start) return;
      start = window.paStart.create({ ctx, whole: main,
        connected: async () => {
          await ctx.changed();
          await refreshState();
        },
        redraw() {
          renderText();
          renderSetup();
        } });
      if (start.whole) {
        parts.greet.after(...start.notes);
        parts.empty.prepend(start.language);
      }
      start.load();
    }

    // To another place with the keys, the caret and a word half written in it, for a node appended elsewhere loses them.
    function carry(node, place) {
      if (node.parentNode === place) return;
      const held = node.contains(document.activeElement) && document.activeElement;
      if (held && place.moveBefore) place.moveBefore(node, null);
      else place.append(node);
      if (held && document.activeElement !== held) held.focus({ preventScroll: true });
    }
    // Which the page shows: the thread, or the empty start. The composer is in one or the other; with no model what
    // connects one stands in its place and it waits in the dock out of sight, its text kept.
    function renderSetup() {
      const configured = Boolean(view.state?.configured);
      wantStart();
      const empty = loaded && !parts.messages.querySelector(".me, .ai, .aside, .chat-error") && (configured || Boolean(start?.ready));
      parts.empty.hidden = !empty;
      parts.empty.classList.toggle("chat-start", Boolean(start));
      parts.scroll.hidden = empty;
      carry(parts.compose, empty && configured ? parts.emptySlot : dockCol);
      parts.compose.hidden = Boolean(start);
      parts.off.hidden = !start;
      if (start) carry(start.node, empty ? parts.emptySlot : parts.off);
      parts.dock.hidden = empty || !(configured || start?.ready);
      parts.compose.classList.toggle("in-empty", empty);
      // The mark heads the thread; the empty start says it itself, with the way back.
      parts.mark.hidden = !view.privateChat;
      parts.privateToggle.hidden = !view.privateChat;
      paintPlaceholder(empty);
      paintBanner();
      syncSend();
    }
    // One line over the box: settings.json does not read; else the model out of reach; else the month's limit near or
    // reached (modelbar.js); else, after an update, what became of it (updates.outcome), which waits for days to be closed.
    function paintBanner() {
      // A message that just went unanswered says so itself, with its reason.
      const said = parts.messages.lastElementChild?.matches(".notice.failed");
      const broken = view.state?.broken;
      const unreachable = !broken && Boolean(view.state?.configured && view.state.modelUnreachable && !said);
      const limit = !broken && !unreachable && bar.limitLine();
      const updated = !broken && !unreachable && !limit && view.state?.updated;
      parts.banner.hidden = !(broken || unreachable || updated || limit);
      parts.banner.replaceChildren(...(broken || unreachable
        ? [el("span", "chat-banner-text", broken ? brokenLine(broken) : say("unreachable")),
          settingsButton("pa-btn pa-btn-link chat-banner-link", broken ? "device" : "model")]
        : updated ? updateLine(updated)
          : limit ? [el("span", "chat-banner-text", limit.text),
            button("pa-btn pa-btn-link chat-banner-link", limit.label, limit.open),
            iconButton("chat-banner-close", I.x, words().dismiss, limit.close)]
            : []));
    }
    // One line: the version it is now and the way to what is new in it, or that the update did not finish and where the
    // installer is; closed once read.
    function updateLine(updated) {
      const about = paI18n.words("setup_about");
      const why = !updated.ok && updated.why && about.failedWhy[updated.why];
      const text = fill(updated.ok ? words().updated : why ? about.updateFailedBecause : words().updateFailed,
        { v: updated.version, current: view.state.version, why });
      const line = [el("span", "chat-banner-text", text)];
      const page = anchor(updated.url, "pa-btn pa-btn-link chat-banner-link");
      page.textContent = updated.ok ? paI18n.t("setup_about.notes") : words().releasePage;
      line.push(page, iconButton("chat-banner-close", I.x, words().dismiss, async () => {
        parts.banner.hidden = true;
        await ctx.api("runtime/updated", {}).catch(() => null);
        await refreshState();
      }));
      return line;
    }
    function toBottom() {
      parts.scroll.scrollTop = parts.scroll.scrollHeight;
      // Known at once: a move up by the person in the same frame is told from it by one event for both.
      lastTop = parts.scroll.scrollTop;
      atEnd = true;
      from = null;
    }
    // Something above grew after it was drawn: the end stays in sight only if it was, or the start of what came last.
    function keepEnd() {
      if (from?.isConnected) toStart(from);
      else if (atEnd) toBottom();
    }
    function paintLatest() {
      const box = parts.scroll;
      parts.latest.hidden = box.scrollHeight - box.scrollTop - box.clientHeight < END_PX;
    }
    // The first of the character's messages after number `after` that no message of theirs follows, as drawn.
    function firstAfter(after) {
      // A question that waits stands at the box, and its line here is empty.
      const drawn = [...parts.messages.querySelectorAll("[data-seq]:not(.chat-unseen, :empty)")];
      return drawn.slice(drawn.findLastIndex((node) => node.matches(".me")) + 1).find((node) => Number(node.dataset.seq) > after);
    }
    // What came is read from its start: its first line at the top when it does not all fit, else the chat's end.
    function toStart(node) {
      const top = Math.max(0, parts.scroll.scrollTop + node.getBoundingClientRect().top - parts.scroll.getBoundingClientRect().top - NEW_GAP);
      toBottom();
      from = node;
      if (top >= lastTop) return;
      parts.scroll.scrollTop = top;
      lastTop = parts.scroll.scrollTop;
      atEnd = false;
    }
    // Called with what a look brings before it is drawn, and what this gives once it is: what came while they were away,
    // since the newest message they have read (`read`, the main chat's alone, app/chatroutes.py), is marked as new; what
    // comes as they watch is not. A chat just opened has nothing new when none is kept as read, or out of sight.
    function coming({ read }) {
      const back = away && visible();
      let after = Infinity;
      if (loaded && !back) after = view.seen;
      else if (back && main && (loaded || read !== undefined)) after = hooks.read(read ?? 0);
      const near = atEnd;
      return () => {
        const node = firstAfter(after);
        const line = back ? thread.fresh(node) : node && thread.head(node);
        if (back) away = false;
        if (back || line) last = line;
        if (line && (atEnd || near)) toStart(line);
        if (visible()) hooks.seen(id, view.seen);
      };
    }
    // What is being read moved `by` pixels as something above it changed: a reader away from the end goes with it.
    const keepPlace = (by) => {
      if (!atEnd) parts.scroll.scrollTop += by;
    };
    // The same when the thread's own box changes size (the window, a panel beside it, the box growing) and
    // when what it holds does (a picture or a card that comes late, text wrapping anew), as use-stick-to-bottom
    // watches both the scroller and its content.
    const sized = new ResizeObserver(() => {
      keepEnd();
      paintLatest();
    });
    sized.observe(parts.scroll);
    sized.observe(column);

    // ---- Messages
    // `kept`: as the chat holds it, no reply under way. `sent`: on its way to an answer still, so not one to send again
    // (chatsend.js onWay).
    function drawn(item, kept, sent) {
      const node = thread.draw(item);
      // An answer that was not a yes and got no reply (the app restarted, or the page closed before it was sent on) is
      // answered where it stands when sent again.
      const lapsed = !sent && (item.failed || (kept && item.answers && item.pending && "interrupted"));
      if (item.role === "user" && lapsed)
        failed(node, lapsed, item.text, item.answers ? null : item.seq, item.quote,
          [...item.attachments || [], ...(item.refs || []).map(window.paAttach.asRef)],
          item.choices || [], item.answers ? { seq: item.seq, node } : { pasted: item.pasted }, item.why);
      node.dataset.seq = item.seq || "";
      return node;
    }
    // `loading`: the history reports to the shell once at its end.
    function showMessage(item, arrived = false, loading = false, sent = false) {
      if (item.role === "user" && !loading) last = thread.fresh();
      // Words given to the reply on its way leave the queue once it has read them (chatsend.js steerInto).
      if (item.steer) taken(item.steer);
      const node = drawn(item, loading && !view.sending, sent);
      if (item.ask) asked({ ...item.ask, text: item.text, seq: item.seq }, true);
      if (arrived && item.role !== "user") node.classList.add("arrived");
      view.seen = Math.max(view.seen, item.seq || 0);
      parts.empty.hidden = true;
      parts.connected.textContent = "";
      if (loading) return node;
      // What arrives does not pull someone reading further up down to it, their own message as kept neither.
      if (arrived) keepEnd();
      else toBottom();
      if (visible()) hooks.seen(id, view.seen);
      return node;
    }
    // What came, shown at once and in order; a question drawn before shows how it ended.
    function reveal(items) {
      for (const item of items) {
        if (!(item.seq && item.seq <= view.seen)) {
          if (!adopt(item)) showMessage(item, true);
        } else if (item.ask && item.ask.state !== "waiting") asked({ ...item.ask, text: item.text, seq: item.seq });
      }
    }
    // The marks of a reply being waited for go.
    function stopReveal() {
      for (const node of parts.messages.querySelectorAll(".line.typing")) thread.unline(node);
    }
    let quiet = 0;
    // What was said before is not news.
    function hush() {
      parts.messages.setAttribute("aria-live", "off");
      clearTimeout(quiet);
      quiet = setTimeout(() => parts.messages.removeAttribute("aria-live"), QUIET_MS);
    }
    function showHistory(value) {
      hush();
      stopReveal();
      // A video playing in the thread drawn before stops with it, and how long it ran is told.
      for (const node of parts.messages.querySelectorAll(".find.is-playing")) window.paFindCard.stop(node);
      thread.reset();
      view.seen = 0;
      view.question = null;
      view.tag = value.chat || "";
      if (view.privateChat !== Boolean(value.private)) {
        view.privateChat = Boolean(value.private);
        renderText();
      }
      const sent = new Set(value.sent?.map((one) => one.seq ?? one.retry));
      // With none of them drawn (showWhole), all there are stand before the next.
      view.first = value.messages[0]?.seq ?? value.last + 1;
      view.more = Boolean(value.more);
      for (const item of value.messages) showMessage(item, false, true, sent.has(item.seq));
      syncAsk();
      thread.mark(value.summary);
      view.seen = Math.max(view.seen, value.last || 0);
      if (visible()) hooks.seen(id, view.seen);
      toBottom();
      look();
    }
    // Older messages are read as the reader nears them, or back to number `reach`, and drawn over the first there is, what
    // is being read staying where it is.
    let reading = null;
    const nearing = new IntersectionObserver(([one]) => {
      if (one.isIntersecting && view.more) older().then(look, () => setTimeout(look, AGAIN_MS));
    }, { root: parts.scroll, rootMargin: NEAR });
    // Told again whether the reader is near.
    function look() {
      nearing.unobserve(parts.older);
      nearing.observe(parts.older);
    }
    function older(reach = "") {
      reading ??= readOlder(reach).finally(() => (reading = null));
      return reading;
    }
    async function backTo(seq) {
      while (view.more && seq < view.first) await older(seq);
    }
    // The place the small chat was at (compact.js arrive).
    root.addEventListener("pa-back", (event) => backTo(event.detail).catch(() => {}));
    async function readOlder(reach) {
      const first = view.first;
      const value = await ctx.api(`chat/history?chat=${encodeURIComponent(id)}&before=${first}&most=${PAGE}${reach && `&reach=${reach}`}`);
      // Drawn anew meanwhile.
      if (first !== view.first) return;
      // Another chat has begun in its place, drawn at the next look (chatpoll.js).
      if (value.chat !== view.tag) throw new Error("invalid_chat");
      hush();
      const box = parts.scroll;
      const left = box.scrollHeight - box.scrollTop;
      thread.before(value.messages, (item) => drawn(item, true));
      view.first = value.messages[0]?.seq;
      view.more = Boolean(value.more);
      thread.mark(value.summary);
      // Chromium keeps the place itself (scroll anchoring) but at the very top.
      if (from?.isConnected) toStart(from);
      else if (atEnd) toBottom();
      else if (box.scrollTop === 0 || !CSS.supports("overflow-anchor: auto")) box.scrollTop = box.scrollHeight - left;
    }
    // The chat as read while a message of theirs may have gone: that one, and the wait for its reply, stay under it.
    function showWhole(value) {
      const own = view.sending && value.sent?.find((one) => one.mark === view.mark)?.seq;
      showHistory(own ? { ...value, messages: value.messages.filter((item) => item.seq < own), last: own - 1 } : value);
      if (!view.sending) return;
      view.mine = showMessage(view.said);
      view.waiting &&= typing();
    }
    // A plain chat deleted from another window: the shell lets it go.
    function lost(error) {
      if (error?.message !== "invalid_chat") return false;
      hooks.gone(id);
      return true;
    }

    // A temporary chat opens in this chat's place, or leaving one goes back to the main chat (app.js).
    function setPrivate(on) {
      ctx.privateChat(on);
    }

    async function refreshState() {
      const before = start;
      try {
        view.state = await ctx.api("state");
      } catch {
        // Kept as it was: a failed send says what went wrong.
      }
      // As the chat first opens they have just read theirs.
      if (loaded) {
        bar.refresh();
        if (main) plus.refresh();
      }
      // The name of the model's provider, while what connected it is still there to say it.
      const service = before && !off() ? before.service(view.state.provider) : "";
      renderText();
      renderSetup();
      // A notice above the composer takes room: the newest message stays in sight.
      keepEnd();
      if (service) arrived(service);
    }
    // A model was connected: the message box comes where the way to one stood, holding what was put in it meanwhile.
    function arrived(service) {
      parts.compose.classList.add("arrived");
      parts.compose.addEventListener("animationend", () => parts.compose.classList.remove("arrived"), { once: true });
      grow();
      parts.empty.scrollTop = 0;
      if (visible() && free()) {
        parts.input.focus();
        parts.input.setSelectionRange(parts.input.value.length, parts.input.value.length);
      }
      // Said once the line is on the page: a screen reader reads what changes in one it knows.
      setTimeout(() => (parts.connected.textContent = fill(paI18n.t("start_screen.connected"), { name: service })), 100);
    }
    // The window came to the front with no model: one may have been connected in another window, or by the sign-in.
    async function lookAgain() {
      if (!start || !visible()) return;
      const now = await ctx.api("state").catch(() => null);
      if (!now?.configured) return;
      await ctx.changed();
      await refreshState();
    }

    async function loadHistory(asked = history()) {
      try {
        const value = await asked;
        const came = coming(value);
        showWhole(value);
        came();
        loaded = true;
        onWay(value);
        sendQueued();
        draft.bring().then(takenBack);
      } catch (error) {
        if (lost(error)) return;
        const note = el("div", "chat-error");
        note.append(el("p", "", say("loadFailed")),
          button("pa-btn pa-btn-sm", say("reload"), async () => {
            note.remove();
            await loadHistory();
            renderSetup();
            poll();
          }));
        parts.messages.replaceChildren(note);
      }
    }

    // ---- Bringing one thing into view, as the pet's card asks
    function flashOn(node, block = "center") {
      if (block === "start") node.style.scrollMarginTop = `${DAY_LINE}px`;
      // Older messages read on the way would end a glide before it is there.
      node.scrollIntoView({ block, behavior: view.more ? "auto" : motion() });
      atEnd = false;
      from = null;
      // Restart the mark when the same thing is asked for twice in a row.
      node.classList.remove("msg-flash");
      void node.offsetWidth;
      node.classList.add("msg-flash");
      setTimeout(() => node.classList.remove("msg-flash"), 2400);
    }
    const byItem = (item) => [...parts.messages.querySelectorAll(".line[data-item]")].find((n) => n.dataset.item === item);

    // ---- The rest of the chat, each in a file of its own: the questions a reply waits on (chatask.js), sending
    // (chatsend.js) and the looks (chatpoll.js). What one takes of another made after it is called through here.
    const { answer, asked, syncAsk, adopt, during, stand } = window.paChatAsk.create({ view, parts, thread,
      picture: blob, visible, atBox, keepEnd, showMessage, pasted, plus, attached, grow, paintPlaceholder, syncSend,
      typing: () => typing(), sendQueued: () => sendQueued() });
    const { failed, takenBack, onWay, typing, submit, paintQueue, ask, sendQueued, stopReply, follow, waits, stopOf,
      taken } = window.paChatSend.create({
      view, id, main, ctx, hooks, parts, thread, say, tell, visible, atBox, history, turnMs, settingsButton,
      keepEnd, keepPlace, toBottom, showMessage, reveal, stopReveal, showHistory, renderSetup, refreshState, lost,
      suggestion, attached, pasted, plus, bar, typed, grow, syncSend, setReply, restore, takeEdit, answer, asked, stand, poll: () => poll(),
      changed: () => draft.changed() });
    const draft = window.paChatDraft.create({ view, id, ctx, parts, attached, pasted, plus, restore, paintQueue });
    const { poll } = window.paChatPoll.create({ view, id, parts, ctx, hooks, thread, history, asking, turnMs,
      keepEnd, showWhole, reveal, coming, renderSetup, refreshState, lost, tell, during, syncAsk, stand, stopReply,
      follow, waits, stopOf });

    renderText();
    renderSetup();
    let showing = null,
      opening = null;
    return {
      node: root,
      restate: () => loaded && refreshState(),
      // `again`: in front already, as when the character brings the window up on it: the look its showing made may have
      // drawn what came, or is about to.
      show(again = false) {
        showing = (async () => {
          if (again && !away && last?.isConnected) toStart(last);
          else {
            away = !view.sending;
            if (loaded) toBottom();
          }
          // Asked for beside the state, not after it.
          const asked = loaded ? null : history();
          asked?.catch(() => {});
          await refreshState();
          if (!loaded) {
            // Once, however often it is shown meanwhile: drawn a second time, nothing in it would be new.
            opening ??= loadHistory(asked).finally(() => (opening = null));
            await opening;
            renderSetup();
          }
          // A new chat waits for words, so its box takes the focus; a thread opens at rest,
          // and the first key typed puts the caret in the box (app.js). The press that opened it may still hold the
          // focus; a field somewhere else keeps it.
          if (view.state?.configured && visible() && !parts.empty.hidden && (free() || document.activeElement.matches("button")))
            parts.input.focus();
          poll();
        })();
        return showing;
      },
      // The main chat's message carrying library item `item`: the one there, or one the character sends now.
      async bring(item, shown = showing) {
        await shown;
        let node = byItem(item);
        if (!node) {
          let seq;
          try {
            ({ seq } = await ctx.api("chat/bring", { id: item }));
          } catch {
            // Gone from the library: the chat stays as it is.
            return;
          }
          // Shown at once, not typed out: the person asked for it.
          stopReveal();
          try {
            await backTo(seq);
            const value = await history(view.seen);
            if (value.chat !== view.tag) showWhole(await history());
            else for (const message of value.messages) if (message.seq > view.seen) showMessage(message);
          } catch {
            return;
          }
          renderSetup();
          node = parts.messages.querySelector(`[data-seq="${seq}"]`) || byItem(item);
        }
        if (node) flashOn(node);
      },
      // The message a search found (chatsearch.js) or a task said, or where a conversation begins (`block` "start"), brought
      // into view.
      async reach(seq, shown = showing, block = "center") {
        await shown;
        await backTo(seq).catch(() => {});
        const node = parts.messages.querySelector(`[data-seq="${seq}"]`);
        if (node) flashOn(node, block);
      },
      // A recommendation now, as its "+" menu gets one.
      async find(shown) {
        await shown;
        plus.find();
      },
      title(text) {
        view.title = text;
        nameHeading();
      },
      // Its agent was renamed or given other instructions (app.js): said again where they show.
      retell: () => renderText(),
      // Another character is in use (app.js): its name over its messages and in the box.
      worn: () => refreshState(),
      // A suggestion or a goto may fill the box from outside.
      focus() {
        if (view.state?.configured) parts.input.focus();
      },
      drop() {
        clearTimeout(view.pollTimer);
        clearTimeout(quiet);
        draft.drop();
        nearing.disconnect();
        for (const [type, run] of Object.entries(listeners)) document.removeEventListener(type, run);
        removeEventListener("focus", lookAgain);
        start?.drop();
        plus.drop();
        bar.drop();
        suggestion.drop();
        root.remove();
        for (const url of blobs.values()) url.then((value) => URL.revokeObjectURL(value)).catch(() => {});
        attached.drop();
        // Queued messages go with the view, unsent.
        for (const entry of view.queue) for (const item of entry.files || []) if (item.url) URL.revokeObjectURL(item.url);
      },
    };
  }

  return { create };
})();
