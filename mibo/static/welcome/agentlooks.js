"use strict";
// The avatars of the agents of theirs (engine/agentlooks.py chooses and keeps one for each): a thing of the work with
// Mibo's visor and eyes, in one of eight colours and three finishes. All that is drawn is here, so another set can take its
// place: `draw(look, run)` gives the picture as an SVG, `swatch(colour)` the fill that stands for one of `colours`. Drawn for Mibo, under the
// repository's licence.
window.paAgentLooks = (() => {
  const near = (value) => +value.toFixed(2);
  const box = (x, y, w, h, r) =>
    `M${near(x + r)} ${y}h${near(w - 2 * r)}a${r} ${r} 0 0 1 ${r} ${r}v${near(h - 2 * r)}a${r} ${r} 0 0 1-${r} ${r}h-${near(w - 2 * r)}a${r} ${r} 0 0 1-${r}-${r}v-${near(h - 2 * r)}a${r} ${r} 0 0 1 ${r}-${r}z`;
  const disc = (x, y, r) => `M${near(x - r)} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0-${2 * r} 0z`;

  // The parts of a thing, each naming its paint after a % (`paints`): its body and another part of it, both shaded; what
  // is light on it; what is dark; and a line.
  const body = (d) => `<path %b d="${d}"/><path %s d="${d}"/>`;
  const part = (d) => `<path %p d="${d}"/><path %q d="${d}"/>`;
  const light = (d) => `<path %h d="${d}"/>`;
  const dark = (d) => `<path %k d="${d}"/>`;
  const line = (d, width = 2, paint = "h") => `<path %l${paint} stroke-width="${width}" d="${d}"/>`;

  // Each on 64 by 64. `face`: the visor's middle, width and height; with no height it is a round lens.
  const THINGS = {
    travel: { face: [32, 34.5, 34, 21], art:
      line("M23.5 14V8.5a3.5 3.5 0 0 1 3.5-3.5h10a3.5 3.5 0 0 1 3.5 3.5V14", 4, "p") + dark(box(13, 53, 10, 8, 3.5) + box(41, 53, 10, 8, 3.5)) +
      body(box(5, 12, 54, 45, 11)) + part("M12.5 12h6v45h-6zM45.5 12h6v45h-6z") },
    papers: { face: [30, 33, 34, 21], art:
      part(box(17, 3, 41, 52, 6)) + body("M13 8h22.5l14.5 14.5V55a6 6 0 0 1-6 6H13a6 6 0 0 1-6-6V14a6 6 0 0 1 6-6z") +
      light("M35.5 8l14.5 14.5H39.5a4 4 0 0 1-4-4z") + line("M15 15.5h13M15 50h27", 3) },
    reports: { face: [32, 30, 34, 21], art:
      body(box(8, 7, 48, 54, 9)) + part(box(21, 2.5, 22, 11.5, 5)) + light(box(16, 50, 7, 6, 2) + box(28.5, 47, 7, 9, 2) + box(41, 44, 7, 12, 2)) },
    shopping: { face: [32, 38, 34, 21], art:
      line("M21 25v-9a11 11 0 0 1 22 0v9", 4, "p") + body("M15.5 19h33a5 5 0 0 1 5 4.4l3.5 31a6 6 0 0 1-6 6.6H13a6 6 0 0 1-6-6.6l3.5-31a5 5 0 0 1 5-4.4z") +
      light(disc(21, 25, 2) + disc(43, 25, 2)) },
    study: { face: [32, 41, 34, 21], art:
      body("M10 24h44v18a19 19 0 0 1-19 19h-6a19 19 0 0 1-19-19z") +
      part("M29.8 3.7a6 6 0 0 1 4.4 0L60 13.9a2.2 2.2 0 0 1 0 4.2L34.2 28.3a6 6 0 0 1-4.4 0L4 18.1a2.2 2.2 0 0 1 0-4.2z") +
      line("M32 16l24.5 4.5V32", 2.5, "t") + `<path %t d="${box(53.5, 31, 6, 9, 2.5)}"/>` },
    money: { face: [27, 41.5, 34, 21], art:
      part(disc(35, 16, 12.5)) + body(disc(20, 17, 13.5)) + `<circle %lh stroke-width="2.4" cx="20" cy="17" r="9"/>` + body(box(3, 21, 55, 40, 10)) +
      part(box(47, 34, 15.5, 15, 7)) + light(disc(54.5, 41.5, 2.8)) },
    health: { face: [32, 27, 34, 21], art:
      body("M32 60C28 60 3.5 43 3.5 23C3.5 12 11 5 19.5 5C25 5 29.5 7.8 32 12C34.5 7.8 39 5 44.5 5C53 5 60.5 12 60.5 23C60.5 43 36 60 32 60z") +
      light("M30 42h4v4h4v4h-4v4h-4v-4h-4v-4h4z") },
    news: { face: [28, 36, 34, 21], art:
      part("M44 17h11a6 6 0 0 1 6 6v29a7 7 0 0 1-7 7H44z") + body("M10 6h36a6 6 0 0 1 6 6v40a7 7 0 0 0 2.5 7H11a7 7 0 0 1-7-7V12a6 6 0 0 1 6-6z") +
      light(box(11, 13, 34, 7, 2)) + line("M12 53h20", 3) },
    code: { face: [32, 25, 36, 22], art:
      body(box(7, 5, 50, 41, 9)) + part("M4 47h56a2 2 0 0 1 2 2v1a8 8 0 0 1-8 8H10a8 8 0 0 1-8-8v-1a2 2 0 0 1 2-2z") +
      light("M25 47h14v1a3 3 0 0 1-3 3h-8a3 3 0 0 1-3-3z") },
    writing: { face: [32, 41, 31, 20], art:
      light("M13 27L28.5 6a4.4 4.4 0 0 1 7 0L51 27v4H13z") + dark("M24.8 11L28.5 6a4.4 4.4 0 0 1 7 0L39.2 11C35 13.5 29 13.5 24.8 11z") +
      body("M13 27c4.5-3.5 8.5-3.5 12.7 0c4.2-3.5 8.4-3.5 12.6 0c4.2-3.5 8.2-3.5 12.7 0v27a7 7 0 0 1-7 7H20a7 7 0 0 1-7-7z") + part("M13 53.5h38v.5a7 7 0 0 1-7 7H20a7 7 0 0 1-7-7z") },
    translation: { face: [27.5, 37, 34, 21], art:
      part("M30 3h22a9 9 0 0 1 9 9v17a9 9 0 0 1-4 7.5V43l-8-5H30a9 9 0 0 1-9-9V12a9 9 0 0 1 9-9z") +
      line("M34 9.5h19M43.5 6.5v3M37 18c6-2 10-5 11.5-8.5M50 18c-6-2-10-5-11.5-8.5", 2.4) +
      body("M14 20h27a11 11 0 0 1 11 11v12a11 11 0 0 1-11 11H25l-9.5 7v-7H14A11 11 0 0 1 3 43V31a11 11 0 0 1 11-11z") },
    files: { face: [32, 41, 34, 21], art:
      part("M10 7h13.5a6 6 0 0 1 4.5 2l3.5 4H54a6 6 0 0 1 6 6v20H4V13a6 6 0 0 1 6-6z") + light(box(9, 18, 46, 20, 4)) +
      body("M9 24h46a6 6 0 0 1 6 6.5l-1.5 22a7 7 0 0 1-7 6.5h-41a7 7 0 0 1-7-6.5L3 30.5A6 6 0 0 1 9 24z") },
    pictures: { face: [32, 36, 30], art:
      part("M22.5 6h19a4 4 0 0 1 3.5 2.2L49 16H15l4-7.8A4 4 0 0 1 22.5 6z") + body(box(3, 13, 58, 46, 12)) + light(disc(32, 36, 19) + disc(53, 21.5, 2.6)) },
    calendar: { face: [32, 36, 34, 21], art:
      body(box(6, 8, 52, 52, 10)) + part("M16 8h32a10 10 0 0 1 10 10v3H6v-3A10 10 0 0 1 16 8z") + dark(box(17, 3, 5.5, 12, 2.75) + box(41.5, 3, 5.5, 12, 2.75)) +
      light(box(15, 50.5, 6, 5, 1.6) + box(24.3, 50.5, 6, 5, 1.6) + box(33.7, 50.5, 6, 5, 1.6)) },
    mail: { face: [32, 41, 34, 21], art:
      part("M4.5 26L27.5 5.5a6.5 6.5 0 0 1 9 0L59.5 26z") + light(box(14, 13.5, 36, 30, 4)) + line("M21 20.5h22", 3, "p") +
      body("M9 24a3 3 0 0 1 2 .7L28.5 40a5.5 5.5 0 0 0 7 0L53 24.7a3 3 0 0 1 2-.7a6 6 0 0 1 6 6v23a7 7 0 0 1-7 7H10a7 7 0 0 1-7-7V30a6 6 0 0 1 6-6z") },
    home: { face: [32, 41, 34, 21], art:
      part(box(44, 6, 9, 18, 2.5)) + body("M10 28L32 10L54 28v26a7 7 0 0 1-7 7H17a7 7 0 0 1-7-7z") +
      `<path %lp stroke-width="7" d="M6.5 29.5L32 7.5L57.5 29.5"/>` },
    cooking: { face: [32, 41, 34, 21], art:
      part(box(.5, 31, 12, 10, 5) + box(51.5, 31, 12, 10, 5)) + dark(box(26.5, 4, 11, 9, 4.5)) + part("M7 24C7 15 17 10 32 10S57 15 57 24z") +
      body("M9 24h46a3 3 0 0 1 3 3v19a14 14 0 0 1-14 14H20A14 14 0 0 1 6 46V27a3 3 0 0 1 3-3z") },
    children: { face: [32, 35, 34, 21], art:
      part(disc(13.5, 14.5, 11) + disc(50.5, 14.5, 11)) + light(disc(13.5, 14.5, 5.5) + disc(50.5, 14.5, 5.5)) +
      body("M32 8C48 8 60 19 60 34.5S48 60 32 60S4 50 4 34.5S16 8 32 8z") + light(box(27.5, 49, 9, 6, 3)) },
    law: { face: [32, 47, 34, 20], art:
      line("M32 6v28", 4, "p") + line("M9 9.5h46", 4, "p") + line("M9 10.5L3.5 23M9 10.5L14.5 23M55 10.5L49.5 23M55 10.5L60.5 23", 1.6, "p") +
      dark(disc(32, 6, 4)) + body("M1.5 22.5h15a1 1 0 0 1 1 1a8.5 7.5 0 0 1-17 0a1 1 0 0 1 1-1zM47.5 22.5h15a1 1 0 0 1 1 1a8.5 7.5 0 0 1-17 0a1 1 0 0 1 1-1z") +
      body(box(9, 33, 46, 28, 11)) },
    languages: { face: [30, 28, 34, 21], art:
      dark(box(17, 56, 26, 5.5, 2.75)) + line("M44 4.5A27.5 27.5 0 1 1 9 49.5", 4, "p") + body(disc(30, 28, 22.5)) +
      `<path %lh stroke-width="2" d="M30 5.5c-15 10-15 35 0 45c15-10 15-35 0-45M11 16h38M11 40h38"/>` },
    price: { face: [32, 36, 34, 21], art:
      body("M25.5 3h13a7 7 0 0 1 5.2 2.3l9.5 10.5A7 7 0 0 1 55 20.5V54a7 7 0 0 1-7 7H16a7 7 0 0 1-7-7V20.5a7 7 0 0 1 1.8-4.7l9.5-10.5A7 7 0 0 1 25.5 3z") +
      dark(disc(32, 13.5, 4)) + `<circle %lh stroke-width="2.5" cx="32" cy="13.5" r="5.5"/>` + line("M32 49.5v7M28.3 53.3l3.7 3.7l3.7-3.7", 2.6) },
    data: { face: [32, 45, 34, 21], art:
      body("M7 31h13.5v30H9a6 6 0 0 1-6-6V35a4 4 0 0 1 4-4z") + part("M43.5 3H57a4 4 0 0 1 4 4v48a6 6 0 0 1-6 6H43.5z") + body("M24.5 17h15a4 4 0 0 1 4 4v40h-23V21a4 4 0 0 1 4-4z") },
    research: { face: [37, 26.5, 34], art:
      `<path %lp stroke-width="10" d="M18 45.5L8 55.5"/>` + body(disc(37, 26.5, 24)) + light(disc(37, 26.5, 19.5)) },
    film: { face: [32, 42, 34, 21], art:
      body(box(4, 24, 56, 37, 8)) + `<g transform="rotate(-9 6 23)">` + part(box(4, 11, 56, 12, 4)) + light("M14 11h8l-5 12H9zM30 11h8l-5 12h-8zM46 11h8l-5 12h-8z") + `</g>` },
    other: { face: [32, 31, 36, 23], art:
      part(box(1.5, 25, 9, 17, 4.5) + box(53.5, 25, 9, 17, 4.5)) + body(box(6.5, 4, 51, 57, 24)) + line("M12 48.5q20 5 40 0", 1.6, "p") },
  };

  const COLOURS = {
    coral: { body: "#e27e76", part: "#a54c48", light: "#ffeae8", deep: "#6d2f2c" },
    orange: { body: "#eaa266", part: "#af6f36", light: "#fdede0", deep: "#65390d" },
    gold: { body: "#eac66e", part: "#c08943", light: "#f7f0de", deep: "#574200" },
    green: { body: "#70b081", part: "#3f7b51", light: "#e4f5e8", deep: "#264f32" },
    teal: { body: "#7bc7c6", part: "#4a9190", light: "#def6f5", deep: "#1a4e4e" },
    blue: { body: "#649dd7", part: "#35699d", light: "#e4f2ff", deep: "#22476c" },
    purple: { body: "#917fc5", part: "#5f4e8c", light: "#f1edff", deep: "#483c69" },
    pink: { body: "#e5a4c2", part: "#ab728d", light: "#feeaf2", deep: "#5e374a" },
  };
  const FINISHES = {
    painted: (c) => ({ body: c.body, part: c.part, light: c.light, edge: c.part, ring: "none" }),
    // As Mibo's own shell.
    white: (c) => ({ body: "#eef1f5", part: c.body, light: c.body, edge: "#b9bec6", ring: "none" }),
    deep: (c) => ({ body: c.deep, part: c.body, light: c.body, edge: c.deep, ring: c.body }),
  };
  const GOLD = "#e9b949";
  const EYE = "#f3f7fb";
  const round = 'fill="none" stroke-linecap="round" stroke-linejoin="round"';
  const paints = (c) => ({
    b: `fill="${c.body}" stroke="${c.edge}" stroke-opacity=".55"`,
    s: 'fill="url(#agent-shade)"',
    p: `fill="${c.part}"`,
    q: 'fill="url(#agent-shade)" opacity=".4"',
    h: `fill="${c.light}"`,
    k: 'fill="#2c3038"',
    t: `fill="${GOLD}"`,
    lh: `${round} stroke="${c.light}"`,
    lp: `${round} stroke="${c.part}"`,
    lt: `${round} stroke="${GOLD}"`,
    g: `fill="url(#agent-glass)" stroke="${c.ring}" stroke-width="1.6"`,
    gl: 'fill="url(#agent-gloss)"',
    y: `class="agent-eye" fill="${EYE}"`,
    yl: `class="agent-eye" ${round} stroke="${EYE}" stroke-width="3"`,
  });

  // The eyes say what the agent is at beside its badge: to one side at work, round while it waits for the person, smiling
  // when it is done, shut when it was not completed; open for the rest.
  const EYES = {
    open: (x, y) => `<rect %y x="${near(x - 2.3)}" y="${near(y - 4.6)}" width="4.6" height="9.2" rx="2.3"/>`,
    asking: (x, y) => `<circle %y cx="${near(x)}" cy="${y}" r="4.4"/>`,
    finished: (x, y) => `<path %yl d="M${near(x - 4.2)} ${near(y + 2)}q4.2-6.4 8.4 0"/>`,
    failed: (x, y) => `<path %yl d="M${near(x - 3.8)} ${y}h7.6"/>`,
  };
  EYES.running = (x, y) => EYES.open(x + 2.6, y + 1.2);
  function face([x, y, w, h], run) {
    const glass = h ? box(near(x - w / 2), near(y - h / 2), w, h, near(h / 2)) : disc(x, y, w / 2);
    const gloss = h ? box(near(x - w / 2 + 2), near(y - h / 2 + 1.2), w - 4, near(h * 0.4), near(h * 0.2))
      : box(near(x - w * 0.3), near(y - w * 0.42), near(w * 0.6), near(w * 0.26), near(w * 0.13));
    const apart = h ? 7.7 : 5.8;
    const eye = EYES[run] || EYES.open;
    return `<path %g d="${glass}"/><path %gl d="${gloss}"/>${eye(x - apart, y)}${eye(x + apart, y)}`;
  }

  // The shades every picture takes its light from, once in the page.
  const fade = (id, ...stops) =>
    `<linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">${stops.map(([at, colour, seen]) => `<stop offset="${at}" stop-color="${colour}" stop-opacity="${seen}"/>`).join("")}</linearGradient>`;
  document.body.append(window.paKit.svg(fade("agent-shade", [0, "#fff", 0.3], [0.5, "#fff", 0], [1, "#101828", 0.16]) +
    fade("agent-glass", [0, "#30343c", 1], [1, "#0f1115", 1]) + fade("agent-gloss", [0, "#fff", 0.2], [1, "#fff", 0]), "agent-shades"));

  function draw({ kind, colour, finish }, run = "") {
    const paint = paints(FINISHES[finish](COLOURS[colour]));
    const thing = THINGS[kind];
    const node = window.paKit.svg((thing.art + face(thing.face, run)).replace(/%(\w+)/g, (_, name) => paint[name]), "agent-look");
    node.setAttribute("viewBox", "0 0 64 64");
    return node;
  }
  return { draw, colours: Object.keys(COLOURS), swatch: (colour) => COLOURS[colour].body };
})();
