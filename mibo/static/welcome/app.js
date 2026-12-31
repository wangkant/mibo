"use strict";
// The app behind the pet: a sidebar as chat apps have one, the chats it opens, Settings,
// and the window's own bar. At the top of the sidebar is the character's main chat, the one chat
// with it, where it also brings what it found; under it, newest first, the conversations held in it, the plain chats
// earlier versions made (kept, opened and written in as before) and the temporary chat of this run. No new plain
// chat is made: a temporary chat is the only other chat, started from the composer's "+" (plus.js). Above those chats,
// the agents of theirs, each with a chat of its own (sideagents.js), and the scheduled tasks (sidetasks.js).
// chat.js draws the chats, setup.js Settings, faces.js the character's figure and sidechats.js the
// list under the main chat.
(() => {
  const $ = (id) => document.getElementById(id);
  const MAIN = "main";
  // The list of chats, and whether the main chat has something new, are asked for this often; in
  // its own window the page is told when a chat changes (paChats, window.py) and asks only now and then.
  const CHATS_MS = 5000;
  const TOLD_MS = 60000;
  // What the character is doing now is asked for this often.
  const NOW_MS = 30000;
  // Below the first width the sidebar is a rail of marks, below the second its button alone (app.css); opened, it lies
  // over the page.
  const NARROW = matchMedia("(max-width: 999.98px)");
  const TINY = matchMedia("(max-width: 560px)");

  // The token and the page's key (the window's, or the small chat's) come once in the fragment; the kit reads them
  // from this tab's storage.
  const fragment = new URLSearchParams(location.hash.slice(1));
  if (fragment.get("frame")) sessionStorage.setItem("mibo-frame", fragment.get("frame"));
  if (fragment.get("press")) sessionStorage.setItem("mibo-press", fragment.get("press"));
  const holdToken = (token) => token && sessionStorage.setItem("mibo-setup-token", token);
  holdToken(fragment.get("token"));
  if (fragment.has("token") || fragment.has("frame")) history.replaceState(null, "", location.pathname);
  // A browser is started with a one-time code instead (app/running.py open_page): it is spent for the token, and the
  // page starts again with that.
  if (fragment.get("code")) {
    history.replaceState(null, "", location.pathname);
    fetch("/token", { headers: { "X-Mibo-Code": fragment.get("code") } })
      .then((response) => response.json())
      .then((given) => holdToken(given.token))
      .catch(() => {})
      .finally(() => location.reload());
    return;
  }
  const { I, el, button, svg, mark, badge, file, debounce, composing } = window.paKit;
  const frameKey = window.paKit.frame();

  // Every ask carries this page's key; the app decides which of them only its own page may make: a wider permission
  // ("rules", "guardset", "mcp"), an agent's instructions, the update ("runtime/update"), the window's bar ("window").
  // `keepalive`: the request still goes out while the page closes. A Blob body (a picture) goes as it is.
  // `signal`: an AbortSignal that ends the wait (a chat reply's stop button).
  const api = (path, body, options = {}) => window.paKit.api(path, body, { ...options, own: true });

  // A picture behind the API needs the page's token, which an <img> cannot send: it comes as a blob.
  const picture = (path) =>
    file(path, "blob").then(
      (blob) => URL.createObjectURL(blob),
      (error) => {
        throw error.message === "file_gone" ? new Error("picture_gone") : error;
      },
    );
  // A text file attached to a message, the same way.
  const attachedText = (path) => file(path, "text");

  // How the page was left, kept by the app (panels/appsettings.py), as the window keeps no storage past its close:
  // `was` is that once the app has told it, `keep` writes what changed. One not kept costs a dot or an open sidebar.
  let wasKnown;
  window.paKept = {
    was: new Promise((done) => (wasKnown = done)),
    keep: (change) => api("page", change, { keepalive: true }).catch(() => {}),
  };
  const { keep } = window.paKept;
  const keepRead = debounce(() => keep({ read }), 1000);

  let state = null;
  let frame = { frameless: false, maximized: false, front: true, figure: "", goto: "" };
  // Pages are shown once the state is read; a goto that comes sooner waits.
  let ready = false,
    waiting = "";
  // What is open: {page: "chat", chat: id} or {page: "setup"}.
  let current = null;
  // The chat last in front, which Settings goes back to.
  let front = MAIN;
  let setupMounted = false;
  const views = new Map();
  // The main chat as the list says it, the plain chats newest first, and the newest main message seen here.
  let main = { id: MAIN, name: "", last: 0 };
  let chats = [];
  // The agents of theirs, each with the id of its own chat once it was opened (engine/agentchats.py).
  let agents = [];
  // The conversations held in the main chat (engine/pagechat.py talks), and the scheduled tasks (panels/schedule.py listed).
  let talks = [],
    tasks = [];
  let listed = false;
  let read = 0;
  const say = (key) => paI18n.t(`app.${key}`);

  const faces = window.paFaces({ picture, state: () => state, shown: () => frame });
  // What a reply on its way is doing, by chat ("Searching the web: …").
  const doings = new Map();
  // What a chat is at: `run`, a badge's name (kit.js), the word for it at the end of its row, and the line that says its step;
  // all "" at rest. A question waiting there comes first: the reply stands still until it is answered.
  function at(id, asking) {
    const line = doings.get(id) || "";
    // Its own view knows sooner than the list as last read that a question was answered.
    if (line ? line === paI18n.words("activity").status.asked : asking)
      return { run: "asking", word: paI18n.t("petline.asked"), line: paI18n.t("petline.asked") };
    return { run: line && "running", word: line && paI18n.t("agents.running"), line };
  }
  const listing = {
    api,
    at,
    folded: () => folded(),
    open: (id) => openChat(id),
    reload: () => loadChats(),
    rerender: () => renderSide(),
    remove: removeRow,
    confirm: confirmBox,
    begin: (chat) => openMade(chat),
    railMark,
  };
  const openAt = (chat, seq, block) => openChat(chat, (view, shown) => view.reach(seq, shown, block));
  const sideChats = window.paSideChats({ ...listing, chats: () => chats, talks: () => talks, openTalk: (seq) => openAt(MAIN, seq, "start") });
  const sideAgents = window.paSideAgents({ ...listing, agents: () => agents, connected: () => Boolean(state?.configured) });
  const sideTasks = window.paSideTasks({ ...listing, tasks: () => tasks, agents: () => agents, openAt,
    writeIn: (chat, text) => openChat(chat, (view, shown) => shown.then(() => window.paScheduleChat.writeIn(view.node, text))) });
  const updateSign = window.paUpdateSign({
    api, reread, install: () => api("runtime/update", {}), folded: () => folded(), confirm: confirmBox, about: () => openSetup("about") });
  const menus = [sideChats, sideAgents, updateSign];
  const agentOf = (chat) => agents.find((agent) => agent.chat && agent.chat === chat) || null;
  const search = window.paChatSearch({
    api,
    nameOf: ({ chat, title }) => (chat === MAIN ? mainName() : agentOf(chat)?.name || title),
    agentOf: (chat) => agentOf(chat),
    open: (chat, seq) => (seq ? openAt(chat, seq) : openChat(chat)),
  });
  const known = (id) => chats.some((chat) => chat.id === id) || Boolean(agentOf(id));
  const begins = (id) => chats.some((chat) => chat.id === id && chat.agent && !chat.title);

  // For a reply's row (packchat.js) and Settings › Character.
  window.paShown = {
    name: () => mainName(),
    figure: (className) => faces.node("pa-figure", className),
    // One named character's head, and the characters after a change to them (GET /api/characters) shown on the page.
    face: (key, className) => faces.node("pa-face", className, key),
    worn(value) {
      faces.refresh();
      faces.pick({ key: value.figure, color: value.color });
      ctx.changed().then(() => views.get(current.chat)?.worn());
      return value;
    },
    settings: (part) => openSetup(part),
    links: { chat: MAIN, api, picture },
  };

  const ctx = {
    api,
    confirm: confirmBox,
    // “New topic” in the main chat (chatcompose.js): the sidebar shows the new conversation at once.
    async newTalk() {
      await api("talks/new", {});
      await loadChats();
    },
    // On: a temporary chat opened in place of the chat on screen; off: back to the main chat.
    privateChat: (on) => (on ? privateChat() : openChat(MAIN)),
    picture,
    attachedText,
    // In its own window: told when a chat changes ("pa-chats"), so the chat asks only now and then.
    told: Boolean(frameKey),
    get lang() {
      return paI18n.lang;
    },
    get name() {
      return state?.name || "";
    },
    // The character's head in a circle, and its whole figure; sized by the caller's class.
    face: (className) => faces.node("pa-face", className),
    body: (className) => faces.node("pa-figure", className),
    // Another language on the start screen: the page follows at once.
    async setLang(code) {
      await paI18n.use(code);
      renderText();
      renderFrame();
    },
    // Settings saved another language for the screens: every open window starts again in it, this one back
    // where it was.
    relang() {
      paI18n.told();
      sessionStorage.setItem("mibo-goto", "setup/language");
      location.reload();
    },
    get state() {
      return state;
    },
    // Settings saved something the sidebar shows (the character's name or picture): read it again now.
    async changed() {
      try {
        state = await api("state");
      } catch {
        return;
      }
      faces.redraw();
      settled();
      await loadChats();
    },
    // Where Settings' list of sections stands, the window's bar drawn again for it, a section chosen there, and the way
    // back to the chat that was in front.
    sections: $("side-sections"),
    bar: () => renderTitle(),
    opened: () => closeDrawer(),
    leave: leaveSetup,
    // A place in the app: "chat", "chat/<id>", "feed/<id>", "setup/model" and so on.
    go(page) {
      if (!ready) waiting = page;
      else follow(page);
    },
  };

  // ---- Pages
  // What a chat view tells the shell: what it has shown, a new title, a chat gone elsewhere.
  const hooks = {
    // The agent whose own chat `id` is, else null: its name and instructions in the chat (chat.js); and whether it is a
    // chat where one begins with the first message.
    agent: (id) => agentOf(id),
    begins: (id) => begins(id),
    seen(id, seq) {
      if (id !== MAIN || seq <= read) return;
      read = seq;
      keepRead();
      renderSide();
    },
    // The newest message of the main chat they have read, here or as the app keeps it (`kept`): in another window.
    read: (kept) => (read = Math.max(read, kept)),
    changed(id, title) {
      const chat = chats.find((one) => one.id === id);
      if (chat && title && !chat.title && !chat.agent) {
        chat.title = title;
        renderSide();
      }
      loadChats();
    },
    gone(id) {
      forget(id);
      loadChats();
    },
    // What a reply on its way in chat `id` is doing, in the line under its name; "" when it is done.
    doing(id, line) {
      if (line === (doings.get(id) || "")) return;
      if (line) doings.set(id, line);
      else {
        doings.delete(id);
        // What was last read may still say that it answers, and is read only now and then.
        loadNow();
      }
      renderSide();
    },
  };
  // A chat that is no more: its view goes, and if it was open the main chat takes its place.
  function forget(id) {
    const view = views.get(id);
    if (!view) return;
    view.drop();
    views.delete(id);
    if (current?.chat === id) openChat(MAIN);
  }

  function openChat(id, then) {
    // A plain chat the list no longer has (deleted in another window) opens the main chat instead.
    if (id !== MAIN && listed && !known(id)) id = MAIN;
    // Back from Settings: what was connected there shows on the sidebar.
    if (current?.page === "setup") reread();
    const again = current?.page === "chat" && current.chat === id;
    current = { page: "chat", chat: id };
    front = id;
    $("setup-view").hidden = true;
    $("chat-view").hidden = false;
    const view = viewOf(id);
    for (const [key, other] of views) other.node.hidden = key !== id;
    renderSide();
    closeDrawer();
    const shown = view.show(again);
    then?.(view, shown);
  }
  // A chat's view, made out of sight the first time it is needed.
  function viewOf(id) {
    if (!views.has(id)) {
      const view = window.paChat.create(id, ctx, hooks);
      view.node.hidden = true;
      views.set(id, view);
      $("chat-view").append(view.node);
    }
    return views.get(id);
  }

  // The home's state again: what Settings changed, or a version found meanwhile.
  async function reread() {
    try {
      state = await api("state");
    } catch {
      return;
    }
    renderSide();
  }

  // Back from Settings, the keys to that chat's box: what was pressed is gone.
  function leaveSetup() {
    openChat(front);
    views.get(current.chat).focus();
  }

  function openSetup(part) {
    current = { page: "setup" };
    $("chat-view").hidden = true;
    $("setup-view").hidden = false;
    if (!setupMounted) {
      setupMounted = true;
      window.paSetup.mount($("setup-view"), ctx);
    }
    // The row that was pressed gives its place to the sections, and the keys with it.
    const held = document.activeElement;
    renderSide();
    closeDrawer();
    window.paSetup.show(part);
    const sections = $("side-sections");
    if (!sections.hidden && $("side").contains(held) && !held.checkVisibility()) sections.querySelector("[aria-current]").focus();
  }

  function follow(goto) {
    const [name, ...rest] = goto.split("/");
    const part = rest.join("/");
    if (name === "settings" || name === "setup") return openSetup(part || undefined);
    if (name === "chat" && part) return openChat(part);
    // The desktop pet asked for a recommendation where it has no room for a card (petbring.js).
    if (name === "find") return openChat(MAIN, (view, shown) => view.find(shown));
    if (name === "feed" && part) return openChat(MAIN, (view, shown) => view.bring(part, shown));
    openChat(MAIN);
  }

  // ---- The sidebar
  const mainName = () => main.name || state?.name || say("someone");
  // What the character is doing now, as the pet reads it.
  let now = null;

  async function loadNow() {
    try {
      ({ now } = await api("home"));
    } catch {
      now = null;
    }
    renderSide();
  }
  let nowTimer = null;
  async function pollNow() {
    clearTimeout(nowTimer);
    if (document.hidden) return;
    await loadNow();
    clearTimeout(nowTimer);
    if (!document.hidden) nowTimer = setTimeout(pollNow, NOW_MS);
  }
  function mainAt() {
    const here = at(MAIN, main.asking);
    if (here.run) return here;
    const words = paI18n.words("app").now;
    if (state && !state.configured) return { run: "", word: words.noModel, line: words.noModel };
    // Another chat's reply is not the main chat's: it is said in its own row.
    return now?.state === "answering" && [MAIN, ""].includes(now.chat)
      ? { run: "running", word: paI18n.t("agents.running"), line: words.answering } : here;
  }

  // The character changed a setting of the app at their word, in any chat: what shows it reads it again, in every window.
  let changes = 0;
  async function settingsChanged() {
    await ctx.changed();
    // The figure is the window's to say, or in a browser tab its answer's: a character picked on this page before gives way.
    await loadFrame();
    faces.pick(null);
    window.paSetup.again();
    for (const view of views.values()) view.restate();
    // Another language: the page starts again in it, once no reply is on its way.
    if (!state || state.ui === paI18n.lang || doings.size) return;
    sessionStorage.setItem("mibo-goto", current?.page === "setup" ? "setup" : `chat/${front}`);
    location.reload();
  }
  async function loadChats() {
    const said = ({ name, task, look }) => JSON.stringify([name, task, look]);
    const told = new Map(agents.map((agent) => [agent.chat, said(agent)]));
    try {
      const value = await api("chats");
      main = value.main;
      chats = value.chats;
      agents = value.agents;
      talks = value.talks;
      tasks = value.tasks;
      const was = changes;
      changes = value.settings;
      if (listed && was !== changes) settingsChanged();
      listed = true;
    } catch {
      // The list stays as it was; the next look tries again.
      return;
    }
    for (const id of [...views.keys()]) if (id !== MAIN && !known(id)) forget(id);
    // An agent begun, renamed, or given other instructions or another avatar: its open chat says them again.
    for (const agent of agents)
      if (told.get(agent.chat) !== said(agent)) views.get(agent.chat)?.retell();
    renderSide();
  }

  let chatsTimer = null;
  async function pollChats() {
    clearTimeout(chatsTimer);
    if (document.hidden) return;
    await loadChats();
    clearTimeout(chatsTimer);
    if (!document.hidden) chatsTimer = setTimeout(pollChats, frameKey ? TOLD_MS : CHATS_MS);
  }
  // window.py: a chat changed. The list looks again, and so does the chat on screen (chat.js).
  window.paChats = () => {
    if (!ready) return;
    pollChats();
    document.dispatchEvent(new Event("pa-chats"));
  };

  function renderSide() {
    const open = current?.page === "chat" ? current.chat : "";
    const mainButton = $("side-main");
    $("side-main-name").textContent = mainName();
    const { run, word, line } = mainAt();
    $("side-main-sub").textContent = word;
    $("side-main-sub").dataset.run = run;
    mainButton.dataset.run = run;
    badge($("side-main-badge"), run);
    mainButton.classList.toggle("active", open === MAIN);
    if (open === MAIN) mainButton.setAttribute("aria-current", "page");
    else mainButton.removeAttribute("aria-current");
    // New since last seen here, unless it is on screen right now.
    const fresh = main.last > read && (open !== MAIN || document.hidden);
    $("side-new").hidden = !fresh;
    mainButton.setAttribute("aria-label", [mainName(), line, fresh ? say("unread") : ""].filter(Boolean).join(" · "));
    mainButton.dataset.tip = mainName();
    mainButton.dataset.tipNote = line;
    // Settings has the open sidebar to itself; the rail keeps its marks.
    const inSetup = current?.page === "setup";
    const sections = inSetup && !folded();
    for (const node of [mainButton, $("side-chats"), $("side-foot")]) node.hidden = sections;
    $("side-sections").hidden = !sections;
    $("side-settings").classList.toggle("active", inSetup);
    if (inSetup) $("side-settings").setAttribute("aria-current", "page");
    else $("side-settings").removeAttribute("aria-current");
    const all = [[MAIN, main.asking], ...chats.map((chat) => [chat.id, chat.asking]), ...agents.map((one) => [one.chat, one.asking])];
    updateSign.draw(state?.update);
    // Out of sight in a very small window and behind Settings: a chat that waits for an answer, else new messages.
    const waits = all.some(([id, asking]) => id !== open && at(id, asking).run === "asking");
    away = waits ? "asking" : fresh ? "new" : "";
    renderToggle();
    window.paSetup.away(away);

    sideAgents.draw(open);
    sideTasks.draw();
    sideChats.draw(open);
    renderTitle();
    for (const [id, view] of views) if (id !== MAIN) view.title(chats.find((chat) => chat.id === id)?.title || "");
  }

  // The bar names a plain chat on the column's left edge, renamed by a click; the main chat
  // is named by the sidebar's card, so the bar stays empty for it; Settings has its own there (setup.js).
  function renderTitle() {
    const bar = $("page-title");
    if (current?.page === "setup") return window.paSetup.bar(bar);
    if (bar.querySelector("input")) return;
    const chat = current?.page === "chat" && current.chat !== MAIN && !begins(current.chat) ? chats.find((one) => one.id === current.chat) : null;
    // An agent's chat is named by the agent, its avatar before the name.
    const agent = current?.page === "chat" ? agentOf(current.chat) : null;
    if (!chat && !agent) return bar.replaceChildren();
    let name = bar.querySelector(".titlebar-title");
    if (!name) {
      name = button("titlebar-title", "", () => {
        const own = agentOf(current.chat);
        if (own) sideAgents.rename(own.id, bar);
        else sideChats.rename(current.chat, bar);
      });
      name.append(el("span", "agent-mark"), el("span", "titlebar-name"), svg(I.pencil));
      bar.replaceChildren(name);
    }
    const shown = agent ? agent.name : sideChats.titleOf(chat);
    const how = agent ? paI18n.t("agents.renameTitle") : say("renameChat");
    const face = name.querySelector(".agent-mark");
    face.hidden = !agent;
    if (agent) mark(agent, face);
    name.querySelector(".titlebar-name").textContent = shown;
    name.title = how;
    name.setAttribute("aria-label", `${shown} · ${how}`);
  }

  // One question in the middle of the window before something that is not done lightly: true on its yes, which is red
  // where something is deleted or ended (`danger`). With `also`, a tick for a further step, unticked: its yes is
  // { also } with the tick's state. `no` is what the other button says in place of Cancel, `more` a link under the words.
  function confirmBox({ title, text = "", ok, also = "", danger = false, no = "", more = null }) {
    const box = el("dialog", "confirm");
    const words = el("h2", "confirm-title", title);
    words.id = "confirm-title";
    box.setAttribute("aria-labelledby", words.id);
    const note = el("p", "confirm-text");
    note.append(text);
    note.id = "confirm-text";
    if (text) box.setAttribute("aria-describedby", note.id);
    note.hidden = !text;
    const body = el("div", "confirm-body");
    const actions = el("div", "confirm-actions");
    for (const [cls, label, answer] of [["confirm-btn", no || say("cancel"), ""], [`confirm-btn confirm-ok${danger ? " confirm-danger" : ""}`, ok, "ok"]])
      actions.append(button(cls, label, () => box.close(answer)));
    // A link among the words does not take the keys first.
    actions.firstChild.autofocus = more?.tagName === "A";
    const tick = el("label", "confirm-also");
    const check = el("input");
    check.type = "checkbox";
    tick.append(check, also);
    tick.hidden = !also;
    body.append(words, note, ...(more ? [more] : []), tick, actions);
    box.append(body);
    // A click on the dimmed page around it is a no.
    box.addEventListener("click", (event) => event.target === box && box.close(""));
    return new Promise((resolve) => {
      box.addEventListener("close", () => {
        box.remove();
        resolve(box.returnValue === "ok" && (also ? { also: check.checked } : true));
      });
      document.body.append(box);
      box.showModal();
    });
  }
  // One question, then what a sidebar row stands for is deleted; the keys go to the row beside it.
  async function removeRow(row, path, id, words) {
    if (!(await confirmBox({ ...words, danger: true }))) return;
    const rows = [...$("side-chats").querySelectorAll(".side-chat")];
    const next = rows[rows.indexOf(row) + 1] || rows[rows.indexOf(row) - 1];
    try {
      await api(path, { id });
    } catch {
      // Not deleted: the list shows it as it is.
    }
    await loadChats();
    if (document.activeElement === document.body) (next?.querySelector(".side-chat-open") || $("side-main")).focus();
  }

  // A temporary chat, as ChatGPT's Temporary Chat and Claude's incognito chat start one beside the kept chats; one not
  // written in yet is opened again rather than another made.
  async function privateChat() {
    const blank = chats.find((chat) => !chat.title && chat.private);
    if (blank) return openChat(blank.id);
    let made;
    try {
      made = await api("chats", { private: true });
    } catch {
      return;
    }
    openMade(made);
  }
  function openMade(made) {
    chats = [made, ...chats.filter((chat) => chat.id !== made.id)];
    openChat(made.id);
    loadChats();
  }

  $("side-main").addEventListener("click", () => openChat(MAIN));
  $("side-search").addEventListener("click", () => search.show());
  $("side-settings").addEventListener("click", () => (current?.page === "setup" ? leaveSetup() : openSetup()));

  // ---- The rail: below 1000px, or folded by hand, the sidebar is a strip of marks;
  // opening it from there lays the whole sidebar over the page.
  let collapsed = false;
  // Only the person folds it.
  const railed = () => NARROW.matches || collapsed;
  const folded = () => railed() && !document.body.classList.contains("side-open");
  // What waits in a sidebar that shows nothing but its button.
  let away = "";
  function renderToggle() {
    const label = say(folded() ? "sideOpen" : "sideClose");
    const sign = TINY.matches && folded() ? away : "";
    const toggle = $("side-toggle");
    toggle.setAttribute("aria-label",
      [label, sign === "asking" && paI18n.t("petline.asked"), sign === "new" && say("unread")].filter(Boolean).join(" · "));
    toggle.title = folded() ? "" : label;
    toggle.dataset.tip = label;
    $("side-search").title = folded() ? "" : `${say("search")} (${/Mac/.test(navigator.platform) ? "⌘K" : "Ctrl+K"})`;
    badge($("side-toggle-badge"), sign);
  }
  function renderSideState() {
    const rail = railed();
    document.body.classList.toggle("side-rail", rail);
    // The person's own fold, which a wider window keeps.
    document.body.classList.toggle("side-folded", collapsed);
    if (!rail) document.body.classList.remove("side-open");
    // Under the sidebar laid over it the page takes no keys either, nor its bar.
    for (const under of document.querySelectorAll(".titlebar > :not(.window-controls), .stage")) under.inert = rail && !folded();
    $("side-toggle").setAttribute("aria-expanded", String(!folded()));
    hideTip();
    window.paSetup.place(folded());
    // A strip of marks has no room for a name being changed: it is kept as written.
    if (folded()) $("side").querySelector(".rename-input")?.blur();
    renderSide();
  }
  // Whether there was one to close.
  function closeDrawer(focusBack = false) {
    if (!document.body.classList.contains("side-open")) return false;
    document.body.classList.remove("side-open");
    for (const one of menus) one.closeMenu();
    const held = document.activeElement;
    renderSideState();
    // In a very small window what was pressed goes out of sight with the rest: the keys stay on the sidebar's button.
    if (focusBack || ($("side").contains(held) && !held.checkVisibility())) $("side-toggle").focus();
    return true;
  }
  function openDrawer() {
    document.body.classList.add("side-open");
    renderSideState();
    (current.page === "setup" ? $("side-sections").querySelector("[aria-current]") : $("side-main")).focus();
  }
  // What stands for a whole list on the rail: a press opens the sidebar there, the keys on the list's first row.
  // `draw(label, now)`: the list's name, and what one of it is at (`at`).
  function railMark(icon) {
    const node = button("side-item side-place", "", () => {
      openDrawer();
      let first = node;
      while (!first.matches(".side-chat-open")) first = first.querySelector(".side-chat-open") || first.nextElementSibling;
      first.closest(".side-group").scrollIntoView({ block: "nearest" });
      first.focus();
    });
    const slot = el("span", "side-slot");
    const sign = el("span", "run-badge");
    const name = el("span", "side-name");
    slot.append(svg(icon), sign);
    node.append(slot, name);
    return {
      node,
      draw(label, { run, line }) {
        node.dataset.tip = label;
        node.dataset.tipNote = line;
        name.textContent = [label, line].filter(Boolean).join(" · ");
        badge(sign, run);
      },
    };
  }
  $("side-toggle").addEventListener("click", () => {
    if (document.body.classList.contains("side-open")) {
      // Folded by hand on a wide window: opening from the rail unfolds it for good.
      if (!NARROW.matches) {
        collapsed = false;
        keep({ side: "open" });
      }
      closeDrawer();
    } else if (railed() && NARROW.matches) openDrawer();
    else {
      collapsed = !railed();
      keep({ side: collapsed ? "collapsed" : "open" });
      renderSideState();
    }
  });
  // F6 goes on round the parts of the window and Shift+F6 back, as in Windows' own apps: the sidebar and what is
  // open.
  function nextPart(back) {
    const seen = (nodes) => [...nodes].find((node) => node.checkVisibility({ visibilityProperty: true }));
    const stage = $(current.page === "setup" ? "setup-view" : "chat-view");
    const parts = [
      { node: $("side"), go: () => (seen($("side").querySelectorAll("[aria-current]")) || $("side-toggle")).focus() },
      { node: stage, go: () => seen(stage.querySelectorAll(
        "h1[tabindex], .chat-input, .reply-panel-close, .start-connect :is(input, button), .chat-error button"))?.focus() },
    ].filter(({ node }) => node.checkVisibility());
    // The bar, and keys that are nowhere, stand after what is open.
    const at = parts.findIndex(({ node }) => node.contains(document.activeElement));
    closeDrawer();
    parts.at((at < 0 ? parts.length - (back ? 1 : 0) : at + (back ? -1 : 1)) % parts.length).go();
  }
  $("side-scrim").addEventListener("click", () => closeDrawer());
  NARROW.addEventListener("change", renderSideState);
  TINY.addEventListener("change", renderToggle);
  // The name of a mark in the folded sidebar, and what it is at, beside it: one node on the page itself, which the
  // list's own scrolling cannot cut off.
  const tip = el("div", "side-tip");
  tip.setAttribute("aria-hidden", "true");
  tip.hidden = true;
  tip.append(el("span"), el("small"));
  document.body.append(tip);
  function showTip(node) {
    if (!node || !folded()) return hideTip();
    tip.firstChild.textContent = node.dataset.tip;
    tip.lastChild.textContent = node.dataset.tipNote || "";
    tip.hidden = false;
    const row = node.getBoundingClientRect();
    tip.style.top = `${row.top + row.height / 2 - tip.offsetHeight / 2}px`;
  }
  function hideTip() {
    if (tip.hidden) return;
    tip.hidden = true;
  }
  const tipped = (event) => event.target.closest("[data-tip]");
  $("side").addEventListener("mouseover", (event) => showTip(tipped(event)));
  $("side").addEventListener("mouseleave", hideTip);
  $("side").addEventListener("focusin", (event) => showTip(event.target.matches(":focus-visible") && tipped(event)));
  $("side").addEventListener("focusout", hideTip);
  $("side-chats").addEventListener("scroll", hideTip);
  document.addEventListener("keydown", (event) => {
    if (composing(event)) return;
    if (event.key === "Escape") {
      hideTip();
      // A dialog takes its own; what is closed here stops nothing else.
      if (document.querySelector("dialog[open]")) return;
      const list = menus.find((one) => one.menuOpen());
      if (list) list.closeMenu(true);
      else if (!closeDrawer(true)) return;
      event.preventDefault();
      return;
    }
    if (event.key === "F6" && ready && !document.querySelector("dialog[open]")) {
      event.preventDefault();
      return nextPart(event.shiftKey);
    }
    // A key typed while nothing takes text goes into the open chat's box, as chat apps have it.
    const typed = event.key.trim().length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey;
    const field = event.target.closest?.("input, textarea, select, [contenteditable]");
    if (typed && !field && !menus.some((one) => one.menuOpen()) && ready && current?.page === "chat" && !document.body.classList.contains("side-open"))
      views.get(current.chat)?.focus();
  });

  function renderText() {
    for (const node of document.querySelectorAll("[data-t]")) node.textContent = say(node.dataset.t);
    $("side").setAttribute("aria-label", say("nav"));
    $("side-settings").dataset.tip = say("settings");
    $("side-search").setAttribute("aria-label", say("search"));
    $("side-search").dataset.tip = say("search");
    for (const [id, key] of [
      ["window-minimize", "minimize"],
      ["window-close", "close"],
    ]) {
      $(id).setAttribute("aria-label", say(key));
      $(id).title = say(key);
    }
    renderSideState();
  }

  // ---- The window's bar: drawn by the page while the window has none of its own.
  function renderFrame() {
    document.body.classList.toggle("frameless", frame.frameless);
    document.body.classList.toggle("maximized", frame.frameless && frame.maximized);
    document.body.classList.toggle("behind", frame.frameless && !frame.front);
    $("window-controls").hidden = !frame.frameless;
    const key = frame.maximized ? "restore" : "maximize";
    $("window-maximize").setAttribute("aria-label", say(key));
    $("window-maximize").title = say(key);
  }

  // Asked when the page shows or takes the focus, and when window.py says the window changed
  // (maximized or restored, in front or behind another, the pet sent it somewhere, another figure): paFrame.
  async function loadFrame() {
    const was = faces.figure();
    try {
      const value = await api("window");
      const moved = String(value.figure || "") !== frame.figure;
      frame = {
        frameless: Boolean(value.frameless),
        maximized: Boolean(value.maximized),
        front: Boolean(value.front),
        figure: String(value.figure || ""),
        color: String(value.color || ""),
        goto: String(value.goto || ""),
      };
      // The window's figure moved (the pet's menu, a choice in Settings): it wins over one picked here before.
      if (moved) faces.pick(null);
    } catch {
      // In a browser tab, or before the page is let in: the window keeps its own bar.
    }
    renderFrame();
    if (faces.figure() !== was) faces.redraw();
    if (frame.goto && ready) follow(frame.goto);
    else if (frame.goto) waiting = frame.goto;
  }
  window.paFrame = loadFrame;
  async function windowDo(action) {
    try {
      const value = await api("window", { action });
      frame.frameless = Boolean(value.frameless);
      frame.maximized = Boolean(value.maximized);
      renderFrame();
    } catch {
      // The window is gone or will not do it: its bar stays as it was.
    }
  }
  $("window-minimize").addEventListener("click", () => windowDo("minimize"));
  $("window-maximize").addEventListener("click", () => windowDo(frame.maximized ? "restore" : "maximize"));
  $("window-close").addEventListener("click", () => windowDo("close"));
  // Double-clicking a title bar maximizes the window, as Windows' own does.
  $("titlebar").addEventListener("dblclick", (event) => {
    if (frame.frameless && !event.target.closest("button")) windowDo(frame.maximized ? "restore" : "maximize");
  });
  // The pet opens the window on a thing by showing it or bringing it forward; where to go is read then,
  // whether or not the window draws its own bar.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      clearTimeout(chatsTimer);
      clearTimeout(nowTimer);
    } else {
      loadFrame();
      if (ready) {
        reread();
        pollChats();
        pollNow();
      }
    }
    renderSide();
  });
  // A file let go anywhere but on a chat (chat.js takes files there) does nothing: without this the window
  // would try to open it, which the app refuses (window/winforms.py), and the pointer would promise a drop.
  // Text dragged within the page is left alone.
  for (const type of ["dragover", "drop"]) {
    window.addEventListener(type, (event) => {
      if (event.defaultPrevented || ![...(event.dataTransfer?.types || [])].includes("Files")) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "none";
    });
  }

  // Coming to the front, the app's own window, the small chat's too, hands focus to the first control it finds: a ring
  // nobody asked for. A button that gets focus in that moment lets it go, unless a key brought it: a Tab past the last
  // control comes round through the window, and what a key closes gives the focus back.
  // The control left when the window was left keeps it. So does what the page itself gives it: a choice among several
  // (the language just taken in Settings).
  let arrived = performance.now();
  let keyed = -Infinity;
  let left = null;
  document.addEventListener("keydown", () => (keyed = performance.now()), true);
  document.addEventListener("pointerdown", () => (keyed = -Infinity), true);
  document.addEventListener("visibilitychange", () => (arrived = performance.now()));
  document.addEventListener("focusin", (event) => {
    const own = frameKey || document.body.classList.contains("compact");
    if (own && keyed < arrived - 400 && performance.now() - arrived < 400 && event.target !== left
        && event.target.matches(':is(button:not([role="radio"]), a)')) event.target.blur();
  });
  window.addEventListener("blur", () => (left = document.activeElement));
  window.addEventListener("focus", () => {
    arrived = performance.now();
    loadFrame();
  });
  // window.py: a game or something full screen is in front (quiet), or went. Meanwhile the page
  // counts as hidden, here and in chat.js, so it asks nothing, as in the tray.
  let quietNow = false;
  const seenHidden = Object.getOwnPropertyDescriptor(Document.prototype, "hidden").get;
  Object.defineProperty(document, "hidden", { get: () => quietNow || seenHidden.call(document) });
  window.paQuiet = (on) => {
    if (on === quietNow) return;
    quietNow = on;
    document.dispatchEvent(new Event("visibilitychange"));
  };

  // A home with a model is set up: kept once, for what looks at it on the next start (welcome.settle_keeping).
  let kept = false;
  async function settled() {
    if (kept || !state?.configured) return;
    kept = true;
    try {
      if (!(await api("look")).toured) await api("look/toured", {});
    } catch {
      // Not kept: asked again at the next change.
      kept = false;
    }
  }

  // The sidebar and its pages, opening on the main chat, which connects a model where there is none (start.js).
  function enter() {
    ready = true;
    $("side-avatar").prepend(ctx.face("who-face"));
    const goto = waiting;
    waiting = "";
    follow(goto);
    pollChats();
    pollNow();
    settled();
  }

  (async () => {
    // First, and not waited for: a frameless window needs its buttons whatever else loads.
    loadFrame();
    try {
      state = await api("state");
    } catch {
      // The pages say for themselves what they cannot reach.
    }
    const was = state?.page || {};
    read = Math.max(read, was.read || 0);
    collapsed = was.side === "collapsed";
    wasKnown(was);
    // Back where a change of language left it.
    waiting = sessionStorage.getItem("mibo-goto") || waiting;
    sessionStorage.removeItem("mibo-goto");
    // The character is known now: the page takes its colour and its faces.
    faces.redraw();
    renderText();
    renderFrame();
    document.body.classList.remove("starting");
    enter();
  })();
})();
