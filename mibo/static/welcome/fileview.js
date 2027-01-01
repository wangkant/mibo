"use strict";
// A file drawn as it looks in the panel beside the chat (madefiles.js), from what shell/made.py read of it: a deck's
// slides in a frame of their own (deckview.js), a PDF's pages in the webview's own viewer, a Word document's pages (office/preview_doc.py), a workbook's or a CSV
// file's sheets as a grid (preview_sheet.py), and Markdown rendered. Every size on a page is in container query units of
// its own width (cqw), so it scales with the panel and keeps its proportions. Nothing of a file goes into the page as
// markup: text is textContent, looks are set through element.style, a picture is a data: URL the app made, and Markdown
// is drawn from markdown-it's tokens, never from its HTML.
window.paFileView = (() => {
  const { el, button, rove, scrolls } = window.paKit;
  const SVG = "http://www.w3.org/2000/svg";
  // Word's single line is about 1.15 times the size of its default fonts.
  const WORD_LINE = 1.15;
  // A Word table cell's default inner margin (0.08 in) and Word's default tab stops (0.5 in), in points.
  const CELL_PAD = 5.4;
  const TAB = 36;
  // The rows of a long table drawn at first to see where a page ends: more than most pages hold [own choice].
  const ROWS = 100;
  const words = () => paI18n.words("made");

  // A length of `v` points on a slide or page `base` points wide.
  const at = (v, base) => `${((+v || 0) / base) * 100}cqw`;
  // Typefaces as a CSS list, each quoted, then the app's own as the last resort.
  function family(list) {
    const faces = (list || []).filter(Boolean).map((face) => `"${String(face).replace(/["\\]/g, "")}"`);
    return [...faces, "var(--pa-font, sans-serif)"].join(", ");
  }

  // ---------------------------------------------------------------- text, as a deck and a document set it

  function runNode(run, base) {
    const node = el("span", "fv-run", run.t ?? "");
    const style = node.style;
    if (run.s) style.fontSize = at(run.s, base);
    if (run.b) style.fontWeight = "700";
    if (run.i) style.fontStyle = "italic";
    const lines = [run.u && "underline", run.k && "line-through"].filter(Boolean);
    if (lines.length) style.textDecorationLine = lines.join(" ");
    if (run.c) style.color = run.c;
    if (run.f?.length) style.fontFamily = family(run.f);
    if (run.cap) style.textTransform = "uppercase";
    if (run.hl) style.backgroundColor = run.hl;
    if (run.sup) {
      style.verticalAlign = run.sup > 0 ? "super" : "sub";
      style.fontSize = at((run.s || 12) * 0.65, base);
    }
    return node;
  }

  function svgNode(tag, attrs = {}, text = "") {
    const node = document.createElementNS(SVG, tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    if (text) node.textContent = text;
    return node;
  }

  // A chart `w` by `h` points (office/preview_chart.py), as an SVG that scales with what holds it.
  function chartNode(chart, w, h) {
    const box = svgNode("svg", { class: "fv-chart", viewBox: `0 0 ${w} ${h}` });
    const size = (look) => look?.s || chart.ink.s;
    const say = (words, x, y, look, anchor = "middle") => box.append(svgNode("text", { x, y, "font-size": size(look),
      fill: look?.c || chart.ink.c, "text-anchor": anchor, ...(look?.b ? { "font-weight": 700 } : {}) }, words));
    const wide = (words, look) => [...String(words)].reduce((sum, c) => sum + (c > "\u2e7f" ? 1 : 0.55), 0) * size(look);
    const all = chart.plots.flatMap((plot) => plot.series.map((one) => ({ ...one, plot })));
    const room = { l: 4, r: w - 4, t: 4, b: h - 4 };
    if (chart.title) {
      const look = { ...chart.ink, s: chart.ink.s * 1.2 };
      say(chart.title, w / 2, room.t + look.s, look);
      room.t += look.s * 1.8;
    }
    const round = ["pie", "doughnut"].includes(all[0].k);
    if (chart.leg) {
      const rows = round ? chart.cats.map((name, n) => [name, all[0].pts[n]]) : all.map((one) => [one.name, one.c]);
      const s = size(chart.leg);
      const widths = rows.map(([name]) => wide(name, chart.leg) + s * 2.2);
      const beside = ["l", "r", "tr"].includes(chart.leg.at);
      const most = Math.max(...widths);
      const line = widths.reduce((a, b) => a + b, 0);
      let x = beside ? (chart.leg.at === "l" ? room.l : room.r - most) : Math.max(room.l, (w - line) / 2);
      let y = beside ? Math.max(room.t, (h - rows.length * s * 1.6) / 2) : chart.leg.at === "b" ? room.b - s * 1.2 : room.t;
      for (const [n, [name, color]] of rows.entries()) {
        if (color !== "none") box.append(svgNode("rect", { x, y: y + s * 0.15, width: s * 0.75, height: s * 0.75, fill: color }));
        say(name, x + s * 1.1, y + s * 0.85, chart.leg, "start");
        if (beside) y += s * 1.6;
        else x += widths[n];
      }
      if (beside) room[chart.leg.at === "l" ? "l" : "r"] += (chart.leg.at === "l" ? 1 : -1) * (most + 4);
      else room[chart.leg.at === "b" ? "b" : "t"] += (chart.leg.at === "b" ? -1 : 1) * s * 1.9;
    }
    if (round) {
      const one = all[0];
      const sum = one.v.reduce((a, v) => a + Math.max(v || 0, 0), 0) || 1;
      const inside = one.k === "doughnut" || ["ctr", "inEnd", "inBase"].includes(one.at);
      const r = Math.min(room.r - room.l, room.b - room.t) / 2 - (inside ? 4 : size(one.li) * 1.8);
      const cx = (room.l + room.r) / 2;
      const cy = (room.t + room.b) / 2;
      const hole = one.k === "doughnut" ? (r * one.plot.hole) / 100 : 0;
      const p = (angle, radius) => [cx + Math.sin(angle) * radius, cy - Math.cos(angle) * radius];
      let from = 0;
      one.v.forEach((v, n) => {
        const to = from + (Math.max(v || 0, 0) / sum) * Math.PI * 2 - (v === sum ? 1e-4 : 0);
        const large = to - from > Math.PI ? 1 : 0;
        const d = `M ${p(from, r)} A ${r} ${r} 0 ${large} 1 ${p(to, r)} L ${p(to, hole)} ${hole ? `A ${hole} ${hole} 0 ${large} 0 ${p(from, hole)}` : ""} Z`;
        box.append(svgNode("path", { d, fill: one.pts[n], stroke: one.edge === "none" ? "none" : one.edge || "#ffffff", "stroke-width": 1 }));
        const [x, y] = p((from + to) / 2, inside ? (r + hole) / 2 + (hole ? 0 : r * 0.12) : r + size(one.li) * 0.9);
        if (one.lab[n]) say(one.lab[n], x, y + size(one.li) * 0.35, one.li);
        from = to;
      });
      return box;
    }
    const { up, down } = chart;
    const across = all.every((one) => one.k === "bar");
    const count = Math.max(chart.cats.length, ...all.map((one) => one.v.length), 1);
    const spread = all.every((one) => one.k === "points");
    const deep = size(down) * 1.7;
    const long = Math.max(0, ...up.marks.map(([, words]) => wide(words, up))) + 6;
    const names = Math.min((room.r - room.l) * 0.45, Math.max(0, ...chart.cats.map((name) => wide(name, down))) + 6);
    if (across) {
      if (!down.hide) room.l += names;
      if (!up.hide) room.b -= size(up) * 1.6;
      room.r -= size() * 2;
    } else {
      if (!up.hide) room.l += long;
      if (!down.hide) room.b -= deep;
      room.t += size() * 1.2;
    }
    const span = up.max - up.min || 1;
    const length = across ? room.r - room.l : room.b - room.t;
    const value = (v) => (across ? room.l : room.b) + (across ? 1 : -1) * ((Math.min(Math.max(v, up.min), up.max) - up.min) / span) * length;
    const band = (across ? room.b - room.t : room.r - room.l) / count;
    const place = (n) => (across ? room.t : room.l) + ((across ? down.last : !down.last) ? n + 0.5 : count - n - 0.5) * band;
    const rule = (at, color) => box.append(svgNode("line", across ? { x1: at, x2: at, y1: room.t, y2: room.b, stroke: color }
      : { x1: room.l, x2: room.r, y1: at, y2: at, stroke: color }));
    for (const [v, words] of up.marks) {
      if (chart.grid !== "none") rule(value(v), chart.grid);
      if (up.hide) continue;
      if (across) say(words, value(v), room.b + size(up) * 1.2, up);
      else say(words, room.l - 6, value(v) + size(up) * 0.35, up, "end");
    }
    const every = across || spread ? 1 : Math.ceil(Math.max(...chart.cats.map((name) => wide(name, down)), 0) / (band * 1.05));
    if (!down.hide && !spread) chart.cats.forEach((name, n) => {
      if (across) say(name, room.l - 6, place(n) + size(down) * 0.35, down, "end");
      else if (n % every === 0) say(name, place(n), room.b + size(down) * 1.25, down);
    });
    const xs = all.flatMap((one) => one.x || []).filter((v) => v !== null);
    const [left, right] = [Math.min(...xs), Math.max(...xs)];
    const spot = (one, n) => (spread ? room.l + ((one.x[n] - left) / (right - left || 1)) * (room.r - room.l) * 0.94 + (room.r - room.l) * 0.03 : place(n));
    for (const plot of chart.plots) {
      const bars = ["col", "bar"].includes(plot.series[0]?.k);
      const sides = plot.stack ? 1 : plot.series.length;
      const thick = band / (sides + plot.gap / 100);
      const highs = Array(count).fill(0);
      const lows = Array(count).fill(0);
      plot.series.forEach((one, order) => {
        const line = [];
        one.v.forEach((v, n) => {
          if (v === null) return;
          const from = plot.stack ? (v < 0 ? lows : highs)[n] : 0;
          const to = from + v;
          if (plot.stack) (v < 0 ? lows : highs)[n] = to;
          const [a, b] = [value(from), value(to)];
          let [x, y] = across ? [b, place(n)] : [spot(one, n), b];
          if (bars) {
            const at = place(n) - (thick * sides) / 2 + (plot.stack ? 0 : order * thick);
            const shape = across ? { x: Math.min(a, b), y: at, width: Math.abs(b - a), height: thick }
              : { x: at, y: Math.min(a, b), width: thick, height: Math.abs(b - a) };
            if ((one.pts?.[n] || one.c) !== "none") box.append(svgNode("rect", { ...shape, fill: one.pts?.[n] || one.c }));
            if (across) y = at + thick / 2;
            else x = at + thick / 2;
          } else {
            line.push([x, y]);
            if (one.marks) box.append(svgNode("circle", { cx: x, cy: y, r: 2.6, fill: one.c }));
          }
          if (!one.lab[n]) return;
          const s = size(one.li);
          const within = bars && (plot.stack || ["ctr", "inEnd", "inBase"].includes(one.at));
          if (across) say(one.lab[n], within ? (a + b) / 2 : b + (v < 0 ? -4 : 4), y + s * 0.35, one.li, within ? "middle" : v < 0 ? "end" : "start");
          else say(one.lab[n], x, within ? (a + b) / 2 + s * 0.35 : v < 0 && bars ? b + s * 1.1 : y - s * 0.5, one.li);
        });
        if (bars || one.k === "points" || !line.length) return;
        const path = line.map((q) => q.join(" ")).join(" L ");
        if (one.k === "area") box.prepend(svgNode("path", { d: `M ${line[0][0]} ${value(0)} L ${path} L ${line.at(-1)[0]} ${value(0)} Z`, fill: one.c }));
        else if (one.c !== "none") box.append(svgNode("path", { d: `M ${path}`, fill: "none", stroke: one.c, "stroke-width": 2.25, "stroke-linejoin": "round" }));
      });
    }
    if (down.line !== "none") rule(value(0), down.line);
    return box;
  }

  // ---------------------------------------------------------------- a deck

  // The deck `bytes` (an ArrayBuffer) of the file `name` drawn in a frame that has none of the page's rights (deckview.js);
  // `counted(count, cut)` once its slides are known, `failed` when it cannot be drawn. `more`: its first slide alone and small
  // ({ only: [1], small: true }).
  function deck(bytes, name, { counted, failed, ...more } = {}) {
    const frame = el("iframe", "fv-deck");
    frame.setAttribute("sandbox", "allow-scripts");
    frame.title = name;
    frame.src = "/deck";
    const heard = ({ source, data }) => {
      if (!frame.isConnected) return removeEventListener("message", heard);
      if (source !== frame.contentWindow || data?.deck !== true) return undefined;
      if (data.ready) {
        const theme = getComputedStyle(frame);
        frame.contentWindow.postMessage({ deck: bytes, slide: words().slide, hidden: words().hiddenSlide,
          looks: { "--number": theme.getPropertyValue("--pa-muted"), "--line": theme.getPropertyValue("--pa-line") }, ...more }, "*");
      }
      if (data.height) frame.style.height = `${data.height}px`;
      if (data.count !== undefined) counted?.(data.count, data.cut);
      if (data.failed) failed?.();
      return undefined;
    };
    addEventListener("message", heard);
    return frame;
  }

  // ---------------------------------------------------------------- a PDF

  // The blob of the PDF shown last, given back once its frame is gone.
  let shownPdf = null;
  // The PDF `bytes` (an ArrayBuffer) of the file `name` drawn by the webview's own viewer, its pages as wide as the panel
  // (Adobe's PDF Open Parameters, view=FitH): a frame of a blob the page made, as the frame reaches no file of the API.
  function pdf(bytes, name) {
    if (shownPdf && !shownPdf.frame.isConnected) URL.revokeObjectURL(shownPdf.url);
    const frame = el("iframe", "fv-pdf");
    frame.title = name;
    const url = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
    frame.src = `${url}#view=FitH`;
    shownPdf = { frame, url };
    return frame;
  }

  // ---------------------------------------------------------------- a Word document's pages

  function wordParagraph(para, base, fields) {
    const node = el("div", "fv-wp");
    const style = node.style;
    style.fontSize = at(para.s || 10, base);
    style.textAlign = { ctr: "center", r: "right", just: "justify" }[para.a] || "left";
    if (para.goesOn && para.a === "just") style.textAlignLast = "justify";
    if (para.kn) node.dataset.next = "";
    style.tabSize = at(TAB, base);
    if (para.ml) style.marginLeft = at(para.ml, base);
    if (para.mr) style.marginRight = at(para.mr, base);
    if (para.fi) style.textIndent = at(para.fi, base);
    if (para.sb) style.paddingTop = at(para.sb, base);
    if (para.sa) style.paddingBottom = at(para.sa, base);
    style.lineHeight = para.lp ? at(para.lp, base) : String((para.lh || 1) * WORD_LINE);
    if (para.bg) style.backgroundColor = para.bg;
    for (const [side, edge] of Object.entries(para.bd || {})) {
      const name = { t: "Top", b: "Bottom", l: "Left", r: "Right" }[side];
      style[`border${name}`] = `${at(edge.w, base)} solid ${edge.c}`;
      style[`padding${name}`] = at(edge.sp || 1, base);
    }
    if (para.num) {
      const mark = el("span", "fv-bullet", para.num.t);
      mark.style.fontSize = at(para.num.s || para.s, base);
      if (para.num.c) mark.style.color = para.num.c;
      if (para.num.b) mark.style.fontWeight = "700";
      if (para.fi < 0) mark.style.width = at(-para.fi, base);
      else mark.style.paddingRight = "0.5em";
      node.append(mark);
    }
    for (const run of para.runs) {
      if (run.chart) {
        const chart = el("span", "fv-inline-pic");
        chart.style.width = at(run.w, base);
        chart.style.aspectRatio = `${run.w} / ${run.h}`;
        chart.append(chartNode(run.chart, run.w, run.h));
        node.append(chart);
      } else if (run.t === "\t" && para.tabs) {
        const tab = el("span", "fv-tab-stop");
        tab.dataset.stops = JSON.stringify(para.tabs);
        node.append(tab);
      } else if (run.img !== undefined) {
        const image = el(run.img ? "img" : "span", run.img ? "fv-inline-pic" : "fv-inline-pic fv-blank");
        if (run.img) {
          image.src = run.img;
          image.alt = "";
        }
        image.style.width = at(run.w, base);
        image.style.height = at(run.h, base);
        node.append(image);
      } else if (run.field) {
        const number = runNode({ ...run, t: "" }, base);
        fields.push([number, run.field]);
        node.append(number);
      } else node.append(runNode(run, base));
    }
    if (!para.runs.length) node.append(el("span", "fv-run", "\u200b"));
    return node;
  }

  function wordTable(table, base, fields, most) {
    const node = el("table", "fv-wtable");
    const total = table.cols.reduce((a, b) => a + b, 0);
    if (total) node.style.width = at(total, base);
    const cols = el("colgroup");
    for (const width of table.cols) {
      const col = el("col");
      col.style.width = at(width, base);
      cols.append(col);
    }
    node.append(cols);
    for (const row of table.rows.slice(0, most)) {
      const tr = el("tr");
      for (const cell of row.cells) {
        if (!cell) continue;
        const td = el("td");
        if (cell.cs) td.colSpan = cell.cs;
        if (cell.rs) td.rowSpan = cell.rs;
        if (cell.bg) td.style.backgroundColor = cell.bg;
        td.style.verticalAlign = { center: "middle", bottom: "bottom" }[cell.va] || "top";
        td.style.padding = `0 ${at(CELL_PAD, base)}`;
        if (table.border) td.style.border = `${at(0.5, base)} solid ${table.border}`;
        for (const [side, edge] of Object.entries(cell.bd || {}))
          td.style[`border${side}`] = edge ? `${at(edge.w, base)} solid ${edge.c}` : "none";
        for (const block of cell.blocks) td.append(wordBlock(block, base, fields));
        tr.append(td);
      }
      node.append(tr);
    }
    return node;
  }

  // The tabs of the paragraphs in `node`, each as wide as to its next stop; what follows a right or a centred stop ends or
  // is centred there, and a leader's dots fill it.
  function tabbed(node, base) {
    const all = node.classList.contains("fv-wp") ? [node] : [...node.querySelectorAll(".fv-wp")];
    for (const para of all) {
      const box = para.getBoundingClientRect();
      const unit = para.closest(".fv-page").clientWidth / base;
      const start = box.left - parseFloat(getComputedStyle(para).marginLeft);
      for (const tab of para.querySelectorAll(".fv-tab-stop")) {
        const here = (tab.getBoundingClientRect().left - start) / unit;
        const stops = JSON.parse(tab.dataset.stops);
        const [stop, kind, dots] = stops.find(([to]) => to > here + 0.5) || [(Math.floor(here / TAB) + 1) * TAB, "left", ""];
        let after = 0;
        if (kind !== "left") {
          const range = document.createRange();
          range.setStartAfter(tab);
          const next = [...para.querySelectorAll(".fv-tab-stop")].find((one) => tab.compareDocumentPosition(one) & 4);
          if (next) range.setEndBefore(next);
          else range.setEndAfter(para.lastChild);
          after = (range.getBoundingClientRect().width / unit) * (kind === "center" ? 0.5 : 1);
        }
        tab.style.width = at(Math.max(stop - here - after, 1), base);
        if (dots) tab.classList.add("fv-dots");
      }
    }
  }

  // `most`: of a table, no more than its first rows.
  function wordBlock(block, base, fields, most) {
    return block.table ? wordTable(block.table, base, fields, most) : wordParagraph(block, base, fields);
  }

  // ---- a block that runs past a page's foot, in two as Word cuts it: [what stays, the rest for the next page], null
  // when nothing of it fits. `alone`: it has the page to itself, so what cannot be cut stays and only what follows goes on

  // The space after a paragraph may hang over the foot.
  const bottomOf = (node) =>
    node.getBoundingClientRect().bottom - (node.tagName === "TABLE" ? 0 : parseFloat(getComputedStyle(node).paddingBottom));

  // Between two lines, at least two of them on either page (w:widowControl, on in Word when a document does not say).
  function cutParagraph(para, node, foot) {
    if (para.runs.some((run) => run.img !== undefined)) return null;
    const texts = [...node.querySelectorAll(".fv-run")].map((run) => run.firstChild);
    const height = parseFloat(getComputedStyle(node).lineHeight);
    const range = document.createRange();
    const middle = (box) => (box.top + box.bottom) / 2;
    const lines = [];
    for (const text of texts) {
      if (!text) continue;
      range.selectNodeContents(text);
      for (const box of range.getClientRects())
        if (!lines.length || middle(box) - lines.at(-1) > height / 2) lines.push(middle(box));
    }
    const fit = Math.min(lines.filter((line) => line + height / 2 <= foot).length, lines.length - 2);
    if (fit < 2) return null;
    const below = (n, k) => {
      range.setStart(texts[n], k);
      range.setEnd(texts[n], k + 1);
      return middle(range.getBoundingClientRect()) > lines[fit] - height / 2;
    };
    const n = texts.findIndex((text, i) => text?.length && below(i, text.length - 1));
    let k = 0;
    for (let last = texts[n].length - 1; k < last; ) {
      const mid = (k + last) >> 1;
      if (below(n, mid)) last = mid;
      else k = mid + 1;
    }
    const run = para.runs[n];
    return [{ ...para, runs: [...para.runs.slice(0, n), { ...run, t: run.t.slice(0, k) }], sa: 0, goesOn: true },
      { ...para, runs: [{ ...run, t: run.t.slice(k) }, ...para.runs.slice(n + 1)], sb: 0, fi: 0, num: null }];
  }

  // Rows in two above row `at`: a cell that spans the cut ends there and goes on below it, empty. `grown`: 1 when the
  // row above the cut is the upper part of the one below it.
  function divide(rows, at, grown) {
    const [above, below] = [rows.slice(0, at), rows.slice(at)].map((part) => part.map((row) => ({ ...row, cells: [...row.cells] })));
    const held = new Map();
    const each = (row, seen) => {
      let column = 0;
      row.cells.forEach((cell, k) => {
        seen(cell, k, column);
        column += (cell || held.get(column)?.cell)?.cs || 1;
      });
    };
    above.forEach((row, start) => each(row, (cell, k, column) => cell && held.set(column, { cell, row, k, start })));
    each(below[0], (cell, k, column) => {
      const from = held.get(column);
      if (cell || !from) return;
      from.row.cells[from.k] = { ...from.cell, rs: at - from.start };
      below[0].cells[k] = { ...from.cell, blocks: [], rs: from.start + (from.cell.rs || 1) + grown - at };
    });
    return [above, below];
  }

  function cutCell(cell, node, foot, page, alone) {
    let at = [...node.children].findIndex((child) => bottomOf(child) > foot);
    if (at < 0) return [cell.blocks, []];
    const halves = cut(cell.blocks[at], node.children[at], foot, page, alone && at === 0);
    if (halves) return [[...cell.blocks.slice(0, at), halves[0]], [halves[1], ...cell.blocks.slice(at + 1)]];
    if (alone) at = Math.max(at, 1);
    return [cell.blocks.slice(0, at), cell.blocks.slice(at)];
  }

  // Between two rows, the header repeated above the rest (w:tblHeader) unless it takes half the page; a row that no page
  // has room for under it, inside its cells.
  function cutTable(table, node, foot, page, alone) {
    const { rows } = table;
    const high = (k) => node.rows[k].getBoundingClientRect().height;
    const at = [...node.rows].findIndex((row) => row.getBoundingClientRect().bottom > foot);
    let heads = Math.max(rows.findIndex((row) => !row.head), 0);
    let room = page;
    for (let k = 0; k < heads; k += 1) room -= high(k);
    if (at < heads || room < page / 2) [heads, room] = [0, page];
    let halves = null;
    if (high(at) > room) {
      const cells = [...node.rows[at].cells];
      const parts = rows[at].cells.map((cell) => cell && cutCell(cell, cells.shift(), foot, page, alone && at === heads));
      // A cell with words has some of them above the cut, else the row goes on whole.
      const filled = parts.filter((part) => part?.[0].length || part?.[1].length);
      if (filled.every((part) => part[0].length) && filled.some((part) => part[1].length)) {
        const half = (side) => ({ ...rows[at], cells: rows[at].cells.map((cell, k) =>
          cell && { ...cell, blocks: parts[k][side], rs: side ? cell.rs : 1 }) });
        halves = divide([...rows.slice(0, at), half(0), half(1), ...rows.slice(at + 1)], at + 1, 1);
      }
    }
    if (!halves && at > heads) halves = divide(rows, at, 0);
    if (!halves && alone && at + 1 < rows.length) halves = divide(rows, at + 1, 0);
    return halves && [{ table: { ...table, rows: halves[0] } },
      { table: { ...table, rows: [...rows.slice(0, heads), ...halves[1]] } }];
  }

  const cut = (block, node, foot, page, alone) =>
    block.table ? cutTable(block.table, node, foot, page, alone) : cutParagraph(block, node, foot);

  // The document's blocks laid out on pages of its size: what runs past a page's foot goes on on the next page, and a
  // page break starts one.
  function pages(view, holder, counted) {
    const { page } = view;
    const base = page.w;
    const list = el("div", "fv-pages");
    holder.append(list);
    const fields = [];
    let body = null;
    let count = 0;
    let section = 0;
    let first = true;
    function sheet() {
      const bandsOf = [];
      const face = el("div", "fv-page");
      face.style.aspectRatio = `${page.w} / ${page.h}`;
      count += 1;
      face.setAttribute("role", "group");
      face.setAttribute("aria-label", paI18n.t("made.page", { n: count }));
      const own = view.sections[section];
      const [top, right, bottom, left] = own.m || page.m;
      const inner = el("div", "fv-page-body");
      Object.assign(inner.style, { top: at(top, base), right: at(right, base), bottom: at(bottom, base),
        left: at(left, base) });
      // The first page of a section with a first page of its own takes its own header and footer.
      const bands = first && own.first ? own.first : own;
      first = false;
      for (const [kind, blocks] of [["head", bands.header], ["foot", bands.footer]]) {
        if (!blocks) continue;
        const band = el("div", `fv-page-${kind}`);
        Object.assign(band.style, { left: at(left, base), right: at(right, base) });
        band.style[kind === "head" ? "top" : "bottom"] = at(Math.min(36, (kind === "head" ? top : bottom) / 2), base);
        const numbers = [];
        for (const block of blocks) band.append(wordBlock(block, base, numbers));
        for (const [node, field] of numbers) fields.push([node, field, count]);
        face.append(band);
        bandsOf.push(band);
      }
      face.append(inner);
      list.append(face);
      for (const band of bandsOf) tabbed(band, base);
      body = inner;
    }
    sheet();
    for (const block of view.blocks) {
      if (block.break) {
        if (block.section) {
          section = block.section;
          first = true;
        }
        if (body.childElementCount || block.section) sheet();
        continue;
      }
      for (let left = block, most = ROWS; left; ) {
        const node = wordBlock(left, base, fields, most);
        body.append(node);
        tabbed(node, base);
        const foot = body.getBoundingClientRect().bottom + 1;
        if (bottomOf(node) <= foot) {
          if (!(left.table?.rows.length > most)) break;
          node.remove();
          most *= 2;
          continue;
        }
        const alone = body.childElementCount === 1;
        // A table whose rows are each kept with the next one goes on the next page whole.
        const whole = left.table?.rows.length > 1 && left.table.rows.slice(0, -1).every((row) => row.cells.some((cell) => cell?.blocks[0]?.kn));
        const halves = whole && !alone ? null : cut(left, node, foot, body.clientHeight, alone);
        // Taller than a page and of one piece, such as a picture.
        if (!halves && alone) break;
        // What is kept with the next paragraph (w:keepNext), as a heading is, goes with it.
        let kept = [];
        for (let one = node.previousElementSibling; !halves && one?.dataset.next !== undefined; one = one.previousElementSibling)
          kept.unshift(one);
        node.remove();
        if (kept.length === body.childElementCount) kept = [];
        if (halves) {
          body.append(wordBlock(halves[0], base, fields));
          tabbed(body.lastElementChild, base);
        }
        left = halves ? halves[1] : left;
        sheet();
        body.append(...kept);
      }
    }
    for (const [node, field, n] of fields) node.textContent = String(field === "pages" ? count : n || "");
    counted?.(count);
    return list;
  }

  // ---------------------------------------------------------------- sheets

  function grid(sheet) {
    const scroller = scrolls(el("div", "fv-grid-wrap"));
    const table = el("table", sheet.plain ? "fv-grid fv-plain" : "fv-grid");
    const head = el("tr");
    head.append(el("th", "fv-corner"));
    sheet.cols.forEach((letter, k) => {
      const th = el("th", "", letter);
      if (sheet.widths[k]) th.style.minWidth = `${Math.round(sheet.widths[k] * 1.33)}px`;
      head.append(th);
    });
    const thead = el("thead");
    thead.append(head);
    table.append(thead);
    const tbody = el("tbody");
    for (const row of sheet.rows) {
      const tr = el("tr");
      tr.append(el("th", "", String(row.n)));
      if (row.h) tr.style.height = `${row.h * 1.333}px`;
      for (const [k, cell] of row.cells.entries()) {
        if (!cell) continue;
        const td = el("td", "", cell.v);
        // Words go on over the empty cells beside them, as in Excel.
        if (cell.v && !cell.n && !cell.cs && (!cell.a || cell.a === "l") && row.cells[k + 1]?.v === "") td.classList.add("fv-goes-on");
        if (cell.cs) td.colSpan = cell.cs;
        if (cell.rs) td.rowSpan = cell.rs;
        if (cell.b) td.style.fontWeight = "600";
        if (cell.i || cell.fx) td.style.fontStyle = "italic";
        if (cell.s) td.style.fontSize = `${cell.s * 1.333}px`;
        for (const [side, edge] of Object.entries(cell.bd || {})) td.style[`border${side}`] = `${edge.w}px solid ${edge.c}`;
        if (cell.c) td.style.color = cell.c;
        if (cell.bg) td.style.backgroundColor = cell.bg;
        const align = { l: "left", c: "center", r: "right" }[cell.a] || (cell.n ? "right" : "");
        if (align) td.style.textAlign = align;
        if (cell.n) td.classList.add("fv-num");
        tr.append(td);
      }
      tbody.append(tr);
    }
    table.append(tbody);
    scroller.append(table);
    return scroller;
  }

  // The charts and pictures of a sheet over its cells, each from the corner of the cell it is kept at. Called once the
  // grid is on the page, whose cells are as wide as their words.
  function overlay(sheet, scroller) {
    const table = scroller.firstElementChild;
    scroller.classList.add("fv-over");
    const zero = table.getBoundingClientRect();
    const row = (n) => table.tBodies[0].rows[n]?.firstElementChild.getBoundingClientRect();
    const col = (n) => table.tHead.rows[0].cells[n + 1]?.getBoundingClientRect();
    for (const one of sheet.over || []) {
      const [x, y] = [col(one.at[0]), row(one.at[1])];
      if (!x || !y) continue;
      const node = el(one.img ? "img" : "div", "fv-on-sheet");
      if (one.img) {
        node.src = one.img;
        node.alt = "";
      }
      Object.assign(node.style, { left: `${x.left - zero.left}px`, top: `${y.top - zero.top}px`, width: `${one.w * 1.333}px`, height: `${one.h * 1.333}px` });
      if (one.chart) node.append(chartNode(one.chart, one.w, one.h));
      scroller.append(node);
    }
  }

  function sheets(view) {
    const box = el("div", "fv-sheets");
    const shown = el("div", "fv-sheet");
    const named = view.sheets.filter((one) => one.name);
    if (named.length > 1) {
      const tabs = el("div", "fv-tabs");
      tabs.setAttribute("role", "tablist");
      shown.setAttribute("role", "tabpanel");
      // The arrow keys go among them, and the one that is on is the Tab key's stop.
      rove(tabs, () => [...tabs.children], true);
      const pick = (k) => {
        for (const [n, tab] of [...tabs.children].entries()) {
          tab.setAttribute("aria-selected", String(n === k));
          tab.tabIndex = n === k ? 0 : -1;
        }
        shown.setAttribute("aria-label", view.sheets[k].name);
        const cells = grid(view.sheets[k]);
        shown.replaceChildren(cells);
        // The first is picked before the box is on the page.
        requestAnimationFrame(() => overlay(view.sheets[k], cells));
      };
      view.sheets.forEach((one, k) => {
        const tab = button("fv-tab", one.name, () => pick(k));
        tab.setAttribute("role", "tab");
        tabs.append(tab);
      });
      box.append(tabs, shown);
      pick(0);
    } else {
      box.append(shown);
      if (view.sheets[0]) {
        const cells = grid(view.sheets[0]);
        shown.append(cells);
        requestAnimationFrame(() => overlay(view.sheets[0], cells));
      }
    }
    return box;
  }

  // ---------------------------------------------------------------- Markdown

  // CommonMark with GitHub's tables, as the chat reads a reply (chattext.js); no HTML in the file is drawn.
  let reader = null;
  function markdown(text) {
    reader ??= window.markdownit({ html: false, linkify: false });
    const tokens = reader.parse(String(text || ""), {});
    const root = el("div", "fv-md");
    const stack = [root];
    const top = () => stack[stack.length - 1];
    function inline(parent, children) {
      const marks = [parent];
      const here = () => marks[marks.length - 1];
      for (const token of children || []) {
        if (token.type === "text") here().append(token.content);
        else if (token.type === "code_inline") here().append(el("code", "", token.content));
        else if (token.type === "softbreak") here().append(" ");
        else if (token.type === "hardbreak") here().append(el("br"));
        else if (token.type === "image") here().append(el("span", "fv-md-alt", token.content || token.attrGet("src") || ""));
        else if (token.nesting === 1) {
          // A link is drawn as its words, its address on hover: a file's link is not followed from here.
          const node = el(token.tag === "a" ? "span" : token.tag, token.tag === "a" ? "fv-md-link" : "");
          if (token.tag === "a") node.title = token.attrGet("href") || "";
          here().append(node);
          marks.push(node);
        } else if (token.nesting === -1 && marks.length > 1) marks.pop();
      }
    }
    for (const token of tokens) {
      if (token.type === "inline") inline(top(), token.children);
      else if (token.type === "fence" || token.type === "code_block") top().append(scrolls(el("pre", "fv-md-code", token.content)));
      else if (token.type === "hr") top().append(el("hr"));
      // A tight list's paragraphs are not drawn as paragraphs (markdown-it marks them hidden).
      else if (token.hidden && token.nesting === 1) stack.push(top());
      else if (token.nesting === 1) {
        const node = el(token.tag);
        const align = token.attrGet("style")?.match(/text-align:(left|right|center)/)?.[1];
        if (align) node.style.textAlign = align;
        if (token.tag === "ol" && token.attrGet("start")) node.start = +token.attrGet("start");
        if (token.tag === "table") {
          const wrap = scrolls(el("div", "fv-md-table"));
          wrap.append(node);
          top().append(wrap);
        } else top().append(node);
        stack.push(node);
      } else if (token.nesting === -1 && stack.length > 1) stack.pop();
    }
    return root;
  }

  return { deck, pdf, pages, sheets, grid, overlay, markdown };
})();
