"use strict";
// The pill at the top of the screen (window/pill.py): at work a few words of the task and Stop, and pressed or typed at a
// line to type to it in; opened by the person's keys, that line alone. An answer or a question hangs under it as a bubble. It
// is another view of a chat: a question here is the chat's own (safety/cardwait.py), answered once, and what is typed here
// joins the chat.
//
// The window tells it how the run stands (`paPill.at`); the rest it reads from the chat. It tells the window what of it
// the page draws, which alone takes the pointer (`shape`).
window.paPill = (() => {
  const { I, el, button, svg, api, file, pressHeaders, composing, fault, rove, files: { LIMITS, charsOf, base64Of, sendable, PICTURES } } =
    window.paKit;
  const MAIN = "main";
  // [own choices] How often the chat is looked at while something is under way; how long an answer stays, at least and for
  // each of its words, and the words of a run that ended with nothing to read; how long an empty line stays open at work.
  const LOOK_MS = 900;
  const STAYS_MS = 4000;
  const WORD_MS = 300;
  const DONE_MS = 3000;
  const FOLD_MS = 5000;
  // Two presses of Esc within this stop the run (desk/strip.py TWICE_S).
  const TWICE_MS = 1000;
  // The mouse went this far with the button down, device px: the pill was moved, not pressed (window/pill.py MOVED).
  const MOVED = 4;
  // How far beyond what is drawn the window shows its shadow (pill.css --pill-shadow), CSS px.
  const SHADOW = 7;
  // This many lines of a question's facts stand here, the rest in the chat.
  const LINES = 4;
  // [own choice] A question stands this long before its yes takes a press.
  const MEANT_MS = 700;
  // [own choice] The words' room at work, CSS px, where its own words need no more.
  const ROOM = 160;
  const MARK = '<rect class="visor" x="2.6" y="6" width="18.8" height="12.2" rx="6.1"/><g class="eyes">'
    + '<rect class="eye" x="7.3" y="9.3" width="2.7" height="5.5" rx="1.35"/><rect class="eye" x="14" y="9.3" width="2.7" height="5.5" rx="1.35"/>'
    + '<path class="arc" d="M6.7 13.2q2-3.3 4 0M13.3 13.2q2-3.3 4 0"/></g>';
  const EYES = { type: "words", work: "work", show: "work", turn: "work", ask: "wide", paused: "half", stopped: "half" };

  const fragment = new URLSearchParams(location.hash.slice(1));
  for (const [name, key] of [["token", "mibo-setup-token"], ["press", "mibo-press"]])
    if (fragment.get(name)) sessionStorage.setItem(key, fragment.get(name));
  if (fragment.has("token")) history.replaceState(null, "", location.pathname);

  const [pill, mark, words, shot, input, resume, end, bubble, menu] =
    ["pill", "mark", "words", "picture", "input", "go", "stop", "bubble", "menu"].map((id) => document.getElementById(id));
  const body = document.body;
  const say = (key) => paI18n.t(`pill.${key}`);
  const own = (path, value, options = {}) => api(path, value, { ...options, own: true });
  const app = () => window.pywebview?.api;
  const pasted = window.paPasted.attach(input);
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  // How the run stands as the window last told it: {n, on, doing, halted, rests, busy, yours, reply, chat, home, status}; `on` is
  // "work", "turn" once the work is over and the character writes its reply, and "" for none.
  let run = { n: 0, on: "" };
  let chat = MAIN;
  // The question that waits in the chat; a message of the person's from here on its way, and whether the turn under way is
  // its; how the last one ended, "done", "ended" (its reply says how), "stopped" or "unfinished", while its words stand; what the
  // bubble says: {node, stays}.
  let ask = null;
  let sending = null;
  let mine = false;
  let ended = "";
  let note = null;
  // Whether the line to type in was asked for at work, by a press, a letter or the keys, and when it was last used.
  let opened = false;
  let used = 0;
  // The newest message this has shown an answer up to, and from where the chat is read.
  let shown = 0;
  let base = null;
  // Which coming up of the window this is, as it last told (window/pill.py `came`).
  let came = 0;
  // What the character does with no program in use (activity.js).
  let doing = "";
  // A picture that goes with the message being typed: {name, label, data}; and whether the window in front can be pictured.
  let held = null;
  let pictured = false;

  const working = () => run.on === "work";
  // It shows them a place; or a drawing of its stands on the screen (`drawing`), which is nothing under way.
  const showing = () => run.on === "show";
  const under = () => Boolean((run.on && !run.drawing) || sending);
  // The question stands here but where they are in the app's own window, which shows it too (`home`).
  const asks = () => Boolean(ask) && !run.home;
  function view() {
    if (asks()) return "ask";
    if (working()) return run.halted || "work";
    if (showing() && !(run.drawing && sending)) return "show";
    if (under()) return "turn";
    return ended ? "done" : "type";
  }
  const typing = () => view() === "type" || (opened && document.hasFocus());

  // ---- Its mark: Mibo's visor, whose eyes tell how it stands; any other character's face
  let state = null;
  let shows = {};
  const picture = (path) => file(path, "blob").then((blob) => URL.createObjectURL(blob));
  const faces = window.paFaces({ picture, state: () => state, shown: () => shows });
  async function readMark() {
    [state, shows] = await Promise.all([own("state"), own("window")]);
    faces.redraw();
    const painted = faces.figure() !== "mibo" || (state.avatar === "own" && state.ownAvatar);
    mark.replaceChildren(painted ? faces.node("pa-face") : svg(MARK));
  }

  // ---- What stands on it
  let moving = null;
  function paint() {
    const wide = pill.offsetWidth;
    moving?.cancel();
    const now = view();
    const line = typing();
    body.dataset.view = now;
    body.dataset.eyes = line ? "words" : now === "done" ? ({ done: "glad", ended: "words" }[ended] || "half") : EYES[now];
    body.classList.toggle("line", line);
    words.textContent = {
      type: "", show: "", work: run.doing || say("working"), ask: run.doing || say("working"), turn: doing || paI18n.words("app").now.answering,
      paused: run.yours ? paI18n.t("pill.yours", { what: run.doing }) : say(run.rests ? "rests" : "paused"), stopped: paI18n.t("using.stopping"),
      done: ended && say(ended),
    }[now];
    // A pause that goes on by itself says so in place of Continue; why it paused is said on hover and aloud. On their turn
    // (desk/strip.py YOURS) Continue stands, and it also goes on once the page has moved on.
    const why = now === "paused" ? say(run.yours ? "yoursWhy" : run.busy ? "busy" : "changed") : "";
    resume.hidden = !(now === "show" || (now === "paused" && !run.rests)) || line;
    resume.textContent = now !== "show" ? paI18n.t("using.go") : say(run.drawing ? "wipe" : "finish");
    // A hand on its way to Stop pauses the run: the words have room for the pause's own in this language and font, and Continue
    // takes its room from them, so that Stop stays where it was.
    const room = Math.max(ROOM, across(words, say("rests")), across(words, say("paused")) + across(resume, paI18n.t("using.go")));
    pill.style.setProperty("--room", `${Math.ceil(room)}px`);
    pill.style.setProperty("--key", `${resume.getBoundingClientRect().width}px`);
    words.title = [words.scrollWidth > words.clientWidth ? words.textContent : "", why].filter(Boolean).join("\n");
    // Stop stands for as long as anything is under way.
    end.hidden = !under();
    shot.hidden = !held || !line;
    input.placeholder = say(ask ? "reply" : "ask");
    input.setAttribute("aria-label", input.placeholder);
    if (line) pill.style.minWidth = "";
    paintBubble();
    // Not each step of it.
    tell({ work: say("working"), show: run.doing, paused: `${words.textContent}\n${why}`, stopped: words.textContent, done: words.textContent }[now] || "");
    grow(wide);
    folding();
  }
  // How wide `text` stands in `node`, with its padding.
  const ruler = document.createElement("canvas").getContext("2d");
  function across(node, text) {
    const style = getComputedStyle(node);
    ruler.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    return ruler.measureText(text).width + parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
  }
  // From one width to the other; the window is told the wider at once, so that nothing of it is cut off (`shape`).
  let widest = 0;
  function grow(from) {
    const to = pill.offsetWidth;
    widest = to;
    if (!from || from === to || calm() || body.classList.contains("away")) return;
    widest = Math.max(from, to);
    moving = pill.animate([{ minWidth: 0, width: `${from}px` }, { minWidth: 0, width: `${to}px` }], { duration: 220, easing: "cubic-bezier(.2, 0, 0, 1)" });
    moving.onfinish = () => (widest = 0);
  }
  // Under the pointer it grows no narrower, so that Stop does not move away from it.
  pill.addEventListener("pointerenter", () => {
    if (!typing()) pill.style.minWidth = `${pill.offsetWidth}px`;
  });
  pill.addEventListener("pointerleave", () => (pill.style.minWidth = ""));

  // What a screen reader is told: the window has seldom the focus, so it says it itself (pill.py speak). How it stands, once
  // each time that changes.
  const voice = (text) => text && app()?.speak(text);
  let told = "";
  function tell(text) {
    if (text !== told) voice(text);
    told = text;
  }

  // ---- The bubble under it: the question that waits, else what there is to read
  let drawn = "";
  function paintBubble() {
    const here = asks();
    const key = here ? `${ask.id} ${ask.state}` : "";
    if (here && drawn !== key) drawAsk();
    else if (!here && note && bubble.firstChild !== note.node) bubble.replaceChildren(note.node);
    drawn = key;
    bubble.classList.toggle("asking", here);
    if (here) bubble.setAttribute("role", "alertdialog");
    else bubble.removeAttribute("role");
    bubble.hidden = !here && !note;
  }
  // A question of a step: what, and why or what it costs; its facts where it has some; and two buttons. Only a press
  // presses them: Enter sends what is in the line, and nothing else. An ordinary question is answered by words
  // (cardwait.answer), so its button says one for them.
  function drawAsk() {
    [stood, moved, rested] = [performance.now(), false, null];
    const { question, cost } = window.paActivity.saidOf(ask.text, ask);
    const { quote, lines = [], review, ...more } = ask.detail || {};
    const why = cost || review || "";
    const facts = [...(lines.length ? [window.paActivity.askLines(lines.slice(0, LINES))] : []), ...window.paActivity.command(ask),
      ...(quote ? [el("blockquote", "", quote)] : [])];
    const rest = ask.always || ask.once || lines.length > LINES || Object.keys(more).some((name) => !["command", "window"].includes(name));
    const card = ask.tier === "card";
    const press = (cls, label, does) => {
      const node = button(`pill-choice ${cls}`, label, does);
      node.disabled = ask.state === "answering";
      return node;
    };
    const go = paI18n.t("using.go");
    const choices = el("div", "pill-choices");
    choices.append(...(rest ? [button("pill-more", paI18n.t("ask.more"), full)] : []),
      press("", card ? ask.decline : paI18n.t("ask.decline"), () => answer("", "no")),
      card ? press("yes", ask.act, (event) => meant(event) && answer("", "yes")) : press("yes", go, (event) => meant(event) && answer(go)));
    const box = el("div", "pill-facts");
    box.append(...facts);
    bubble.replaceChildren(el("strong", "", question), ...(why ? [el("p", "pill-why", why)] : []), ...(facts.length ? [box] : []), choices);
    bubble.setAttribute("aria-label", question);
    if (ask.state === "waiting") voice([question, why].filter(Boolean).join("\n"));
  }
  // The question may come up under a mouse that is clicking in another program: its yes is pressed by one that moved since, and by
  // nothing in its first moment.
  let [stood, moved, rested] = [0, false, null];
  addEventListener("pointermove", ({ screenX, screenY, timeStamp }) => {
    if (!rested && timeStamp - stood < MEANT_MS) rested = [screenX, screenY];
    else moved ||= !rested || Math.hypot(screenX - rested[0], screenY - rested[1]) * devicePixelRatio >= MOVED;
  }, true);
  const meant = (event) => event.timeStamp - stood >= MEANT_MS && (moved || event.pointerType !== "mouse");
  async function answer(text, choice = null, spans = []) {
    const asked = ask;
    const typed = Boolean(text) && text === input.value;
    ask = { ...asked, state: "answering" };
    paint();
    const taken = await fetch("/api/confirm", { method: "POST", credentials: "same-origin", headers: pressHeaders(),
      body: JSON.stringify(choice ? { id: asked.id, choice } : { id: asked.id, text, pasted: spans }) })
      .then((response) => response.json()).catch(() => ({}));
    if (!("ok" in taken)) {
      // Not taken by the app: the question still waits, and so do their words.
      ask = asked;
      return paint();
    }
    ask = null;
    if (typed) empty();
    fold();
    // Words that were not a yes are a message of their own, answered once the reply under way has ended; so is what was
    // typed under a question that no longer waited.
    if (text && !(taken.ok && taken.yes)) message(text, spans, taken.ok ? { answering: taken.seq } : {});
    look();
  }

  // `node` under the pill until its `text` was read; `stays`: until the person puts it away.
  let leaving = 0;
  function show(node, stays = false, text = node.textContent) {
    note = { node, stays };
    const count = [...new Intl.Segmenter(paI18n.locale, { granularity: "word" }).segment(text)].filter((one) => one.isWordLike).length;
    leave(Math.max(STAYS_MS, count * WORD_MS));
    paint();
    bubble.scrollTop = 0;
  }
  // After `after` ms what stands goes, and with nothing under way the pill too; not from under the pointer, nor with
  // something typed.
  function leave(after) {
    clearTimeout(leaving);
    leaving = setTimeout(() => {
      if (note?.stays || ask) return;
      if (pill.matches(":hover") || bubble.matches(":hover") || !menu.hidden || (typing() && input.value)) return leave(LOOK_MS);
      // A line opened since stays, and the key beside a drawing.
      if (!under() && !opened && !showing()) return close();
      note = null;
      paint();
    }, after);
  }
  const plain = (text) => el("div", "", text);

  // ---- The line to type in
  function openLine() {
    opened = true;
    used = performance.now();
    if (!under() && !ask) ended = "";
    paint();
    input.focus();
  }
  // Put aside, its words kept: the program before it has the keys again.
  function fold() {
    opened = false;
    if (document.hasFocus()) app()?.back();
    paint();
  }
  let toFold = 0;
  function folding() {
    clearTimeout(toFold);
    if (opened && !input.value && !held && view() !== "type") toFold = setTimeout(fold, Math.max(0, FOLD_MS - (performance.now() - used)));
  }
  function empty() {
    input.value = "";
    held = null;
    input.dispatchEvent(new Event("input"));
  }
  input.addEventListener("input", () => {
    used = performance.now();
    folding();
  });
  addEventListener("focus", () => {
    paint();
    if (typing()) input.focus();
  });
  addEventListener("blur", () => {
    opened = false;
    paint();
  });
  // Pressed anywhere but on a button it is the line to type in; once the work is done, the chat. Moved, it is neither.
  let from = [0, 0];
  const others = (event) => event.target.closest(".pill-line, .pill-key, .pill-stop");
  pill.addEventListener("pointerdown", (event) => {
    from = [event.screenX, event.screenY];
    if (event.button === 0 && !others(event)) app()?.drag();
  });
  pill.addEventListener("click", (event) => {
    if (others(event)) return;
    if (event.detail && Math.hypot(event.screenX - from[0], event.screenY - from[1]) * devicePixelRatio >= MOVED) {
      if (!typing()) fold();
    } else if (view() === "done") full();
    else openLine();
  });
  input.addEventListener("keydown", (event) => {
    if (composing(event)) return;
    if (event.key === "ArrowDown" && !input.value) {
      event.preventDefault();
      openMenu();
    }
    if (event.key !== "Enter" || event.shiftKey) return;
    event.preventDefault();
    submit();
  });
  let escaped = -Infinity;
  document.addEventListener("keydown", (event) => {
    if (composing(event)) return;
    if (event.key === "Escape") {
      event.preventDefault();
      if (!menu.hidden) return shutMenu();
      if (under() && event.timeStamp - escaped < TWICE_MS) return stop();
      escaped = event.timeStamp;
      return under() || ask ? fold() : close();
    }
    // Typed at, it is the line: the letter goes into it. A button that has the focus keeps its own keys.
    const letter = event.key.length === 1 && !event.ctrlKey && !event.metaKey && !(event.key === " " && document.activeElement !== body);
    if (letter && menu.hidden && !typing()) openLine();
  });
  input.addEventListener("paste", async (event) => {
    const found = [...event.clipboardData.files].find((one) => PICTURES.has(one.type));
    if (!found || event.clipboardData.types.includes("text/plain")) return;
    event.preventDefault();
    hold("clipPicture", "clipPictureName", await base64Of(await sendable(found)));
  });
  function hold(label, name, data) {
    held = { label: paI18n.t(`plus.${label}`), name: paI18n.t(`plus.${name}`), data };
    shot.replaceChildren(el("span", "", held.label), svg(I.x));
    shot.title = paI18n.t("plus.remove", { what: held.label });
    shot.setAttribute("aria-label", shot.title);
    openLine();
  }
  shot.addEventListener("click", () => {
    held = null;
    openLine();
  });

  function submit() {
    const text = input.value;
    if (charsOf(text) > LIMITS.text || !(text.trim() || held)) return;
    if (ask) {
      if (ask.state === "waiting" && text.trim()) answer(text, null, pasted.spans());
    } else if (working() && !held) add(text);
    else message(text, pasted.spans());
  }
  // To the run under way: it goes on, and its answer comes back in the bubble.
  async function add(text) {
    const spans = pasted.spans();
    empty();
    fold();
    show(plain(say("got")));
    const taken = await own("programs/say", { text, pasted: spans }).catch(() => ({ ok: false }));
    if (!taken.ok) message(text, spans);
  }
  async function message(text, spans, answering = {}) {
    const sent = (sending = { mark: `${Date.now()}-${Math.random()}` });
    const typed = text === input.value;
    const took = typed ? held : null;
    if (typed) empty();
    [mine, opened, note, ended] = [true, false, null, ""];
    paint();
    look();
    try {
      const value = await own("chat", { text, pasted: spans, chat, mark: sent.mark,
        attachments: took ? [{ kind: "picture", name: took.name, data: took.data }] : [], ...answering });
      if (sending !== sent) return;
      sending = null;
      // A run it went into tells how it went itself (`finish`).
      if (!run.on && value.last > shown) answered(value.stopped ? "stopped" : "done", value);
    } catch (error) {
      if (sending !== sent) return;
      sending = null;
      if (typed && !input.value) [input.value, held] = [text, took];
      ended = document.hasFocus() ? "" : "unfinished";
      const codes = paI18n.words("chat");
      const failed = plain(String(codes[error.message] || codes.generic).replaceAll("{name}", state?.name || "Mibo"));
      voice(failed.textContent);
      failed.append(footer());
      show(failed, true);
    }
    paint();
  }

  // ---- What the chat says of it
  let looking = 0;
  const read = (after, sent = "") => own(`chat/history?chat=${encodeURIComponent(chat)}&after=${after}${sent && `&mark=${sent}`}`);
  async function look() {
    clearTimeout(looking);
    try {
      base ??= Math.max(0, (await read(2 ** 30)).last - 8);
      const value = await read(base, sending?.mark);
      const waits = value.messages.findLast((one) => one.ask?.state === "waiting");
      if (!waits) ask = ask?.state === "answering" ? ask : null;
      else if (ask?.id !== waits.ask.id) ask = { ...waits.ask, text: waits.text };
      doing = value.doing ? window.paActivity.live(row, value.doing) : "";
      paint();
    } catch (error) {
      fault(error);
    }
    watch();
  }
  function watch() {
    clearTimeout(looking);
    if (under() || ask) looking = setTimeout(look, LOOK_MS);
  }
  // activity.js words a step on a row of the chat; this one is drawn nowhere.
  const row = el("div");
  row.append(el("span", "doing"));
  function footer() {
    const foot = el("div", "pill-choices");
    foot.append(button("pill-more", paI18n.t("compact.full"), full));
    return foot;
  }
  // How the turn ended, from its last words. Asked from here they are read here, whole; else the chat has them, and their first
  // sentence stands here, with the way to the rest: the app's window is behind the page they are looking at.
  function answered(status, value) {
    // The message and the run both tell the end of one turn: read under it already, the answer stays.
    if (note && value.last <= shown) return;
    const since = value.messages.findLastIndex((one) => one.role === "user");
    const said = value.messages.slice(since + 1).filter((one) => one.role !== "user" && one.text && !one.ask && !one.meanwhile)
      .map((one) => one.text).join("\n\n");
    shown = Math.max(shown, value.last || 0);
    const ok = ["done", "ended", "unchanged", "looked"].includes(status);
    const whole = mine;
    // Asked from here and still here, they can go on at once.
    ended = whole && ok && document.hasFocus() ? "" : ok ? (status === "ended" ? status : "done") : status === "stopped" ? "stopped" : "unfinished";
    [note, mine] = [null, false];
    if (!said || status === "stopped") return leave(DONE_MS);
    const node = window.paChatText.sayNode(said, { chat, api: own, picture, grew() {}, goOn() {}, go: full }, (key) => paI18n.t(`chat.${key}`));
    const [first = ""] = [...new Intl.Segmenter(paI18n.locale, { granularity: "sentence" }).segment(node.textContent.trim())].map((one) => one.segment.trim());
    const all = el("div");
    all.append(whole ? node : plain(first), footer());
    show(all, !ok, whole ? node.textContent : first);
    voice(first);
  }

  // ---- Stop, away, the whole window
  function stop() {
    if (working() || showing()) app()?.stop();
    else own("chat/stop", { chat }).catch(fault);
  }
  end.addEventListener("click", () => {
    stop();
    fold();
  });
  resume.addEventListener("click", () => {
    app()?.go();
    fold();
  });
  function close() {
    body.classList.add("away");
    setTimeout(() => {
      if (!body.classList.contains("away")) return;
      [note, ended, chat, base] = [null, "", MAIN, null];
      shutMenu();
      paint();
      app()?.away(came);
    }, calm() ? 0 : 200);
  }
  function full() {
    const [draft, spans] = [input.value, pasted.kept()];
    if (draft) empty();
    app()?.full({ goto: chat === MAIN ? "chat" : `chat/${chat}`, draft, pasted: spans });
    if (!under() && !ask) close();
  }

  // ---- Its menu, by the other mouse button or, from the empty line, the arrow down
  function shutMenu() {
    menu.hidden = true;
    menu.replaceChildren();
    if (typing()) input.focus();
  }
  function openMenu(at = null) {
    const item = (label, does) => {
      const node = button("", label, () => {
        shutMenu();
        does();
      });
      node.setAttribute("role", "menuitem");
      return node;
    };
    const hidden = body.classList.contains("nomark");
    const add = () => own("compose/window", {}).then((found) => hold("window", "shotName", found.picture)).catch(fault);
    menu.replaceChildren(
      ...(view() === "type" && pictured && !held ? [item(paI18n.t("plus.offer", { what: paI18n.t("plus.window") }), add)] : []),
      item(paI18n.t("compact.full"), full),
      item(say(hidden ? "showMark" : "hideMark"), () => {
        body.classList.toggle("nomark", !hidden);
        app()?.mark(hidden);
      }),
      item(say("middle"), () => app()?.middle()),
      ...(under() ? [item(paI18n.t("using.stop"), stop)] : []),
    );
    menu.hidden = false;
    const { left, top, bottom } = pill.getBoundingClientRect();
    menu.style.left = `${Math.min(at ?? left, innerWidth - menu.offsetWidth - SHADOW)}px`;
    menu.style.top = `${body.classList.contains("low") ? top - menu.offsetHeight - 6 : bottom + 6}px`;
    menu.firstChild.focus({ focusVisible: at === null });
  }
  pill.addEventListener("contextmenu", (event) => {
    if (event.target === input && !getSelection().isCollapsed) return;
    event.preventDefault();
    openMenu(event.button === 2 ? event.clientX : null);
  });
  rove(menu, () => [...menu.children]);
  document.addEventListener("pointerdown", (event) => menu.hidden || menu.contains(event.target) || shutMenu(), true);

  // ---- What of the page the window shows and gives the pointer, each part with its shadow
  let cut = "";
  function shape() {
    const parts = [];
    const add = (node, corner, wide = 0) => {
      const { left, top, width, height } = node.getBoundingClientRect();
      const by = SHADOW + Math.max(0, (wide - width) / 2);
      parts.push([left - by, top - SHADOW, width + 2 * by, height + 2 * SHADOW, corner + SHADOW]);
    };
    if (!body.classList.contains("away")) {
      add(pill, 18, widest);
      if (!bubble.hidden) add(bubble, 16);
      if (!menu.hidden) add(menu, 14);
    }
    const key = JSON.stringify([parts, devicePixelRatio]);
    if (key === cut) return;
    cut = key;
    app().shape(parts, devicePixelRatio);
  }
  (function each() {
    // pywebview's own script comes a little after the page's.
    if (app()?.shape) shape();
    requestAnimationFrame(each);
  })();

  // ---- Its language: changed in another window, or while this one was out of sight. Never by starting again, which would
  // lose what it was just opened for.
  function label() {
    resume.textContent = paI18n.t("using.go");
    end.title = `${paI18n.t("using.stop")} (${say("keys")})`;
    end.setAttribute("aria-label", paI18n.t("using.stop"));
  }
  async function follows(lang) {
    if (lang === paI18n.lang) return;
    await paI18n.use(lang);
    drawn = "";
    label();
    paint();
  }

  // ---- What the window tells
  const low = (on) => body.classList.toggle("low", on);
  function place(now) {
    came = now.came;
    body.classList.remove("away");
    body.classList.toggle("nomark", !now.mark);
    low(now.low);
    follows(now.lang).catch(fault);
  }
  function at(now) {
    if (now.n < run.n) return;
    const before = run;
    const writes = typing() && Boolean(input.value) && document.hasFocus();
    place(now);
    if (now.on === "over") {
      run = { n: now.n, on: "" };
      // A drawing was wiped: there is nothing more to say.
      if (now.status === "wiped") return under() || opened || ask ? paint() : close();
      return finish(now);
    }
    run = now;
    if (now.on !== "turn" && now.chat && now.chat !== chat) [chat, base] = [now.chat, null];
    if (now.on === "work" && before.on !== "work") {
      // What they are writing stays under their hands; an empty line comes back with the next letter.
      [note, ended, opened] = [null, "", writes];
      used = performance.now();
      look();
    }
    if (now.reply?.[0] && now.reply[0] !== before.reply?.[0]) {
      show(plain(now.reply[1]));
      voice(now.reply[1]);
    }
    paint();
  }
  async function finish({ status }) {
    ask = null;
    answered(status, await read(base ?? 0).catch(() => ({ messages: [] })));
    paint();
    watch();
  }
  // Opened by the person's keys.
  async function open(now) {
    place(now);
    openLine();
    pictured = await own("compose").then((found) => found.window, () => false);
  }
  // The keys pressed in it: it goes, and on its way out it stays.
  function press(now) {
    if (body.classList.contains("away")) return open(now);
    came = now.came;
    close();
  }
  // Another window came in front: with nothing to say it goes, its words kept.
  function left() {
    if (view() !== "type") return;
    if (!note) return close();
    ended = note.stays ? "unfinished" : "done";
    paint();
  }

  window.paChats = () => (under() || ask) && look();
  window.paFrame = () => readMark().catch(fault);
  window.paFollows = (lang) => follows(lang).catch(fault);
  label();
  paint();
  input.focus();
  window.paFrame();

  return { at, open, press, close, left, low };
})();
