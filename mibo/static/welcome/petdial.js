"use strict";
// ---- its dial: while the pointer stays on it (petpointer.js showQuick), six buttons in one bar over its head,
// always in the same places, the name of the one pointed at or focused above them: Chat, Recommend one, Do not
// disturb, Ask about a screenshot, Open the browser, Settings.
// Recommend one and Do not disturb are petpointer.js's; the rest are handled here, Chat and Ask about a
// screenshot in the compact chat (window/petchat.py). The window takes the pointer over the buttons while the
// dial is out.
(() => {
  const W = paI18n.words("petdial");
  // Lucide-style strokes.
  const ICONS = {
    chat: paKit.I.post,
    find: '<path d="M12 3.5l2 5.6 5.9.3-4.6 3.7 1.6 5.7L12 15.5l-4.9 3.3 1.6-5.7-4.6-3.7 5.9-.3z"/>',
    quiet: '<path d="M4 14.5V12a8 8 0 0 1 16 0v2.5"/><rect x="2.8" y="13" width="4.4" height="7.4" rx="1.8"/><rect x="16.8" y="13" width="4.4" height="7.4" rx="1.8"/>',
    shot: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><circle cx="12" cy="12" r="3.5"/>',
    browser: paKit.I.desk,
    settings: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  };
  // The width the figure's window has at rest, and the least left free at its sides for a name's edge.
  const CELL = 200;
  const EDGE = 2;
  const ORDER = ["chat", "find", "quiet", "shot", "browser", "settings"];
  const buttons = ORDER.map((name) => {
    const node = paKit.el("button", `quick-${name}`);
    node.type = "button";
    node.append(paKit.svg(ICONS[name], ""));
    return node;
  });
  quick.append(...buttons);
  const pill = paKit.el("div", "dial-name");
  pill.setAttribute("aria-hidden", "true");
  quick.append(pill);
  const nameOf = (button) => button.getAttribute("aria-label") || "";
  for (const [i, button] of buttons.entries()) {
    const name = ORDER[i];
    button.setAttribute("aria-label", W[name]);
    button.addEventListener("pointerenter", () => named(button));
    button.addEventListener("focus", () => named(button));
    button.addEventListener("pointerleave", () => named(null));
    button.addEventListener("blur", () => named(null));
  }
  // Centred over its button, but within the window.
  function named(button) {
    pill.textContent = button ? nameOf(button) : "";
    pill.classList.toggle("on", Boolean(button));
    if (!button) return;
    // As wide as its longer line: two balanced lines would leave the box half empty.
    pill.style.width = "";
    const words = document.createRange();
    words.selectNodeContents(pill);
    pill.style.width = `${Math.ceil(words.getBoundingClientRect().width)}px`;
    const half = pill.offsetWidth / 2;
    const middle = quick.offsetLeft + button.offsetLeft + button.offsetWidth / 2;
    pill.style.left = `${clamp(middle, half + EDGE, CELL - half - EDGE) - quick.offsetLeft - half}px`;
  }

  // The bar over its head, and how much of the window over the bar the names may take: two lines of one.
  const GAP = 6;
  const NAMES = 46;
  function place() {
    if (!quick.classList.contains("on")) return petUx.spot("dial", null);
    quick.style.bottom = `${PAD[1] + BOX[1] - (rig?.head ?? PAD[1]) + GAP}px`;
    // From the names down to the head, so the pointer going from the figure to a button never leaves the window.
    const [x, y, wide, high] = petUx.boxOf(quick);
    petUx.spot("dial", [[x, y - NAMES, wide, high + NAMES + GAP, 0]]);
  }
  // Out and in with petpointer.js's own: placed as it comes out, and where the window takes the pointer.
  new MutationObserver(() => {
    if (quick.classList.contains("on")) buttons[2].setAttribute("aria-label", petSnoozed() ? W.unquiet : W.quiet);
    else named(null);
    place();
  }).observe(quick, { attributes: true, attributeFilter: ["class"] });
  // The figure stepped onto something, or down: the bar goes with it.
  pet.addEventListener("lift", place);

  // The four handled here; petpointer.js's listener on the dial sees none of them.
  quick.addEventListener(
    "click",
    (event) => {
      const button = event.target.closest("button");
      const name = button && Object.keys(ACTIONS).find((key) => button.classList.contains(`quick-${key}`));
      if (!name) return;
      event.stopImmediatePropagation();
      hideQuick();
      ACTIONS[name]();
    },
    true,
  );
  const ACTIONS = {
    chat: () => window.pywebview.api.chat("show"),
    // The person picks a part of the screen (compose.py snip); it goes into the compact chat's box as a
    // picture, for the person to ask about.
    async shot() {
      try {
        const response = await api("/api/compose/capture", { lang: paI18n.lang });
        const picture = response.ok ? (await response.json()).picture : "";
        const name = W.shotName;
        if (picture) window.pywebview.api.chat("take", { files: [{ name, type: "image/png", data: picture }] });
      } catch {
        // Nothing taken.
      }
    },
    // The app window, its browser on the last page read there, else on Bing, which picks its market from the
    // visitor's region and language [own choice until a start-page setting exists].
    async browser() {
      let address = "";
      try {
        const response = await api("/api/compose/recent");
        if (response.ok) address = (await response.json()).pages?.[0]?.url || "";
      } catch {
        // None known: the search page.
      }
      window.pywebview.api.browse(address || "https://www.bing.com/");
    },
    settings: () => window.pywebview.api.open_at("settings"),
  };
})();
