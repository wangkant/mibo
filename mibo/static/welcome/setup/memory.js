"use strict";
// Settings › Memory: what the character keeps about the one person (person.json). Three switches (use and update
// memory; read past chats; keep health details), an add field, the items by kind with the day each was kept, the
// chat lines it came from, rewrite and forget, what can be brought back, 概括 (the talk's summary and topics, the
// character's notes, the preferences mentioned once), export as JSON or Markdown, another
// assistant's list pasted and kept item by item once ticked, and forget all (GET /api/person,
// POST /api/person/<action>, GET /api/person/said/<id>, /api/person/export).
(() => {
  // A fact's kind to its group; what they like, the form they want things in and how to treat them are one group,
  // their preferences (person.PREFERENCE_GROUPS); plans are group 4.
  const GROUP = { who: 0, people: 0, health: 0, like: 1, manner: 1, form: 1, dislike: 2, life: 3, other: 3 };
  const PLANS = 4;
  // An item takes at most what the page sends (workspace.person_write); past what the store keeps whole
  // (person.TEXT_MAX, 200) the page says it is too long, so nothing is cut unseen. A pasted list what the page reads.
  const TEXT_MAX = 400;
  const PASTE_MAX = 8000;

  window.paSetup.part("memory", (kit) => {
    const { el } = kit;
    const t = kit.words("setup_memory");
    const ctx = kit.ctx;
    // `draft`: the words in the field being rewritten; `refused`: {at, text}, why a save from a field (`at`: an
    // item's id, "talk", "notes" or "add") was not kept, said under that field.
    const mem = { view: null, busy: false, editing: "", draft: "", refused: null, open: "", said: {}, pasted: null };
    const node = kit.section("memory");
    const error = kit.errorLine();

    // ---- The switches; turning one off deletes nothing.
    const switches = kit.card();
    switches.classList.add("setup-options");
    const use = kit.switchRow("memory-on", t.onTitle, t.onText, (box) => write("settings", { on: box.checked }));
    const chats = kit.switchRow("memory-chats", t.chatsTitle, t.chatsText, (box) => write("settings", { chats: box.checked }));
    const health = kit.switchRow("memory-health", t.healthTitle, t.healthText, (box) => write("settings", { health: box.checked }));
    switches.append(use.row, chats.row, health.row);

    // ---- Add one.
    const adding = kit.card();
    adding.classList.add("setup-memory-add");
    const addField = kit.input("setup-memory-input");
    addField.placeholder = t.addPlaceholder;
    addField.maxLength = TEXT_MAX;
    addField.setAttribute("aria-label", t.addLabel);
    const addButton = kit.button("setup-button-secondary setup-button-sm", t.add, add);
    addField.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.isComposing) add();
    });
    const addRow = el("div", "setup-memory-add-row");
    addRow.append(addField, addButton);
    const addRefused = refusedLine("setup-memory-add-refused");
    // Memory is full (person.KEPT_MAX): nothing new is kept until some items go, as ChatGPT tells it.
    const full = el("p", "setup-help", t.full);
    full.hidden = true;
    adding.append(addRow, addRefused, full);

    const empty = kit.card();
    empty.append(el("p", "setup-help", t.none));
    const groups = kit.item("items", el("div", "setup-memory-groups"));
    // 概括: the rest of what is kept about them, the talk's summary and topics every reply reads, the character's
    // notes for its finds and walks, and the preferences mentioned once; each changed or forgotten here.
    const talkBox = el("div", "setup-memory-groups");

    // ---- What still holds and is out of every reply's reach until named (person.BACKGROUND): folded, with its
    // count, each row with 移回.
    const background = kit.fold("");
    background.node.classList.add("setup-memory-background");
    background.node.hidden = true;

    // ---- Export and import, folded.
    const more = kit.fold(t.moreTitle);
    kit.item("transfer", more.node);
    const exportRow = kit.optionRow(t.exportTitle, t.exportText, (() => {
      const buttons = el("div", "setup-memory-tools setup-memory-export");
      buttons.append(
        kit.button("setup-button-secondary setup-button-sm", "JSON", () => save("json")),
        kit.button("setup-button-secondary setup-button-sm", "Markdown", () => save("md")),
      );
      return buttons;
    })());
    const exportNote = el("p", "setup-help");
    exportNote.hidden = true;
    exportRow.words.append(exportNote);
    const importBox = el("div", "setup-memory-import");
    const paste = el("textarea", "setup-input setup-textarea setup-memory-paste");
    paste.rows = 5;
    paste.maxLength = PASTE_MAX;
    paste.setAttribute("aria-label", t.importLabel);
    const read = kit.button("setup-button-secondary setup-button-sm", t.importRead, readPaste);
    const offered = el("div", "setup-memory-offered");
    const keep = kit.button("setup-button-primary setup-button-sm", "", keepPasted);
    const importNote = el("p", "setup-help");
    importNote.hidden = true;
    importBox.append(el("p", "setup-option-name", t.importTitle), el("p", "setup-option-text", t.importText), paste, read, offered, keep, importNote);
    more.body.append(exportRow.row, importBox);

    const all = kit.item("all", kit.card());
    const allButton = kit.button("setup-button-secondary setup-button-sm", t.allTitle, forgetAll);
    all.append(kit.optionRow(t.allTitle, t.allText, allButton).row);
    switches.hidden = adding.hidden = empty.hidden = more.node.hidden = all.hidden = true;
    node.append(error, switches, adding, empty, groups, background.node, talkBox, more.node, all);

    function day(iso) {
      const when = new Date(`${iso}T00:00:00`);
      if (Number.isNaN(when.getTime())) return iso;
      return when.toLocaleDateString(paI18n.locale, { month: "short", day: "numeric" });
    }
    function plainDate(epoch) {
      return new Date(epoch * 1000).toLocaleDateString(paI18n.locale, { month: "short", day: "numeric" });
    }

    // One kept item: its words, the day it was kept and the way to its source, then rewrite and forget; or the
    // field while it is being rewritten.
    function itemRow(item, when, front = false) {
      const row = el("div", "setup-memory-item");
      if (mem.editing === item.id) {
        const field = kit.input("setup-memory-input");
        field.maxLength = TEXT_MAX;
        const save = kit.button("setup-button-primary setup-button-sm", t.save, () => write("edit", { id: item.id, text: field.value }, save, item.id));
        const cancel = kit.button("setup-button-secondary setup-button-sm", t.cancel, () => edit(""));
        field.addEventListener("keydown", (event) => {
          if (event.key === "Enter" && field.value.trim()) save.click();
          if (event.key === "Escape") cancel.click();
        });
        const tools = el("div", "setup-memory-tools");
        tools.append(save, cancel);
        row.classList.add("setup-memory-editing");
        row.append(field, tools, editor(field, t.editLabel));
        return row;
      }
      const words = el("div", "setup-memory-words");
      words.append(el("p", "setup-memory-text", item.text));
      const meta = el("p", "setup-help setup-memory-meta");
      meta.append([when, item.at ? paI18n.t("setup_memory.kept", { day: plainDate(item.at) }) : ""].filter(Boolean).join(" · "));
      if (item.said) {
        const opened = mem.open === item.id;
        const link = el("button", "setup-memory-said-open", opened ? t.saidClose : t.saidOpen);
        link.type = "button";
        link.setAttribute("aria-expanded", String(opened));
        link.addEventListener("click", () => showSaid(item.id));
        meta.append(" · ", link);
      }
      words.append(meta);
      if (mem.open === item.id && mem.said[item.id]) words.append(quotes(mem.said[item.id]));
      const tools = el("div", "setup-memory-tools");
      if (front) {
        const back = kit.button("setup-button-secondary setup-button-sm", t.toFront, () => write("front", { id: item.id }, back));
        tools.append(back);
      }
      tools.append(
        kit.iconButton("setup-memory-icon", "pencil", t.edit, () => edit(item.id, item.text)),
        kit.iconButton("setup-memory-icon setup-memory-forget", "cross", t.forget, async () => {
          // The chats keep their words unless the person ticks the second choice.
          const sure = await ctx.confirm({ title: t.forgetAsk, text: t.forgetText, ok: t.forget, also: t.forgetChats });
          if (sure) write(sure.also ? "forget_chats" : "forget", { id: item.id });
        }),
      );
      row.append(words, tools);
      return row;
    }

    // The chat lines an item came from, each with its day.
    function quotes(lines) {
      const box = el("div", "setup-memory-quotes");
      if (!lines.length) box.append(el("p", "setup-help", t.saidNone));
      for (const line of lines) {
        const quote = el("blockquote", "setup-memory-quote");
        quote.append(el("span", "setup-memory-quote-day", plainDate(line.at)), el("span", "", line.text));
        box.append(quote);
      }
      return box;
    }

    async function showSaid(id) {
      if (mem.open === id) {
        mem.open = "";
        return render();
      }
      try {
        mem.said[id] = (await ctx.api(`person/said/${encodeURIComponent(id)}`)).lines;
        mem.open = id;
      } catch (failure) {
        tell(failure);
      }
      render();
    }

    function deletedRow(row) {
      const line = el("div", "setup-memory-item");
      const words = el("div", "setup-memory-words");
      words.append(el("p", "setup-memory-text setup-memory-gone", row.text),
        el("p", "setup-help", [t.why[row.why], row.at ? plainDate(row.at) : ""].filter(Boolean).join(" · ")));
      const back = kit.button("setup-button-secondary setup-button-sm", t.restore, () => write("restore", { id: row.tid }, back));
      line.append(words, back);
      return line;
    }

    function group(title, rows) {
      const box = kit.card(title);
      box.classList.add("setup-memory-group");
      box.append(...rows);
      return box;
    }

    // A kept text of the 概括 section (the summary, the notes): its words with rewrite and clear, or the field while
    // it is being rewritten; `action` is where it is written (person/talk, person/notes).
    function textCard(title, help, value, action) {
      const box = group(title, []);
      box.append(el("p", "setup-help", help));
      if (mem.editing === action) {
        const field = el("textarea", "setup-input setup-textarea");
        field.rows = 4;
        const save = kit.button("setup-button-primary setup-button-sm", t.save, () => write(action, { text: field.value }, save, action));
        const tools = el("div", "setup-memory-tools");
        tools.append(save, kit.button("setup-button-secondary setup-button-sm", t.cancel, () => edit("")));
        box.append(field, tools, editor(field, title));
        return box;
      }
      const row = el("div", "setup-memory-item");
      const words = el("div", "setup-memory-words");
      words.append(el("p", "setup-memory-text", value));
      const tools = el("div", "setup-memory-tools");
      tools.append(
        kit.iconButton("setup-memory-icon", "pencil", t.edit, () => edit(action, value)),
        kit.button("setup-button-secondary setup-button-sm", t.clear, () => write(action, { text: "" })),
      );
      row.append(words, tools);
      box.append(row);
      return box;
    }

    // Into rewriting one item or 概括 text (`id`: the item's id, "talk" or "notes"; "" out of it): the field starts
    // from its kept words, with nothing refused yet.
    function edit(id, text = "") {
      mem.editing = id;
      mem.draft = text;
      mem.refused = null;
      render();
    }

    // The field an item or a 概括 text is rewritten in. What is typed stays through a redraw, and a save that is not
    // kept is said right under the field and tied to it, where the person is looking, as Material's text fields and
    // Apple's HIG show what a field did not take: the section's own line is at its top, out of view lower down.
    function editor(field, label) {
      field.value = mem.draft;
      field.setAttribute("aria-label", label);
      field.addEventListener("input", () => {
        mem.draft = field.value;
      });
      const line = refusedLine("setup-memory-edit-refused");
      showRefused(field, line, mem.refused?.at === mem.editing ? mem.refused.text : "");
      requestAnimationFrame(() => field.focus());
      return line;
    }

    // The line under a field that says why its words were not kept (`showRefused`).
    function refusedLine(id) {
      const line = kit.errorLine();
      line.classList.add("setup-memory-refused");
      line.id = id;
      return line;
    }

    // `text` on a field's line, the field marked so for screen readers (aria-invalid, aria-describedby); "" clears it.
    function showRefused(field, line, text) {
      line.textContent = text;
      line.hidden = !text;
      field.setAttribute("aria-invalid", String(Boolean(text)));
      if (text) field.setAttribute("aria-describedby", line.id);
      else field.removeAttribute("aria-describedby");
    }

    // Why a write was not kept; words past their limit name the limit of that field (the view's limits: the summary's,
    // the notes', else an item's).
    function refusal(failure, action) {
      if (kit.errorCode(failure) !== "memory_too_long") return kit.say(failure, t);
      return kit.fill(t.errors.memory_too_long, { max: mem.view.limits[action] ?? mem.view.limits.item });
    }

    // A failure said on the section's line and brought into view: what it came from may be far down the page.
    function tell(failure, action) {
      error.textContent = refusal(failure, action);
      error.hidden = false;
      requestAnimationFrame(() => error.scrollIntoView({ block: "nearest" }));
    }

    // One line of the 概括 section that can only be forgotten: a topic, a preference mentioned once.
    function forgetRow(text, when, forget) {
      const row = el("div", "setup-memory-item");
      const words = el("div", "setup-memory-words");
      words.append(el("p", "setup-memory-text", text));
      if (when) words.append(el("p", "setup-help setup-memory-meta", when));
      const tools = el("div", "setup-memory-tools");
      tools.append(kit.iconButton("setup-memory-icon setup-memory-forget", "cross", t.forget, forget));
      row.append(words, tools);
      return row;
    }

    function talkCards(view) {
      const cards = [];
      const talk = view.talk;
      if (talk.summary || talk.topics.length) {
        const box = textCard(t.talkTitle, t.talkText, talk.summary, "talk");
        if (talk.topics.length) box.append(el("p", "setup-option-name", t.topicsTitle));
        for (const topic of talk.topics) box.append(forgetRow(topic.words, day(topic.day), () => write("forget_topic", { text: topic.words })));
        cards.push(box);
      }
      if (view.notes) cards.push(textCard(t.notesTitle, t.notesText, view.notes, "notes"));
      if (view.hints.length) {
        const box = group(t.hintsTitle, view.hints.map((hint) => forgetRow(hint.text, hint.at ? plainDate(hint.at) : "", () => write("forget", { id: hint.id }))));
        box.querySelector(".setup-card-title").after(el("p", "setup-help", t.hintsText));
        cards.push(box);
      }
      return cards;
    }

    // What a pasted list offers: a tick for each item that may be kept, the reason beside each that may not.
    function renderPasted() {
      const lines = mem.pasted;
      offered.replaceChildren();
      keep.hidden = true;
      if (!lines) return;
      if (!lines.length) return offered.append(el("p", "setup-help", t.importNone));
      for (const line of lines) {
        const row = el("label", "setup-memory-offer");
        const tick = el("input");
        tick.type = "checkbox";
        tick.checked = line.ok && line.pick !== false;
        tick.disabled = !line.ok || mem.busy;
        tick.addEventListener("change", () => {
          line.pick = tick.checked;
          renderPasted();
        });
        const words = el("span", "setup-memory-offer-words");
        words.append(el("span", line.ok ? "" : "setup-memory-gone", line.text));
        if (!line.ok) words.append(el("span", "setup-help", t.refused[line.why] || ""));
        row.append(tick, words);
        offered.append(row);
      }
      const count = lines.filter((line) => line.ok && line.pick !== false).length;
      kit.relabel(keep, paI18n.t("setup_memory.importKeep", { count }));
      keep.hidden = !lines.some((line) => line.ok);
      keep.disabled = !count || mem.busy;
    }

    function render() {
      const view = mem.view;
      if (!view) return;
      const on = view.settings.on;
      use.box.checked = on;
      chats.box.checked = view.settings.chats;
      health.box.checked = view.settings.health;
      const sorted = t.groups.map(() => []);
      for (const fact of view.facts) sorted[GROUP[fact.kind] ?? 3].push(itemRow(fact, ""));
      for (const plan of view.plans) {
        // A plan's day is in its words once they carry the date; otherwise it is said under them.
        const when = plan.dated ? "" : plan.until && plan.until !== plan.due ? paI18n.t("setup_memory.until", { from: day(plan.due), to: day(plan.until) }) : day(plan.due);
        sorted[PLANS].push(itemRow(plan, when));
      }
      const cards = sorted.map((rows, i) => (rows.length ? group(t.groups[i], rows) : null)).filter(Boolean);
      if (view.trash.length) {
        const box = group(t.deleted, view.trash.map(deletedRow));
        box.classList.add("setup-memory-trash");
        box.querySelector(".setup-card-title").after(el("p", "setup-help", t.deletedHint));
        cards.push(box);
      }
      // An empty box would add a second gap of the section's between its neighbours.
      groups.replaceChildren(...cards);
      groups.hidden = !cards.length;
      const behind = view.background || [];
      background.summary.lastChild.textContent = paI18n.t("setup_memory.background", { n: behind.length });
      background.body.replaceChildren(el("p", "setup-help", t.backgroundHint), ...behind.map((fact) => itemRow(fact, "", true)));
      background.node.hidden = !behind.length;
      const rest = talkCards(view);
      talkBox.replaceChildren(...rest);
      talkBox.hidden = !rest.length;
      const kept = view.facts.length + view.plans.length + rest.length + behind.length;
      switches.hidden = more.node.hidden = false;
      adding.hidden = !on;
      showRefused(addField, addRefused, mem.refused?.at === "add" ? mem.refused.text : "");
      full.hidden = !view.full;
      importBox.hidden = !on;
      empty.hidden = Boolean(kept || view.trash.length);
      all.hidden = !(kept || view.trash.length);
      for (const control of node.querySelectorAll("button, input, textarea")) control.disabled = mem.busy;
      // Health details are a part of memory: their switch waits while memory is off.
      health.box.disabled = mem.busy || !on;
      renderPasted();
    }

    // `at`: the field the words were saved from (an item's id, "talk", "notes", "add"), under which a refusal is said;
    // anything else, and a field whose item went meanwhile, is said on the section's line. Either is brought into view.
    async function write(action, body, spinner, at = "") {
      if (mem.busy) return;
      mem.busy = true;
      error.hidden = true;
      mem.refused = null;
      if (spinner) kit.busy(spinner, true);
      for (const control of node.querySelectorAll("button, input, textarea")) control.disabled = true;
      try {
        mem.view = await ctx.api(`person/${action}`, body);
        mem.editing = "";
        return true;
      } catch (failure) {
        if (at && failure.message !== "activity_changed") mem.refused = { at, text: refusal(failure, action) };
        else tell(failure, action);
        if (failure.message === "activity_changed") {
          mem.editing = "";
          await load();
        }
        return false;
      } finally {
        if (spinner) kit.busy(spinner, false);
        mem.busy = false;
        render();
        if (mem.refused) requestAnimationFrame(() => node.querySelector(".setup-memory-refused:not([hidden])").scrollIntoView({ block: "nearest" }));
      }
    }

    async function add() {
      const text = addField.value.trim();
      if (!text || mem.busy) return;
      if (await write("add", { text }, addButton, "add")) addField.value = "";
    }

    // In the app window the system's Save dialog; in a browser the browser's own download.
    async function save(format) {
      exportNote.hidden = error.hidden = true;
      try {
        if (ctx.told) {
          if ((await ctx.api("person/export", { format })).saved) {
            exportNote.textContent = t.exportSaved;
            exportNote.hidden = false;
          }
          return;
        }
        const file = await ctx.api(`person/export?format=${format}`);
        const link = el("a");
        link.href = URL.createObjectURL(new Blob([file.text], { type: format === "json" ? "application/json" : "text/markdown" }));
        link.download = file.file;
        link.click();
        URL.revokeObjectURL(link.href);
      } catch (failure) {
        tell(failure);
      }
    }

    async function readPaste() {
      const text = paste.value.trim();
      importNote.hidden = true;
      if (!text || mem.busy) return;
      mem.busy = true;
      kit.busy(read, true);
      try {
        mem.pasted = (await ctx.api("person/import_preview", { text })).lines;
      } catch (failure) {
        tell(failure);
      } finally {
        kit.busy(read, false);
        mem.busy = false;
        render();
      }
    }

    async function keepPasted() {
      const lines = mem.pasted.filter((line) => line.ok && line.pick !== false).map((line) => line.text);
      if (!lines.length) return;
      if (await write("import", { lines }, keep)) {
        importNote.textContent = paI18n.t("setup_memory.importDone", { count: mem.view.imported });
        importNote.hidden = false;
        mem.pasted = null;
        paste.value = "";
        render();
      }
    }

    async function forgetAll() {
      const sure = await ctx.confirm({ title: t.allAsk, text: t.allAskText, ok: t.allTitle });
      if (sure) write("forget_all", {}, allButton);
    }

    async function load() {
      try {
        mem.view = await ctx.api("person");
      } catch (failure) {
        tell(failure);
      }
    }

    async function show() {
      if (mem.busy) return;
      error.hidden = true;
      mem.editing = "";
      mem.refused = null;
      mem.open = "";
      await load();
      render();
    }

    return { node, show };
  });
})();
