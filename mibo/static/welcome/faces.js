"use strict";
// The character's figure on the app page: its face in a circle or its whole figure, as Mibo's drawing, a pack's pictures
// (skills/characters.py) or the picture of its own a character may have. app.js mounts it with what it reads the figure
// from: the character's state and what the window shows, {figure, color}.
window.paFaces = ({ picture, state, shown }) => {
  const MIBO = "mibo";
  // The 3D model one's own character was given (panels/vrm.py); without one, one's own is Mibo.
  const OWN = "custom";
  // A figure's frame is 320 by 380; its head sits in this square, as parts of the frame's width: lower on Mibo's drawing,
  // which carries an antenna above its shell, as far as the antenna's tip allows.
  const FRAME_TALL = 380 / 320;
  const HEAD_OF = { [OWN]: { size: 0.62, left: 0.19, top: 0.12 }, [MIBO]: { size: 0.62, left: 0.19, top: 0.145 } };

  // The figure: as just picked on this page, else as the window says, else the character's own, else Mibo's.
  let picked = null;
  const figure = () => picked?.key || shown().figure || (state()?.avatar !== "own" && state()?.avatar) || MIBO;
  const tint = () => (picked || shown()).color || "";

  // A figure's picture, whole or, of a pack, its face: {src, face: whether it is a face already}. One that cannot be read
  // is Mibo.
  const drawn = new Map();
  const drawing = { src: "/assets/figures/mibo.svg" };
  function sheet(key, kind) {
    if (key === MIBO) return drawing;
    const id = `${key}/${kind}`;
    if (!drawn.has(id)) {
      const face = key !== OWN && kind === "face";
      // The still of one's own model's head is a whole frame of its own.
      const path = key === OWN ? "/api/vrm/face.webp" : `/api/characters/${encodeURIComponent(key)}/${kind}.webp`;
      drawn.set(id, picture(path).then((src) => ({ src, face }), () => ({ ...drawing, mibo: true })));
    }
    return drawn.get(id);
  }
  // A character with a picture of its own (PERSONA_AVATAR "own") has it for a face; the whole figure stays.
  const owned = new Map();
  function wanted(box) {
    // A box drawn for one named figure (a choice among the characters) keeps it.
    if (box.dataset.fixed) return box.dataset.fixed;
    const own = state()?.avatar === "own" && state().ownAvatar;
    return own && !box.classList.contains("pa-figure") ? `own:${state().ownAvatar}` : figure();
  }
  function ownSheet(key) {
    if (!owned.has(key)) owned.set(key, picture("/api/avatar").then((src) => ({ src, face: true, own: true }), () => sheet(figure(), "face")));
    return owned.get(key);
  }
  // The figure in `box`: whole, or its head in a square.
  async function draw(box) {
    const key = wanted(box);
    box.dataset.figure = key;
    const small = box.classList.contains("pa-face");
    const { src, face, own, mibo } = await (key.startsWith("own:") ? ownSheet(key) : sheet(key, small ? "face" : "figure"));
    if (box.dataset.figure !== key) return;
    const crop = small && !face ? HEAD_OF[mibo ? MIBO : key] : null;
    const width = crop ? 100 / crop.size : 100;
    let img = box.querySelector("img");
    if (!img) {
      img = document.createElement("img");
      img.alt = "";
      img.decoding = "async";
      img.addEventListener("load", () => img.classList.add("ready"));
      box.append(img);
    }
    img.style.width = `${width}%`;
    img.style.height = own ? "100%" : "";
    img.style.objectFit = own ? "cover" : "";
    img.style.left = crop ? `${-crop.left * width}%` : "0";
    img.style.top = crop ? `${-crop.top * width * FRAME_TALL}%` : "0";
    if (img.getAttribute("src") !== src) {
      img.classList.remove("ready");
      img.src = src;
    }
  }
  // A box of `kind` (pa-face, pa-figure), sized by the caller's class; with `fixed`, one named figure.
  function node(kind, className = "", fixed = "") {
    const box = document.createElement("span");
    box.className = `${kind} ${className}`.trim();
    if (fixed) box.dataset.fixed = fixed;
    box.setAttribute("aria-hidden", "true");
    draw(box);
    return box;
  }
  // The figure changed: every face on the page follows, and the ground behind it takes the character's tint.
  function redraw() {
    const { style, dataset } = document.documentElement;
    dataset.figure = figure();
    if (tint()) style.setProperty("--char", tint());
    else style.removeProperty("--char");
    for (const box of document.querySelectorAll(".pa-face, .pa-figure"))
      if (box.dataset.figure !== wanted(box)) draw(box);
  }
  // One picked on this page, {key, color}; null gives the window's back.
  function pick(one) {
    picked = one;
    redraw();
  }
  // The files of a pack that was taken away or added anew are read afresh.
  function refresh() {
    drawn.clear();
  }

  return { figure, node, redraw, refresh, pick };
};
