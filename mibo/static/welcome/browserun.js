"use strict";
// The run while the character operates the page for the person (web/operate.py), as window/browser.py last told it
// ({task, held, end, why, note, steps, card, wait}), while it is under way or waits on the person: a strip over the page
// says whose turn it is and holds what they may press, and the steps come out from behind the chat's box, under a
// sign-in that asks (Sign in automatically). A step that waits on the person's yes is asked in the chat itself
// (safety/cardwait.py, chatthread.js); here the strip only says so. browse.js mounts it, sets `op` as it is told and
// draws it with the rest of the pane.
window.paBrowseRun = ({ pane, post, name, chatNow, beside, goOn, answered }) => {
  const { I, el, svg, button, fill, toBox } = window.paKit;
  // A step's mark: done, failed, stopped or cancelled.
  const MARKS = {
    done: '<path d="M5 12.5l4.5 4.5L19 7.5" />',
    failed: I.cross,
    stopped: '<path d="M7 12h10" />',
    cancelled: '<path d="M7 12h10" />',
  };
  // The ends after which the page is the person's until they say to go on (paneop.THEIRS), and those among them whose
  // answer is given in the chat.
  const THEIRS = ["handover", "asked", "paused", "cap", "waiting"];
  const IN_CHAT = ["asked", "waiting"];
  const col = () => paI18n.words("browse").col;

  const strip = el("div", "browse-strip browse-run-strip");
  strip.hidden = true;
  const says = el("div", "browse-strip-words");
  says.setAttribute("role", "status");
  const lead = el("span", "browse-strip-lead");
  const line = el("span", "browse-strip-line");
  says.append(el("span", "browse-ring"), lead, line);
  const actions = el("div", "browse-strip-acts browse-run-actions");
  strip.append(says, actions);
  pane.append(strip);

  const panel = el("div", "browse-run");
  const cardBox = el("div");
  const list = el("ol", "browse-steps");
  panel.append(cardBox, list);

  let op = null;
  let shownCard = "";
  const running = () => Boolean(op && !op.end);
  // The run ended waiting on the person: what they type or press next goes on with it.
  const waits = () => Boolean(op) && THEIRS.includes(op.end);
  const autoCard = () => (running() && op.card?.kind === "auto_sign_in" ? op.card : null);
  // What a run asks is answered in the chat: a question there, a sign-in to allow over its steps, words to type.
  const asks = (run) => Boolean(run) && Boolean(run.card || IN_CHAT.includes(run.end));

  // The steps as the list shows them: those taken for one purpose (the loop's note, kept with each step by
  // window/browser.py) stand together under it; a step with no note stands by its own words.
  function stepRows(steps) {
    const rows = [];
    for (const step of steps) {
      const last = rows.at(-1);
      if (step.note && last?.acts && last.note === step.note) last.acts.push(step);
      else rows.push(step.note ? { note: step.note, acts: [step] } : step);
    }
    return rows;
  }
  // One row: what it is for as its title, each action beneath in the person's words, and under an action that did
  // not work, why. Its mark is how its last action stands: one under way waits while the turn is the person's.
  function stepNode(row, yours) {
    const acts = row.acts || [row];
    const last = acts.at(-1).state;
    const state = yours && last === "doing" ? "waiting" : last;
    const node = el("li", `browse-step is-${state}`);
    const mark = el("span", state === "doing" ? "browse-ring" : "browse-step-mark");
    if (MARKS[state]) mark.append(svg(MARKS[state], ""));
    const said = el("div", "browse-step-words");
    if (row.acts) said.append(el("span", "", row.note));
    // Of what is done, its purpose is enough, and what did not work on the way.
    for (const act of row.acts && state === "done" ? acts.filter((one) => one.why) : acts) {
      said.append(el("span", row.acts ? "browse-step-act" : "", act.text + (act.n > 1 ? col().times.replace("{n}", act.n) : "")));
      if (act.why) said.append(el("span", `browse-step-why${act.state === "failed" ? " is-failed" : ""}`, act.why));
    }
    node.append(mark, said);
    return node;
  }
  // The Sign in automatically card, with its three answers, drawn once each.
  function drawCard(card) {
    if ((card?.id || "") === shownCard) return;
    shownCard = card?.id || "";
    cardBox.replaceChildren();
    if (!card) return;
    const signin = col().signin;
    const node = el("div", "browse-ask");
    const row = el("div", "browse-ask-buttons");
    const choices = [["once", "pa-btn-primary"], ["always", "pa-btn-secondary"], ["no", "pa-btn-ghost"]];
    for (const [said, look] of choices) {
      row.append(button(`pa-btn ${look} pa-btn-sm`, signin[said], async () => {
        toBox(row);
        for (const other of row.children) other.disabled = true;
        const response = await post("signins/card", { id: card.id, answer: said });
        const ok = response && (await response.json().catch(() => ({}))).ok;
        if (ok || shownCard !== card.id) return;
        row.hidden = true;
        node.append(el("p", "browse-ask-told", signin.gone));
      }));
    }
    node.append(el("p", "browse-ask-title", signin.autoTitle.replace("{site}", card.site)),
      el("p", "browse-ask-meta", signin.autoMeta), row);
    cardBox.append(node);
  }

  // Why the run left the page to the person and what they should do, the button that goes on named by its word.
  function endWords() {
    if (op.end !== "handover") return `${col().ends[op.end]}${String(op.note || "").trim()}`;
    const [kind, field] = (op.why || "stuck").split(/:(.*)/);
    const { handover, goOn: next } = col();
    const said = handover[kind === "sign_in_overlay" ? "sign_in" : kind] || handover.stuck;
    return fill(said, { field, button: next });
  }
  // The strip as the run stands: {yours, lead, line, acts}. One button at most is ink: what to press now. `on` is
  // whether the chat is on screen beside the page (or over it, `over`).
  function standing(on, over) {
    const words = col();
    const { modes, signin } = words;
    const step = op.steps.at(-1);
    const doing = step?.note || step?.text || words.thinking;
    const act = (key, look, text, run, title = "") => ({ key, look, text, run, title });
    const leave = (action) => () => {
      answered();
      post("browser/do", { action });
    };
    const stop = (look) => act("stop", look, words.stop, leave("op_stop"));
    // The run left the page to them: stopped here, nothing goes on with it and the strip goes.
    const end = act("end", "secondary", words.stop, leave("op_stop"));
    const take = act("take", "ghost", words.take, leave("op_take"), words.takeTitle);
    // The answer is in the chat: put away, or lying over the page it is about, it is brought or put away from here.
    const chat = on && !over ? []
      : [act("chat", "ghost", on ? paI18n.t("browse.besideOn") : words.open, () => beside(!on))];
    const yours = (lead, line, acts) => ({ yours: true, lead, line, acts });
    if (running()) {
      if (op.held === "stopped") return { lead: modes.stopping, line: doing, acts: [] };
      const auto = autoCard();
      if (auto) return yours(modes.waiting, signin.autoTitle.replace("{site}", auto.site), [...chat, stop("secondary")]);
      if (op.wait) {
        // Signing in is theirs, in the page; the wait's words come with it (panels/signins.py).
        const { wall, say, to, go, pass } = op.wait;
        const skip = () => {
          answered();
          for (const other of actions.querySelectorAll("[data-act=go], [data-act=skip]")) other.disabled = true;
          post("signins/wait", { action: "skip" });
        };
        return yours(signin.modes[wall === "verification" ? "verification" : "sign_in"], say,
          [...(to ? [act("go", "primary", go, () => post("signins/wait", { action: "go" }))] : []),
            act("skip", "ghost", pass, skip), stop("secondary")]);
      }
      if (op.held) return yours(words.strip.yours, doing, [stop("secondary")]);
      if (op.card) return yours(modes.waiting, words.strip.inChat, [...chat, take, stop("secondary")]);
      return { lead: fill(paI18n.t("browse.chip.live"), { name: name() }), line: doing, acts: [take, stop("primary")] };
    }
    if (op.end === "waiting") return yours(modes.waiting, words.strip.inChat, chat);
    if (op.end === "asked") return yours(modes.theirs, endWords(), chat);
    // Continue, but where the page cannot be worked.
    const text = ["paused", "cap"].includes(op.end) ? words.goOnPaused : words.goOn;
    const next = [...(["drawn", "empty"].includes(op.why) ? [] : [act("go-on", "primary", text, () => goOn(text))]), end];
    if (op.end === "paused") return yours(words.strip.yours, fill(words.strip.yoursThen, { button: text, name: name() }), next);
    return yours(modes.theirs, endWords(), next);
  }
  // The buttons are drawn again only when they change, as a press whose button is replaced under it presses nothing.
  let shownActs = "";
  function drawActs(acts) {
    const key = JSON.stringify([acts, paI18n.lang]);
    if (key === shownActs) return;
    shownActs = key;
    // The keys stay on the button of the same act as its neighbours change.
    const held = actions.contains(document.activeElement) ? document.activeElement.dataset.act : "";
    actions.replaceChildren(...acts.map(({ key: which, look, text, run, title }) => {
      const node = button(`pa-btn pa-btn-${look} pa-btn-sm`, text, run);
      node.dataset.act = which;
      if (title) node.title = title;
      if (!["stop", "end"].includes(which)) return node;
      node.classList.add("browse-stop");
      node.prepend(svg(I.stop, ""));
      // Esc stops a run under way alone.
      if (which === "stop") node.append(el("kbd", "browse-key", "Esc"));
      return node;
    }));
    if (held) actions.querySelector(`[data-act="${held}"]`)?.focus({ preventScroll: true });
  }
  // The strip over the page, and the steps where the chat is, while the run is under way or waits on the person (once
  // it has ended otherwise, the chat's reply carries its steps). `here`: the tab in front is the one it ended in; over
  // another the strip says nothing.
  function draw(on, over, here) {
    const live = !pane.hidden && (running() || (waits() && here));
    const now = live ? standing(on, over) : { acts: [] };
    strip.hidden = !live;
    pane.classList.toggle("op-live", live);
    pane.classList.toggle("op-yours", Boolean(now.yours));
    drawActs(now.acts);
    if (live) {
      // Written only when it changed: a screen reader says each line once.
      if (lead.textContent !== now.lead) lead.textContent = now.lead;
      if (line.textContent !== now.line) line.textContent = now.line;
      says.title = `${now.lead}\n${now.line}`;
    }
    const form = live && on ? chatNow()?.querySelector(".chat-composer") : null;
    // While a question waits in the chat it is the one coloured thing there.
    const asked = live && (op.end === "waiting" || (op.card && !autoCard()));
    drawCard(live ? autoCard() : null);
    const rows = live ? stepRows(op.steps) : [];
    if (live && running() && !op.card && !op.held && !op.wait && op.steps.at(-1)?.state !== "doing") {
      rows.push({ text: col().thinking, state: "doing" });
    }
    if (!form || asked || !(rows.length || shownCard)) return panel.remove();
    if (panel.nextElementSibling !== form) form.before(panel);
    panel.classList.toggle("yours", Boolean(now.yours));
    // Kept at the end as it grows, unless the person scrolled back to read.
    const atEnd = list.scrollTop + list.clientHeight >= list.scrollHeight - 12;
    list.replaceChildren(...rows.map((row) => stepNode(row, now.yours)));
    if (atEnd) list.scrollTop = list.scrollHeight;
  }

  return {
    strip,
    actions,
    draw,
    running,
    waits,
    asks,
    get op() {
      return op;
    },
    set op(next) {
      op = next;
    },
  };
};
