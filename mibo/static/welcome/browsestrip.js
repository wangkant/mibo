"use strict";
// What a site asks of the person, in a row of its own between the pane's bar and the page, outside what the site can
// draw: the camera, the microphone, the location and the rest (Allow / Always allow / Don't allow), a link that would
// start a program of this computer (Open / Cancel), and a popup the page opened by itself, which was stopped (Open /
// Close). window/browser.py keeps what each tab asked and tells the first of the tab in front; nothing a site asks is
// granted but by a press here. browse.js mounts it, hands it what it is told and lays the page out after it.
window.paBrowseStrip = ({ pane, post, answered }) => {
  const { I, el, svg, button: press } = window.paKit;
  const ICONS = {
    camera: '<path d="M3.5 8a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-8a2 2 0 0 1-2-2z" /><path d="M15.5 10.5 20.5 7.5v9l-5-3" />',
    microphone: '<rect x="9" y="3.5" width="6" height="11" rx="3" /><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5" />',
    geolocation: '<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z" /><circle cx="12" cy="10" r="2.3" />',
    clipboard: '<rect x="5.5" y="5" width="13" height="15.5" rx="2" /><path d="M9 5V3.5h6V5" />',
    ask: I.ask,
    app: I.external,
    popup: '<rect x="3.5" y="5" width="17" height="14" rx="2" /><path d="M3.5 9h17" /><path d="M9.5 12.5l5 5M14.5 12.5l-5 5" />',
  };
  // The buttons of each kind, as the page's data-act and what window/browser.py is told.
  const BUTTONS = {
    permission: [["no", "pa-btn-ghost", "refuse"], ["always", "pa-btn-secondary", "allow_always"], ["once", "pa-btn-primary", "allow_once"]],
    app: [["cancel", "pa-btn-ghost", "refuse"], ["open", "pa-btn-primary", "allow_once"]],
    popup: [["close", "pa-btn-ghost", "refuse"], ["open", "pa-btn-primary", "allow_once"]],
  };
  const strip = el("div", "browse-strip browse-prompt");
  strip.setAttribute("role", "dialog");
  strip.setAttribute("aria-live", "polite");
  strip.hidden = true;
  pane.append(strip);
  let prompt = null;
  let drawn = "";

  function draw() {
    const said = paI18n.words("browse").prompt;
    const site = prompt.host || said.thisPage;
    let icon = prompt.kind;
    let title = "";
    if (prompt.kind === "permission") {
      icon = ICONS[prompt.what[0]] && prompt.what.length === 1 ? prompt.what[0] : prompt.what.includes("camera") ? "camera" : "ask";
      const what = new Intl.ListFormat(paI18n.locale, { type: "conjunction" }).format(prompt.what.map((kind) => said.kinds[kind]));
      title = paI18n.fill(said.permission, { site, what });
    } else {
      title = paI18n.fill(said[prompt.kind], { site });
    }
    const words = el("div", "browse-strip-words");
    const mark = el("span", "browse-ask-icon");
    mark.append(svg(ICONS[icon]));
    words.append(mark, el("p", "browse-strip-lead", title));
    words.title = title;
    if (prompt.kind !== "permission") {
      words.append(el("p", "browse-strip-line", prompt.url));
      words.title += `\n${prompt.url}`;
    }
    const row = el("div", "browse-strip-acts");
    for (const [act, look, action] of BUTTONS[prompt.kind]) {
      const button = press(`pa-btn ${look} pa-btn-sm`, said[act], () => {
        answered();
        for (const other of row.children) other.disabled = true;
        post("browser/do", { action, tab: prompt.id });
      });
      button.dataset.act = act;
      row.append(button);
    }
    strip.replaceChildren(words, row);
    strip.setAttribute("aria-label", title);
  }
  function show() {
    const key = prompt ? JSON.stringify([prompt, paI18n.lang]) : "";
    if (prompt && key !== drawn) draw();
    drawn = key;
    strip.hidden = !prompt;
  }

  return (state) => {
    if (state.open === false) prompt = null;
    if ("prompt" in state) prompt = state.prompt;
    show();
  };
};
