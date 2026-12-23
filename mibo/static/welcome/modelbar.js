"use strict";
// The model control beside the composer's "+": the saved model's short name, and in its menu the service's
// other models, Manage models…, what the calls spent with the account's balance, and the chat's context: how much of the
// model's window its last request took. Settings' model page shows the same: the measured abilities and the usage,
// with the monthly limit (settings below). Reads /api/modelbar and /api/usage (panels/modelbar.py) and
// /api/chat/context (app/welcome.py); the composer (chatcompose.js) makes one control per chat view.
window.paModelBar = (() => {
  // A list longer than this gets a search box.
  const SEARCH_FROM = 8;
  const POLL_MS = 2500;
  // The usage is read again after a reply at most this often.
  const USAGE_EVERY_MS = 60000;
  const { el, svg, fill, placeAbove, composing } = window.paKit;
  const I = {
    down: window.paKit.I.down,
    check: window.paKit.I.seen,
    right: window.paKit.I.right,
    left: window.paKit.I.left,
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
  // One period's figure: the cost where every token has a price, else tokens.
  function figure(period, w) {
    if (!period.tokens) return { main: w.noUse, sub: "" };
    const count = fill(w.tokens, { n: tokens(period.tokens) });
    return period.cost == null ? { main: count, sub: "" } : { main: money(period.cost), sub: count };
  }
  function ago(at) {
    const s = Math.max(0, Date.now() / 1000 - at);
    if (s < 90) return paI18n.t("modelbar.ago.now");
    return s < 5400 ? paI18n.t("modelbar.ago.m", { count: Math.round(s / 60) }) : paI18n.t("modelbar.ago.h", { count: Math.round(s / 3600) });
  }
  function link(href, text) {
    const a = el("a", "mb-link", text);
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener";
    a.append(svg(I.out));
    return a;
  }

  // ---- The usage, as the popover and Settings both show it
  function usageNode(view, { full = false } = {}) {
    const w = paI18n.words("modelbar");
    const box = el("div", "mb-usage");
    const periods = el("div", "mb-periods");
    for (const key of ["today", "month"]) {
      const shown = figure(view.usage[key], w);
      const cell = el("div", "mb-period");
      cell.append(el("span", "mb-period-name", w[key]), el("span", "mb-period-main", shown.main));
      if (shown.sub) cell.append(el("span", "mb-period-sub", shown.sub));
      periods.append(cell);
    }
    box.append(periods);
    const month = view.usage.month;
    if (month.by.length) {
      box.append(el("p", "mb-split-title", w.byUse));
      const rows = el("div", "mb-split");
      const most = Math.max(...month.by.map((row) => row.tokens));
      for (const row of month.by) {
        const line = el("div", "mb-split-row");
        const bar = el("span", "mb-split-bar");
        bar.style.setProperty("--share", `${Math.max(2, (row.tokens / most) * 100)}%`);
        line.append(
          el("span", "mb-split-name", w.groups[row.group] || row.group),
          bar,
          el("span", "mb-split-value", row.cost == null ? tokens(row.tokens) : money(row.cost)),
        );
        rows.append(line);
      }
      box.append(rows);
      if (month.cost == null) box.append(el("p", "mb-note", w.noPrice));
    }
    const limit = view.limit;
    if (limit) {
      const used = Math.round(limit.share * 100);
      const block = el("div", `mb-limit mb-limit-${limit.state}`);
      const head = el("div", "mb-limit-head");
      const amount = limit.kind === "cost" ? money(limit.value) : fill(w.tokens, { n: tokens(limit.value) });
      head.append(el("span", "", `${w.limit} ${amount}`), el("span", "", fill(w.limitUsed, { p: used })));
      const meter = el("div", "mb-meter");
      meter.style.setProperty("--used", `${Math.min(100, used)}%`);
      block.append(head, meter);
      if (limit.state === "reached") block.append(el("p", "mb-note mb-note-strong", w.limitReached));
      box.append(block);
    }
    const funds = el("div", "mb-balance");
    const b = view.balance;
    if (view.local) funds.append(el("p", "mb-note", w.local));
    else if (b && b.remaining != null) {
      const row = el("div", "mb-balance-row");
      row.append(el("span", "mb-balance-name", b.kind === "key" ? w.keyLeft : w.balance),
        el("span", "mb-balance-value", money(b.remaining, b.currency)));
      funds.append(row);
      if (full && b.at) funds.append(el("p", "mb-note", fill(w.updated, { t: ago(b.at) })));
    } else if (b && b.usedMonth != null) {
      const row = el("div", "mb-balance-row");
      row.append(el("span", "mb-balance-name", w.usedOnService), el("span", "mb-balance-value", money(b.usedMonth, b.currency)));
      funds.append(row);
    } else funds.append(el("p", "mb-note", view.balanceKnown ? w.balanceFailed : w.noBalance));
    if (b && b.freeLeft != null && b.freeLimit) funds.append(el("p", "mb-note", fill(w.freeLeft, { n: b.freeLeft, of: b.freeLimit })));
    if (view.console && !view.local) funds.append(link(view.console, w.console));
    box.append(funds);
    return box;
  }

  // ---- The composer's control
  function create(env) {
    const { ctx } = env;
    const w = () => paI18n.words("modelbar");
    let info = { configured: false };
    let models = null;
    let usage = null;
    let usageAt = 0;
    let open = false;
    let view = "main";
    let busyWith = "";
    let pollTimer = 0;
    let query = "";
    // The chat's context (dm.chat_context), read each time the menu opens.
    let held = null;

    const wrap = el("div", "mb-wrap");
    const button = el("button", "mb-pill");
    button.type = "button";
    button.setAttribute("aria-haspopup", "menu");
    button.setAttribute("aria-expanded", "false");
    const name = el("span", "mb-name");
    button.append(name, svg(I.down));
    const menu = el("div", "side-menu mb-menu browse-over");
    menu.setAttribute("role", "menu");
    menu.hidden = true;
    wrap.append(button, menu);
    wrap.hidden = true;

    function paint() {
      wrap.hidden = !info.configured;
      if (!info.configured) return;
      const t = w();
      name.textContent = busyWith ? t.switching : info.short;
      button.title = info.model;
      button.setAttribute("aria-label", `${t.open}: ${button.title}`);
      button.classList.toggle("busy", Boolean(busyWith));
    }

    async function load() {
      try {
        info = await ctx.api("modelbar");
      } catch {
        return;
      }
      paint();
      env.told(info);
      if (open) draw();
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
    // Every name starts at one edge; what is said of one (in use, free, leads on) stands at the other.
    function item(label, run, { hint = "", checked = null, more = false, back = false, free = false, cls = "" } = {}) {
      const node = el("button", `side-menu-item mb-item ${cls}`.trim());
      node.type = "button";
      node.setAttribute("role", checked === null ? "menuitem" : "menuitemradio");
      if (checked !== null) node.setAttribute("aria-checked", String(checked));
      const text = el("span", "mb-text");
      text.append(el("span", "mb-label", label));
      if (hint) text.append(el("span", "mb-hint", hint));
      if (back) node.append(svg(I.left));
      node.append(text);
      if (free) node.append(el("span", "mb-free", w().free));
      if (checked) node.append(svg(I.check));
      if (more) node.append(svg(I.right));
      node.classList.toggle("on", Boolean(checked));
      node.classList.toggle("more", more);
      node.addEventListener("click", (event) => {
        event.stopPropagation();
        run();
      });
      return node;
    }
    const head = (text) => el("div", "mb-head", text);
    const rule = () => el("div", "mb-rule");
    const backRow = (title) => item(title, () => ((view = "main"), draw(), focusFirst()), { back: true, cls: "mb-back" });
    const modelRow = (m) => item(short(m), () => choose(m), { free: Boolean(models?.free.includes(m)), cls: "mb-model" });

    function mainView() {
      const t = w();
      const out = [];
      out.push(head(t.model));
      out.push(item(info.short, () => close(true), { checked: true, hint: info.checking ? t.checking : "" }));
      const recent = models?.recent || [];
      out.push(...recent.slice(0, 3).map(modelRow));
      if (models && models.models.length + recent.length > 3)
        out.push(item(t.more, () => ((view = "models"), (query = ""), draw(), focusFirst()), { more: true, cls: "mb-more" }));
      out.push(item(t.manage, () => (close(), ctx.go("setup/model"))));
      out.push(rule());
      const today = usage ? figure(usage.usage.today, t) : null;
      out.push(item(t.usage, () => showUsage(), {
        more: true,
        hint: today ? `${t.today} ${today.main}` : "",
      }));
      if (held) out.push(rule(), ...contextRows(held));
      return out;
    }

    // The gauge, its parts on hover or focus, and what can be done with the chat's context.
    function contextRows(c) {
      const t = w();
      const out = [];
      if (c.known) {
        const row = el("div", "side-menu-item mb-item mb-ctx");
        row.tabIndex = -1;
        row.setAttribute("role", "menuitem");
        const text = el("span", "mb-text");
        const meter = el("span", "mb-meter");
        meter.style.setProperty("--used", `${c.percent}%`);
        text.append(el("span", "mb-label", fill(t.context, { p: c.percent })), meter);
        const tip = el("div", "mb-ctx-tip browse-over");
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
        row.append(text, tip);
        // Beside the menu, where the menu's own scrolling does not cut it off.
        const showTip = () => {
          tip.hidden = false;
          const at = row.getBoundingClientRect();
          const wide = tip.offsetWidth;
          const left = at.right + 8 + wide <= innerWidth - 8 ? at.right + 8 : Math.max(8, at.left - 8 - wide);
          tip.style.left = `${left}px`;
          tip.style.top = `${Math.max(8, Math.min(at.top, innerHeight - tip.offsetHeight - 8))}px`;
          window.paOver?.();
        };
        const hideTip = () => {
          tip.hidden = true;
          window.paOver?.();
        };
        row.addEventListener("mouseenter", showTip);
        row.addEventListener("focus", showTip);
        row.addEventListener("mouseleave", hideTip);
        row.addEventListener("blur", hideTip);
        out.push(row);
      }
      return out;
    }
    async function readContext() {
      held = await ctx.api(`chat/context?chat=${encodeURIComponent(env.chat)}`).catch(() => held);
    }
    function modelsView() {
      const t = w();
      const out = [backRow(t.more)];
      const all = [...(models?.recent || []), ...(models?.models || [])];
      if (all.length > SEARCH_FROM) {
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
        const q = query.trim().toLowerCase();
        const match = (m) => !q || m.toLowerCase().includes(q);
        const rows = [];
        const recent = (models?.recent || []).filter(match);
        const rest = (models?.models || []).filter((m) => match(m) && !recent.includes(m));
        if (recent.length) rows.push(head(t.recent), ...recent.map(modelRow));
        if (rest.length) rows.push(...(recent.length ? [head(t.all)] : []), ...rest.slice(0, 200).map(modelRow));
        if (!rows.length) rows.push(el("p", "mb-empty", t.noMatch));
        list.replaceChildren(...rows);
        if (list.isConnected) place();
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
      out.push(body, rule(), item(t.settings, () => (close(), ctx.go("setup/model"))));
      return out;
    }

    const labelOf = (node) => node.querySelector(".mb-label")?.textContent;
    function draw() {
      const held = menu.contains(document.activeElement) && document.activeElement;
      const t = view === "models" ? modelsView() : view === "usage" ? usageView() : mainView();
      menu.replaceChildren(...t);
      menu.classList.toggle("mb-wide", view !== "main");
      place();
      // Its lists come after it opens: the entry that had the keys keeps them.
      if (held) (items().find((node) => labelOf(node) === labelOf(held)) || items()[0]).focus();
    }
    // As the "+" menu opens.
    const place = () => {
      placeAbove(menu, button, wrap);
      window.paOver?.();
    };
    const items = () => [...menu.querySelectorAll(".mb-item, .mb-search-input")];
    const focusFirst = () => items()[view === "main" ? 0 : 1]?.focus();

    async function show(fromKeys = false) {
      if (open || busyWith) return;
      open = true;
      view = "main";
      button.setAttribute("aria-expanded", "true");
      wrap.classList.add("open");
      menu.hidden = false;
      draw();
      if (fromKeys) focusFirst();
      const [list] = await Promise.all([
        ctx.api("modelbar/models").catch(() => models),
        Date.now() - usageAt > USAGE_EVERY_MS ? readUsage() : null,
        readContext(),
      ]);
      models = list;
      if (open && view === "main") draw();
    }
    function close(focusBack = false) {
      if (!open) return;
      open = false;
      menu.hidden = true;
      window.paOver?.();
      wrap.classList.remove("open");
      button.setAttribute("aria-expanded", "false");
      if (focusBack) button.focus();
    }
    async function showUsage() {
      view = "usage";
      draw();
      focusFirst();
      await readUsage(true);
      if (open && view === "usage") draw();
    }

    async function choose(model) {
      close(true);
      const before = info.abilities;
      busyWith = model;
      paint();
      try {
        info = await ctx.api("modelbar/model", { model });
        models = null;
      } catch (error) {
        busyWith = "";
        paint();
        env.refuse(w().errors[error.message] || w().errors.generic);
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

    button.addEventListener("click", (event) => (open ? close() : show(event.detail === 0)));
    button.addEventListener("keydown", (event) => {
      if ((event.key === "ArrowUp" || event.key === "ArrowDown") && !open) {
        event.preventDefault();
        show(true);
      }
    });
    menu.addEventListener("keydown", (event) => {
      if (composing(event)) return;
      if (event.key === "Tab") return close();
      const list = items();
      const at = list.indexOf(document.activeElement);
      const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 }[event.key];
      // In the search box those but ArrowDown move its own caret.
      const inSearch = document.activeElement.classList.contains("mb-search-input") && event.key !== "ArrowDown";
      if (to === undefined || inSearch) return;
      event.preventDefault();
      list.at(to % list.length).focus();
    });
    const outside = (event) => {
      if (open && !wrap.contains(event.target)) close();
    };
    const keys = (event) => {
      if (event.key === "Escape" && open && !composing(event)) {
        event.preventDefault();
        event.stopPropagation();
        if (view !== "main") {
          view = "main";
          draw();
          focusFirst();
        } else close(true);
      }
    };
    const resized = () => close();
    document.addEventListener("pointerdown", outside, true);
    document.addEventListener("keydown", keys, true);
    addEventListener("resize", resized);

    return {
      node: wrap,
      limitLine,
      render() {
        paint();
        if (open) draw();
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
      drop() {
        clearTimeout(pollTimer);
        document.removeEventListener("pointerdown", outside, true);
        document.removeEventListener("keydown", keys, true);
        removeEventListener("resize", resized);
      },
    };
  }
  // The name without the vendor's prefix, unless the rest says nothing alone (openrouter/free).
  const short = (model) => {
    const name = model.split("/").pop().replace(/:free$/, "");
    return !name || ["free", "auto"].includes(name) ? model : name;
  };

  // ---- Settings › Model: the abilities and the usage, under what is connected.
  function settings(kit, section) {
    const { el: make, button, busy, ctx } = kit;
    const t = paI18n.words("modelbar");
    let info = null;
    let timer = 0;

    const recheck = button("setup-button-secondary setup-button-sm", t.recheck, async () => {
      busy(recheck, true, t.rechecking);
      try {
        info = await ctx.api("modelbar/check", {});
      } catch {
        // The rows say what is known.
      }
      busy(recheck, false, t.recheck);
      paintAbilities();
    });
    const abilityCard = kit.card(t.abilities, recheck);
    const rows = make("div", "setup-options");
    const foot = make("p", "setup-help mb-measured");
    abilityCard.append(rows, foot);

    const usageCard = kit.card(t.usageTitle);
    usageCard.classList.add("setup-options");
    const usageBody = make("div");
    const limit = kit.switchRow("usage-limit", t.limitSwitch, t.limitText, () => {
      amountRow.hidden = !limit.box.checked;
      if (!limit.box.checked) saveLimit(null);
      else amount.focus();
    });
    const amountRow = make("form", "mb-limit-form");
    amountRow.noValidate = true;
    const amount = kit.input("mb-limit-input");
    amount.inputMode = "decimal";
    amount.setAttribute("aria-label", t.limitAmount);
    const kind = kit.select(t.limitAmount, Object.entries(t.limitKinds));
    const save = button("setup-button-secondary setup-button-sm", t.save);
    save.type = "submit";
    const note = make("p", "setup-foot-note");
    note.setAttribute("aria-live", "polite");
    amountRow.append(amount, kind, save, note);
    amountRow.addEventListener("submit", (event) => {
      event.preventDefault();
      const value = Number(amount.value.replace(",", "."));
      if (!(value > 0)) {
        note.textContent = t.invalidLimit;
        return;
      }
      saveLimit({ kind: kind.value, value: kind.value === "tokens" ? value * 1e4 : value });
    });
    usageCard.append(usageBody, limit.row, amountRow);
    section.append(abilityCard, usageCard);

    async function saveLimit(value) {
      note.textContent = "";
      try {
        paintUsage(await ctx.api("usage/limit", { limit: value }));
        if (value) note.textContent = t.saved;
      } catch (error) {
        note.textContent = kit.say(error);
      }
    }

    function paintAbilities() {
      clearTimeout(timer);
      abilityCard.hidden = !info?.configured;
      if (!info?.configured) return;
      const rec = info.abilities;
      rows.replaceChildren();
      for (const key of ["tools", "pictures", "thinking"]) {
        const value = info.checking ? "checking" : rec?.[key] || "";
        let why = "";
        if (value === "no") why = t.instead[key];
        else if (value === "unstable") why = t.unstable;
        else if (key === "thinking" && value === "yes" && rec.efforts.length && !rec.efforts.includes("off")) why = t.alwaysThinks;
        const state = make("span", `mb-state mb-state-${value || "none"}`,
          value === "checking" ? t.rechecking : t.states[value]);
        rows.append(kit.optionRow(t.names[key], why, state).row);
      }
      const problem = rec?.error ? t.problems[rec.error] || t.problems.unreachable : "";
      foot.textContent = info.checking ? "" : problem ? `${t.checkFailed}${problem}` : rec?.at ? fill(t.measuredAt, { t: ago(rec.at) }) : "";
      foot.classList.toggle("setup-error", Boolean(problem));
      busy(recheck, info.checking, info.checking ? t.rechecking : t.recheck);
      if (info.checking) timer = setTimeout(load, POLL_MS);
    }

    function paintUsage(view) {
      usageCard.hidden = !kit.state.configured;
      usageBody.replaceChildren(usageNode(view, { full: true }));
      const set = view.limit;
      limit.box.checked = Boolean(set);
      amountRow.hidden = !set;
      if (set && document.activeElement !== amount) {
        kind.value = set.kind;
        amount.value = String(set.kind === "tokens" ? set.value / 1e4 : set.value);
      }
      if (!set && document.activeElement !== amount) kind.value = view.usage.month.cost == null && view.usage.month.tokens ? "tokens" : "cost";
    }

    async function load() {
      try {
        info = await ctx.api("modelbar");
      } catch {
        return;
      }
      paintAbilities();
    }
    return {
      async show() {
        await load();
        try {
          paintUsage(await ctx.api("usage?fresh=1"));
        } catch {
          usageCard.hidden = true;
        }
      },
    };
  }

  return { create, settings };
})();
