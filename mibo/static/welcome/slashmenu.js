"use strict";
// The composer's "/" menu: while the box holds only "/" and the start of a name, the commands that fit it (GET
// /api/commands, panels/tools.py): the skills they may start by name and their MCP servers' prompts, each prompt as
// Claude Code lists it, /server:prompt with an MCP mark, and its arguments. Arrow keys move, Enter or Tab puts the
// command in the box, where they add its words and send it themselves; Esc puts the menu away. The caret stays in the
// box, which names the chosen row (the ARIA combobox pattern). The composer (chatcompose.js) makes one per chat view.
window.paSlash = (() => {
  const { el, composing } = window.paKit;
  // "/" and the start of one word, with nothing after it.
  const TYPED = /^\/(\S*)$/;
  // The caret stays in the box, so the kit's rove, which moves the focus, does not fit: the row moves instead.
  const STEPS = new Map([["ArrowDown", 1], ["ArrowUp", -1]]);
  let made = 0;

  // `grow()` sizes the box once a command is put in it.
  function attach(input, { grow }) {
    const list = el("div", "side-menu slash-menu");
    list.id = `slash-menu-${++made}`;
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", paI18n.t("chat.commands"));
    list.hidden = true;
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-controls", list.id);
    input.setAttribute("aria-expanded", "false");
    let all = [],
      shown = [],
      at = 0,
      asking = null;

    function close() {
      list.hidden = true;
      shown = [];
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    }
    function mark() {
      list.querySelectorAll("[role=option]").forEach((row, n) => row.setAttribute("aria-selected", String(n === at)));
      const row = list.children[at];
      if (!row) return;
      input.setAttribute("aria-activedescendant", row.id);
      row.scrollIntoView({ block: "nearest" });
    }
    function take(one) {
      input.value = `${one.command} `;
      input.setSelectionRange(input.value.length, input.value.length);
      close();
      grow();
      input.focus();
    }
    // A prompt's arguments as its line shows them: a required one in angle brackets, any other in square ones.
    const hint = (one) => one.arguments.map((arg) => (arg.required ? `<${arg.name}>` : `[${arg.name}]`)).join(" ");
    function row(one, n) {
      const node = el("div", "side-menu-item mb-item slash-item");
      node.id = `${list.id}-${n}`;
      node.setAttribute("role", "option");
      const text = el("span", "mb-text");
      const head = el("span", "mb-label");
      head.append(el("span", "slash-name", one.label));
      if (one.arguments.length) head.append(el("span", "slash-args", ` ${hint(one)}`));
      text.append(head);
      if (one.description) text.append(el("span", "mb-hint", one.description));
      node.append(text);
      if (one.kind === "mcp") node.append(el("span", "slash-kind", paI18n.t("chat.commandMcp")));
      // The box keeps the caret: a press picks without taking it.
      node.addEventListener("mousedown", (event) => event.preventDefault());
      node.addEventListener("click", () => take(one));
      return node;
    }
    function draw(word) {
      const low = word.toLocaleLowerCase();
      const fits = (one) => [one.command, one.label].some((name) => name.slice(1).toLocaleLowerCase().includes(low));
      shown = all.filter(fits);
      if (!shown.length) return close();
      at = Math.min(at, shown.length - 1);
      list.replaceChildren(...shown.map(row));
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
      mark();
    }
    async function sync() {
      const typed = TYPED.exec(input.value);
      if (!typed || input.selectionStart !== input.value.length) return close();
      // Asked as the menu opens, since a skill or a server may have come or gone; kept while it is open.
      if (list.hidden) asking ||= window.paKit.api("commands").then((value) => value.commands, () => []).then((found) => {
        all = found;
        asking = null;
      });
      await asking;
      if (TYPED.exec(input.value)?.[1] === typed[1]) draw(typed[1]);
    }
    input.addEventListener("input", () => {
      at = 0;
      sync();
    });
    input.addEventListener("blur", close);
    input.addEventListener("keydown", (event) => {
      if (list.hidden || composing(event)) return;
      const moves = STEPS.get(event.key);
      if (moves) at = (at + moves + shown.length) % shown.length;
      else if (event.key === "Enter" || event.key === "Tab") take(shown[at]);
      else if (event.key === "Escape") close();
      else return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (moves) mark();
    });
    return { node: list, close };
  }

  return { attach };
})();
