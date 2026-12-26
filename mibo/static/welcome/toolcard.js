"use strict";
// A form one of the person's MCP servers asks them to fill in during a call (connectors/mcp_hub.py, mcp_schema.ask_fields),
// at the message box while the reply waits on it, where every question stands (chatask.js): what the server asks, a
// labelled field each, and its two buttons. What they fill in is sent with its button (POST /api/mcp/card), to the
// server alone; words typed in the box do not answer it.
(() => {
  const { el, button, fill, pressHeaders, toBox, orPlain } = window.paKit;

  // One labelled input per field; returns the node, the line that says a required field was left empty, and a reader of
  // the values. Such a field is marked until it is filled, the first takes the keys, and the reader gives null.
  function form({ id, fields }, t) {
    const node = el("div", "ask-form");
    const reads = [];
    for (const field of fields) {
      const row = el(field.kind === "choices" ? "div" : "label", "ask-field");
      const name = el("span", "ask-field-name", field.title);
      if (field.required) name.append(el("span", "ask-field-meta", ` · ${t.required}`));
      row.append(name);
      let input;
      if (field.kind === "choice") {
        input = el("select", "pa-select");
        if (!field.required) input.append(el("option", "", ""));
        for (const option of field.options) {
          const item = el("option", "", option.label);
          item.value = option.value;
          input.append(item);
        }
        input.value = field.default ?? (field.required ? field.options[0]?.value : "");
        reads.push(() => [field, [input], input.value]);
      } else if (field.kind === "choices") {
        row.setAttribute("role", "group");
        row.setAttribute("aria-label", field.title);
        input = el("span", "ask-field-choices");
        const boxes = field.options.map((option) => {
          const box = el("input", "pa-check");
          box.type = "checkbox";
          box.value = option.value;
          box.checked = (field.default || []).includes(option.value);
          const one = el("label", "ask-field-choice");
          one.append(box, el("span", "", option.label));
          input.append(one);
          return box;
        });
        reads.push(() => [field, boxes, boxes.filter((b) => b.checked).map((b) => b.value)]);
      } else if (field.kind === "boolean") {
        input = el("input", "pa-check");
        input.type = "checkbox";
        input.checked = field.default === true;
        row.classList.add("ask-field-check");
        reads.push(() => [field, [input], input.checked]);
      } else {
        input = el("input", "pa-input");
        const numeric = field.kind === "number" || field.kind === "integer";
        input.type = numeric ? "number"
          : { email: "email", uri: "url", date: "date", "date-time": "datetime-local" }[field.format] || "text";
        if (numeric) {
          if (field.minimum !== undefined) input.min = field.minimum;
          if (field.maximum !== undefined) input.max = field.maximum;
          input.step = field.kind === "integer" ? "1" : "any";
        }
        if (field.default !== undefined) input.value = field.default;
        reads.push(() => [field, [input],
          input.value.trim() === "" ? "" : numeric ? Number(input.value) : input.value.trim()]);
      }
      row.append(input);
      if (field.description) row.append(el("span", "ask-field-meta", field.description));
      node.append(row);
    }
    const missing = el("p", "ask-form-missing");
    missing.id = `ask-missing-${id}`;
    missing.setAttribute("role", "alert");
    // The values, with the inputs of each required field left empty marked.
    function read() {
      const out = {};
      const wrong = [];
      for (const one of reads) {
        const [field, inputs, value] = one();
        const empty = value === "" || (Array.isArray(value) && !value.length);
        for (const input of inputs) {
          if (field.required && empty) {
            input.setAttribute("aria-invalid", "true");
            input.setAttribute("aria-describedby", missing.id);
            wrong.push(input);
          } else for (const name of ["aria-invalid", "aria-describedby"]) input.removeAttribute(name);
        }
        if (!empty) out[field.name] = value;
      }
      missing.textContent = wrong.length ? paI18n.t("setup_tools.errors.tools_required") : "";
      return [out, wrong];
    }
    node.addEventListener("input", () => missing.textContent && read());
    const values = () => {
      const [out, wrong] = read();
      wrong[0]?.focus();
      return wrong.length ? null : out;
    };
    return [node, missing, values];
  }

  // `card` from GET /api/mcp/card (a form: typed false) put up at `stand` (chatask.js); null takes an unanswered one away.
  // `stand.form`: the one put up last, `up` while it can still be answered.
  function show(stand, card) {
    if (stand.form && stand.form.id !== card?.id) {
      if (stand.form.up) stand.clear();
      stand.form = null;
    }
    if (!card || stand.form) return;
    const t = paI18n.words("toolcard");
    const mine = (stand.form = { id: card.id, up: true });
    // A form that cannot be drawn can still be declined.
    const [fields, missing, values] = orPlain(() => form(card, t), () => [el("p", "act-ask-note", paI18n.t("ask.notWhole")), el("p")]);
    const told = el("p", "ask-form-told");
    told.setAttribute("role", "alert");
    const answer = async (value) => {
      const filled = value === "once" ? values() : undefined;
      if (filled === null) return;
      toBox(fields);
      told.textContent = "";
      const controls = [...fields.querySelectorAll("input, select"), ...buttons];
      const hold = (on) => {
        for (const one of controls) one.disabled = on;
        for (const one of buttons) one.setAttribute("aria-busy", String(on));
      };
      hold(true);
      let said = {};
      try {
        const response = await fetch("/api/mcp/card", {
          method: "POST",
          credentials: "same-origin",
          headers: pressHeaders(),
          body: JSON.stringify({ id: card.id, answer: value, values: filled }),
        });
        said = await response.json();
      } catch {
        // Nothing came back: it is no longer there to answer.
      }
      if (stand.form !== mine) return;
      if (said.problem) {
        // The server's form wants something else: it stays up to be corrected.
        hold(false);
        told.textContent = t.fix;
        // Unless the person is writing something else by now.
        if (!document.activeElement.value) fields.querySelector("input, select")?.focus();
        return;
      }
      mine.up = false;
      stand.clear();
      stand.told({ yes: said.ok && value === "once", name: fill(t.askTitle, card),
        about: said.ok ? t[value === "once" ? "askOnce" : "askNo"] : t.gone });
    };
    const buttons = [["", t.decline, "no"], ...(values ? [["pa-btn-primary", t.submit, "once"]] : [])]
      .map(([look, text, value]) => button(`pa-btn ${look}`, text, () => answer(value)));
    stand.put({ id: card.id, title: fill(t.askTitle, card), about: fill(t.askMeta, card),
      facts: [...(card.message ? [el("blockquote", "ask-quote", card.message)] : []), fields],
      foot: [missing, told, el("p", "ask-form-note", fill(t.askNote, card))], buttons });
  }

  window.paToolCard = { show };
})();
