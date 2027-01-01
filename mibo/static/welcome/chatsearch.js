"use strict";
// Search in the chats: what was said in any of them, theirs and the character's, and what the replies did, by the words
// typed, the newest first, as messaging apps have it; one chosen opens its chat at that message. Before a word is typed, what was talked about last and
// the agents. Opened from the top of the sidebar or by Ctrl K
// (⌘ K on a Mac), as ChatGPT opens its own. The search is the app's (engine/pagechat.py messages_with): a temporary chat is in
// none. app.js mounts it. `nameOf(chat)`: what a chat is called; `agentOf(chat)`: whose own chat it is, if an agent's;
// `open(chat, seq)`: a chat at a message, or as it is.
window.paChatSearch = ({ api, nameOf, agentOf, open }) => {
  const { I, el, svg, iconButton, fill, debounce, composing, dayLabel, mark } = window.paKit;
  const say = (key, values = {}) => fill(paI18n.t(`app.${key}`), values);
  // [own choice] The conversations listed before a word is typed.
  const LATELY = 6;
  // Asked once the keys rest this long.
  const REST_MS = 150;
  let box = null;

  // `text` in `node` with each of `terms` marked, whatever its case.
  function marked(node, text, terms) {
    const low = text.toLowerCase();
    let at = 0;
    while (at < text.length) {
      const next = terms.map((term) => [low.indexOf(term, at), term.length]).filter(([start]) => start >= 0)
        .sort((a, b) => a[0] - b[0] || b[1] - a[1])[0];
      if (!next) break;
      node.append(text.slice(at, next[0]), el("mark", "", text.slice(next[0], next[0] + next[1])));
      at = next[0] + next[1];
    }
    node.append(text.slice(at));
    return node;
  }

  function show() {
    if (box) return;
    box = el("dialog", "confirm chat-search");
    box.setAttribute("aria-label", say("search"));
    const head = el("div", "chat-search-head");
    const field = el("input", "chat-search-field");
    field.type = "text";
    field.enterKeyHint = "search";
    field.maxLength = 120;
    field.placeholder = say("search");
    field.setAttribute("role", "combobox");
    field.setAttribute("aria-autocomplete", "list");
    field.setAttribute("aria-controls", "chat-search-list");
    field.setAttribute("aria-label", say("search"));
    head.append(svg(I.search), field, iconButton("icon-btn", I.x, say("close"), () => box.close()));
    const note = el("p", "chat-search-note");
    note.setAttribute("role", "status");
    const list = el("ul", "chat-search-list");
    list.id = "chat-search-list";
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", say("search"));
    box.append(head, note, list);

    // `last`: the words asked for last, and when the list answers them.
    let rows = [],
      chosen = -1,
      last = {};
    function choose(index) {
      chosen = rows.length ? (index + rows.length) % rows.length : -1;
      [...list.children].forEach((node, n) => node.setAttribute("aria-selected", String(n === chosen)));
      const node = list.children[chosen];
      if (node) field.setAttribute("aria-activedescendant", node.id);
      else field.removeAttribute("aria-activedescendant");
      node?.scrollIntoView({ block: "nearest" });
    }
    function go(row) {
      box.close();
      open(row.chat, row.seq);
    }
    function rowOf(row, terms, index) {
      const node = el("li", "chat-search-row");
      node.id = `chat-search-${index}`;
      node.setAttribute("role", "option");
      const about = el("span", "chat-search-about");
      const name = row.name || nameOf(row);
      const who = el("strong");
      // Theirs says in which chat; a step of a reply says it is one.
      about.append(row.text ? who : marked(who, name, terms),
        row.mine ? el("span", "", name) : row.step ? el("span", "", say("searchStep")) : "",
        el("time", "", row.at ? dayLabel(new Date(row.at).getTime(), paI18n.words("chat")).split(" · ")[0] : ""));
      const agent = agentOf(row.chat);
      if (agent) about.prepend(mark(agent));
      if (row.text) who.textContent = row.mine ? say("searchYou") : name;
      node.append(about, row.text ? marked(el("span", "chat-search-text"), row.text, terms) : "");
      node.addEventListener("click", () => go(row));
      node.addEventListener("pointermove", () => chosen !== index && choose(index));
      return node;
    }
    const typed = () => field.value.trim();
    function look() {
      if (typed() !== last.words) {
        last = { words: typed() };
        last.listed = answer(last.words);
      }
      return last.listed;
    }
    // The conversations of the main chat and the chats beside it, the newest first, then the agents spoken with.
    async function lately() {
      const { main, talks, chats, agents } = await api("chats");
      const spoken = [...talks.map((talk) => ({ ...talk, chat: main.id })), ...chats.filter((chat) => chat.title && !chat.private)
        .map((chat) => ({ at: chat.at, title: chat.title, chat: chat.id }))]
        .sort((a, b) => new Date(b.at) - new Date(a.at)).slice(0, LATELY);
      return { found: [...spoken, ...agents.filter((agent) => agent.chat).map((agent) => ({ chat: agent.chat, title: agent.name }))]
        .map((row) => ({ ...row, name: row.title })), more: false };
    }
    async function answer(words) {
      let value;
      try {
        value = words ? await api("chats/search", { words }) : await lately();
      } catch {
        // Not reached: the list stays as it was, and the next key asks again.
        if (last.words === words) last.words = null;
        return;
      }
      if (last.words !== words || !box) return;
      const terms = words.toLowerCase().split(/\s+/).filter(Boolean);
      rows = value.found;
      list.replaceChildren(...rows.map((row, index) => rowOf(row, terms, index)));
      field.setAttribute("aria-expanded", String(rows.length > 0));
      note.textContent = words && !rows.length ? say("searchNone", { words })
        : value.more ? say("searchMost", { n: rows.length }) : "";
      list.scrollTop = 0;
      choose(0);
    }
    field.setAttribute("aria-expanded", "false");
    field.addEventListener("input", debounce(look, REST_MS));
    field.addEventListener("keydown", (event) => {
      if (composing(event)) return;
      if (event.key === "ArrowDown") choose(chosen + 1);
      else if (event.key === "ArrowUp") choose(chosen - 1);
      // Pressed before the list answers what is typed, it opens what that finds, never a row of the words before.
      else if (event.key === "Enter")
        look().then(() => box && typed() === last.words && rows[chosen] && go(rows[chosen]));
      else return;
      event.preventDefault();
    });
    // A press on the dimmed page around it closes it.
    box.addEventListener("click", (event) => event.target === box && box.close());
    box.addEventListener("close", () => {
      box.remove();
      box = null;
    });
    document.body.append(box);
    box.showModal();
    field.focus();
    look();
  }

  document.addEventListener("keydown", (event) => {
    if (event.key.toLowerCase() !== "k" || !(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
    if (document.body.classList.contains("compact") || document.querySelector("dialog[open]")) return;
    event.preventDefault();
    show();
  });
  return { show };
};
