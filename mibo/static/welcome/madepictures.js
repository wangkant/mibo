"use strict";
// The pictures among the files a reply gives (madefiles.js), seen in the reply itself: one at a good size, several as a
// grid of even cells, each with its name and its presses under it and its room kept while it loads. A press opens it
// large in the panel, over the whole chat, and another there has it beside the conversation.
//
// A picture is drawn by an <img> and nothing else. An SVG, which may be a stranger's, comes to it as a data: address:
// there a browser runs no script of it, fetches nothing and follows no link, and the address is of no origin, so opened
// anywhere it is no page of the app's (shell/pictures.py refuses one that would hold up the page).
window.paMadePictures = (() => {
  const { el, button, file: fetched, files: { base64Of } } = window.paKit;
  // As many of a reply's pictures as are shown at first [own choice].
  const SHOWN = 6;
  // How far from its place on screen a picture is fetched: the long history above costs nothing until it is read.
  const AHEAD = "600px";
  // The shapes a picture's frame takes in the reply; a longer one shows its beginning, and all of itself when opened.
  const TALLEST = 0.45;
  const WIDEST = 6;
  // The side a small drawing's strokes are drawn up to, which an SVG takes without a blur [own choice].
  const DRAWN_UP = 240;
  const words = () => paI18n.words("pictures");
  const within = (value, least, most) => Math.min(Math.max(value, least), most);
  const altOf = (file) => (file.picture.title ? `${file.picture.title} (${file.name})` : file.name);

  // The address an <img> draws the picture at `path` from.
  async function address(path, picture, links) {
    if (!picture.svg) return links.picture(path);
    return `data:image/svg+xml;base64,${await base64Of(await fetched(path, "blob"))}`;
  }

  // What is clear in a picture stands on white, as on paper, and a light drawing on a dark ground: read in both themes.
  function ground(image, box) {
    const side = 32;
    const canvas = el("canvas");
    canvas.width = canvas.height = side;
    const pen = canvas.getContext("2d", { willReadFrequently: true });
    pen.drawImage(image, 0, 0, side, side);
    const { data } = pen.getImageData(0, 0, side, side);
    let solid = 0,
      light = 0;
    for (let n = 0; n < data.length; n += 4) {
      solid += data[n + 3];
      light += data[n + 3] * (0.2126 * data[n] + 0.7152 * data[n + 1] + 0.0722 * data[n + 2]);
    }
    if (solid > (data.length / 4) * 250) return;
    box.classList.add("clear");
    box.classList.toggle("light", solid > 0 && light / solid > 200);
  }

  // The picture at `path` in `box`, whose room is kept; `failed(error)` when it cannot be read.
  function load(box, path, file, links, failed) {
    const image = el("img");
    image.alt = altOf(file);
    image.addEventListener("error", () => failed(new Error("broken")));
    image.addEventListener("load", () => {
      box.classList.remove("pa-shimmer");
      box.append(image);
      ground(image, box);
    }, { once: true });
    address(path, file.picture, links).then((url) => {
      image.src = url;
    }, failed);
  }
  const near = new IntersectionObserver((seen) => {
    for (const { target, isIntersecting } of seen) {
      if (!isIntersecting) continue;
      near.unobserve(target);
      target.dispatchEvent(new Event("near"));
    }
  }, { rootMargin: AHEAD });

  // One picture: a press that opens it, and under it its name, what is said of it and its presses.
  function figure(file, { path, links, ratio, open, failed, foot }) {
    const { w, h, svg } = file.picture;
    const node = el("figure", "made-pic");
    const up = svg ? Math.max(1, DRAWN_UP / Math.max(w, h)) : 1;
    node.style.setProperty("--w", w * up);
    node.style.setProperty("--h", h * up);
    node.style.setProperty("--ratio", ratio);
    const box = button("made-see pa-shimmer", "", () => open(box));
    box.setAttribute("aria-expanded", "false");
    box.setAttribute("aria-label", altOf(file));
    box.title = file.path || file.name;
    box.classList.toggle("cut", within(w / h, TALLEST, WIDEST) !== w / h);
    box.addEventListener("near", () => load(box, path, file, links, (error) => node.isConnected && failed(error)), { once: true });
    near.observe(box);
    node.append(box, foot(node));
    return node;
  }

  // `files` as a grid; `one(file)` gives a figure's `path`, `open(press)`, `failed(error)` and `foot(node)`.
  function gallery(files, links, one) {
    const grid = el("div", "made-pics");
    const ratios = files.map(({ picture: { w, h } }) => within(w / h, TALLEST, WIDEST)).sort((a, b) => a - b);
    // Cells of one shape, the middle one of theirs: pictures made alike fill theirs whole.
    const even = within(ratios[ratios.length >> 1], 0.7, 1.8);
    const alone = files.length === 1;
    grid.classList.toggle("alone", alone);
    grid.style.setProperty("--columns", files.length === 2 || files.length === 4 ? 2 : 3);
    const nodes = files.map((file) => figure(file, { links, ratio: alone ? ratios[0] : even, ...one(file) }));
    grid.append(...nodes);
    const rest = nodes.slice(SHOWN);
    if (rest.length) {
      for (const node of rest) node.hidden = true;
      const all = button("pa-btn pa-btn-sm made-pics-all", paI18n.t("pictures.showAll", { count: nodes.length }), () => {
        for (const node of rest) node.hidden = false;
        all.remove();
        rest[0].querySelector("button").focus({ preventScroll: true });
        links.grew?.();
      });
      grid.append(all);
    }
    return grid;
  }

  // The picture large, for the panel, which takes the whole room of the chat (`root`) for it; a press on the picture has
  // it beside the conversation, and back.
  function large(file, path, links, root, failed) {
    const { w, h, svg } = file.picture;
    const box = button("made-large pa-shimmer", "", () => size(!root.classList.contains("panel-whole")));
    function size(whole) {
      root.classList.toggle("panel-whole", whole);
      box.title = whole ? words().shrink : words().enlarge;
    }
    box.style.setProperty("--w", svg ? Math.max(w, 4000) : w);
    box.style.setProperty("--ratio", w / h);
    box.classList.toggle("long", w / h < TALLEST);
    box.setAttribute("aria-label", altOf(file));
    size(true);
    load(box, path, file, links, failed);
    return box;
  }

  // On the row `card` of a deck or a document its first slide or page as it looks, in the place of its kind's sign, and to
  // `counted` how many it has, where all of a document has come (shell/made.py first); a deck is drawn from its own `bytes()`.
  function first(card, ask, counted, bytes) {
    card.addEventListener("near", async () => {
      const { shows, preview } = await ask().catch(() => ({}));
      const deck = shows === "deck" && (await bytes().catch(() => null));
      const tile = card.querySelector(".out-tile");
      if (!preview || !tile || (shows === "deck" && !deck)) return;
      const holder = el("span", "out-thumb");
      holder.setAttribute("aria-hidden", "true");
      tile.replaceWith(holder);
      if (deck) {
        const frame = window.paFileView.deck(deck, card.querySelector(".out-name").textContent, { only: [1], small: true, failed: () => holder.replaceWith(tile),
          counted: (count) => counted(paI18n.t("made.slides", { count })) });
        frame.tabIndex = -1;
        holder.append(frame);
      } else holder.replaceChildren(window.paFileView.pages(preview, holder,
        (count) => preview.cut || counted(paI18n.t("made.pages", { count }))).querySelector(".fv-page"));
    }, { once: true });
    near.observe(card);
  }

  return { gallery, large, first };
})();
