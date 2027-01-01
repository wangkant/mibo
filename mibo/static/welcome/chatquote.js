"use strict";
// Words selected in one of the character's replies: a small bar over the selection's end with Quote and Copy, as dsh's
// message-quotes plugin offers Quote (QuoteSelection.tsx). Quote puts the selection into the message box as a Markdown
// quote, written back as Markdown from the reply drawn (dsh's range-to-markdown.ts does so with mdast): emphasis, code,
// links with their addresses, lists with their numbers, tables and code blocks. Copy puts the selected words on the
// clipboard as they read.
window.paChatQuote = (() => {
  const { el, button } = window.paKit;
  // The bar's distance from the selected line, as dsh's [own choice there], and how long "Copied" stays [own choice].
  const GAP = 8;
  const TOLD_MS = 1200;
  const MARKS = { STRONG: "**", B: "**", EM: "*", I: "*", S: "~~", DEL: "~~" };
  const BLOCKS = /^(P|UL|OL|LI|BLOCKQUOTE|HR|H[3-6]|DIV|TABLE)$/;

  // What `range` holds of a text node.
  function part(text, range) {
    const from = text === range.startContainer ? range.startOffset : 0;
    return text.data.slice(from, text === range.endContainer ? range.endOffset : text.data.length);
  }
  const shown = (node, range) => [...node.childNodes].filter((child) => range.intersectsNode(child));
  // The words of `node` within `range`, all its text nodes, as a code block's coloured spans hold them.
  function words(node, range) {
    const walk = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    let out = "";
    while (walk.nextNode()) if (range.intersectsNode(walk.currentNode)) out += part(walk.currentNode, range);
    return out;
  }
  // A mark round words, the spaces at their ends left outside it, as Markdown takes no emphasis that opens on a space.
  function marked(mark, inner) {
    const [, before, middle, after] = /^(\s*)([\s\S]*?)(\s*)$/.exec(inner);
    return middle ? `${before}${mark}${middle}${mark}${after}` : inner;
  }
  // A code span's fence: longer than any run of backticks in it (CommonMark 6.1).
  function code(text) {
    const fence = "`".repeat(Math.max(0, ...(text.match(/`+/g) || []).map((run) => run.length)) + 1);
    return `${fence}${/^`|`$/.test(text) ? ` ${text} ` : text}${fence}`;
  }

  // One node of a line as Markdown.
  function piece(node, range) {
    if (node.nodeType === Node.TEXT_NODE) return part(node, range);
    if (node.nodeType !== Node.ELEMENT_NODE || node.classList.contains("say-coming")) return "";
    if (MARKS[node.tagName]) return marked(MARKS[node.tagName], inline(node, range));
    if (node.tagName === "CODE") return code(words(node, range));
    if (node.tagName === "BR") return "\n";
    if (node.tagName !== "A") return inline(node, range);
    // A bare address is drawn as its site's name (linkcard.js inline): it is written as the address again.
    const url = node.title || node.getAttribute("href");
    return node.classList.contains("lk-inline") ? url : `[${inline(node, range)}](${url})`;
  }
  const inline = (node, range) => shown(node, range).map((child) => piece(child, range)).join("");

  // The blocks `range` holds of `node`, each as Markdown; words between blocks are a block of their own.
  function blocks(node, range) {
    const out = [];
    let run = "";
    for (const child of shown(node, range)) {
      if (child.nodeType === Node.ELEMENT_NODE && BLOCKS.test(child.tagName)) {
        if (run.trim()) out.push(run.trim());
        run = "";
        const one = block(child, range);
        if (one.trim()) out.push(one);
      } else run += piece(child, range);
    }
    if (run.trim()) out.push(run.trim());
    return out;
  }
  const prefixed = (text, first, rest) => text.split("\n").map((line, n) => (line ? (n ? rest : first) + line : line)).join("\n");

  function block(node, range) {
    const tag = node.tagName;
    if (tag === "P") return inline(node, range);
    if (/^H[3-6]$/.test(tag)) return `${"#".repeat(+tag[1] - 2)} ${inline(node, range).trim()}`;
    if (tag === "HR") return "---";
    if (tag === "BLOCKQUOTE") return prefixed(blocks(node, range).join("\n\n"), "> ", "> ").replace(/^$/gm, ">");
    if (tag === "UL" || tag === "OL") {
      const items = [...node.children];
      return items.filter((item) => range.intersectsNode(item)).map((item) => {
        const marker = tag === "OL" ? `${node.start + items.indexOf(item)}. ` : "- ";
        return prefixed(blocks(item, range).join("\n"), marker, " ".repeat(marker.length));
      }).join("\n");
    }
    // A code block (chattext.js codeNode): its language and code, never the words of its Copy button.
    if (node.classList.contains("code")) {
      const text = words(node.querySelector("code"), range).replace(/\n$/, "");
      const fence = "`".repeat(Math.max(3, ...(text.match(/`{3,}/g) || []).map((run) => run.length + 1)));
      return `${fence}${node.querySelector(".code-lang").textContent}\n${text}\n${fence}`;
    }
    if (node.classList.contains("say-table")) {
      const rows = [...node.querySelectorAll("tr")].filter((row) => range.intersectsNode(row));
      return rows.flatMap((row) => {
        const cells = [...row.children].filter((cell) => range.intersectsNode(cell))
          .map((cell) => inline(cell, range).trim().replaceAll("|", "\\|"));
        const line = `| ${cells.join(" | ")} |`;
        return row.parentElement.tagName === "THEAD" ? [line, `| ${cells.map(() => "---").join(" | ")} |`] : [line];
      }).join("\n");
    }
    return blocks(node, range).join("\n\n");
  }

  // What `range` holds of the reply `say` as Markdown.
  const markdown = (range, say) => blocks(say, range).join("\n\n").trim();

  // The bar of one chat's thread. `scroll`: what scrolls it; `messages`: its replies; `quote(text)`: the composer's
  // (chatcompose.js); `say(key)`: the chat's words.
  function attach({ scroll, messages, quote, say }) {
    const bar = el("div", "say-pick");
    bar.setAttribute("role", "toolbar");
    bar.setAttribute("aria-label", say("selection"));
    bar.hidden = true;
    let held = null;
    let timer = 0;
    function hide() {
      clearTimeout(timer);
      held = null;
      bar.hidden = true;
      copy.textContent = say("copy");
    }
    function done() {
      document.getSelection().removeAllRanges();
      hide();
    }
    const quoting = button("say-pick-do", say("quote"), () => {
      quote(markdown(held.range, held.reply));
      done();
    });
    const copy = button("say-pick-do", say("copy"), async () => {
      try {
        await navigator.clipboard.writeText(held.text);
        copy.textContent = say("copied");
        timer = setTimeout(done, TOLD_MS);
      } catch {
        // Still selected, for the keys' own copy.
        hide();
      }
    });
    // A press on the bar keeps the selection it acts on.
    bar.addEventListener("pointerdown", (event) => event.preventDefault());
    bar.append(quoting, copy);
    document.body.append(bar);

    // Over the selection's end, centred on it, or under it where there is no room above; within what the thread shows.
    function place() {
      const view = scroll.getBoundingClientRect();
      const lines = [...held.range.getClientRects()].filter((line) => line.width || line.height);
      const end = (held.backward ? lines[0] : lines.at(-1)) || held.range.getBoundingClientRect();
      bar.style.visibility = end.bottom < view.top || end.top > view.bottom ? "hidden" : "";
      const above = end.top - GAP - bar.offsetHeight;
      const x = (held.backward ? end.left : end.right) - bar.offsetWidth / 2;
      bar.style.left = `${Math.max(view.left + GAP, Math.min(x, view.right - bar.offsetWidth - GAP))}px`;
      bar.style.top = `${above >= view.top ? above : end.bottom + GAP}px`;
    }
    // A selection within one finished reply brings the bar; any other takes it away.
    function check() {
      const selection = document.getSelection();
      const range = selection.rangeCount ? selection.getRangeAt(0) : null;
      const reply = (node) => (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement)?.closest(".say.rich");
      const one = range && !range.collapsed && reply(range.startContainer);
      if (!one || one !== reply(range.endContainer) || !messages.contains(one) || one.closest(".typing") || !selection.toString().trim())
        return hide();
      held = { range: range.cloneRange(), reply: one, text: selection.toString(), backward: selection.direction === "backward" };
      bar.hidden = false;
      place();
    }
    messages.addEventListener("pointerup", () => setTimeout(check));
    messages.addEventListener("keyup", check);
    document.addEventListener("selectionchange", () => {
      if (held && document.getSelection().isCollapsed) hide();
    });
    document.addEventListener("keydown", (event) => {
      if (held && event.key === "Escape") hide();
    });
    scroll.addEventListener("scroll", () => held && place(), { passive: true });
    window.addEventListener("resize", () => held && place());
    return bar;
  }

  return { attach, markdown };
})();
