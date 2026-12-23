"use strict";
// ---- the line under its feet, which it stands on, while the character works in a chat. window/pet.py says when a
// reply starts and ends (petActivity); meanwhile the main chat's step is asked for (GET /api/chat/doing) and, when it is a
// search, a read, the browser, a program or a command, shown in the chat's own words (activity.js) with
// its icon. A press on the line opens the compact chat, at its end where the reply is; its Stop ends the
// turn as the chat's does. A question in the chat waiting on the person's answer (`asked`, safety/cardwait.py) is told in
// the app's amber with its mark (petline.asked) and opens the chat too, where what will be done is read before it is
// answered. Thinking alone shows nothing. The line gives way to the compact chat, to a card, which the figure steps
// over to, and to a tucked pet.
(() => {
  const STEP_MS = 1200;
  const W = paI18n.words("petline");
  const QUIET = new Set(["write", "recall"]);
  const MARK = '<path d="M12 5v8.5M12 18.5v.01"/>';
  const line = paKit.el("div", "pet-line stand");
  const open = paKit.el("button", "line-open");
  open.type = "button";
  open.append(paKit.el("span", "doing"));
  const stop = paKit.el("button", "line-stop");
  stop.type = "button";
  stop.title = W.stop;
  stop.setAttribute("aria-label", W.stop);
  line.append(open, stop);
  line.setAttribute("role", "status");
  pet.after(line);
  for (const node of [line, open, stop]) {
    node.addEventListener("pointerdown", (event) => event.stopPropagation());
    node.addEventListener("dblclick", (event) => event.stopPropagation());
  }
  open.addEventListener("click", (event) => {
    event.stopPropagation();
    window.pywebview.api.chat("show");
  });
  stop.addEventListener("click", (event) => {
    event.stopPropagation();
    api("/api/chat/stop", { why: "stopped" }).catch(() => {});
    show(false);
  });

  let on = false;
  let shown = false;
  let words = "";
  // The step the line shows, as [tool, what].
  let drawn = "";
  let timer = 0;
  // Where the window takes the pointer for it, told again only when it changed.
  let told = "";
  function place() {
    const box = shown ? [petUx.boxOf(line, line.offsetHeight / 2)] : null;
    if (JSON.stringify(box) === told) return;
    told = JSON.stringify(box);
    petUx.spot("line", box);
  }
  // Too long for the figure's width, the chevron goes, then the words are a size smaller; the mark stays. Half a px
  // too long is cut like the rest, so the widths are not the rounded ones.
  function fit() {
    const text = document.createRange();
    const cut = () => {
      const head = open.querySelector(".act-live-head");
      text.selectNodeContents(head);
      return text.getBoundingClientRect().width - head.getBoundingClientRect().width > 0.01;
    };
    line.classList.remove("tight", "tighter");
    for (const less of ["tight", "tighter"])
      if (line.classList.contains("asked") && cut()) line.classList.add(less);
  }
  const due = () => on && Boolean(words) && pose === "standing" && !hushed && !petUx.busy() && !("off" in pet.dataset);
  // Its window takes the pointer over the figure where the line lifts it to.
  const lifted = (px) => window.pywebview.api.lifted(px);
  async function show(yes) {
    yes = yes && due() && !card.open;
    if (yes) {
      const fresh = !shown;
      shown = true;
      line.classList.add("on");
      const need = needOf(line);
      open.tabIndex = stop.tabIndex = 0;
      line.setAttribute("aria-hidden", "false");
      place();
      if (lift === need && !fresh) return;
      if (raised() === need) appear(line);
      lifted(need);
      await stepTo(line, need, need, STEP_UP_MS);
      return;
    }
    if (!shown) return;
    shown = false;
    open.tabIndex = stop.tabIndex = -1;
    line.setAttribute("aria-hidden", "true");
    place();
    // A card comes: the figure goes from the line straight onto it (card.js).
    if (!card.open) {
      if (!(await stepTo(line, needOf(line), 0, STEP_DOWN_MS)) && shown) return;
      if (!card.open) lifted(0);
    }
    if (!shown) line.classList.remove("on");
  }
  // How high the line will lift the figure once the card is gone (card.js close).
  petUx.next = () => (due() ? needOf(line) : 0);
  // The question's own look, its mark before the words and the way to the chat after them; or a step's.
  function ask(yes) {
    line.classList.toggle("asked", yes);
    open.querySelector(".act-live-icon")?.remove();
    for (const node of open.querySelectorAll(".line-mark, .line-to")) node.remove();
    drawn = "";
    if (yes) {
      const mark = paKit.el("span", "line-mark");
      mark.append(paKit.svg(MARK, ""));
      open.prepend(mark);
      open.querySelector(".doing").replaceChildren(paKit.el("span", "act-live-head", W.asked));
      open.append(paKit.svg(paKit.I.right, "line-to"));
    }
    fit();
  }
  async function step() {
    let value = null;
    try {
      const response = await api("/api/chat/doing");
      if (response.ok) value = await response.json();
    } catch {
      // The service is not answering: asked again.
    }
    if (!on) return;
    // The turn is over, though window/pet.py's word of it did not come.
    if (value && !value.busy) return end();
    const doing = value?.doing || null;
    const asked = Boolean(value?.asked);
    const was = line.classList.contains("asked");
    // Tucked at a side, it leans out the moment a question waits on the person (petedge.js).
    if (asked && !was && "edge" in pet.dataset) petLook();
    if (asked !== was) ask(asked);
    if (was && !asked) busyAgain();
    // Drawn again only when the step changed: a press that spans a redraw is lost, its node gone.
    if (asked) words = W.asked;
    else if (doing && !QUIET.has(doing.tool)) {
      const key = JSON.stringify([doing.tool, doing.what, doing.seconds != null, doing.last]);
      if (key !== drawn) {
        drawn = key;
        words = paActivity.live(open, doing) || "";
      }
    } else if (words === W.asked) {
      words = "";
    }
    // Thinking or writing between two steps keeps the last step, so the line does not go out and come back each time.
    open.title = words ? `${words} · ${W.open}` : "";
    open.setAttribute("aria-label", open.title);
    show(true);
    if (asked && !was && shown) play("wave");
    timer = setTimeout(step, STEP_MS);
  }
  function begin() {
    if (on) return;
    on = true;
    ask(false);
    step();
  }
  function end() {
    on = false;
    clearTimeout(timer);
    words = drawn = "";
    delete open.dataset.stepped;
    show(false);
  }
  const before = petActivity;
  window.petActivity = (kind) => {
    before(kind);
    if (kind) begin();
    else end();
  };
  // Something else came beside the pet, or went: the line gives way, or comes back.
  const again = () => show(on);
  new MutationObserver(again).observe(cardBox, { attributes: true, attributeFilter: ["hidden"] });
  cardBox.addEventListener("card-gone", again);
  new MutationObserver(again).observe(pet, { attributes: true, attributeFilter: ["data-edge", "data-chat", "data-off", "class"] });
})();
