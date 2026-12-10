"use strict";
// What the character did for a reply, as one component for every kind of step. While it works: one quiet live
// line where the typing dots are. When done: one sentence above the reply saying what happened, with the time
// taken, that opens to a timeline (a line a step: its icon, a plain title, the detail that matters, the raw
// key presses and commands behind Details, activity.more); and under the reply one button for its sources, which
// lists them in the panel beside the chat. Steps come as chat.js stores them ({ tool, what, out, cmd, status, ... }, welcome.py `_entry`);
// a kind not known here shows by its own words.
window.paActivity = (() => {
  const { el, svg, button, anchor, hostOf, fill, pressHeaders } = window.paKit;
  // Lucide-style strokes, one per kind.
  const ICONS = {
    search: '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
    read: '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>',
    pick: '<path d="M12 3.5l2 5.6 5.9.3-4.6 3.7 1.6 5.7L12 15.5l-4.9 3.3 1.6-5.7-4.6-3.7 5.9-.3z"/>',
    recall: '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3.5V8h4.5M12 7.5V12l3 2"/>',
    look: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    pages: '<path d="M3 12a9 9 0 1 0 2.6-6.4L3 8"/><path d="M3 3.5V8h4.5M12 7.5V12l3 2"/>',
    operate: '<path d="M4.5 4.5l6.4 15.4 2.3-6.7 6.7-2.3z"/>',
    desk: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 9h18M6.5 6.5h.01M9.5 6.5h.01"/>',
    shell: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="m7.5 10 2.5 2-2.5 2M12.5 14.5h4"/>',
    write: '<path d="M12 3v3.5M12 17.5V21M3 12h3.5M17.5 12H21M5.6 5.6l2.5 2.5M15.9 15.9l2.5 2.5M5.6 18.4l2.5-2.5M15.9 8.1l2.5-2.5"/>',
    skill: '<path d="M6 3.5h8.5L19 8v11.5a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z"/><path d="M14 3.5V8h5M8.5 12.5h7M8.5 16h4.5"/>',
    mcp: '<path d="M14.7 6.3a4 4 0 0 0-5.2 5.2l-5 5a1.5 1.5 0 0 0 2.1 2.1l5-5a4 4 0 0 0 5.2-5.2l-2.4 2.4-2.1-.4-.4-2.1z"/>',
    helper: '<circle cx="9" cy="8" r="3.2"/><path d="M3 20v-1a5 5 0 0 1 5-5h2a5 5 0 0 1 5 5v1M16.5 4.8a3.2 3.2 0 0 1 0 6.4M21 20v-1a5 5 0 0 0-3.5-4.8"/>',
    chats: '<path d="M14 9a2 2 0 0 1-2 2H6l-4 4V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2z"/><path d="M18 9h2a2 2 0 0 1 2 2v11l-4-4h-6a2 2 0 0 1-2-2v-1"/>',
    other: '<circle cx="12" cy="12" r="2.5"/>',
    chevron: '<path d="m9 6 6 6-6 6"/>',
  };
  const kindOf = (step) => (ICONS[step?.tool] && step.tool !== "chevron" ? step.tool : "other");
  const OK = new Set(["", "done", "ok", "confirmed"]);
  // A program step's program and task: its own fields (desk/tool.py, surface.py), else its "program: task" as 0.4.x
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
    return s < 60 ? fill(w.seconds, { s }) : fill(w.minutes, { m: Math.floor(s / 60), s: s % 60 });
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
      node.textContent = `· ${fill(w.elapsed, { t: clock((performance.now() - from) / 1000, w) })}`;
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
    // that ended between two looks included (`after`).
    if (step?.after) row.dataset.stepped = "1";
    if (!step || (step.tool === "write" && !row.dataset.stepped)) {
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
    // (i18n.step_lang); then how long it has run and the last line it printed.
    if (kind === "shell") [head, detail] = [what || head, step.last ? `· ${step.last}` : ""];
    // A step a helper takes says whose it is before its own words.
    if (step.helper) detail = detail ? `${step.helper} · ${detail}` : String(step.helper);
    const time = step.seconds == null ? null : el("span", "act-live-time");
    label.replaceChildren(
      el("span", "act-live-head", head),
      ...(time ? [time] : []),
      ...(detail ? [el("span", "act-live-what", detail)] : []),
    );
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
        const said = status === "declined" ? w.deskDeclined : status === "looked" || status === "unchanged" ? w.deskLooked
          : OK.has(status) ? w.desked : w.deskNot;
        parts.push(program ? fill(said, { program }) : w.title.desk);
      } else if (step.tool === "shell") {
        // The app's own words for the command in the page's language (shell/words.py, i18n.step_lang); a step
        // with none is said by the page's own.
        const what = String(step.what || "");
        parts.push(status === "declined" ? w.shellDeclined : !OK.has(status) ? w.shellNot : what ? fill(w.shelled, { what }) : w.title.shell);
      } else if (step.tool === "skill") parts.push(fill(w.skilled, { name: step.what }));
      else if (step.tool === "helper") parts.push(fill(OK.has(status) ? w.helped : w.helpNot, { name: step.what }));
      else if (step.tool === "mcp") {
        // "server · title": the tool's own name is what the sentence says.
        const name = String(step.what || "").split(" · ").pop();
        parts.push(fill(["declined", "start_declined", "never"].includes(status) ? w.mcpDeclined : OK.has(status) ? w.mcped : w.mcpNot, { name }));
      }
    }
    const known = new Set(["search", "read", "pick", "look", "pages", "chats", "operate", "desk", "shell", "skill", "mcp", "helper", "recall", "write"]);
    const others = trace.filter((step) => !known.has(step.tool)).length;
    if (others) parts.push(paI18n.t("activity.otherSteps", { count: others }));
    const unique = [...new Set(parts)];
    // The first two parts as one sentence, a later part starting in lower case where its script has case.
    const lower = (part) => part.charAt(0).toLocaleLowerCase(paI18n.locale) + part.slice(1);
    return unique.slice(0, 2).map((part, n) => (n ? lower(part) : part)).join(w.listSep) +
      (unique.length > 2 ? paI18n.t("steplog.etc") : "");
  }

  // A site's icon, as linkcard.js keeps it; a letter in a square until one comes, or when there is none.
  function siteMark(host, opts, className = "act-fav") {
    const box = el("span", className);
    box.textContent = (host.replace(/^www\./, "")[0] || "·").toUpperCase();
    window.paLinks?.icon(host, opts).then((url) => {
      if (!url) return;
      const img = el("img");
      img.alt = "";
      img.src = url;
      box.textContent = "";
      box.classList.add("has-img");
      box.append(img);
    });
    return box;
  }
  // Folded under one step: the raw key presses, the command and what it printed.
  function more(w, blocks) {
    const box = el("details", "act-more");
    const head = el("summary", "act-more-head", w.more);
    box.append(head);
    for (const [label, text, mono] of blocks) {
      if (!text) continue;
      if (label) box.append(el("div", "act-more-label", label));
      box.append(el(mono ? "pre" : "div", mono ? "act-more-pre" : "act-more-text", text));
    }
    return box;
  }

  function stepNode(step, sources, used, w, opts, said) {
    const kind = kindOf(step);
    const status = String(step.status || "");
    const item = el("li", `act-step act-${kind}`);
    const mark = el("span", "act-mark");
    mark.append(svg(ICONS[kind]));
    const body = el("div", "act-body");
    const head = el("div", "act-title");
    const what = String(step.what || "");
    let title = w.title[kind] || what || step.tool || w.title.other;
    let detail = kind === "other" || !w.title[kind] ? "" : what;
    if (kind === "desk") {
      const [program, task] = programOf(step);
      [title, detail] = [program || w.title.desk, task];
    }
    head.append(el("span", "", title));
    if (["operate", "desk", "shell", "mcp"].includes(kind) && !OK.has(status))
      head.append(el("span", "act-status", w.status[status] || w.status.other));
    body.append(head);
    if (kind === "read") {
      // The page itself, as the sources list keeps it: its icon, title and host.
      const source = sources.find((s, n) => !used.has(n) && (s.site === what || hostOf(s.url) === what));
      if (source) {
        used.add(sources.indexOf(source));
        const page = anchor(source.url, "act-page");
        page.append(siteMark(hostOf(source.url), opts), el("span", "act-page-title", source.title || source.site),
          el("span", "act-page-host", hostOf(source.url)));
        body.append(page);
        detail = "";
      }
    }
    // Not said twice: a detail the sentence above already says.
    if (detail && !said.includes(detail)) body.append(el("div", "act-detail", detail));
    const lines = String(step.out || "").split("\n").filter((line) => line.trim());
    if (kind === "shell" && (step.cmd || step.out))
      body.append(more(w, [[w.command, step.cmd, true], [w.result, step.out, true]]));
    else if (kind === "mcp" && (step.cmd || step.out)) body.append(more(w, [[w.args, step.cmd, true], [w.result, step.out, true]]));
    else if ((kind === "desk" || kind === "operate") && lines.length) body.append(more(w, [["", lines.join("\n"), false]]));
    else if (kind === "chats")
      // The chats the lines came from, a line each ("id\tday\ttitle", pastchats.py), each opening that chat.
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
        body.append(chat);
      }
    item.append(mark, body);
    return item;
  }

  // ---- The model's reasoning, where its service returns it: one line while it is written, its latest sentence in
  // place of the last, the way Claude.ai shows reasoning under way, and once the model has moved on the same line
  // says how long it took, as ChatGPT's and Claude.ai's do; a press on the line opens the reasoning whole and another
  // folds it. A reply with none keeps the typing dots.

  // The reasoning of the reply under way in `chat`, heard as it comes (GET /api/chat/thinking, server-sent events):
  // `heard({ text, s, going })` after each event, until the reply ends or `signal` aborts.
  async function followThinking(chat, signal, heard) {
    const response = await fetch(`/api/chat/thinking?chat=${encodeURIComponent(chat)}`,
      { credentials: "same-origin", headers: pressHeaders(), signal });
    if (!response.ok) return;
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let held = "",
      text = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      const events = (held + value).split("\n\n");
      held = events.pop();
      for (const event of events) {
        const said = JSON.parse(event.slice("data: ".length));
        text = said.text ?? text + said.add;
        heard({ text, s: said.s, going: said.going });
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
    head.append(el("span", "think-said"), el("span", "think-time"), svg(ICONS.chevron, "i act-chevron"));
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
    if (!row || !state) return;
    let node = row.querySelector(":scope > .think");
    if (!node) {
      node = thinkBlock();
      row.prepend(node);
    }
    paintThinking(node, state);
  }

  // Above a reply's words, folded: null for a reply that came with no reasoning.
  function thought(item) {
    const text = String(item.thinking?.text || "");
    if (!text) return null;
    const node = thinkBlock();
    paintThinking(node, { text, s: item.thinking.s, going: false });
    return node;
  }

  // Keep tool evidence separate from the model's words. Offsets count Unicode code points as in Python.
  function diagnostics(item) {
    if (!item.diagnostics?.length) return null;
    const w = paI18n.words("activity").diagnostics;
    const node = el("details", "act tool-history");
    const head = el("summary", "act-head");
    const issues = item.diagnostics.filter((e) => e.state !== "returned").length;
    head.append(el("span", "tool-label", w.title), el("span", "act-took", String(item.diagnostics.length)));
    if (issues) head.append(el("strong", "tool-issue", "⚠ " + issues));
    head.append(svg(ICONS.chevron, "i act-chevron"));
    const list = el("div", "tool-events");
    const text = Array.from(item.thinking?.text || "");
    for (const event of item.diagnostics) {
      if (event.end > event.start) {
        const words = text.slice(event.start, event.end).join("").trim();
        if (words) list.append(el("div", "think-text", words));
      }
      const line = el("div", "tool-event");
      const parts = [event.helper, w.round + " " + event.round, event.tool, w[event.state]];
      if (event.field) parts.push(event.field);
      if (event.attempt > 1) parts.push(w.attempt + " " + event.attempt);
      if (Number.isFinite(event.ms)) parts.push(event.ms + " ms");
      line.textContent = parts.filter(Boolean).join(" · ");
      if (event.state !== "returned") line.classList.add("tool-issue");
      list.append(line);
    }
    node.append(head, list);
    return node;
  }

  // Above the reply: null when it took no steps worth telling. The turn's changes to files are drawn under it.
  function summary(item, opts = {}) {
    // The turn's record of the browser is its box under the reply (browsechip.js).
    const trace = (item.trace || []).filter((step) => step && step.tool && !["write", "recall", "changes", "presented", "browser"].includes(step.tool));
    if (!trace.length) return null;
    const w = paI18n.words("activity");
    const node = el("details", "act");
    const head = el("summary", "act-head");
    const said = sentence(trace, w);
    head.append(el("span", "act-sentence", said));
    if (item.took > 0) head.append(el("span", "act-took", fill(w.took, { t: clock(item.took, w) })));
    head.append(svg(ICONS.chevron, "i act-chevron"));
    const list = el("ol", "act-steps");
    const used = new Set();
    for (const step of trace) list.append(stepNode(step, item.sources || [], used, w, opts, said));
    node.append(head, list);
    // A question nobody answered in time ended its step (cardwait.py): Continue (activity.goOn) under the latest
    // reply asks again.
    if (!opts.goOn || !trace.some((step) => step.status === "unanswered")) return node;
    const row = el("div", "act-go-on");
    const go = el("button", "pa-btn pa-btn-secondary pa-btn-sm", w.goOn);
    go.type = "button";
    go.addEventListener("click", () => {
      go.disabled = true;
      opts.goOn(w.goOnSaid);
    });
    row.append(go);
    const both = document.createDocumentFragment();
    both.append(node, row);
    return both;
  }

  // Under the reply: one quiet button for the pages it drew on, its first sites' icons stacked beside the count, as
  // ChatGPT's Sources button sits under an answer and Gemini's pill under a response. A press lists them in the panel
  // beside the chat (replypanel.js), as both open theirs in a sidebar: each its site's icon and name over its title,
  // a link that opens the page the way every link in the chat does. [own choice] Three icons on the button.
  const STACKED = 3;
  function sources(list, opts = {}) {
    if (!list?.length) return null;
    const label = paI18n.t("activity.sources", { count: list.length });
    const node = el("div", "act-src");
    const open = button("act-src-open", "", () => listed(open, list, label, opts));
    open.setAttribute("aria-expanded", "false");
    const marks = el("span", "act-src-marks");
    for (const host of [...new Set(list.map((source) => hostOf(source.url)).filter(Boolean))].slice(0, STACKED))
      marks.append(siteMark(host, opts));
    open.append(marks, el("span", "act-src-count", label));
    node.append(open);
    return node;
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

  // An edit's unified difference (shell/files.py diff): each line as it is, indentation kept, added and removed
  // lines marked; the @@ lines say where. Drawn under an edit's question and in the fold below.
  function diff(text) {
    const box = el("pre", "act-diff");
    for (const line of String(text || "").split("\n")) {
      const kind = line.startsWith("@@") ? "hunk" : line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "";
      box.append(el("span", kind ? `act-diff-${kind}` : "", line || " "));
    }
    return box;
  }

  // A press that changes files: from the app's own page with its window key, as an answer is (chat.js).
  const press = (path, body) =>
    fetch(`/api/${path}`, {
      method: "POST",
      credentials: "same-origin",
      headers: pressHeaders(),
      body: JSON.stringify(body),
    }).then((r) => r.json());

  // Under the reply: the files the turn made, changed, moved or moved to the Recycle Bin (shell/checkpoint.py), each
  // shown in its folder by a click, an edit with its difference, and Undo these changes (activity.undoTurn) putting
  // the whole turn back.
  function changes(item, opts = {}) {
    const turn = (item.trace || []).find((step) => step?.tool === "changes")?.what;
    if (!turn || !opts.api) return null;
    const w = paI18n.words("activity");
    const node = el("details", "act-chg");
    const head = el("summary", "act-chg-head");
    const count = el("span", "act-chg-count");
    head.append(svg(ICONS.read, "i act-chg-icon"), el("span", "", w.changes), count, svg(ICONS.chevron, "i act-chevron"));
    const list = el("ol", "act-chg-list");
    const foot = el("div", "act-chg-foot");
    node.append(head, list, foot);
    // Shown once the list has come.
    node.hidden = true;
    const draw = (view, done) => {
      node.hidden = false;
      count.textContent = paI18n.t("activity.changesCount", { count: view.items.length });
      list.replaceChildren();
      view.items.forEach((row, n) => {
        const li = el("li", "act-chg-row");
        const line = el("div", "act-chg-line");
        const place = row.dest || row.path;
        const gone = row.op === "deleted" || row.op === "removed";
        const name = el(gone ? "span" : "button", "act-chg-name", place.split(/[\\/]/).pop());
        if (!gone) {
          name.type = "button";
          name.title = w.reveal;
          name.addEventListener("click", () => press("shell/reveal", { turn, n }).catch(() => {}));
        }
        line.append(el("span", `act-chg-op act-chg-${row.op}`, w.changeOp[row.op] || row.op), name,
          el("span", "act-chg-where", place.split(/[\\/]/).slice(-2, -1)[0] || ""));
        if (row.diff) line.append(el("span", "act-chg-lines", `+${row.added} −${row.removed}`));
        li.append(line);
        if (row.diff) {
          const fold = el("details", "act-more");
          fold.append(el("summary", "act-more-head", w.showDiff), diff(row.diff));
          li.append(fold);
        }
        list.append(li);
      });
      foot.replaceChildren();
      if (view.undone) {
        foot.append(el("p", "act-chg-told", w.undone));
        if (done?.left?.length) foot.append(el("p", "act-chg-told", paI18n.t("activity.undoLeft", { count: done.left.length })));
      } else if (view.kept) {
        const undo = el("button", "pa-btn pa-btn-secondary pa-btn-sm", w.undoTurn);
        undo.type = "button";
        undo.addEventListener("click", async () => {
          undo.disabled = true;
          const after = await press("shell/undo", { turn }).catch(() => null);
          if (after?.items) draw(after, after);
          else undo.disabled = false;
        });
        foot.append(undo);
      }
      opts.grew?.();
    };
    opts.api(`shell/changes?turn=${encodeURIComponent(turn)}`).then((view) => view?.items?.length && draw(view)).catch(() => {});
    return node;
  }

  // ---- Beside a question a step waits on (cardwait.py, asked.py): the step's own facts as the gate read them, under
  // one fold. Text from a page, a file, a window or a server is shown here as data, never in the question's sentence.
  // `opts.picture(name)`: the picture of the window or page, drawn here on a card (chatthread.js). null when there
  // is nothing to show.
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
    if (d.lines?.length) {
      const list = el("ul", "act-ask-lines");
      for (const line of d.lines) list.append(el("li", "", line));
      box.append(list);
    }
    if (d.diff) box.append(diff(d.diff));
    add(w.facts.target, d.target);
    add(d.files?.length && ask.kind !== "page" ? w.facts.newName : w.facts.text, d.text);
    add(w.facts.files, (d.files || []).join("\n"));
    if (d.button) add("", fill(w.ring, { button: d.button }));
    for (const [name, value] of d.args || []) add(name, value, true);
    add(w.facts.command, d.command, true);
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

  // ---- Under a plain question that offers it (asked.py "always", a connector tool Settings would always allow): the
  // one reply a press gives, "Always allow {tool}", in the app's words. Yes and no stay typed. Shown while the
  // question waits, held while the answer is on its way, gone once it is answered. `opts.answer(id, "always")`.
  function reply(ask, opts = {}) {
    if (!ask.always || !(ask.state === "waiting" || ask.state === "answering")) return null;
    const row = el("div", "ask-replies");
    const press = button("pa-btn pa-btn-secondary pa-btn-sm", ask.always, () => opts.answer?.(ask.id, "always"));
    press.title = paI18n.words("always").toolHint || "";
    press.disabled = ask.state === "answering";
    if (press.disabled) press.setAttribute("aria-busy", "true");
    row.append(press);
    return row;
  }

  return { live, followThinking, liveThinking, thought, diagnostics, summary, sources, siteMark, changes, diff, asked, reply };
})();
