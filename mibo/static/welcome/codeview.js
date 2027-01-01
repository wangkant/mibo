"use strict";
// Code as the person sees it (the code view): a command the character runs, what it prints, and a file it reads, writes or
// edits. One quiet line a step, said in the app's words with how it ended and the time it took, that opens to the code
// and what it printed; while a command runs, the last line it printed stands under the step and opens to the same. Colours come from highlight.js and ansi_up (vendor/, NOTICE), loaded the first time code
// is drawn; until then, and where a language has no grammar here, the text stands as it is. Nothing is typed out for
// show. A step's texts are the record's own, masked where the app masks them (shell/tool.py, engine/pagechat.py).
window.paCode = (() => {
  const { I, el, svg, button, fill, goes, scrolls } = window.paKit;
  const VENDOR = "/assets/vendor";
  // The grammars vendored (vendor/highlight/languages), each with the names a fence or a file's ending gives it.
  const GRAMMARS = {
    powershell: ["powershell", "pwsh", "ps", "ps1", "psm1", "psd1"],
    bash: ["bash", "sh", "shell", "zsh", "console"],
    python: ["python", "py", "pyw"],
    javascript: ["javascript", "js", "mjs", "cjs", "jsx"],
    typescript: ["typescript", "ts", "tsx", "mts", "cts"],
    json: ["json", "jsonc", "jsonl", "webmanifest"],
    xml: ["xml", "html", "htm", "svg", "xhtml", "xaml", "csproj", "vue"],
    css: ["css"],
    yaml: ["yaml", "yml"],
    sql: ["sql"],
    ini: ["ini", "toml", "cfg", "conf", "properties", "editorconfig"],
    dos: ["dos", "bat", "cmd", "batch"],
    markdown: ["markdown", "md"],
  };
  // No prototype: a fence named "constructor" is no language.
  const NAMES = Object.assign(Object.create(null),
    Object.fromEntries(Object.entries(GRAMMARS).flatMap(([name, known]) => known.map((one) => [one, name]))));
  const PROGRAMS = { powershell: "PowerShell", bash: "Bash" };
  // [own choice] Code longer than this stays plain; the lines of output shown before "Show all"; the lines of a
  // running command kept on the page; how often its new lines are asked for.
  const PAINT_MAX = 60000;
  const FOLD_LINES = 12;
  const LIVE_LINES = 400;
  const LIVE_MS = 500;
  const OK = new Set(["", "done", "ok", "confirmed"]);

  // ---- Colours: highlight.js for code, one grammar fetched the first time its language is drawn
  let core = null;
  const fetched = new Map();
  const ready = new Map();
  function grammar(name) {
    if (!fetched.has(name))
      fetched.set(name, (async () => {
        core ??= import(`${VENDOR}/highlight/core.min.js`).then((module) => module.default);
        const [hljs, made] = await Promise.all([core, import(`${VENDOR}/highlight/languages/${name}.min.js`)]);
        hljs.registerLanguage(name, made.default);
        ready.set(name, hljs);
        return hljs;
      })().catch(() => null));
    return fetched.get(name);
  }
  const langOf = (name) => NAMES[String(name || "").toLowerCase().replace(/^.*\./, "")] || "";
  // `node`'s text in its language's colours: at once when the grammar is here, else when it has come and the text
  // is still the same. highlight.js writes the text escaped, in spans of its own classes.
  function paint(node, lang) {
    const name = langOf(lang);
    const text = node.textContent;
    if (!name || !text || text.length > PAINT_MAX) return;
    const draw = (hljs) => {
      if (!hljs || node.textContent !== text) return;
      node.innerHTML = hljs.highlight(text, { language: name, ignoreIllegals: true }).value;
      node.classList.add("hl");
    };
    if (ready.has(name)) draw(ready.get(name));
    else grammar(name).then(draw);
  }

  // ---- What a program printed: plain text, and where it carries escape codes, their colours by ansi_up
  let ansi = null;
  const ESC = "\u001b";
  // Its escape codes (ECMA-48 control sequences and operating system commands), left out of a line that stands alone.
  const ESCAPES = new RegExp(`${ESC}(?:\\[[\\d;?]*[A-Za-z]|\\][^\\u0007${ESC}]*(?:\\u0007|${ESC}\\\\))`, "g");
  // The style ansi_up writes on a span, set through the element's own style (the page's policy takes no style
  // attribute): colours of the 256 and the 24-bit palettes, and its weights.
  const STYLES = { color: "color", "background-color": "backgroundColor", "font-weight": "fontWeight",
    "font-style": "fontStyle", "text-decoration": "textDecoration", opacity: "opacity" };
  // Any scheme: a link's text is kept, and the link itself is made text below.
  const ANY = new Proxy({}, { get: () => 1 });
  // A printer for one stream of output: `add(text)` draws the next piece into `node`, a colour left open by one
  // piece carried into the next.
  function printer(node) {
    let up = null;
    let line = Promise.resolve();
    const plain = (text) => node.append(text);
    async function coloured(text) {
      ansi ??= import(`${VENDOR}/ansi_up/ansi_up.js`).then((module) => module.AnsiUp).catch(() => null);
      const AnsiUp = await ansi;
      if (!AnsiUp) return plain(text.replaceAll(ESC, ""));
      if (!up) {
        up = new AnsiUp();
        up.use_classes = true;
        up.url_allowlist = ANY;
      }
      const held = document.createElement("template");
      held.innerHTML = up.ansi_to_html(text).replace(/<span style="/g, '<span data-style="');
      for (const span of held.content.querySelectorAll("[data-style]")) {
        for (const rule of span.dataset.style.split(";")) {
          const [name, value] = rule.split(":");
          if (STYLES[name?.trim()]) span.style[STYLES[name.trim()]] = (value || "").trim();
        }
        span.removeAttribute("data-style");
      }
      // A link a program printed is its text: nothing a program writes becomes a link of the page.
      for (const link of held.content.querySelectorAll("a")) link.replaceWith(link.textContent);
      node.append(held.content);
    }
    return {
      // In order, though the renderer comes later than a plain piece is drawn.
      add(text) {
        if (!text) return line;
        line = line.then(() => (up || text.includes(ESC) ? coloured(text) : plain(text)));
        return line;
      },
    };
  }

  // ---- Shared pieces
  const say = () => paI18n.words("activity").code;
  // A step's line: `head` its parts, and `parts` what the line itself opens to, where the step has any.
  function line(head, parts, grew) {
    const row = el(parts.length ? "summary" : "div", "run-step");
    row.append(...head);
    if (!parts.length) return row;
    row.classList.add("cv-head");
    row.append(goes());
    const box = el("details", "cv");
    const body = el("div", "cv-body");
    body.append(...parts);
    box.append(row, body);
    box.addEventListener("toggle", () => grew?.());
    return box;
  }
  // The time a step took, by the app's own words; tenths under ten seconds. [own choice] Under a second it is not
  // said: on every quick command it would only be noise.
  function took(seconds) {
    const w = paI18n.words("activity");
    const s = Number(seconds);
    if (!(s >= 1)) return "";
    if (Math.round(s) >= 60) return window.paActivity.clock(s, w);
    const digits = s < 10 && Math.round(s * 10) % 10 ? 1 : 0;
    return fill(w.seconds, { s: new Intl.NumberFormat(paI18n.locale, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(s) });
  }
  // A folder as quiet text: its last two names, by the separator the path uses; the whole path on hover.
  function place(path) {
    const sep = String(path).includes("\\") ? "\\" : "/";
    const parts = String(path || "").split(/[\\/]/).filter(Boolean);
    const node = el("span", "cv-where", parts.length > 2 ? `…${sep}${parts.slice(-2).join(sep)}` : path);
    node.title = path;
    return node;
  }
  // “Copy” for the code of a view: the text itself on the clipboard, said for a moment on the button.
  function copier(text) {
    const w = say();
    let back = 0;
    const node = button("cv-copy", w.copy, async () => {
      try {
        await navigator.clipboard.writeText(text());
      } catch {
        // The code is still there to select by hand.
        return;
      }
      node.textContent = w.copied;
      node.classList.add("is-done");
      clearTimeout(back);
      back = setTimeout(() => {
        node.textContent = w.copy;
        node.classList.remove("is-done");
      }, 1500);
    });
    return node;
  }
  // Code in its language's colours; a command wraps, as it is read and not scrolled.
  function codeNode(text, lang, command) {
    const pre = scrolls(el("pre", command ? "cv-code is-command" : "cv-code"));
    const inner = el("code", "", text);
    pre.append(inner);
    paint(inner, lang);
    return pre;
  }
  // Output longer than FOLD_LINES is cut there, with one press that shows all of it and one that folds it again.
  function folded(pre, text, grew) {
    const count = text.replace(/\n+$/, "").split("\n").length;
    const box = el("div", "cv-print");
    box.append(pre);
    if (count <= FOLD_LINES) return box;
    const w = say();
    pre.classList.add("is-cut");
    const all = paI18n.t("activity.code.showAll", { count });
    const more = button("cv-more", all, () => {
      const open = pre.classList.toggle("is-cut") === false;
      more.textContent = open ? w.showLess : all;
      more.setAttribute("aria-expanded", String(open));
      grew?.();
    });
    more.setAttribute("aria-expanded", "false");
    box.append(more);
    return box;
  }
  function output(text, className, grew) {
    const pre = scrolls(el("pre", `cv-out ${className}`.trim()));
    printer(pre).add(text);
    return folded(pre, text, grew);
  }
  // Where the code ran, for the fold's line once it is open: its program and folder, where the record has them.
  function toldOf(lang, where) {
    const told = [];
    if (Object.hasOwn(PROGRAMS, lang)) told.push(el("span", "cv-program", PROGRAMS[lang]));
    if (where) told.push(place(where));
    const node = el("span", "cv-told");
    node.append(...told);
    return node;
  }

  // What a file tool found, of its record: the tool's call and the line its answer begins with are the model's. Of a file
  // read, its lines without their numbers, and how many more it has (shell/files.py read).
  function foundBy(call, out) {
    const [first, ...rows] = out.split("\n");
    if (!call.startsWith("read_file ")) return { found: rows.filter((row) => row !== "(empty)").join("\n") };
    const lines = rows.map((row) => /^ *(\d+)\t(.*)$/.exec(row)).filter(Boolean);
    const total = Number(/; lines \d+-\d+ of (\d+)\)$/.exec(first)?.[1]);
    return { found: lines.map((one) => one[2]).join("\n"), more: lines.length ? total - Number(lines.at(-1)[1]) : 0 };
  }

  // ---- A step that ended (the record under a reply, workspace._trace): one line, which opens to what it holds
  function step(record, opts = {}) {
    const w = say();
    const status = String(record.status || "");
    const ran = OK.has(status);
    const failed = ran && /^-?\d+$/.test(record.code || "") && record.code !== "0";
    const file = String(record.file || "");
    const diff = String(record.diff || "");
    const code = String(record.cmd || "");
    const lang = record.lang || "";
    let text = String(record.text || "");
    // A new file cut short ends with how many more lines it had (shell/panel.py _view): said apart, not coloured.
    const rest = file && !diff ? text.match(/\n(… \+\d+)$/) : null;
    if (rest) text = text.slice(0, rest.index);
    const words = paI18n.words("activity");
    const said = el("span", "run-said", record.what || words.title.shell);
    said.title = file || said.textContent;
    const marks = [];
    const call = !lang && /^\w+ \{/.test(code) ? code : "";
    const count = file && (diff ? window.paChange.places(diff) : w.newFile);
    if (count) marks.push(el("span", "cv-count", count));
    if (!file && (lang || record.cwd)) marks.push(toldOf(lang, record.cwd));
    // How it ended: not run, stopped by them or at its time limit (said instead of the exit code that came of it), or
    // failed, in the quiet colour whichever it was: a step that failed is often mended by the next.
    // One still running at its limit went on in the background (shell/jobs.py): said, and no failure.
    const moved = ran && record.ended === "moved";
    const ended = !ran ? words.status[status] || words.status.other : record.ended === "stopped" ? words.status.stopped
      : moved ? w.moved : record.ended ? words.status.timeout : failed ? w.failed : "";
    if (ended) marks.push(el("span", "act-status", ended));
    const head = [svg(ended && !moved ? I.skip : I.seen), said, ...marks];
    const time = took(record.secs);
    if (time) head.push(el("span", "run-took", time));
    const parts = [];
    let copy = null;
    if (file) {
      // A file edited, as it is now with what changed marked; or the new file's text in its language.
      copy = copier(() => (diff ? window.paChange.now(diff) : text));
      parts.push(diff ? window.paChange.node(diff, { code: Boolean(langOf(file)), grew: opts.grew }) : codeNode(text, file, false));
      if (rest) parts.push(el("div", "cv-note", rest[1]));
    } else if (code && !call) {
      copy = copier(() => code);
      parts.push(codeNode(code, lang, true));
    }
    // What it printed, then its errors. A step that did not run says why in the app's words (`out`), unless its
    // title already does; a record from before the code view has only `out` for what it printed.
    const log = String(record.log || "");
    const err = String(record.err || "");
    // What the Recycle Bin did not take (shell/tool.py _bin_view) is said in the page's words; the line `out` leads
    // with for it is the model's.
    const binned = [["binGone", record.bin_gone], ["binLeft", record.bin_left]].filter(([, count]) => count > 0);
    const out = String(record.out || "").split("\n").slice(binned.length ? 1 : 0).join("\n");
    const grew = opts.grew;
    if (log) parts.push(output(log, "", grew));
    if (err) parts.push(output(err, "cv-err", grew));
    if (failed && !record.ended) parts.push(el("div", "cv-note cv-exit", fill(w.exit, { code: record.code })));
    if (moved && opts.api) {
      // The job in the panel beside the chat, where it is followed and stopped.
      const job = button("act-word cv-job", w.job, () => window.paJobs.list(job, opts.api, String(record.job)));
      parts.push(job);
    }
    if (!ran && out && out !== record.what) parts.push(el("div", "cv-note", out));
    else if (ran && !file && !lang && out) {
      const { found, more = 0 } = call ? foundBy(call, out) : { found: out };
      if (found) parts.push(output(found, "", grew));
      if (more > 0) parts.push(el("div", "cv-note", `… +${more}`));
    }
    for (const [key, count] of binned) parts.push(el("div", "cv-note", paI18n.t(`activity.code.${key}`, { count })));
    const box = line(head, parts, grew);
    if (copy) box.firstChild.after(copy);
    if (diff) box.addEventListener("toggle", () => box.open && window.paChange.arrive(box));
    return box;
  }

  // ---- The turn under way, on the waiting row or the line of a question it waits on (chatthread.js): that it is at work,
  // with how long it has been where that is known (`opts.began`), over its last steps, a line each; the step under way, and under that the command running now, its output asked for as it is printed
  // (/api/shell/running).
  const rows = new WeakMap();
  function pastOf(began) {
    const w = paI18n.words("activity");
    const past = el("details", "act cv-past");
    past.open = true;
    const time = el("span", "act-took");
    const head = el("summary", "act-head");
    head.append(el("span", "act-sentence", w.live.other), time, svg(I.chevron, "i act-chevron"));
    past.append(head, el("div"));
    if (!began) return past;
    const say = () => (time.textContent = w.listSep + fill(w.elapsed, { t: window.paActivity.clock((Date.now() - began) / 1000, w) }));
    say();
    const timer = setInterval(() => (past.isConnected ? say() : clearInterval(timer)), 1000);
    return past;
  }
  function live(row, doing, opts = {}) {
    if (!row) return;
    const steps = doing?.steps || [];
    const shellNow = doing?.tool === "shell";
    const turn = shellNow ? String(doing.turn || "") : "";
    let state = rows.get(row);
    if (!state) {
      if (!steps.length && !turn) return;
      state = { past: pastOf(opts.began), kept: new Map(), run: null, turn: "", busy: false };
      rows.set(row, state);
    }
    // The steps that ended, each drawn once and kept as it stands (opened or shut) while the list moves on.
    if (doing) {
      if (steps.length && !state.past.isConnected) row.prepend(state.past);
      const list = state.past.lastChild;
      const keys = steps.map((one) => JSON.stringify(one));
      const added = keys.filter((key) => !state.kept.has(key));
      for (const [key, node] of state.kept)
        if (!keys.includes(key)) {
          node.remove();
          state.kept.delete(key);
        }
      keys.forEach((key, n) => {
        if (!state.kept.has(key)) state.kept.set(key, step(steps[n], opts));
        const node = state.kept.get(key);
        // Moved only when out of place: a move takes its focus, its scroll and a selection in it.
        if (list.children[n] !== node) list.insertBefore(node, list.children[n] || null);
      });
      // The command that ran is among them now, or the turn has moved on: its view gives way to its own
      // line, which is open when they had opened the view.
      if (added.length && state.run && (state.run.ended || !shellNow)) {
        const { box } = state.run;
        state.run = null;
        box.remove();
        const mine = added.findLast((key) => !steps[keys.indexOf(key)].file);
        if (box.open && mine) state.kept.get(mine).open = true;
      }
      if (added.length) opts.grew?.();
    }
    state.turn = turn;
    if (turn && !state.busy) follow(row, state, opts);
  }
  // One command running: the last line it printed (until there is one, where it runs), which opens to the command and
  // all it has printed.
  function runView(told) {
    const box = el("details", "cv cv-run");
    const code = String(told.command || "");
    const lang = told.lang || "powershell";
    const last = el("span", "cv-last");
    const head = el("summary", "cv-head");
    head.append(last, toldOf(lang, told.cwd), goes());
    const out = scrolls(el("pre", "cv-out cv-stream"));
    const body = el("div", "cv-body");
    body.append(codeNode(code, lang, true), out);
    box.append(head, copier(() => code), body);
    return { box, out, last, print: printer(out), id: told.run, seen: 0, shown: 0, ended: false };
  }
  async function follow(row, state, opts) {
    state.busy = true;
    try {
      while (row.isConnected && state.turn) {
        const run = state.run && !state.run.ended ? state.run : null;
        let told = null;
        try {
          told = await opts.api(`shell/running?turn=${encodeURIComponent(state.turn)}` +
            (run ? `&run=${encodeURIComponent(run.id)}&after=${run.seen}` : ""));
        } catch {
          // The next look asks again.
        }
        // Its record may have come meanwhile and the turn moved on: nothing more to draw.
        if (!row.isConnected || !state.turn) break;
        if (told?.command) {
          let now = state.run;
          if (!now || now.ended || now.id !== told.run) {
            now?.box.remove();
            now = state.run = runView(told);
            row.append(now.box);
          }
          draw(now, told);
          opts.grew?.();
        } else if (told && run) {
          // It ended: the view stands as it is until its record comes, which the page asks for at once.
          ended(run);
          opts.again?.();
        }
        await new Promise((next) => setTimeout(next, LIVE_MS));
      }
    } finally {
      state.busy = false;
      // Left while it still ran (the turn moved on, the row went): it stands still.
      if (state.run && !state.run.ended) ended(state.run);
    }
  }
  function ended(run) {
    run.ended = true;
    run.box.classList.add("is-ended");
  }
  // The lines printed since the last look, at the end of the output; the box stays at its end as it fills unless
  // they scrolled up in it, and holds the last LIVE_LINES lines.
  function draw(run, told) {
    const lines = told.lines || [];
    // Lines the app no longer held when they were asked for are said by one quiet line.
    const missed = told.count - lines.length - run.seen;
    run.seen = told.count;
    if (!lines.length) return;
    const words = lines.map((line) => line.replace(ESCAPES, "").trim()).findLast(Boolean);
    if (words) run.last.textContent = words;
    const atEnd = run.out.scrollHeight - run.out.scrollTop - run.out.clientHeight < 8;
    run.shown += lines.length;
    run.print.add((missed > 0 ? "…\n" : "") + lines.join("\n") + "\n").then(() => {
      if (run.shown > LIVE_LINES * 2) trim(run);
      if (atEnd) run.out.scrollTop = run.out.scrollHeight;
    });
  }
  // The oldest lines leave a long stream, whole lines at a time, and the colours they had with them.
  function trim(run) {
    const text = run.out.textContent.split("\n");
    if (text.length <= LIVE_LINES) return;
    const walk = document.createTreeWalker(run.out, NodeFilter.SHOW_TEXT);
    let over = text.length - LIVE_LINES;
    const gone = [];
    while (over > 0 && walk.nextNode()) {
      const node = walk.currentNode;
      const parts = node.data.split("\n");
      if (parts.length - 1 <= over) {
        over -= parts.length - 1;
        gone.push(node);
      } else {
        node.data = parts.slice(over).join("\n");
        over = 0;
      }
    }
    for (const node of gone) node.remove();
    for (const span of run.out.querySelectorAll("span:empty")) span.remove();
    run.shown = LIVE_LINES;
  }

  return { paint, line, step, live, langOf };
})();
