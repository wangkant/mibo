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
  const { I, el, button, svg, mark, iconButton, anchor, fill, motion, composing, files: { LIMITS, charsOf } } = window.paKit;
  const MAIN = "main";
  // Past the service's own wait for a reply (state.turnS, workspace.turn_s) and this margin, a reply is not
  // coming: the wait ends [own choice].
  const TURN_MARGIN_S = 30;
  // Closer to the end than this, the chat counts as read to the end and stays there as it grows.
  const END_PX = 80;
  // A screen reader is told the next step of a reply under way no sooner than this, and nothing of a history as it is
  // drawn, whose changes a browser tells a little after they are made [own choices].
  const TELL_MS = 5000;
  const QUIET_MS = 500;
  const IDEA_ICONS = { main: [I.folder, I.globe, I.alarm], plain: [I.talk, I.calendar, I.help] };
  // The one of the main chat's ideas a model that cannot call tools does too: the app searches for it.
  const WEB_IDEA = 1;

  function create(id, ctx, hooks) {
    const main = id === MAIN;
    const words = () => paI18n.words("chat");
    // What the chat's files share of the chat as it now stands. Each reads it here as it uses it and keeps no copy:
    // a copy would not see the next change.
    const view = {
      // As the shell last read it, so a new chat can be typed in at once; read again on show.
      state: ctx.state,
      seen: 0,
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
      // The page the reply under way works in in the app's browser ({ turn, host }), as the last look had it.
      browsing: null,
      title: "",
      replying: null,
      // A temporary chat: it reads no memory and leaves none (app/welcome.py PageChat.private).
      privateChat: false,
    };
    // How long a reply is waited for, from what the service says it waits (/api/state).
    const turnMs = () => (view.state.turnS + TURN_MARGIN_S) * 1000;
    let loaded = false,
      atEnd = true,
      dragDepth = 0;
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
    const displayName = () => agent()?.name || view.state?.name || ctx.name || words().someone;
    const say = (key, name = displayName()) => String(words()[key] ?? words().generic).replaceAll("{name}", name);
    const settingsButton = (className = "pa-btn pa-btn-secondary pa-btn-sm") =>
      button(className, say("settings"), () => ctx.go("setup/model"));
    const visible = () => root.isConnected && !root.closest("[hidden]") && !document.hidden;
    // A reply under way keeps asking out of sight too: a question it waits on stays (safety/cardwait.py) and is there
    // when they come back, and the wait for the reply goes on.
    const asking = () => root.isConnected && (view.sending || visible());
    // Whether a box here may take the keys: the person is in no other part of the app (a rename in the sidebar, the
    // page beside the chat, a form).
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
    const history = (after, mark = "") =>
      ctx.api(`chat/history?chat=${encodeURIComponent(id)}${after === undefined ? "" : `&after=${after}`}${mark && `&mark=${mark}`}`);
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
    column.append(parts.messages);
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
    // browser makes itself when the thread is laid out anew (scroll anchoring, as the chat goes beside a page and
    // its text wraps taller) comes before the ResizeObserver below and moves down, away from the end, not up.
    let lastTop = 0;
    parts.scroll.addEventListener("scroll", () => {
      const box = parts.scroll;
      const left = box.scrollHeight - box.scrollTop - box.clientHeight;
      // The least move up leaves it, or a reply that grows as it is written would pull them back.
      if (box.scrollTop < lastTop && left > 1) atEnd = false;
      else if (left < END_PX) atEnd = true;
      lastTop = box.scrollTop;
      finds.closeMenus();
    });

    // No messages yet: a greeting, the character standing on the composer's upper edge, a few ideas under it.
    parts.empty = el("div", "chat-empty");
    const emptyCol = el("div", "chat-col");
    const hello = el("div", "chat-hello");
    parts.greet = el("h1");
    parts.emptyText = el("p");
    parts.lead = el("div", "chat-lead");
    parts.lead.append(parts.greet, parts.emptyText);
    hello.append(parts.lead, ctx.body("chat-figure"));
    parts.foot = el("p", "chat-foot");
    parts.tasks = el("p", "start-tasks");
    parts.tasks.hidden = true;
    parts.ideas = el("div", "chat-ideas");
    parts.emptySlot = el("div", "chat-empty-slot");
    // A temporary chat's mark heads the chat; its empty start has the way back to the main chat.
    parts.privateToggle = button("chat-private-toggle", "", () => setPrivate(false));
    parts.mark = el("div", "chat-private");
    parts.mark.hidden = true;
    emptyCol.append(hello, parts.emptySlot, parts.ideas, parts.tasks, parts.privateToggle);
    parts.empty.append(emptyCol, parts.foot);
    parts.empty.hidden = true;

    // The composer (chatcompose.js), its nodes named in `parts` with the page's. The thread and the looks are made
    // after it: what it takes of them is called through here.
    const { suggestion, attached, plus, bar, paintPlaceholder, typed, stops, syncSend, grow, setReply, paintQuote, restore } =
      window.paChatCompose.create({ view, parts, ctx, main, id, say, displayName,
        quoteNode: (card) => thread.quoteNode(card),
        keepEnd: () => keepEnd(), poll: () => poll(), setPrivate, learned, limited: () => paintBanner() });
    // Which model was just connected, over the box that takes the place of what connected it.
    parts.connected = el("p", "chat-connected");
    parts.connected.setAttribute("role", "status");
    parts.form.before(parts.connected);
    parts.dock = el("div", "chat-dock");
    const dockCol = el("div", "chat-col");
    // No model, under messages already there: said, with the way to one in the box's place.
    parts.off = el("div", "chat-off");
    parts.offText = el("p", "chat-off-text");
    parts.off.append(parts.offText);
    parts.off.hidden = true;
    parts.dock.append(dockCol);
    dockCol.append(parts.off, parts.compose);
    // Files dragged over the chat: a frame saying they can be let go here.
    parts.dropZone = el("div", "chat-drop");
    root.append(parts.scroll, parts.status, parts.empty, parts.dock, parts.dropZone);

    // A find as this chat draws one (findcard.js); its reply rides on this chat's composer.
    const finds = window.paFindCard.create({ api: ctx.api, picture: blob, say, reply: (card) => setReply(card),
      grew: () => keepEnd(), root });
    const thread = window.paThread.create({ messages: parts.messages, id, say, words, displayName,
      face: (cls) => (agent() ? mark(agent(), el("span", `agent-mark ${cls}`)) : ctx.face(cls)),
      picture: blob, attachedText: ctx.attachedText, links, findCard: finds.card,
      choices: (list) => plus.sent(list), ask: (text) => ask(text), grew: () => keepEnd() });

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
      attached.add([...event.dataTransfer.files]);
    });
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

    parts.input.addEventListener("input", () => {
      grow();
      markIdeas();
    });
    parts.input.addEventListener("keydown", (event) => {
      // A key an input method took picks or drops the word: it neither sends nor stops a reply.
      if (composing(event)) return;
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        submit();
      } else if (event.key === "Escape" && view.sending) {
        event.stopPropagation();
        stopReply("stopped");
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
      visibilitychange: () => {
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
    // The words under the heading: an agent's task, or that this model does less; at the page's foot what the character
    // never does alone. None while the permission mode keeps it from doing any of it.
    function paintAbout(own) {
      const about = parts.emptyText;
      about.textContent = own ? own.task
        : !main || !can.computer ? ""
          : off() ? (waiting() ? "" : fill(paI18n.t("start_screen.text"), { name: start.name() || displayName() }))
            : can.tools === "no" ? words().noTools : "";
      parts.foot.textContent = own || !main || !can.computer || (off() && !waiting()) || about.textContent ? "" : words().emptyMain;
      if (!own && about.textContent && !off() && can.tools === "no")
        about.append(paI18n.t("setup_device.join"),
          button("pa-btn pa-btn-link", paI18n.t("setup_model.changeModel"), () => ctx.go("setup/model")));
      about.hidden = !about.textContent;
    }
    // First things to ask for. A press fills the box, and the person sends it. The main chat's use what it can do on
    // the computer, a plain chat's are only talk, an agent's chat has none: it has a job of its own. On the start
    // screen they are switches, and the one on waits in the box for a model.
    const waiting = () => Boolean(start?.whole);
    function paintIdeas(own) {
      const icons = IDEA_ICONS[main ? "main" : "plain"];
      const able = (index) => !main || ((can.computer || index) && (off() || can.tools !== "no" || index === WEB_IDEA));
      const ideas = own || (off() && !waiting()) ? [] : words()[main ? "ideas" : "ideasPlain"];
      parts.ideas.replaceChildren(...ideas.flatMap((idea, index) => {
        if (!able(index)) return [];
        const chip = button("chat-idea", "", () => {
          parts.input.value = waiting() && parts.input.value === idea ? "" : idea;
          grow();
          markIdeas();
          if (!waiting()) parts.input.focus();
        });
        chip.dataset.idea = idea;
        const said = el("span", "chat-idea-words");
        if (main) {
          said.append(el("strong", "", words().ideaNames[index]));
          chip.dataset.of = ["files", "web", "time"][index];
        }
        said.append(el("span", "", idea));
        chip.append(svg(icons[index]), said, svg(I.seen, "i chat-idea-tick"));
        return [chip];
      }));
      markIdeas();
      if (waiting()) {
        parts.tasks.textContent = paI18n.t("start_screen.tasksHelp");
        parts.ideas.setAttribute("role", "group");
        parts.ideas.setAttribute("aria-label", paI18n.t("start_screen.tasks"));
      } else for (const name of ["role", "aria-label"]) parts.ideas.removeAttribute(name);
    }
    function markIdeas() {
      const chips = [...parts.ideas.children];
      if (waiting()) for (const chip of chips) chip.setAttribute("aria-pressed", String(chip.dataset.idea === parts.input.value));
      // What becomes of it, once one is chosen.
      parts.tasks.hidden = !waiting();
      parts.tasks.classList.toggle("none", !chips.some((chip) => chip.getAttribute("aria-pressed") === "true"));
    }
    // The model's check or the permission mode told something new of what it can do.
    function learned(told) {
      if (Object.keys(told).every((key) => can[key] === told[key])) return;
      can = { ...can, ...told };
      paintHello();
    }
    function paintHello() {
      const own = agent();
      root.classList.toggle("chat-agent", Boolean(own));
      hello.querySelector(".agent-mark")?.remove();
      if (own) hello.prepend(mark(own));
      parts.greet.replaceChildren(...(own ? [own.name] : clauses(off() && main ? paI18n.t("start_screen.title") : greeting())));
      paintAbout(own);
      paintIdeas(own);
    }

    function renderText() {
      root.lang = paI18n.locale;
      wantStart();
      // Drawn in another language now: the task chosen on the start screen is said in it too.
      if (start && start.lang !== paI18n.lang) {
        const at = [...parts.ideas.children].findIndex((chip) => chip.getAttribute("aria-pressed") === "true");
        start.load();
        paintHello();
        const chip = parts.ideas.children[at];
        if (chip) parts.input.value = chip.dataset.idea;
        markIdeas();
      } else paintHello();
      parts.offText.textContent = paI18n.t("start_screen.dockText");
      paintPlaceholder(!parts.empty.hidden);
      parts.queue.setAttribute("aria-label", say("queuedList"));
      syncSend();
      paintQueue();
      plus.render();
      bar.render();
      parts.dropZone.textContent = say("dropHere");
      attached.paint();
      for (const name of parts.messages.querySelectorAll(".ai-name")) name.textContent = displayName();
      if (agent()) for (const face of parts.messages.querySelectorAll(".agent-mark")) mark(agent(), face);
      paintQuote();
      parts.mark.replaceChildren(svg(I.ghost), el("strong", "", say("privateMark")), el("span", "", say("privateNote")));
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
        parts.greet.after(start.faces, ...start.notes);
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
      // The mark heads the empty start or the thread; the way back is a temporary chat's, before its first message.
      parts.mark.hidden = !view.privateChat;
      const marked = empty ? emptyCol : column;
      if (parts.mark.parentNode !== marked) marked.prepend(parts.mark);
      parts.privateToggle.hidden = !view.privateChat;
      paintPlaceholder(empty);
      paintBanner();
      syncSend();
    }
    // One line over the box: the model out of reach; else, in the start after an update, what became of it
    // (updates.outcome); else the month's limit near or reached (modelbar.js).
    function paintBanner() {
      const unreachable = Boolean(view.state?.configured && view.state.modelUnreachable);
      const updated = !unreachable && view.state?.updated;
      const limit = !unreachable && !updated && bar.limitLine();
      parts.banner.hidden = !(unreachable || updated || limit);
      parts.banner.replaceChildren(...(unreachable
        ? [svg(I.alert), el("span", "chat-banner-text", say("unreachable")), settingsButton("pa-btn pa-btn-link chat-banner-link")]
        : updated ? updateLine(updated)
          : limit ? [svg(I.alert), el("span", "chat-banner-text", limit.text),
            button("pa-btn pa-btn-link chat-banner-link", limit.label, limit.open),
            iconButton("chat-banner-close", I.x, words().dismiss, limit.close)]
            : []));
      parts.banner.classList.toggle("chat-banner-done", Boolean(updated?.ok));
    }
    // One line: the version it is now, or that the update did not finish and where the installer is; closed once read.
    function updateLine(updated) {
      const text = fill(updated.ok ? words().updated : words().updateFailed,
        { v: updated.version, current: view.state.version });
      const line = [svg(updated.ok ? I.seen : I.alert), el("span", "chat-banner-text", text)];
      if (!updated.ok) {
        const page = anchor(updated.url, "pa-btn pa-btn-link chat-banner-link");
        page.textContent = words().releasePage;
        line.push(page);
      }
      line.push(iconButton("chat-banner-close", I.x, words().dismiss, async () => {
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
    }
    // Something above grew after it was drawn: the end stays in sight only if it was.
    const keepEnd = () => atEnd && toBottom();
    // What is being read moved `by` pixels as something above it changed: a reader away from the end goes with it.
    const keepPlace = (by) => {
      if (!atEnd) parts.scroll.scrollTop += by;
    };
    // The same when the thread's own box changes size (the window, the chat set beside a page, the box growing) and
    // when what it holds does (a picture or a card that comes late, text wrapping anew), as use-stick-to-bottom
    // watches both the scroller and its content.
    const sized = new ResizeObserver(keepEnd);
    sized.observe(parts.scroll);
    sized.observe(column);
    // Set beside a web page (browse.js): the newest message, wherever the thread stood.
    root.addEventListener("pa-beside", toBottom);

    // ---- Messages
    // `loading`: drawn as part of a whole history, which reports to the shell once at its end.
    // `sent`: on its way to an answer still, so not one to send again (chatsend.js onWay).
    function showMessage(item, arrived = false, loading = false, sent = false) {
      const node = thread.draw(item);
      // An answer that was not a yes and got no reply (the app restarted, or the page closed before it was sent on) is
      // answered where it stands when sent again.
      const lapsed = !sent && (item.failed || (loading && !view.sending && item.answers && item.pending && "interrupted"));
      if (item.role === "user" && lapsed)
        failed(node, lapsed, item.text, item.answers ? null : item.seq, item.quote, item.attachments || [],
          item.choices || [], item.answers ? { seq: item.seq, node } : {});
      node.dataset.seq = item.seq || "";
      if (item.ask) asked({ ...item.ask, text: item.text, seq: item.seq }, true);
      if (arrived && item.role !== "user") node.classList.add("arrived");
      view.seen = Math.max(view.seen, item.seq || 0);
      parts.empty.hidden = true;
      parts.connected.textContent = "";
      if (loading) return node;
      // The main chat's last words from the character stand in when what it is doing is not known.
      if (main && item.role !== "user" && item.text) hooks.said?.(id, item.text);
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
    function showHistory(value) {
      // What was said before is not news.
      parts.messages.setAttribute("aria-live", "off");
      clearTimeout(quiet);
      quiet = setTimeout(() => parts.messages.removeAttribute("aria-live"), QUIET_MS);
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
      for (const item of value.messages) showMessage(item, false, true, sent.has(item.seq));
      syncAsk();
      thread.mark(value.summary);
      const said = value.messages.findLast((item) => item.role !== "user" && item.text);
      if (main && said) hooks.said?.(id, said.text);
      view.seen = Math.max(view.seen, value.last || 0);
      if (visible()) hooks.seen(id, view.seen);
      toBottom();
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
      bar.refresh();
      if (main) plus.refresh();
      // A notice above the composer takes room: the newest message stays in sight.
      const end = atEnd;
      // The name of the model's provider, while what connected it is still there to say it.
      const service = before && !off() ? before.service(view.state.provider) : "";
      renderText();
      renderSetup();
      if (end) toBottom();
      if (service) arrived(service);
    }
    // A model was connected: the message box comes where the way to one stood, holding the task chosen meanwhile.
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

    async function loadHistory() {
      try {
        const value = await history();
        showWhole(value);
        loaded = true;
        onWay(value);
        sendQueued();
      } catch (error) {
        if (lost(error)) return;
        const note = el("div", "chat-error");
        note.append(el("p", "", say("loadFailed")),
          button("pa-btn pa-btn-secondary pa-btn-sm", say("reload"), async () => {
            note.remove();
            await loadHistory();
            renderSetup();
            poll();
          }));
        parts.messages.replaceChildren(note);
      }
    }

    // ---- Bringing one thing into view, as the pet's card asks
    function flashOn(node) {
      node.scrollIntoView({ block: "center", behavior: motion() });
      atEnd = false;
      // Restart the mark when the same thing is asked for twice in a row.
      node.classList.remove("msg-flash");
      void node.offsetWidth;
      node.classList.add("msg-flash");
      setTimeout(() => node.classList.remove("msg-flash"), 2400);
    }
    const byItem = (item) => [...parts.messages.querySelectorAll(".line[data-item]")].find((n) => n.dataset.item === item);

    // ---- The rest of the chat, each in a file of its own: the questions a reply waits on (chatask.js), sending
    // (chatsend.js) and the looks (chatpoll.js). What one takes of another made after it is called through here.
    const { answer, asked, syncAsk, adopt, during, stand } = window.paChatAsk.create({ view, parts, thread, body: ctx.body,
      picture: blob, visible, atBox, keepEnd, showMessage, plus, attached, grow, paintPlaceholder, syncSend,
      typing: () => typing(), sendQueued: () => sendQueued() });
    const { failed, onWay, typing, submit, paintQueue, ask, sendQueued, stopReply, follow, waits } = window.paChatSend.create({
      view, id, main, ctx, hooks, parts, thread, say, tell, visible, atBox, history, turnMs, settingsButton,
      keepEnd, keepPlace, toBottom, showMessage, reveal, stopReveal, showHistory, renderSetup, refreshState, lost,
      suggestion, attached, plus, bar, typed, grow, syncSend, setReply, restore, answer, asked, stand, poll: () => poll() });
    const { poll } = window.paChatPoll.create({ view, id, parts, ctx, hooks, thread, links, history, asking, turnMs,
      displayName, keepEnd, showWhole, reveal, renderSetup, lost, tell, during, syncAsk, stand, stopReply, follow, waits });

    renderText();
    renderSetup();
    let showing = null;
    return {
      node: root,
      show() {
        showing = (async () => {
          await refreshState();
          if (!loaded) {
            await loadHistory();
            renderSetup();
          }
          toBottom();
          if (visible()) hooks.seen(id, view.seen);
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
      // A recommendation now, as its "+" menu gets one.
      async find(shown) {
        await shown;
        plus.find();
      },
      title(text) {
        view.title = text;
      },
      // Its agent was renamed or given other instructions (app.js): said again where they show.
      retell: () => renderText(),
      // A suggestion or a goto may fill the box from outside.
      focus() {
        if (view.state?.configured) parts.input.focus();
      },
      drop() {
        clearTimeout(view.pollTimer);
        clearTimeout(quiet);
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
