"use strict";
// What the character did for a reply, as one component for every kind of step. While it works: one quiet live
// line where the typing dots are. When done: one sentence above the reply saying what happened, with the time
// taken, that opens to a line a step, its reasoning first (a plain title and the detail that matters; a line that holds
// more, as raw key presses or a command, opens to it); and under the reply a word for its sources, which
// lists them in the panel beside the chat. Steps come as chat.js stores them ({ tool, what, out, cmd, status, ... }, app/welcome.py `_entry`);
// a kind not known here shows by its own words while it is under way, and is left out once it is done.
window.paActivity = (() => {
  const { I, el, svg, button, anchor, hostOf, fill, pressHeaders, toBox, outRow, goes } = window.paKit;
  // A word under a reply that opens or does something (activity.css .act-word), an icon before it or none.
  function word(className, icon, label, run) {
    const node = button(`act-word ${className}`, "", run);
    node.append(...[icon && svg(icon), el("span", "", label)].filter(Boolean));
    return node;
  }
  // Lucide-style strokes, one per kind.
  const ICONS = {
    search: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
    read: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
    pick: '<path d="M12 3.5l2 5.6 5.9.3-4.6 3.7 1.6 5.7L12 15.5l-4.9 3.3 1.6-5.7-4.6-3.7 5.9-.3z"/>',
    recall: '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3.5V8h4.5M12 7.5V12l3 2"/>',
    look: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    pages: '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3.5V8h4.5M12 7.5V12l3 2"/>',
    operate: '<path d="M4.5 4.5l6.4 15.4 2.3-6.7 6.7-2.3z"/>',
    desk: window.paKit.I.desk,
    shell: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="m7.5 10 2.5 2-2.5 2M12.5 14.5h4"/>',
    write: '<path d="M12 3v3.5M12 17.5V21M3 12h3.5M17.5 12H21M5.6 5.6l2.5 2.5M15.9 15.9l2.5 2.5M5.6 18.4l2.5-2.5M15.9 8.1l2.5-2.5"/>',
    limited: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    reconnect: '<path d="M4.5 10.5a11 11 0 0 1 15 0M7.5 13.7a6.6 6.6 0 0 1 9 0"/><circle cx="12" cy="17.8" r="1.2"/>',
    character: '<circle cx="12" cy="8" r="4"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>',
    skill: '<path d="M6 3.5h8.5L19 8v11.5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z"/><path d="M14 3.5V8h5M8.5 12.5h7M8.5 16h4.5"/>',
    mcp: '<path d="M14.7 6.3a4 4 0 0 0-5.2 5.2l-5 5a1.5 1.5 0 0 0 2.1 2.1l5-5a4 4 0 0 0 5.2-5.2l-2.4 2.4-2.1-.4-.4-2.1z"/>',
    helper: '<circle cx="9" cy="8" r="3.2"/><path d="M3 20v-1a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v1M16.5 4.8a3.2 3.2 0 0 1 0 6.4M21 20v-1a5 5 0 0 0-3.5-4.8"/>',
    chats: '<path d="M14 9a2 2 0 0 1-2 2H6l-4 4V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2z"/><path d="M18 9h2a2 2 0 0 1 2 2v11l-4-4h-6a2 2 0 0 1-2-2v-1"/>',
    other: '<circle cx="12" cy="12" r="2.5"/>',
  };
  const kindOf = (step) => (ICONS[step?.tool] ? step.tool : "other");
  // Steps of these are said by the words of their record.
  const OWN_WORDS = new Set(["plan", "skill_kept", "mcp_page"]);
  const NOT_TOLD = new Set(["write", "recall", "other"]);
  const OK = new Set(["", "done", "ok", "confirmed", "unchanged", "seen", "shown"]);
  // A program step's program and task: its own fields (desk/tool.py, engine/surface.py), else its "program: task" as 0.4.x
  // kept it and the waiting row still says it. The window in front has no program: the page says it by its own words.
  const programOf = (step) => {
    if (Array.isArray(step.program)) return [paI18n.list(step.program), String(step.task || "")];
    const what = String(step.what || "");
    const at = what.search(/[\uFF1A:]\s?/);
    const [program, task] = at >= 0 ? [what.slice(0, at).trim(), what.slice(at + 1).trim()] : [what, ""];
    return [program === paI18n.t("steplog.desk.front") ? "" : program, task];
  };
  function clock(seconds, w) {
    const s = Math.max(1, Math.round(seconds));
    if (s < 60) return fill(w.seconds, { s });
    return fill(s % 60 ? w.minutes : w.wholeMinutes, { m: Math.floor(s / 60), s: s % 60 });
  }

  // ---- While it works
  // How long a step has run: said by the service every few seconds, counted on here each second between.
  const ticks = new WeakMap();
  function tick(row, node, seconds, w) {
    clearInterval(ticks.get(row));
    if (!node) return;
    const from = performance.now() - seconds * 1000;
    const say = () => {
      if (!node.isConnected) return clearInterval(ticks.get(row));
      node.textContent = fill(w.elapsed, { t: clock((performance.now() - from) / 1000, w) });
    };
    say();
    ticks.set(row, setInterval(say, 1000));
  }

  // The waiting row (chatthread.js typingRow): its dots give way to the step under way, its icon and words.
  function live(row, step) {
    const label = row?.querySelector(".doing");
    if (!label) return "";
    const w = paI18n.words("activity");
    tick(row, null);
    row.querySelector(".act-live-icon")?.remove();
    // Before any step the reply is being written: the dots themselves. A round after a step is thinking, a step
    // that ended between two looks included (`after`); so is a first round long enough to be timed (`seconds`),
    // which says how long it has been.
    if (step?.after) row.dataset.stepped = "1";
    if (!step || (step.tool === "write" && !row.dataset.stepped && step.seconds == null)) {
      label.textContent = "";
      return "";
    }
    const kind = kindOf(step);
    if (kind !== "write" && kind !== "recall") row.dataset.stepped = "1";
    const what = String(step.what || "");
    let head = w.live[kind] || w.live.other;
    let detail = kind === "recall" || kind === "write" ? "" : what;
    if (kind === "desk") {
      const [program, task] = programOf(step);
      head = program ? fill(head, { program }) : w.live.other;
      detail = task;
    }
    if (!w.live[kind] && what) [head, detail] = [what, ""];
    // A command is said by what it does (shell/words.py), a sentence of its own in the page's language
    // (i18n.step_lang), with the last line it printed.
    if (kind === "shell") [head, detail] = [what || head, step.last || ""];
    // A step a helper takes says whose it is before its own words.
    if (step.helper) detail = detail ? `${step.helper} · ${detail}` : String(step.helper);
    const time = step.seconds == null ? null : el("span", "act-live-time");
    const said = detail ? el("span", kind === "shell" ? "act-live-print" : "act-live-what", detail) : null;
    // What a command printed last stands under the line, any other detail in it.
    label.replaceChildren(...[el("span", "act-live-head", head), ...(kind === "shell" ? [time, said] : [said, time])].filter(Boolean));
    label.before(svg(ICONS[kind], "i act-live-icon"));
    tick(row, time, step.seconds, w);
    if (kind === "shell") return head;
    return detail ? paI18n.t("steplog.liveLine", { head, detail }) : head;
  }

  // ---- When done: the sentence, and the timeline it opens to
  function sentence(trace, w) {
    const count = (tool) => trace.filter((step) => step.tool === tool).length;
    const parts = [];
    const searches = count("search"),
      reads = count("read");
    if (searches && reads) parts.push(paI18n.t("activity.searchedRead", { count: reads }));
    else if (searches) parts.push(w.searched);
    else if (reads) parts.push(paI18n.t("activity.readPages", { count: reads }));
    if (count("pick")) parts.push(w.picked);
    if (count("look")) parts.push(w.looked);
    if (count("pages")) parts.push(w.paged);
    if (count("chats")) parts.push(w.chatsSearched);
    for (const step of trace) {
      const status = String(step.status || "");
      if (step.tool === "operate") parts.push(OK.has(status) ? w.operated : w.operateNot);
      else if (step.tool === "desk") {
        const program = programOf(step)[0];
        const said = status === "declined" ? w.deskDeclined : ["looked", "unchanged", "seen"].includes(status) ? w.deskLooked
          : OK.has(status) ? w.desked : w.deskNot;
        parts.push(status === "shown" ? step.task : program ? fill(said, { program }) : w.title.desk);
      } else if (step.tool === "shell") {
        // The app's own words for the command in the page's language (shell/words.py, i18n.step_lang); a step
        // with none is said by the page's own. A command says what language it is in, a file tool's step does not.
        const what = String(step.what || "");
        const [declined, not] = step.lang ? [w.shellDeclined, w.shellNot] : [w.filesDeclined, w.filesNot];
        parts.push(status === "declined" ? declined : !OK.has(status) ? not : what ? fill(w.shelled, { what }) : w.title.shell);
      } else if (step.tool === "skill") parts.push(fill(w.skilled, { name: step.what }));
      else if (step.tool === "skill_kept") parts.push(fill(w.skillKept, { name: step.what }));
      else if (step.tool === "character") parts.push(fill(status === "there" ? w.characterThere : w.characterAdded, { name: step.what }));
      else if (step.tool === "helper") parts.push(fill(OK.has(status) ? w.helped : w.helpNot, { name: step.what }));
      else if (step.tool === "mcp") {
        // "server · title": the tool's own name is what the sentence says.
        const name = String(step.what || "").split(" · ").pop();
        parts.push(fill(["declined", "start_declined", "never"].includes(status) ? w.mcpDeclined : OK.has(status) ? w.mcped : w.mcpNot, { name }));
      } else if (step.tool === "mcp_page") parts.push(step.what);
    }
    // A plan alone is said by the step it is on.
    if (!parts.length) parts.push(trace[0].what);
    const unique = [...new Set(parts)];
    // The first two parts as one sentence, a later part starting in lower case where its script has case.
    const lower = (part) => part.charAt(0).toLocaleLowerCase(paI18n.locale) + part.slice(1);
    return unique.slice(0, 2).map((part, n) => (n ? lower(part) : part)).join(w.listSep) +
      (unique.length > 2 ? paI18n.t("steplog.etc") : "");
  }

  // A site's icon, as linkcard.js keeps it; a globe until one comes, or when there is none.
  function siteMark(host, opts, className = "act-fav") {
    const box = el("span", className);
    // Its site is named beside it.
    box.setAttribute("aria-hidden", "true");
    box.append(svg(I.globe));
    window.paLinks?.icon(host, opts).then((url) => {
      if (!url) return;
      const img = el("img");
      img.alt = "";
      img.src = url;
      box.classList.add("has-img");
      box.replaceChildren(img);
    });
    return box;
  }
  // The reasoning, as the first of a reply's steps.
  function reasonStep({ text, s }, w, opts) {
    const item = el("li", "act-step");
    const line = window.paCode.line([svg(I.seen), el("span", "run-said", s > 0 ? fill(w.thoughtFor, { t: clock(s, w) }) : w.thought)],
      [el("div", "act-text", text)], opts.grew);
    line.classList.add("act-thought");
    item.append(line);
    return item;
  }
  const ACTS = ["operate", "shell", "desk", "mcp"];
  function stepNode(step, sources, used, w, opts, said) {
    const kind = kindOf(step);
    const status = String(step.status || "");
    const item = el("li", "act-step");
    // A command, or a file written or edited: its line opens to its code view (codeview.js).
    if (kind === "shell" && (step.cmd || step.out || step.file)) {
      item.append(window.paCode.step(step, opts));
      return item;
    }
    const ran = OK.has(status);
    const head = [svg(ran ? I.seen : I.skip)];
    const parts = [];
    const what = String(step.what || "");
    const own = OWN_WORDS.has(step.tool);
    // What did not run is worded as something to do, as a file step is.
    let title = own ? what : (!ran && ACTS.includes(kind) ? w.toDo : w.title)[kind];
    let detail = own ? "" : what;
    if (kind === "desk") {
      const [program, task] = programOf(step);
      [title, detail] = [program || w.title.desk, task];
    }
    // A character that was there before is its own sentence.
    if (step.tool === "character" && status === "there") [title, detail] = [fill(w.characterThere, { name: what }), ""];
    // The page itself, as the sources list keeps it, by its title and host.
    const source = kind === "read" && sources.find((s, n) => !used.has(n) && (s.site === what || hostOf(s.url) === what));
    if (source) {
      used.add(sources.indexOf(source));
      const page = anchor(source.url, "act-page");
      page.append(el("span", "act-page-title", source.title || source.site), el("span", "act-page-host", hostOf(source.url)));
      head.push(page);
      detail = "";
    } else head.push(el("span", "run-said", title));
    if (ACTS.includes(kind) && !ran)
      head.push(el("span", "act-status", w.status[status] || w.status.other));
    // Not said twice: a detail the sentence above already says.
    if (detail && !said.includes(detail)) head.push(el("span", "act-detail", detail));
    const lines = String(step.out || "").split("\n").filter((line) => line.trim());
    // What it was given, then what it gave back, as a command and what it printed stand.
    if (kind === "mcp") parts.push(...[step.cmd, step.out].filter(Boolean).map((text) => el("pre", "cv-out", text)));
    // A plan's steps, each with its mark (shell/tool.py).
    else if ((kind === "desk" || kind === "operate" || step.tool === "plan") && lines.length)
      parts.push(el("div", "act-text", lines.join("\n")));
    else if (kind === "chats" && lines.length) {
      // The chats the lines came from, a line each ("id\tday\ttitle", recall/pastchats.py), each opening that chat.
      const found = el("div", "act-text");
      for (const line of lines) {
        const [id, day, name] = line.split("\t");
        const chat = el("a", "act-page");
        chat.href = "#";
        chat.addEventListener("click", (event) => {
          event.preventDefault();
          opts.go?.(`chat/${id}`);
        });
        const date = new Date(`${day}T12:00:00`);
        chat.append(el("span", "act-page-title", name || (id === "main" ? w.chatMain : w.chatUntitled)),
          el("span", "act-page-host", isNaN(date) ? "" : new Intl.DateTimeFormat(paI18n.lang, { month: "short", day: "numeric" }).format(date)));
        found.append(chat);
      }
      parts.push(found);
    }
    item.append(window.paCode.line(head, parts, opts.grew));
    return item;
  }

  // ---- The model's reasoning, where its service returns it: one line while it is written, its latest sentence in
  // place of the last, the way Claude.ai shows reasoning under way, and once the model has moved on the same line
  // says how long it took, as ChatGPT's and Claude.ai's do; a press on the line opens the reasoning whole and another
  // folds it. A reply with none keeps the typing dots.

  // The reply under way in `chat`, heard as it is written (GET /api/chat/thinking, server-sent events):
  // `heard({ text, s, going, words })` after each event, its reasoning and its words, until it ends or `signal` aborts.
  async function followReply(chat, signal, heard) {
    const response = await fetch(`/api/chat/thinking?chat=${encodeURIComponent(chat)}`,
      { credentials: "same-origin", headers: pressHeaders(), signal });
    if (!response.ok) return;
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let held = "",
      text = "",
      words = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      const events = (held + value).split("\n\n");
      held = events.pop();
      for (const event of events) {
        const said = JSON.parse(event.slice("data: ".length));
        text = said.text ?? text + said.textAdd;
        words = said.words ?? words + said.wordsAdd;
        heard({ text, s: said.s, going: said.going, words });
      }
    }
  }

  // The latest whole sentence of the reasoning, as sentence boundaries cut it (UAX #29): one still being written waits
  // until it ends in a sentence terminal (UAX #44 Sentence_Terminal) or a line break. [own choice] Read from the last
  // 600 characters, bold and heading marks left out.
  function lastSentence(text) {
    const parts = [...new Intl.Segmenter(paI18n.locale, { granularity: "sentence" }).segment(text.slice(-600))]
      .flatMap((part) => part.segment.split(/(?<=\n)/));
    const ended = (one) => one.endsWith("\n") || /\p{Sentence_Terminal}\s*$/u.test(one);
    if (parts.length && !ended(parts.at(-1))) parts.pop();
    return parts.map((one) => one.replace(/\*\*/g, "").replace(/^#+\s*/, "").trim()).findLast(Boolean) || "";
  }

  function thinkBlock() {
    const node = el("details", "think");
    const head = el("summary", "act-head");
    head.append(el("span", "think-said"), el("span", "think-time"), svg(I.chevron, "i act-chevron"));
    node.append(head, el("div", "think-text"));
    return node;
  }

  // The line as the reasoning now stands, folded unless they opened it: its latest sentence while the model is at it
  // (the label until one has ended), the time it took once it has moved on.
  function paintThinking(node, { text, s, going }) {
    const w = paI18n.words("activity");
    const said = node.querySelector(".think-said");
    said.classList.toggle("going", going);
    said.textContent = going ? lastSentence(text) || w.live.write : s > 0 ? fill(w.thoughtFor, { t: clock(s, w) }) : w.thought;
    node.querySelector(".think-time").textContent = going && s > 0 ? `· ${clock(s, w)}` : "";
    const body = node.querySelector(".think-text");
    // [own choice] Opened while it is written, the box stays at its end as it fills, unless they scrolled up in it.
    const atEnd = body.scrollHeight - body.scrollTop - body.clientHeight < 8;
    if (body.textContent !== text) body.textContent = text;
    if (going && atEnd) body.scrollTop = body.scrollHeight;
  }

  // On the waiting row (chatthread.js typingRow), above the step under way; nothing before any reasoning came.
  function liveThinking(row, state) {
    if (!state.text) return;
    let node = row.querySelector(":scope > .think");
    if (!node) {
      node = thinkBlock();
      // Under the turn's steps already done (codeview.js), above the step under way.
      const done = row.querySelector(":scope > .cv-past");
      if (done) done.after(node);
      else row.prepend(node);
    }
    paintThinking(node, state);
  }

  // Above the words of a reply that took no steps (`summary`), folded: null when it came with no reasoning.
  function thought(item) {
    const text = String(item.thinking?.text || "");
    if (!text) return null;
    const node = thinkBlock();
    paintThinking(node, { text, s: item.thinking.s, going: false });
    return node;
  }

  // Above the reply: null when it took no step the page has words for. The turn's changes to files are drawn under it.
  function summary(item, opts = {}) {
    // "browser": the record of a page worked in by a version before 0.6.0.
    const trace = (item.trace || []).filter((step) => step && !NOT_TOLD.has(step.tool) && (ICONS[step.tool] || OWN_WORDS.has(step.tool)));
    if (!trace.length) return null;
    const w = paI18n.words("activity");
    const node = el("details", "act");
    const head = el("summary", "act-head");
    const said = sentence(trace, w);
    head.append(el("span", "act-sentence", said));
    if (item.took > 0) head.append(el("span", "act-took", fill(w.tookAfter, { t: clock(item.took, w) })));
    head.append(svg(I.chevron, "i act-chevron"));
    const list = el("ol", "act-steps");
    const used = new Set();
    if (item.thinking?.text) list.append(reasonStep(item.thinking, w, opts));
    for (const step of trace) list.append(stepNode(step, item.sources || [], used, w, opts, said));
    node.append(head, list);
    return node;
  }
  // A question nobody answered in time ended a step of the reply (safety/cardwait.py): Continue under it asks again.
  const unanswered = (item) => (item.trace || []).some((step) => step.status === "unanswered");
  // Continue, under the latest reply alone (activity.css): sends the words that have it go on.
  function goOn(opts) {
    const w = paI18n.words("activity");
    const row = el("div", "act-go-on");
    const go = button("pa-btn pa-btn-sm", w.goOn, () => {
      go.disabled = true;
      opts.goOn(w.goOnSaid);
    });
    row.append(go);
    return row;
  }

  // Under the reply: how many pages it drew on. A press lists them in the panel beside the chat (replypanel.js): each its
  // site's icon and name over its title, a link that opens the page the way every link in the chat does.
  function sources(list, opts = {}) {
    if (!list?.length) return null;
    const label = paI18n.t("activity.sources", { count: list.length });
    const open = word("act-src-open", "", label, () => listed(open, list, label, opts));
    open.setAttribute("aria-expanded", "false");
    return open;
  }
  // The pages in the panel, in the order the turn kept them: pages read first, then the top search results.
  function listed(open, list, label, opts) {
    const panel = window.paPanel.near(open);
    if (!panel?.open(open, label)) return;
    panel.name.textContent = label;
    const rows = el("ol", "act-src-list");
    for (const source of list) {
      const host = hostOf(source.url);
      const title = source.title || source.site || source.url;
      const page = anchor(source.url, "act-src-page");
      page.setAttribute("aria-label", paI18n.t("activity.sourceOpen", { host, title }));
      const site = el("span", "act-src-site");
      site.append(siteMark(host, opts), el("span", "act-src-host", host));
      page.append(site, el("span", "act-src-title", title));
      const item = el("li");
      item.append(page);
      rows.append(item);
    }
    panel.body.replaceChildren(rows);
  }

  // A press that changes files: from the app's own page with its window key, as an answer is (chatask.js).
  const press = (path, body) =>
    fetch(`/api/${path}`, {
      method: "POST",
      credentials: "same-origin",
      headers: pressHeaders(),
      body: JSON.stringify(body),
    }).then((r) => r.json());

  // Under the reply: the files the turn made, changed, moved or moved to the Recycle Bin (shell/checkpoint.py): one
  // row, a lone file by its name and what was done to it, more by their number; opened, each file, shown in its folder by
  // a click, an edited one as it is now with the changed places marked (changeview.js). Undo (activity.undoTurn), which
  // puts the whole turn back, stands in `foot`, the line under the latest reply that changed files (activity.css); an
  // earlier one has it under its opened list, two presses away. Where the turn changed only files the reply gives
  // (`given`, madefiles.js), there is no row: `foot` has the press that opens this list, or, as files that are all new have
  // nothing to list, the undo alone, whichever reply it is.
  function changes(item, opts = {}, foot, given = null) {
    const turn = (item.trace || []).find((step) => step?.tool === "changes")?.what;
    if (!turn || !opts.api) return null;
    const w = paI18n.words("activity");
    const node = el("div", "out act-chg");
    // Shown once the list has come.
    node.hidden = true;
    const row = el("div");
    const list = el("ol", "act-chg-list");
    list.hidden = true;
    const end = el("div", "act-chg-foot");
    end.hidden = true;
    const told = el("p", "act-chg-told");
    const open = button("act-chg-head", "", () => {
      const shut = node.classList.toggle("open") === false;
      list.hidden = end.hidden = shut;
      if (!shut) for (const text of list.querySelectorAll(".act-chg-row > .chg")) window.paChange.arrive(text);
      for (const one of [open, opener]) one.setAttribute("aria-expanded", String(!shut));
      opts.grew?.();
    });
    const opener = word("act-chg-open", I.edit, w.changes, () => open.click());
    for (const one of [open, opener]) one.setAttribute("aria-expanded", "false");
    outRow(row, { tile: I.edit, name: w.changes, about: open });
    row.append(goes());
    node.append(row, told, list, end);
    const undo = (className = "") => {
      const back = word(`act-undo ${className}`.trim(), I.undo, w.undoTurn, async () => {
        toBox(back);
        back.disabled = true;
        const after = await press("shell/undo", { turn }).catch(() => null);
        if (after?.items) draw(after, after);
        else back.disabled = false;
      });
      return back;
    };
    // What was done to a file: where its text is known, in how many places.
    const didTo = (file) => (file.op === "changed" && window.paChange.places(file.diff)) || w.changeOp[file.op] || file.op;
    const draw = (view, done) => {
      node.hidden = false;
      const only = view.items.length === 1 && !view.undone ? view.items[0] : null;
      const last = (path) => path.split(/[\\/]/).pop();
      const name = only ? last(only.dest || only.path) : w.changes;
      open.textContent = view.undone ? w.undone : only ? didTo(only) : paI18n.t("activity.changesCount", { count: view.items.length });
      open.setAttribute("aria-label", `${name}: ${open.textContent}`);
      row.querySelector(".out-name").textContent = name;
      row.hidden = Boolean(given && view.given && !view.undone);
      const lists = view.items.some((file) => file.op !== "created");
      const can = view.kept && !view.undone;
      for (const one of foot.querySelectorAll(".act-undo, .act-chg-open")) one.remove();
      if (row.hidden && lists) foot.append(opener);
      if (can) foot.append(undo(row.hidden && !lists ? "" : "of-latest"));
      if (view.undone) given?.away();
      row.querySelector(".out-tile").replaceWith(window.paFileTile(only && !only.dir ? name : "", only?.dir ? I.folder : I.edit));
      const names = (paths) => paths.slice(0, 5).map(last).join(", ") + (paths.length > 5 ? ", …" : "");
      const held = done?.held || [];
      told.textContent = [["undoHeld", held.length && { names: names(held) }],
        ["undoLeft", done?.left?.length > held.length && { count: done.left.length - held.length }],
        ["undoNewer", done?.newer && { count: done.newer }],
        ["undoMade", done?.made && { names: names(done.made) }]].filter(([, fill]) => fill)
        .map(([key, fill]) => paI18n.t(`activity.${key}`, fill)).join("\n");
      list.replaceChildren(...view.items.map((file) => {
        const place = file.dest || file.path;
        const parts = place.split(/[\\/]/);
        const name = parts.pop();
        const gone = file.op === "deleted" || file.op === "removed";
        const label = gone ? el("span", "act-chg-name", name)
          : button("act-chg-name", name, () => press("shell/reveal", { turn, n: file.n }).catch(() => {}));
        if (!gone) label.title = w.reveal;
        const li = el("li", "act-chg-row");
        const where = el("span", "act-chg-where", file.chat ? paI18n.words("made").keptHere : parts.pop() || "");
        li.append(el("span", "act-chg-op", only ? w.changeOp[file.op] || file.op : didTo(file)), label, where);
        if (file.diff && file.op === "changed") {
          const text = window.paChange.node(file.diff, { code: Boolean(window.paCode.langOf(name)), grew: opts.grew });
          if (only) li.append(text);
          else {
            const fold = el("details", "act-more");
            fold.append(el("summary", "act-more-head", w.showDiff), text);
            fold.addEventListener("toggle", () => {
              if (fold.open) window.paChange.arrive(text);
              opts.grew?.();
            });
            li.append(fold);
          }
        }
        return li;
      }));
      end.replaceChildren(...(can ? [undo()] : []));
      opts.grew?.();
    };
    opts.api(`shell/changes?turn=${encodeURIComponent(turn)}`).then(async (view) => {
      await given?.come;
      if (view?.items?.length) draw(view);
    }).catch(() => {});
    return node;
  }

  // ---- A question a step waits on (safety/cardwait.py, safety/asked.py), at the message box (chatask.js) and in the
  // thread once it is over (chatthread.js).

  // The question and what the step costs, apart: `text` begins with the cost, which one asked before 22 December 2026
  // does not name.
  function saidOf(text, { cost = "" }) {
    const question = cost && text.startsWith(cost) ? text.slice(cost.length).trim() : "";
    return question ? { question, cost } : { question: text, cost: "" };
  }

  // The question once it is over, as the act it asked about: its marks off, and a closing question of its own ("Continue?").
  function actOf(question) {
    const parts = [...new Intl.Segmenter(paI18n.locale, { granularity: "sentence" }).segment(question)];
    const asks = /[?\uFF1F\u061F;]\s*$/;
    const last = parts.at(-1);
    return (parts.length > 1 && asks.test(last.segment) ? question.slice(0, last.index) : question)
      .replace(/^[\s\u00BF]+|[\s?\uFF1F.\u3002]+$/gu, "");
  }

  // The step's own lines (which files, what is sent), a file by its icon.
  const PATH = /^(?:[A-Za-z]:[\\/]|\\\\|~?\/)/;
  function askLines(lines) {
    const list = el("ul", "ask-lines");
    for (const line of lines) {
      const one = el("li");
      if (PATH.test(line)) one.append(svg(I.file));
      one.append(el("span", "", line));
      list.append(one);
    }
    return list;
  }

  // The step's other facts as the gate read them, under one fold. Text from a page, a file, a window or a server is
  // shown here as data, never in the question's sentence. `opts.picture(name)`: the window as it was, drawn here.
  // null when there is nothing to show.
  function asked(ask, opts = {}) {
    const d = ask.detail || {};
    const w = paI18n.words("ask");
    const box = el("details", "act-more act-ask");
    box.append(el("summary", "act-more-head", w.more));
    const add = (label, text, mono = false) => {
      if (!text) return;
      if (label) box.append(el("div", "act-more-label", label));
      box.append(el(mono ? "pre" : "div", mono ? "act-more-pre" : "act-more-text", text));
    };
    // Why the automatic review left it to the person, and what an MCP tool's own marks say.
    if (d.review) box.append(el("p", "act-ask-note", d.review));
    for (const [key, said] of [["changed", w.mcpChanged], ["hard", w.mcpHard], ["destructive", w.mcpDestructive]])
      if (d[key]) box.append(el("p", "act-ask-note", said));
    if (d.lines?.length && !inSight(ask)) {
      const list = el("ul", "act-ask-lines");
      for (const line of d.lines) list.append(el("li", "", line));
      box.append(list);
    }
    if (d.diff) box.append(window.paChange.node(d.diff, { code: Boolean(window.paCode.langOf(d.target)), asked: true }));
    add(w.facts.window, d.window);
    add(w.facts.target, d.target);
    add(d.files?.length && ask.kind !== "page" ? w.facts.newName : w.facts.text, d.text);
    add(w.facts.files, (d.files || []).join("\n"));
    if (d.button) add("", fill(w.ring, { button: d.button }));
    // By its own name: the sentence has the title its server gives it.
    add(w.facts.tool, d.tool);
    for (const [name, value] of d.args || []) add(name, value, true);
    if (!d.whole) add(w.facts.command, d.command, true);
    add(w.facts.where, d.cwd);
    add(w.facts.env, (d.env || []).join(", "));
    add(w.facts.address, d.url);
    add("", d.message);
    add(w.facts.raw, d.raw, true);
    if (d.picture && opts.picture) box.append(opts.picture(d.picture));
    if (box.childElementCount === 1) return null;
    box.addEventListener("toggle", () => opts.grew?.());
    return box;
  }

  // A command whose only wall is the person's yes (safety/asked.py "whole"): all of it, wrapped and never folded, with what
  // the app says of it, which a card's own lines say. Empty for any other question.
  const inSight = (ask) => ask.detail?.whole && ask.tier !== "card";
  function command(ask) {
    if (!ask.detail?.whole) return [];
    const whole = el("pre", "act-ask-command");
    // Each word apart, so that names written from right to left swap no two of them around a > or a |.
    whole.append(...ask.detail.command.split(/([\s|&;<>()]+)/).map((part) => el("span", "", part)));
    return [whole, ...(inSight(ask) && ask.detail.lines?.length ? [askLines(ask.detail.lines)] : [])];
  }

  return { live, followReply, liveThinking, thought, summary, unanswered, goOn, clock, sources, siteMark, changes, saidOf, actOf,
    askLines, asked, command };
})();
