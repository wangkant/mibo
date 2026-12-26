"use strict";
// The model control beside the composer's "+": the saved model's short name, and in its menu the service's
// other models, what the calls spent with the account's balance, the chat's context (how much of the model's window its last
// request took), and the way to Settings. Settings' model page shows the same: what the model lacks and the usage,
// with the monthly limit (settings below). Reads /api/modelbar and /api/usage (panels/modelbar.py) and
// /api/chat/context (app/welcome.py); the composer (chatcompose.js) makes one control per chat view.
window.paModelBar = (() => {
  // A list longer than this gets a search box.
  const SEARCH_FROM = 8;
  // The other models the menu itself shows, before "More models".
  const QUICK = 3;
  const POLL_MS = 2500;
  // The usage is read again after a reply at most this often.
  const USAGE_EVERY_MS = 60000;
  const { el, svg, fill, menuRow, menuButton, composing } = window.paKit;
  const I = {
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    out: '<path d="M14 4.5h5.5V10M19.5 4.5 11 13M18 14v4.5a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1H10"/>',
  };
  // The lines of the monthly limit closed here, each with its month, so no other chat's control says one again.
  const closed = new Set();
  // The parts of a request the gauge names, in the order a request carries them (dm.chat_context).
  const PARTS = ["system", "tools", "memory", "summary", "recent"];

  // ---- Numbers as people read them
  const tokens = (n) => paI18n.compact(n);
  // ECMA-402 currency style; small sums keep more digits [own choice].
  function money(value, currency = "USD") {
    const digits = value === 0 ? 2 : value < 0.01 ? 4 : value < 0.1 ? 3 : 2;
    return new Intl.NumberFormat(paI18n.locale, { style: "currency", currency, minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
  }
  // The unit a limit in tokens is typed in: ten thousand where the language counts by it (1万), else a million.
  const tokenUnit = () => (tokens(10000).startsWith("10") ? 1e6 : 1e4);
  // One period's figure: the cost, of the tokens with a known price where some have none; tokens where none has.
  function figure(period, w) {
    if (!period.tokens) return { main: w.noUse, sub: "" };
    const count = fill(w.tokens, { n: tokens(period.tokens) });
    const cost = period.cost ?? (period.known || null);
    return cost == null ? { main: count, sub: "" } : { main: money(cost), sub: count };
  }
  // What the lists say of a model under its name, from /api/modelbar/models: its window, whether it sees pictures and
  // calls tools, and its price.
  function about(facts) {
    if (!facts) return "";
    const w = paI18n.words("modelbar");
    const [into, out] = facts.price || [0, 0];
    return [facts.context && fill(w.window, { n: tokens(facts.context) }), facts.pictures && w.names.pictures,
      facts.tools === false && w.noTools, (into || out) && fill(w.price, { in: money(into), out: money(out) })].filter(Boolean).join(" · ");
  }
  // What the model in use cannot do, in the one line a person needs of it (panels/modelbar.py `abilities`): "" where
  // nothing is missing, or not known yet.
  function lacks(can) {
    const w = paI18n.words("modelbar").missing;
    if (can?.tools === "no") return can.pictures === "no" ? w.both : w.tools;
    return can?.pictures === "no" ? w.pictures : "";
  }
  // The listed models but the one in use there (`but`), in the order a list shows them, each group with what the search
  // `query` leaves of it: used lately, recommended, the rest with those being retired last. What is said of a model is
  // searched too.
  function groups(list, query, but) {
    const t = paI18n.words("modelbar");
    const facts = list.facts || {};
    const free = new Set(list.free || []);
    const q = query.trim().toLowerCase();
    const match = (m) => m && m !== but && `${m} ${facts[m]?.name || ""} ${free.has(m) ? t.free : ""} ${about(facts[m])}`.toLowerCase().includes(q);
    // The main model, where one set for direct messages answers.
    const recent = [list.current, ...(list.recent || [])].filter(match);
    const good = (list.good || []).filter((m) => match(m) && !recent.includes(m));
    const rest = (list.models || []).filter((m) => match(m) && !recent.includes(m) && !good.includes(m));
    const old = (m) => Boolean(facts[m]?.retiring);
    return { recent, good, rest: [...rest.filter((m) => !old(m)), ...rest.filter(old)], about: (m) => about(facts[m]),
      free: (m) => free.has(m), old,
      // As the service shows it, where it tells a name beside the id.
      name: (m) => facts[m]?.name || m };
  }
  function link(href, text) {
    const a = el("a", "mb-link", text);
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener";
    a.append(svg(I.out));
    return a;
  }

  // ---- The usage, as the menu shows it: today, this month and what for, and the balance where the service tells one
  function line(name, value) {
    const row = el("div", "mb-line");
    row.append(el("span", "", name), el("span", "mb-line-value", value));
    return row;
  }
  function usageNode(view) {
    const w = paI18n.words("modelbar");
    const box = el("div", "mb-usage");
    for (const key of ["today", "month"]) {
      const shown = figure(view.usage[key], w);
      box.append(line(w[key], [shown.sub, shown.main].filter(Boolean).join(" · ")));
    }
    const split = splitNode(view.usage.month);
    if (split) box.append(el("p", "mb-split-title", w.byUse), split);
    const limit = limitNode(view.limit);
    const told = balanceOf(view);
    box.append(...[limit, told && line(told.name, told.value), told?.free && el("p", "mb-note", told.free), consoleLink(view)].filter(Boolean));
    return box;
  }
  // What the month was spent on, only where it was more than one thing; and that a part of it has no price.
  function splitNode(month) {
    if (month.by.length < 2) return null;
    const w = paI18n.words("modelbar");
    const rows = el("div", "mb-split");
    const most = Math.max(...month.by.map((row) => row.tokens));
    for (const row of month.by) {
      const line = el("div", "mb-split-row");
      const bar = el("span", "mb-split-bar");
      bar.style.setProperty("--share", `${Math.max(2, (row.tokens / most) * 100)}%`);
      line.append(el("span", "mb-split-name", w.groups[row.group] || row.group), bar,
        el("span", "mb-split-value", row.cost == null ? tokens(row.tokens) : money(row.cost)));
      rows.append(line);
    }
    if (month.cost == null && month.known) rows.append(el("p", "mb-note", w.part));
    return rows;
  }
  function limitNode(limit) {
    if (!limit) return null;
    const w = paI18n.words("modelbar");
    const used = Math.round(limit.share * 100);
    const block = el("div", `mb-limit mb-limit-${limit.state}`);
    const head = el("div", "mb-limit-head");
    const amount = limit.kind === "cost" ? money(limit.value) : fill(w.tokens, { n: tokens(limit.value) });
    head.append(el("span", "", `${w.limit} ${amount}`), el("span", "", fill(w.limitUsed, { p: used })));
    const meter = el("div", "mb-meter");
    meter.style.setProperty("--used", `${Math.min(100, used)}%`);
    block.append(head, meter);
    if (limit.state === "reached") block.append(el("p", "mb-note mb-note-strong", w.limitReached));
    return block;
  }
  // The balance, what is left of the key, or what was used there this month: whichever the service tells.
  function balanceOf(view) {
    const w = paI18n.words("modelbar");
    const b = view.balance;
    if (!b || view.local || view.plan) return null;
    const left = b.remaining != null;
    if (!left && b.usedMonth == null) return null;
    return { name: left ? (b.kind === "key" ? w.keyLeft : w.balance) : w.usedOnService,
      value: money(left ? b.remaining : b.usedMonth, b.currency),
      free: b.freeLeft != null && b.freeLimit ? fill(w.freeLeft, { n: b.freeLeft, of: b.freeLimit }) : "" };
  }
  const consoleLink = (view) => (view.console && !view.local
    ? link(view.console, paI18n.t(view.plan ? "modelbar.planUsage" : "modelbar.console")) : null);

  // The first time the ChatGPT plan is in use, once: that it is, and whether work the person did not ask for may use it too
  // (developers.openai.com/siwc/ui-ux-guidelines, "Confirm ChatGPT plan use after the first sign-in").
  let asking = false;
  async function askPlan(ctx, info, then) {
    // The small chat beside the pet has no room for it.
    if (asking || info.plan?.asked !== false || location.pathname === "/compact") return;
    asking = true;
    const w = paI18n.words("modelbar");
    const allowed = await ctx.confirm({ title: w.planTitle, text: w.planText, ok: w.planAllow, no: w.planOnly,
      more: link(info.console, w.planUsage) });
    await ctx.api("signin/plan/unasked", { allowed: Boolean(allowed) }).catch(() => {});
    info.plan.asked = true;
    asking = false;
    then?.();
  }

  // ---- The composer's control
  function create(env) {
    const { ctx } = env;
    const w = () => paI18n.words("modelbar");
    let info = { configured: false };
    let models = null;
    let usage = null;
    let usageAt = 0;
    let view = "main";
    let busyWith = "";
    let pollTimer = 0;
    let query = "";
    // The chat's context (dm.chat_context), read each time the menu opens.
    let held = null;

    const control = menuButton({
      rows: () => (view === "models" ? modelsView() : view === "usage" ? usageView() : mainView()),
      up: () => view !== "main" && (turn("main"), true),
      ready: () => !busyWith,
      opened,
    });
    const { wrap, opener: button, name } = control;
    wrap.hidden = true;

    function paint() {
      wrap.hidden = !info.configured;
      if (!info.configured) return;
      const t = w();
      name.textContent = busyWith ? t.switching : info.short;
      button.title = info.replies;
      button.setAttribute("aria-label", `${t.open}: ${button.title}`);
      button.classList.toggle("busy", Boolean(busyWith));
      control.menu.setAttribute("aria-label", t.open);
    }

    async function load() {
      try {
        info = await ctx.api("modelbar");
      } catch {
        return;
      }
      paint();
      env.told(info);
      askPlan(ctx, info);
      control.draw();
      clearTimeout(pollTimer);
      if (info.checking) pollTimer = setTimeout(load, POLL_MS);
      return info;
    }
    async function readUsage(fresh = false) {
      try {
        usage = await ctx.api(fresh ? "usage?fresh=1" : "usage");
        usageAt = Date.now();
      } catch {
        return usage;
      }
      env.limited();
      return usage;
    }
    // At 80 percent of the month's limit one line, at the limit another, each until it is closed once that month: its
    // text, the way to the usage and what closes it; null when there is nothing to say.
    function limitLine() {
      const limit = usage?.limit;
      if (!limit || limit.state === "ok") return null;
      const what = limit.state === "reached" ? "reached" : "near";
      const mine = `${new Date().toISOString().slice(0, 7)} ${what}`;
      if (limit.told.includes(what) || closed.has(mine)) return null;
      return {
        text: what === "reached" ? w().limitReached : fill(w().limitNear, { p: Math.round(limit.share * 100) }),
        label: w().usage,
        open: () => ctx.go("setup/model"),
        close() {
          closed.add(mine);
          ctx.api("usage/told", { what }).catch(() => {});
          env.limited();
        },
      };
    }
    load();
    readUsage();

    // ---- The menu
    const badge = (list, m) => (list?.old(m) ? [el("span", "mb-old", w().retiring)] : list?.free(m) ? [el("span", "mb-free", w().free)] : []);
    const head = (text) => el("div", "mb-head", text);
    const rule = () => el("div", "mb-rule");
    const backRow = (title) => menuRow(title, () => turn("main"), { back: true, cls: "mb-back" });
    // Its id and what is known of it stand in the tooltip.
    const modelRow = (list) => (m) => {
      const row = menuRow(list.name(m) === m ? short(m) : list.name(m), () => choose(m), { tail: badge(list, m), cls: "mb-model" });
      row.title = [m, list.about(m)].filter(Boolean).join("\n");
      return row;
    };
    // Another view in the menu's place, the keys on what stands under its way back.
    function turn(to) {
      view = to;
      control.draw();
      control.items()[to === "main" ? 0 : 1]?.focus();
    }

    function mainView() {
      const t = w();
      const out = [];
      const list = models && groups(models, "", info.replies);
      const current = menuRow(info.short, () => control.close(true), { checked: true, tail: badge(list, info.replies) });
      current.title = [info.replies, lacks(info.abilities)].filter(Boolean).join("\n");
      out.push(current);
      if (list) {
        const all = [...list.recent, ...list.good, ...list.rest];
        // A short list stands here whole; of a long one those used lately, then those recommended.
        const near = all.length <= QUICK ? all : [...list.recent, ...list.good].slice(0, QUICK);
        out.push(...near.map(modelRow(list)));
        if (all.length > near.length) out.push(menuRow(t.more, () => ((query = ""), turn("models")), { more: true, cls: "mb-more" }));
      }
      out.push(rule());
      const month = usage ? figure(usage.usage.month, t) : null;
      out.push(menuRow(t.usage, showUsage, { cls: "mb-usage-row",
        tail: month ? [el("span", "mb-value", `${t.month} ${month.main}`)] : [] }));
      if (held?.known) out.push(contextRow(held));
      if (info.plan) out.push(planRow(t));
      out.push(menuRow(t.manage, () => (control.close(), ctx.go("setup/model"))));
      return out;
    }

    // That the ChatGPT plan answers, with the way to its usage (ui-ux-guidelines, "Show when the ChatGPT plan is in use").
    function planRow(t) {
      const row = el("div", "mb-plan");
      const mark = el("span", "mb-plan-mark");
      mark.innerHTML = window.paProviderMarks.chatgpt;
      row.append(mark, el("span", "", t.plan), link(info.console, t.planUsage));
      return row;
    }

    // The gauge, its parts on hover or focus.
    function contextRow(c) {
      const t = w();
      const row = el("div", "side-menu-item mb-item mb-ctx");
      row.tabIndex = -1;
      row.setAttribute("role", "menuitem");
      const text = el("span", "mb-text");
      text.append(el("span", "mb-label", t.context));
      const tip = el("div", "mb-ctx-tip");
      tip.id = `mb-ctx-${env.chat}`;
      tip.setAttribute("role", "tooltip");
      tip.hidden = true;
      for (const part of PARTS) {
        if (!c.parts[part]) continue;
        const line = el("div", "mb-ctx-part");
        line.append(el("span", "", t.contextParts[part]), el("span", "mb-ctx-n", tokens(c.parts[part])));
        tip.append(line);
      }
      tip.append(el("p", "mb-ctx-total", fill(c.estimated ? t.contextAbout : t.contextOf,
        { n: tokens(c.tokens), of: tokens(c.limit) })));
      row.setAttribute("aria-describedby", tip.id);
      row.append(text, el("span", "mb-value", `${c.percent}%`), tip);
      // Beside the menu, where the menu's own scrolling does not cut it off.
      const showTip = () => {
        tip.hidden = false;
        const at = row.getBoundingClientRect();
        const wide = tip.offsetWidth;
        const left = at.right + 8 + wide <= innerWidth - 8 ? at.right + 8 : Math.max(8, at.left - 8 - wide);
        tip.style.left = `${left}px`;
        tip.style.top = `${Math.max(8, Math.min(at.top, innerHeight - tip.offsetHeight - 8))}px`;
      };
      const hideTip = () => {
        tip.hidden = true;
      };
      row.addEventListener("mouseenter", showTip);
      row.addEventListener("focus", showTip);
      row.addEventListener("mouseleave", hideTip);
      row.addEventListener("blur", hideTip);
      return row;
    }
    async function readContext() {
      held = await ctx.api(`chat/context?chat=${encodeURIComponent(env.chat)}`).catch(() => held);
    }
    function modelsView() {
      const t = w();
      const out = [backRow(t.more)];
      if (models.recent.length + models.models.length > SEARCH_FROM) {
        const field = el("label", "mb-search");
        const input = el("input", "mb-search-input");
        input.type = "text";
        input.placeholder = t.search;
        input.value = query;
        input.setAttribute("aria-label", t.search);
        input.addEventListener("input", () => {
          query = input.value;
          paintList();
        });
        input.addEventListener("keydown", (event) => {
          if (composing(event)) return;
          if (event.key === "ArrowDown") {
            event.preventDefault();
            list.querySelector(".mb-item")?.focus();
          } else if (event.key === "Enter") list.querySelector(".mb-item")?.click();
        });
        field.append(svg(I.search), input);
        out.push(field);
      }
      const list = el("div", "mb-list");
      function paintList() {
        const shown = groups(models, query, info.replies);
        const row = modelRow(shown);
        const rows = [];
        if (shown.recent.length) rows.push(head(t.recent), ...shown.recent.map(row));
        if (shown.good.length) rows.push(head(t.recommended), ...shown.good.map(row));
        if (shown.rest.length) rows.push(...(rows.length ? [head(t.all)] : []), ...shown.rest.slice(0, 200).map(row));
        if (!rows.length) rows.push(el("p", "mb-empty", t.noMatch));
        list.replaceChildren(...rows);
        if (list.isConnected) control.place();
      }
      paintList();
      out.push(list);
      return out;
    }

    function usageView() {
      const t = w();
      const out = [backRow(t.usage)];
      const body = el("div", "mb-usage-wrap");
      body.append(usage ? usageNode(usage) : el("div", "mb-loading pa-shimmer"));
      out.push(body, rule(), menuRow(t.settings, () => (control.close(), ctx.go("setup/model"))));
      return out;
    }

    async function opened() {
      view = "main";
      const [list] = await Promise.all([
        ctx.api("modelbar/models").catch(() => models),
        Date.now() - usageAt > USAGE_EVERY_MS ? readUsage() : null,
        readContext(),
      ]);
      models = list;
      if (view === "main") control.draw();
    }
    async function showUsage() {
      turn("usage");
      await readUsage(true);
      if (view === "usage") control.draw();
    }

    async function choose(model) {
      control.close(true);
      const before = info.abilities;
      busyWith = model;
      paint();
      try {
        info = await ctx.api("modelbar/model", { model, chat: true });
        models = null;
      } catch (error) {
        busyWith = "";
        paint();
        env.refuse(w().errors[error.message] || paI18n.words("setup_model").errors[error.message] || w().errors.generic);
        return;
      }
      busyWith = "";
      paint();
      env.told(info);
      // What changed, said only for an ability the person was using.
      while (info.checking) {
        await new Promise((done) => setTimeout(done, POLL_MS));
        if (!(await load())) return;
      }
      const after = info.abilities;
      if (!before || !after) return;
      const lost = (key) => before[key] === "yes" && after[key] !== "yes" && after[key] !== "";
      const lines = [];
      if (lost("pictures") && env.pictures()) lines.push(w().lostPictures);
      if (lost("tools") && env.tools()) lines.push(w().lostTools);
      if (lines.length) env.refuse(lines.join(" "));
    }

    return {
      node: wrap,
      limitLine,
      render() {
        paint();
        control.draw();
      },
      // Read again: Settings may have changed the model, a reply may have spent.
      refresh() {
        load();
        if (Date.now() - usageAt > USAGE_EVERY_MS) readUsage();
      },
      // At the limit a message asks once a month before it goes; `retry` sends it after a yes.
      allow(retry) {
        const limit = usage?.limit;
        if (!limit || limit.state !== "reached" || limit.told.includes("confirmed")) return true;
        const t = w();
        ctx.confirm({ title: t.confirmTitle, text: t.confirmText, ok: t.confirmOk }).then((answer) => {
          if (!answer) return;
          limit.told.push("confirmed");
          ctx.api("usage/told", { what: "confirmed" }).catch(() => {});
          retry();
        });
        return false;
      },
      // A reply that failed for the account's balance: the sentence and the console's link.
      problem(code) {
        if (code !== "model_no_balance") return null;
        const node = el("p", "mb-problem", w().noBalanceChat);
        if (info.console) node.append(" ", link(info.console, w().topUp));
        return node;
      },
      // The first thing to do about a failure, outside the app: the ChatGPT plan's limit is seen and changed in ChatGPT.
      act(code) {
        if (code !== "model_plan_limit" || !info.console) return [];
        const node = window.paKit.anchor(info.console, "pa-btn pa-btn-primary pa-btn-sm out-act");
        node.append(w().planUsage, svg(I.out));
        return [node];
      },
      drop() {
        clearTimeout(pollTimer);
        control.close();
      },
    };
  }
  // The name without the vendor's prefix, unless the rest says nothing alone (openrouter/free).
  const short = (model) => {
    const name = model.split("/").pop().replace(/:free$/, "");
    return !name || ["free", "auto"].includes(name) ? model : name;
  };

  // ---- Settings › Model: the usage, under what is connected.
  function settings(kit, section) {
    const { el: make, button, ctx } = kit;
    const t = paI18n.words("modelbar");

    const usageBody = make("div", "setup-options");
    const limit = kit.switchRow("usage-limit", t.limitSwitch, t.limitText, () => {
      amountRow.hidden = !limit.box.checked;
      if (!limit.box.checked) saveLimit(null);
      else amount.focus();
    });
    const amountRow = make("form", "setup-option mb-limit-form");
    amountRow.noValidate = true;
    const amount = kit.input("mb-limit-input");
    amount.inputMode = "decimal";
    amount.setAttribute("aria-label", t.limitAmount);
    const kind = kit.select(t.limitAmount, Object.entries(t.limitKinds));
    const save = button("setup-button-sm", t.save);
    save.type = "submit";
    const used = make("p", "setup-option-name");
    const note = make("p", "setup-option-text");
    note.setAttribute("aria-live", "polite");
    const words = make("div", "setup-option-words");
    words.append(used, note);
    amountRow.append(words, amount, kind, save);
    amountRow.addEventListener("submit", (event) => {
      event.preventDefault();
      const value = Number(amount.value.replace(",", "."));
      if (!(value > 0)) {
        note.textContent = t.invalidLimit;
        return;
      }
      saveLimit({ kind: kind.value, value: kind.value === "tokens" ? value * tokenUnit() : value });
    });
    const usageCard = kit.group(t.usageTitle, usageBody, limit.row, amountRow);
    section.append(usageCard);

    async function saveLimit(value) {
      note.textContent = "";
      try {
        paintUsage(await ctx.api("usage/limit", { limit: value }));
        if (value) note.textContent = t.saved;
      } catch (error) {
        note.textContent = kit.say(error);
      }
    }

    // The month, which opens to what it was spent on where that was more than one thing; then the balance and the limit.
    function paintUsage(view) {
      usageCard.hidden = !kit.state.configured;
      const shown = figure(view.usage.month, t);
      const said = [shown.sub, shown.main].filter(Boolean).join(" · ");
      const split = splitNode(view.usage.month);
      const open = usageBody.querySelector("details")?.open;
      const month = split ? kit.fold(t.monthUsage) : kit.optionRow(t.monthUsage, "", make("span", "mb-month", said));
      if (split) {
        month.value(said);
        month.body.append(split);
        month.node.open = Boolean(open);
      }
      const rows = [split ? month.node : month.row];
      const funds = balanceOf(view);
      const site = view.plan ? null : consoleLink(view);
      if (funds) {
        const { row, words } = kit.optionRow(funds.name, funds.free, make("span", "mb-month", funds.value));
        if (site) words.append(site);
        rows.push(row);
      } else if (site) month.row?.firstChild.append(site);
      usageBody.replaceChildren(...rows);
      paintLimit(view);
    }
    function paintLimit(view) {
      const set = view.limit;
      limit.box.checked = Boolean(set);
      amountRow.hidden = !set;
      used.textContent = set ? fill(t.limitUsed, { p: Math.round(set.share * 100) }) : "";
      if (set?.state === "reached") note.textContent = t.limitReached;
      if (set && document.activeElement !== amount) {
        kind.value = set.kind;
        amount.value = String(set.kind === "tokens" ? set.value / tokenUnit() : set.value);
      }
      if (!set && document.activeElement !== amount) kind.value = view.usage.month.cost == null && view.usage.month.tokens ? "tokens" : "cost";
    }

    return {
      async show() {
        try {
          paintUsage(await ctx.api("usage?fresh=1"));
        } catch {
          usageCard.hidden = true;
        }
      },
    };
  }

  return { create, settings, groups, lacks, askPlan };
})();
