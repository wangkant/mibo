"use strict";
// What a change did to a file, for anybody to read: the text as it is now with the changed places softly marked, the
// text before beside it on request. Drawn from the unified difference the record keeps (shell/files.py diff), under a
// reply (activity.js), in a step (codeview.js) and beside a question. Nothing of the file goes into the page as markup.
window.paChange = (() => {
  const { el, button, scrolls } = window.paKit;
  const words = () => paI18n.words("activity").change;
  // How far above the first marked place an opened text starts, in pixels [own choice].
  const ABOVE = 44;

  // The difference in parts: {kind: "same" | "gap" | "changed", before: [...], now: [...]}, and how many lines more it had.
  function parts(diff) {
    const out = [];
    let more = "";
    const last = () => out[out.length - 1];
    for (const [n, line] of String(diff || "").split("\n").entries()) {
      if (line.startsWith("…")) more = line;
      else if (line.startsWith("@@")) n && out.push({ kind: "gap" });
      else {
        const kind = line.startsWith("+") || line.startsWith("-") ? "changed" : "same";
        if (last()?.kind !== kind) out.push({ kind, before: [], now: [] });
        if (line.startsWith("-")) last().before.push(line.slice(1));
        else last().now.push(line.slice(1));
      }
    }
    return { all: out, more };
  }
  const isNew = ({ all }) => all.every((part) => part.kind === "changed" && !part.before.length);

  // "3 places changed", or "" where the record holds a part of the difference only, or the file is new.
  function places(diff) {
    const read = parts(diff);
    const count = read.all.filter((part) => part.kind === "changed").length;
    return read.more || !count || isNew(read) ? "" : paI18n.t("activity.change.places", { count });
  }
  // The text as it is now, as far as the record holds it.
  const now = (diff) => parts(diff).all.flatMap((part) => part.now || []).join("\n");

  // A line with what is new in it marked: all between what it begins and ends with as the line before did, whole words.
  function marked(line, was) {
    const [a, b] = [[...line], [...(was ?? "")]];
    const inWord = (one) => /[\p{L}\p{N}_]/u.test(one || "") && !/[\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}]/u.test(one);
    const most = Math.min(a.length, b.length);
    let head = 0,
      tail = 0;
    while (head < most && a[head] === b[head]) head += 1;
    while (tail < most - head && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail += 1;
    while (head && inWord(a[head - 1]) && (inWord(a[head]) || inWord(b[head]))) head -= 1;
    while (tail && inWord(a[a.length - tail]) && (inWord(a[a.length - tail - 1]) || inWord(b[b.length - tail - 1]))) tail -= 1;
    const end = a.length - tail;
    const mid = a.slice(head, end).join("");
    return [a.slice(0, head).join(""), mid && el("mark", "", mid), a.slice(end).join("")].filter(Boolean);
  }

  // The text of `diff`; `code` for a file whose columns count; `asked` beside a question about the change, where what it
  // would take away is in sight. It opens at its first marked place (`arrive`).
  function node(diff, { code = false, asked = false, grew } = {}) {
    const w = words();
    const read = parts(diff);
    const fresh = isNew(read);
    const box = el("div", asked ? "chg with-old" : "chg");
    const text = scrolls(el("div", `chg-text ${code ? "is-code" : ""}`.trim()));
    const row = (className, content) => {
      const line = el("div", `chg-line ${className}`.trim());
      line.append(...content);
      if (!line.textContent) line.append("\u200b");
      text.append(line);
      return line;
    };
    let old = false;
    for (const part of read.all) {
      if (part.kind === "gap") row("chg-gap", ["⋯"]);
      else if (part.kind === "same" || fresh) for (const line of part.now) row("", [line]);
      else {
        for (const line of part.before) row("chg-old", [line]);
        old = old || part.before.length > 0;
        if (!part.now.length) row("chg-now chg-out", [paI18n.t("activity.change.removed", { count: part.before.length })]);
        for (const [n, line] of part.now.entries()) row("chg-now", marked(line, part.before[n]));
      }
    }
    if (read.more) row("chg-gap", [read.more]);
    box.append(text);
    if (old && !asked) {
      const was = button("chg-was", w.before, () => {
        const on = box.classList.toggle("with-old");
        was.textContent = on ? w.beforeHide : w.before;
        was.setAttribute("aria-pressed", String(on));
        grew?.();
      });
      was.setAttribute("aria-pressed", "false");
      box.append(was);
    }
    return box;
  }
  // The first marked place in sight, once the text is on the page and shown.
  function arrive(box) {
    const first = box.querySelector(".chg-now");
    const text = box.querySelector(".chg-text");
    if (first) text.scrollTop = first.offsetTop - text.offsetTop - ABOVE;
  }

  return { places, now, node, arrive };
})();
