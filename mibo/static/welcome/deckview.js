"use strict";
// A PowerPoint deck drawn slide by slide by @aiden0z/pptx-renderer: in a sandboxed frame of the panel beside the chat
// (fileview.js), and in the headless browser that takes the pictures the model looks at and prints the PDF
// (shell/office/look.py). The frame has no origin of the app's, so whatever a file brings reaches nothing of it.
window.paDeck = (() => {
  // The most slides drawn at once [own choice: a long deck still opens].
  const MOST = 80;
  // How long the charts take to come to rest, which are drawn with their movement [own choice].
  const RESTS_MS = 400;

  // Each slide of the deck `data` (ArrayBuffer) in `into`, or those numbered in `only`: {count, width, height, failed},
  // `failed` the parts that could not be drawn, by slide.
  async function draw(data, into, { only, slide = "Slide {n}", hidden = "", counted } = {}) {
    const { parseZip, buildPresentation, PptxViewer, RECOMMENDED_ZIP_LIMITS } = window.pptxRenderer;
    const deck = buildPresentation(await parseZip(data, RECOMMENDED_ZIP_LIMITS));
    counted?.(deck.slides.length);
    const failed = [];
    let at = 0;
    const viewer = new PptxViewer(document.createElement("div"), { fitMode: "none", pdfjs: false,
      onNodeError: (id) => failed.push(at + 1) });
    viewer.load(deck);
    const fit = new ResizeObserver((all) => {
      for (const { target, contentRect } of all)
        if (target.firstElementChild) target.firstElementChild.style.transform = `scale(${contentRect.width / deck.width})`;
    });
    for (at = 0; at < deck.slides.length && into.childElementCount < MOST; at += 1) {
      if (only && !only.includes(at + 1)) continue;
      const wrap = document.createElement("figure");
      const label = document.createElement("figcaption");
      const face = document.createElement("div");
      wrap.className = "slide-wrap";
      label.className = "slide-no";
      label.textContent = String(at + 1);
      face.className = "slide";
      face.setAttribute("role", "group");
      face.setAttribute("aria-label", slide.replace("{n}", at + 1));
      face.style.aspectRatio = `${deck.width} / ${deck.height}`;
      if (deck.slides[at].hidden) {
        wrap.classList.add("hidden-slide");
        label.title = hidden;
      }
      wrap.append(label, face);
      into.append(wrap);
      const holder = document.createElement("div");
      holder.style.width = `${deck.width}px`;
      holder.style.height = `${deck.height}px`;
      face.append(holder);
      fit.observe(face);
      try {
        await viewer.renderSlideToContainer(at, holder, 1).ready;
      } catch {
        failed.push(at + 1);
      }
    }
    await document.fonts.ready;
    await new Promise((done) => setTimeout(done, RESTS_MS));
    return { count: deck.slides.length, width: deck.width, height: deck.height, failed };
  }

  if (window.parent !== window) {
    addEventListener("message", async ({ data, source }) => {
      if (source !== window.parent || !(data?.deck instanceof ArrayBuffer)) return;
      const tell = (more) => window.parent.postMessage({ deck: true, height: Math.ceil(document.body.getBoundingClientRect().height), ...more }, "*");
      document.body.classList.toggle("small", Boolean(data.small));
      for (const [name, color] of Object.entries(data.looks || {})) document.documentElement.style.setProperty(name, color);
      try {
        new ResizeObserver(() => tell({})).observe(document.body);
        await draw(data.deck, document.body, { ...data, counted: (count) => tell({ count, cut: count > MOST }) });
        tell({});
      } catch {
        tell({ failed: true });
      }
    });
    window.parent.postMessage({ deck: true, ready: true }, "*");
  }
  return { draw };
})();
