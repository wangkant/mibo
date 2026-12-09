"use strict";
// A file drawn as it looks in the panel beside the chat (madefiles.js), from what shell/made.py read of it: a deck's
// slides (office/preview_deck.py), a Word document's pages (preview_doc.py), a workbook's or a CSV file's sheets as a
// grid (preview_sheet.py), and Markdown rendered. Web viewers of Office files lay a slide's or a page's parts out in
// HTML the same way (Office for the web's reading view, PPTXjs, docx-preview); every size here is in container query
// units of the slide's or page's own width (cqw), so a slide or page scales with the panel and keeps its proportions.
// Nothing of a file goes into the page as markup: text is textContent, looks are set through element.style, a
// picture is a data: URL the app made, and Markdown is drawn from markdown-it's tokens, never from its HTML.
window.paFileView = (() => {
  const { el, button } = window.paKit;
  const SVG = "http://www.w3.org/2000/svg";
  // PowerPoint's single line is about 1.2 times the font size; Word's about 1.15 for its default fonts.
  const DECK_LINE = 1.2;
  const WORD_LINE = 1.15;
  // A Word table cell's default inner margin (0.08 in), in points.
  const CELL_PAD = 5.4;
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

  // A deck's paragraph: its bullet or number hanging in its indent, its spacing and its runs.
  function slideParagraph(para, base) {
    const node = el("div", "fv-p");
    const style = node.style;
    style.fontSize = at(para.s, base);
    style.textAlign = { ctr: "center", r: "right", just: "justify", dist: "justify" }[para.a] || "left";
    if (para.ml) style.paddingLeft = at(para.ml, base);
    if (para.in) style.textIndent = at(para.in, base);
    if (para.sb) style.paddingTop = at(para.sb, base);
    if (para.sa) style.paddingBottom = at(para.sa, base);
    if (para.lp) style.lineHeight = at(para.lp, base);
    else style.lineHeight = String((para.lh || 1) * DECK_LINE);
    if (para.bu) {
      const mark = el("span", "fv-bullet", para.bu.t);
      if (para.bu.c) mark.style.color = para.bu.c;
      if (para.bu.f) mark.style.fontFamily = family([para.bu.f]);
      mark.style.fontSize = at(para.bu.s || para.s, base);
      if (para.in < 0) mark.style.width = at(-para.in, base);
      else mark.style.paddingRight = "0.4em";
      node.append(mark);
    }
    for (const run of para.runs) node.append(runNode(run, base));
    // An empty paragraph keeps its line.
    if (!para.runs.some((run) => run.t)) node.append(el("span", "fv-run", "\u200b"));
    return node;
  }

  function frameText(frame, text, base) {
    const box = el("div", `fv-frame fv-anchor-${text.anchor || "t"}`);
    const [l, t, r, b] = text.ins || [7.2, 3.6, 7.2, 3.6];
    Object.assign(box.style, { paddingLeft: at(l, base), paddingTop: at(t, base), paddingRight: at(r, base),
      paddingBottom: at(b, base) });
    if (!text.wrap) box.classList.add("fv-nowrap");
    if (text.vert) box.classList.add("fv-vert");
    for (const para of text.paras) box.append(slideParagraph(para, base));
    frame.append(box);
  }

  // ---------------------------------------------------------------- a slide's parts

  function place(node, shape, deck) {
    const style = node.style;
    style.left = `${(shape.x / deck.w) * 100}%`;
    style.top = `${(shape.y / deck.h) * 100}%`;
    style.width = `${(shape.w / deck.w) * 100}%`;
    style.height = `${(shape.h / deck.h) * 100}%`;
    const turns = [shape.rot && `rotate(${shape.rot}deg)`, shape.fh && "scaleX(-1)", shape.fv && "scaleY(-1)"];
    if (turns.some(Boolean)) style.transform = turns.filter(Boolean).join(" ");
  }

  function paint(node, fill) {
    if (fill.fill) node.style.backgroundColor = fill.fill;
    if (fill.grad?.length) {
      const stops = fill.grad.map(([pos, color]) => `${color} ${pos}%`).join(", ");
      node.style.backgroundImage = `linear-gradient(${fill.angle ?? 180}deg, ${stops})`;
    }
    if (fill.img) {
      node.style.backgroundImage = `url("${fill.img}")`;
      node.style.backgroundSize = "100% 100%";
    }
  }

  function shapeNode(shape, deck) {
    const node = el("div", "fv-shape");
    place(node, shape, deck);
    const back = el("div", "fv-ground");
    paint(back, shape);
    if (shape.geom === "ellipse") back.style.borderRadius = "50%";
    if (shape.geom === "roundRect" && shape.r) back.style.borderRadius = at(shape.r, deck.w);
    if (shape.poly) back.style.clipPath = `polygon(${shape.poly.map(([x, y]) => `${x * 100}% ${y * 100}%`).join(", ")})`;
    if (shape.ln && !shape.poly) back.style.border = `${at(shape.ln.w, deck.w)} solid ${shape.ln.c}`;
    node.append(back);
    // Text stands upright in a flipped shape, as PowerPoint draws it.
    if (shape.text) frameText(node, shape.text, deck.w);
    return node;
  }

  function lineNode(line, deck) {
    const box = document.createElementNS(SVG, "svg");
    box.setAttribute("class", "fv-lines");
    box.setAttribute("viewBox", `0 0 ${deck.w} ${deck.h}`);
    box.setAttribute("preserveAspectRatio", "none");
    const stroke = document.createElementNS(SVG, "line");
    for (const [name, value] of [["x1", line.x1], ["y1", line.y1], ["x2", line.x2], ["y2", line.y2],
      ["stroke", line.c], ["stroke-width", Math.max(line.w, 0.5)]]) stroke.setAttribute(name, value);
    box.append(stroke);
    return box;
  }

  function pictureNode(shape, deck) {
    const node = el(shape.img ? "img" : "div", shape.img ? "fv-pic" : "fv-pic fv-blank");
    place(node, shape, deck);
    if (shape.img) {
      node.src = shape.img;
      node.alt = "";
    }
    if (shape.c) node.style.outline = `${at(shape.w || 1, deck.w)} solid ${shape.c}`;
    return node;
  }

  function tableNode(shape, deck) {
    const node = el("div", "fv-table");
    place(node, shape, deck);
    node.style.transform = "";
    const table = el("table");
    const total = shape.cols.reduce((a, b) => a + b, 0) || 1;
    const cols = el("colgroup");
    for (const width of shape.cols) {
      const col = el("col");
      col.style.width = `${(width / total) * 100}%`;
      cols.append(col);
    }
    table.append(cols);
    for (const row of shape.rows) {
      const tr = el("tr");
      tr.style.height = at(row.h, deck.w);
      for (const cell of row.cells) {
        if (!cell) continue;
        const td = el("td");
        if (cell.cs) td.colSpan = cell.cs;
        if (cell.rs) td.rowSpan = cell.rs;
        paint(td, cell);
        const [l, t, r, b] = cell.ins || [7.2, 3.6, 7.2, 3.6];
        Object.assign(td.style, { paddingLeft: at(l, deck.w), paddingTop: at(t, deck.w), paddingRight: at(r, deck.w),
          paddingBottom: at(b, deck.w), verticalAlign: { ctr: "middle", b: "bottom" }[cell.anchor] || "top" });
        for (const [side, edge] of Object.entries(cell.edges || {})) {
          const name = { l: "borderLeft", t: "borderTop", r: "borderRight", b: "borderBottom" }[side];
          td.style[name] = `${at(edge.w, deck.w)} solid ${edge.c}`;
        }
        for (const para of cell.paras) td.append(slideParagraph(para, deck.w));
        tr.append(td);
      }
      table.append(tr);
    }
    node.append(table);
    return node;
  }

  // ---------------------------------------------------------------- charts, from their own numbers

  function svgNode(tag, attrs = {}, text = "") {
    const node = document.createElementNS(SVG, tag);
    for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
    if (text) node.textContent = text;
    return node;
  }

  function chartNode(shape, deck) {
    const chart = shape.chart;
    const { w, h } = shape;
    const box = svgNode("svg", { class: "fv-chart", viewBox: `0 0 ${w} ${h}` });
    const node = el("div", "fv-shape");
    place(node, shape, deck);
    node.append(box);
    const font = Math.max(8, Math.min(14, Math.min(w, h) * 0.045));
    // Text and lines in the colours the chart gives (preview_deck._chart), else a light deck's defaults.
    const ink = chart.ink || "#404040";
    const grid = chart.grid === "none" ? "" : chart.grid || "#e5e5e5";
    const axis = chart.axis === "none" ? "" : chart.axis || "#bfbfbf";
    const series = chart.series.filter((one) => one.v.length);
    if (!series.length) return node;
    const legend = chart.legend && series.length > 1;
    const top = legend ? font * 2.2 : font;
    if (legend) {
      let x = font;
      for (const one of series) {
        box.append(svgNode("rect", { x, y: font * 0.4, width: font * 0.8, height: font * 0.8, fill: one.c }));
        box.append(svgNode("text", { x: x + font, y: font * 1.15, "font-size": font, fill: chart.leg || ink }, one.name));
        x += font * 2 + one.name.length * font * 0.7;
      }
    }
    if (chart.type === "pie" || chart.type === "doughnut") {
      const values = series[0].v.map((v) => Math.max(v || 0, 0));
      const sum = values.reduce((a, b) => a + b, 0) || 1;
      const r = Math.min(w, h - top) / 2 - font * 2.4;
      const cx = w / 2;
      const cy = top + (h - top) / 2;
      let angle = -Math.PI / 2;
      values.forEach((value, k) => {
        const turn = (value / sum) * Math.PI * 2;
        const end = angle + turn;
        const large = turn > Math.PI ? 1 : 0;
        const p = (a, radius) => `${cx + Math.cos(a) * radius} ${cy + Math.sin(a) * radius}`;
        const d = values.length === 1 ? `M ${p(0, r)} A ${r} ${r} 0 1 1 ${p(Math.PI, r)} A ${r} ${r} 0 1 1 ${p(0, r)} Z`
          : `M ${cx} ${cy} L ${p(angle, r)} A ${r} ${r} 0 ${large} 1 ${p(end, r)} Z`;
        const edge = series[0].edge === "none" ? "none" : series[0].edge || "#ffffff";
        box.append(svgNode("path", { d, fill: series[0].pts?.[k] || series[0].c, stroke: edge, "stroke-width": 1 }));
        const label = [chart.cats[k], series[0].lab[k]].filter(Boolean).join(" ");
        if (label && value) {
          const mid = angle + turn / 2;
          const [lx, ly] = p(mid, r + font * 1.2).split(" ").map(Number);
          box.append(svgNode("text", { x: lx, y: ly, "font-size": font, fill: series[0].li || ink,
            "text-anchor": Math.cos(mid) > 0.2 ? "start" : Math.cos(mid) < -0.2 ? "end" : "middle" }, label));
        }
        angle = end;
      });
      if (chart.type === "doughnut") box.append(svgNode("circle", { cx, cy, r: r * 0.5, fill: "#ffffff" }));
      return node;
    }
    const all = series.flatMap((one) => one.v).filter((v) => v != null);
    const stacked = chart.stack && series.length > 1;
    const sums = chart.cats.map((_, k) => series.reduce((a, one) => a + Math.max(one.v[k] || 0, 0), 0));
    const high = Math.max(0, ...(stacked ? sums : all));
    const low = Math.min(0, ...all);
    const span = high - low || 1;
    const across = chart.type === "bar";
    const left = across ? Math.min(w * 0.3, font * 6) : font * 1.2;
    const plot = { x: left, y: top + font * 1.6, w: w - left - font, h: h - top - font * 4 };
    const count = Math.max(chart.cats.length, ...series.map((one) => one.v.length));
    const band = (across ? plot.h : plot.w) / count;
    const scale = (v) => ((v - low) / span) * (across ? plot.w : plot.h);
    // Gridlines across the value axis, as PowerPoint's default chart has them.
    for (let k = 0; grid && k <= 4; k += 1) {
      const at4 = (k / 4) * (across ? plot.w : plot.h);
      box.append(across
        ? svgNode("line", { x1: plot.x + at4, y1: plot.y, x2: plot.x + at4, y2: plot.y + plot.h, stroke: grid })
        : svgNode("line", { x1: plot.x, y1: plot.y + plot.h - at4, x2: plot.x + plot.w, y2: plot.y + plot.h - at4,
          stroke: grid }));
    }
    chart.cats.forEach((cat, k) => {
      const mid = (k + 0.5) * band;
      box.append(across
        ? svgNode("text", { x: plot.x - font * 0.4, y: plot.y + mid + font * 0.35, "font-size": font, fill: ink,
          "text-anchor": "end" }, cat)
        : svgNode("text", { x: plot.x + mid, y: plot.y + plot.h + font * 1.3, "font-size": font, fill: ink,
          "text-anchor": "middle" }, cat));
    });
    const zero = scale(0);
    if (chart.type === "line" || chart.type === "area") {
      for (const one of series) {
        const points = one.v.map((v, k) => (v == null ? null : [plot.x + (k + 0.5) * band, plot.y + plot.h - scale(v)]));
        const kept = points.filter(Boolean);
        if (chart.type === "area" && kept.length)
          box.append(svgNode("path", { d: `M ${kept[0][0]} ${plot.y + plot.h - zero} ${kept.map((q) => `L ${q[0]} ${q[1]}`).join(" ")} L ${kept.at(-1)[0]} ${plot.y + plot.h - zero} Z`,
            fill: one.c, opacity: 0.35 }));
        box.append(svgNode("polyline", { points: kept.map((q) => q.join(",")).join(" "), fill: "none", stroke: one.c,
          "stroke-width": Math.max(1.5, font * 0.18) }));
        points.forEach((q, k) => {
          if (!q) return;
          box.append(svgNode("circle", { cx: q[0], cy: q[1], r: font * 0.28, fill: one.c }));
          if (one.lab[k]) box.append(svgNode("text", { x: q[0], y: q[1] - font * 0.6, "font-size": font, fill: one.li || ink,
            "text-anchor": "middle" }, one.lab[k]));
        });
      }
      return node;
    }
    const groups = stacked ? 1 : series.length;
    const bar = (band * 0.62) / groups;
    const base = chart.cats.map(() => 0);
    series.forEach((one, n) => {
      one.v.forEach((v, k) => {
        if (v == null) return;
        const from = stacked ? base[k] : 0;
        const a = scale(from + Math.min(v, 0) + (stacked ? 0 : 0));
        const b = scale(from + Math.max(v, 0));
        const lo = stacked ? scale(from) : Math.min(scale(v), zero);
        const length = stacked ? b - scale(from) : Math.abs(scale(v) - zero);
        const offset = k * band + band * 0.19 + (stacked ? 0 : n * bar);
        box.append(across
          ? svgNode("rect", { x: plot.x + lo, y: plot.y + offset, width: Math.max(length, 0.5), height: bar, fill: one.c })
          : svgNode("rect", { x: plot.x + offset, y: plot.y + plot.h - lo - length, width: bar, height: Math.max(length, 0.5),
            fill: one.c }));
        if (one.lab[k] && !stacked) box.append(across
          ? svgNode("text", { x: plot.x + Math.max(a, b) + font * 0.3, y: plot.y + offset + bar / 2 + font * 0.35,
            "font-size": font, fill: one.li || ink }, one.lab[k])
          : svgNode("text", { x: plot.x + offset + bar / 2, y: plot.y + plot.h - Math.max(a, b) - font * 0.4,
            "font-size": font, fill: one.li || ink, "text-anchor": "middle" }, one.lab[k]));
        if (stacked) base[k] += Math.max(v, 0);
      });
    });
    if (axis) box.append(across
      ? svgNode("line", { x1: plot.x + zero, y1: plot.y, x2: plot.x + zero, y2: plot.y + plot.h, stroke: axis })
      : svgNode("line", { x1: plot.x, y1: plot.y + plot.h - zero, x2: plot.x + plot.w, y2: plot.y + plot.h - zero,
        stroke: axis }));
    return node;
  }

  // ---------------------------------------------------------------- a deck

  function deck(view) {
    const w = words();
    const list = el("div", "fv-deck");
    view.slides.forEach((slide, n) => {
      const figure = el("figure", "fv-slide-wrap");
      const label = el("figcaption", "fv-slide-no", String(n + 1));
      const face = el("div", "fv-slide");
      face.setAttribute("role", "img");
      face.setAttribute("aria-label", paI18n.t("made.slide", { n: n + 1 }));
      face.style.aspectRatio = `${view.w} / ${view.h}`;
      paint(face, slide.bg);
      if (slide.bg.img) face.style.backgroundSize = "cover";
      if (slide.hidden) {
        figure.classList.add("fv-hidden");
        label.title = w.hiddenSlide;
      }
      for (const shape of slide.shapes) {
        const made = { sp: shapeNode, line: lineNode, pic: pictureNode, table: tableNode, chart: chartNode }[shape.k];
        if (made) face.append(made(shape, view));
      }
      figure.append(label, face);
      list.append(figure);
    });
    return list;
  }

  // ---------------------------------------------------------------- a Word document's pages

  function wordParagraph(para, base, fields) {
    const node = el("div", "fv-wp");
    const style = node.style;
    style.fontSize = at(para.s || 10, base);
    style.textAlign = { ctr: "center", r: "right", just: "justify" }[para.a] || "left";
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
      if (run.img !== undefined) {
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

  function wordTable(table, base, fields) {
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
    for (const row of table.rows) {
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
        for (const block of cell.blocks) td.append(wordBlock(block, base, fields));
        tr.append(td);
      }
      node.append(tr);
    }
    return node;
  }

  function wordBlock(block, base, fields) {
    return block.table ? wordTable(block.table, base, fields) : wordParagraph(block, base, fields);
  }

  // The document's blocks laid out on pages of its size: a block that would run past a page's foot starts the next
  // page, as Word moves a paragraph that does not fit (its lines are not split here); a page break starts one too.
  function pages(view, holder, counted) {
    const { page } = view;
    const base = page.w;
    const list = el("div", "fv-pages");
    holder.append(list);
    const fields = [];
    let body = null;
    let count = 0;
    function sheet() {
      const face = el("div", "fv-page");
      face.style.aspectRatio = `${page.w} / ${page.h}`;
      count += 1;
      face.setAttribute("role", "img");
      face.setAttribute("aria-label", paI18n.t("made.page", { n: count }));
      const [top, right, bottom, left] = page.m;
      const inner = el("div", "fv-page-body");
      Object.assign(inner.style, { top: at(top, base), right: at(right, base), bottom: at(bottom, base),
        left: at(left, base) });
      // The first page of a document with a first page of its own takes its own header and footer.
      const bands = count === 1 && view.first ? view.first : view;
      for (const [kind, blocks] of [["head", bands.header], ["foot", bands.footer]]) {
        if (!blocks) continue;
        const band = el("div", `fv-page-${kind}`);
        Object.assign(band.style, { left: at(left, base), right: at(right, base) });
        band.style[kind === "head" ? "top" : "bottom"] = at(Math.min(36, (kind === "head" ? top : bottom) / 2), base);
        const own = [];
        for (const block of blocks) band.append(wordBlock(block, base, own));
        for (const [node, field] of own) fields.push([node, field, count]);
        face.append(band);
      }
      face.append(inner);
      list.append(face);
      body = inner;
    }
    sheet();
    for (const block of view.blocks) {
      if (block.break) {
        if (body.childElementCount) sheet();
        continue;
      }
      const node = wordBlock(block, base, fields);
      body.append(node);
      if (body.scrollHeight > body.clientHeight + 1 && body.childElementCount > 1) {
        node.remove();
        sheet();
        body.append(node);
      }
    }
    for (const [node, field, n] of fields) node.textContent = String(field === "pages" ? count : n || "");
    counted?.(count);
    return list;
  }

  // ---------------------------------------------------------------- sheets

  function grid(sheet) {
    const scroller = el("div", "fv-grid-wrap");
    const table = el("table", "fv-grid");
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
      for (const cell of row.cells) {
        if (!cell) continue;
        const td = el("td", "", cell.v);
        if (cell.cs) td.colSpan = cell.cs;
        if (cell.rs) td.rowSpan = cell.rs;
        if (cell.b) td.style.fontWeight = "600";
        if (cell.i || cell.fx) td.style.fontStyle = "italic";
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

  function sheets(view) {
    const box = el("div", "fv-sheets");
    const shown = el("div", "fv-sheet");
    const named = view.sheets.filter((one) => one.name);
    if (named.length > 1) {
      const tabs = el("div", "fv-tabs");
      tabs.setAttribute("role", "tablist");
      const pick = (k) => {
        for (const [n, tab] of [...tabs.children].entries()) tab.setAttribute("aria-selected", String(n === k));
        shown.replaceChildren(grid(view.sheets[k]));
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
      if (view.sheets[0]) shown.append(grid(view.sheets[0]));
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
      else if (token.type === "fence" || token.type === "code_block") top().append(el("pre", "fv-md-code", token.content));
      else if (token.type === "hr") top().append(el("hr"));
      // A tight list's paragraphs are not drawn as paragraphs (markdown-it marks them hidden).
      else if (token.hidden && token.nesting === 1) stack.push(top());
      else if (token.nesting === 1) {
        const node = el(token.tag);
        const align = token.attrGet("style")?.match(/text-align:(left|right|center)/)?.[1];
        if (align) node.style.textAlign = align;
        if (token.tag === "ol" && token.attrGet("start")) node.start = +token.attrGet("start");
        if (token.tag === "table") {
          const wrap = el("div", "fv-md-table");
          wrap.append(node);
          top().append(wrap);
        } else top().append(node);
        stack.push(node);
      } else if (token.nesting === -1 && stack.length > 1) stack.pop();
    }
    return root;
  }

  return { deck, pages, sheets, markdown };
})();
