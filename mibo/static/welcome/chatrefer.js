"use strict";
// The @ picker of a chat's box: "@" at the start of a word lists what the message can point at, the granted folders and
// their newest files, the conversations of the main chat and the other chats (app/chatrefer.py); a folder's name and a
// slash list what is in it. Taken, the word leaves the box and the thing rides on the message as a chip (attach.js refer),
// as dsh's @ menu inserts an atomic reference (packages/client/ui-reference, MIT). The keys stay in the box, as a
// combobox's do (WAI-ARIA APG): Up and Down choose, Enter or Tab takes, Tab on a folder goes into it, Esc closes.
window.paChatRefer = (() => {
  const { I, el, svg, debounce } = window.paKit;
  // [own choice] How long typing rests before the rows are asked for.
  const ASK_MS = 120;
  // The words after "@" up to the caret: folders before a slash may hold spaces, the last word none.
  const WORD = /(?:^|\s)@((?:[^@\n/]*\/)*[^\s@/]*)$/u;
  const HINTS = { folder: "referFolder", file: "referFile", talk: "referTalk", chat: "referChat" };
  // A row as the message points at it (attach.js asRef).
  const refOf = (row) => (row.kind === "folder" || row.kind === "file"
    ? { kind: "path", path: row.path, ...(row.kind === "folder" ? { dir: true } : {}) }
    : { kind: row.kind, id: row.id, title: row.label });

  // `env`: input, form (which holds the list), ctx (the shell's), id (the chat's), say(key), pick(ref), grow().
  function create(env) {
    const { input, form, ctx, id, say } = env;
    const list = el("div", "side-menu chat-refer");
    list.setAttribute("role", "listbox");
    list.id = `chat-refer-${id}`;
    list.setAttribute("aria-label", say("referList"));
    list.hidden = true;
    form.append(list);
    input.setAttribute("aria-controls", list.id);
    input.setAttribute("aria-autocomplete", "list");
    let rows = [],
      at = 0,
      word = null,
      asked = 0;

    function typed() {
      const caret = input.selectionStart;
      if (caret !== input.selectionEnd) return null;
      const found = WORD.exec(input.value.slice(0, caret));
      return found ? { words: found[1], from: caret - found[1].length - 1, to: caret } : null;
    }
    const later = debounce(() => word && ask(), ASK_MS);
    function look() {
      word = typed();
      if (!word) return close();
      later();
    }
    async function ask() {
      const mine = ++asked;
      const found = await ctx.api(`chat/refer?words=${encodeURIComponent(word.words)}&chat=${encodeURIComponent(id)}`)
        .catch(() => null);
      if (mine !== asked || !word) return;
      rows = found?.rows || [];
      at = 0;
      paint();
    }
    function paint() {
      list.hidden = !rows.length;
      input.setAttribute("aria-expanded", String(!list.hidden));
      list.replaceChildren(...rows.map((row, n) => {
        const node = el("div", "side-menu-item mb-item chat-refer-row");
        node.id = `${list.id}-${n}`;
        node.setAttribute("role", "option");
        node.setAttribute("aria-selected", String(n === at));
        const text = el("span", "mb-text");
        text.append(el("span", "mb-label", row.label), el("span", "mb-hint", say(row.agent ? "referAgent" : HINTS[row.kind])));
        node.append(svg(row.kind === "folder" ? I.folder : row.kind === "file" ? I.file : I.talk), text);
        node.title = row.path || row.label;
        // A press takes it, the keys left in the box.
        node.addEventListener("mousedown", (event) => {
          event.preventDefault();
          take(row);
        });
        return node;
      }));
      if (rows.length) input.setAttribute("aria-activedescendant", `${list.id}-${at}`);
      else input.removeAttribute("aria-activedescendant");
      list.children[at]?.scrollIntoView({ block: "nearest" });
    }
    // As the chat's search list chooses (chatsearch.js), the keys left in the box.
    function choose(index) {
      at = (index + rows.length) % rows.length;
      paint();
    }
    function close() {
      asked += 1;
      word = null;
      rows = [];
      paint();
    }
    function take(row) {
      input.setRangeText("", word.from, word.to, "end");
      close();
      env.pick(refOf(row));
      env.grow();
    }
    function into(row) {
      input.setRangeText(`@${row.label}/`, word.from, word.to, "end");
      env.grow();
      look();
    }
    // A key the box was given, before its own: true when the list took it.
    function key(event) {
      if (list.hidden) return false;
      const row = rows[at];
      if (event.key === "ArrowDown") choose(at + 1);
      else if (event.key === "ArrowUp") choose(at - 1);
      else if (event.key === "Tab" && row.kind === "folder") into(row);
      else if (event.key === "Enter" || event.key === "Tab") take(row);
      else if (event.key === "Escape") close();
      else return false;
      event.preventDefault();
      event.stopPropagation();
      return true;
    }
    input.addEventListener("input", look);
    input.addEventListener("click", look);
    input.addEventListener("blur", close);
    return { key, close };
  }

  return { create };
})();
