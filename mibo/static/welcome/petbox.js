"use strict";
// Under the pet's feet besides its finds, on the card's surface (card.js panel): what to do with something dropped
// on it, and a line said for a moment. The compact chat beside it is a window of its own (window/petchat.py,
// petclick.js); what to do with a drop goes there, as a message with it attached.
//
// petUx is what pet.js and the other pieces ask of these: whether the pet is to rest (tucked, petedge.js;
// the chat out, petclick.js) and where its window takes the pointer besides the figure.
const UX_WORDS = paI18n.words("petbox");
// The room over the figure's head in its window (window/pet.py PET_SIZE), in which the dial shows.
const HEAD_ROOM = 112;
// How far a surface's shadow is seen round it, for the window to show it whole: as far as it goes without touching
// the window's side.
const SHADOW = 5;
const OFFER_MS = 20000;
const SAID_ONE_MS = 4000;
// What a message can carry, as the chat attaches it (kit.js files). Words this long or shorter go in the box as a
// quote, as the chat pastes them (plus.js QUOTE_MAX); longer, as a text file. A document past `document` bytes is
// taken in the chat itself: from here it goes by way of two windows, as text [own choice: 5 MB].
const DROP = { ...paKit.files.LIMITS, quote: 2000, document: 5 * 1024 * 1024 };

window.petUx = (() => {
  const spots = new Map();
  let bare = false;
  // Where the window takes the pointer besides the figure: each piece's boxes, CSS px of the pet's cell
  // (its 200 by 326, the room over its head included); `bare` while the figure itself takes none.
  function spot(key, boxes) {
    if (boxes?.length) spots.set(key, boxes);
    else spots.delete(key);
    window.pywebview.api.spots([...spots.values()].flat(), bare);
  }
  function setBare(on) {
    bare = on;
    spot("", null);
  }
  // A node's box in the pet's cell with its shadow round it, its corners as round as `corner`: where it comes to
  // rest, a lift under way (pet.js stepTo) taken as done.
  function boxOf(node, corner = 0) {
    const r = node.getBoundingClientRect();
    const top = r.top - innerHeight + PAD[1] + BOX[1] + HEAD_ROOM + (pet.contains(node) ? raised() - lift : 0);
    const left = r.left - pet.getBoundingClientRect().left;
    return [Math.floor(left) - SHADOW, Math.floor(top) - SHADOW, Math.ceil(r.width) + 2 * SHADOW, Math.ceil(r.height) + 2 * SHADOW, corner + SHADOW];
  }
  return { words: UX_WORDS, spot, setBare, boxOf, busy: () => "edge" in pet.dataset };
})();

// `icon`: a name in the kit's icons.
function uxButton(cls, label, icon, handler) {
  const node = paKit.el("button", cls, icon ? "" : label);
  node.type = "button";
  node.setAttribute("aria-label", label);
  if (icon) {
    node.title = label;
    node.append(paKit.svg(paKit.I[icon], ""));
  }
  node.addEventListener("click", (event) => {
    event.stopPropagation();
    handler();
  });
  return node;
}

// One line on the surface for a moment: what cannot be taken, a picture saved.
function sayOne(text) {
  return card.panel(paKit.el("p", "card-one", text), { ms: SAID_ONE_MS });
}

// ---- something dropped on it: one file or several, a link, or words selected somewhere. As it comes
// near with the button held (window/pet.py says so through petCursor), the whole of its window takes the
// drag, so it notices before the figure is reached; over it, it opens its arms. Let go, it offers what
// it can do with that kind of thing; the choice goes to the compact chat (window/petchat.py) as a message with
// it attached, as the chat's own drop attaches, sent at once or left for the person to write.
CLIPS.reach = async (c, until) => {
  c.face("round");
  c.wait(260).then(() => c.face("happy"));
  await Promise.all([
    arms(c, [R, [0, 0, 64]], [R, [0, 0, -64]], 320, { hold: true, ease: OUT }),
    c.go("body", [R, [0, -1.5, 0, 0.98, 1.03]], 320, { hold: true, ease: OUT }),
    c.go("antenna", [R, [0, 0, 8], [0, 0, -3], R], 600, { at: [0, 0.3, 0.7, 1], delay: 60 }),
  ]);
  await c.until(until);
};
PAINTED.reach = async (c, until) => {
  c.show(either("surprised"));
  await c.go("root", [R, [0, -4], R], 340, { at: [0, 0.45, 1], ease: [OUT, IN] });
  c.show(either("give", "wave1"));
  await c.until(until);
};
// Something was handed to it: its eyes round, down on what it stands on, its hands a little out.
CLIPS.curious = async (c) => {
  c.face("round");
  c.look(0, 4);
  await Promise.all([
    arms(c, [R, [0, 0, 22], [0, 0, 22], R], [R, [0, 0, -22], [0, 0, -22], R], 2200, { at: [0, 0.15, 0.85, 1], ease: [OUT, SOFT, SOFT] }),
    boing(c, 6, 120),
  ]);
};
PAINTED.curious = async (c) => {
  c.show(either("surprised"));
  await c.wait(900);
  c.show("rest", 160);
  c.face("think");
  await c.wait(1300);
  c.face("open");
};
let reaching = null;
function reach(on) {
  if (on === Boolean(reaching)) return;
  if (!on) {
    reaching.end();
    reaching = null;
    return;
  }
  if (pose !== "standing" || hushed || petUx.busy()) return;
  const own = {};
  own.done = new Promise((resolve) => (own.end = resolve));
  reaching = own;
  hideQuick();
  play("reach", own.done);
}
let nearHeld = false;
const cursorBefore = petCursor;
window.petCursor = (at) => {
  cursorBefore(at);
  const held = Boolean(at?.[2]) && pose === "standing" && !hushed && !dragging && !petUx.busy() && !("off" in pet.dataset);
  if (held === nearHeld) return;
  nearHeld = held;
  petUx.spot("drop", held ? [[0, 0, 200, 214 + HEAD_ROOM, 0]] : null);
  if (!held) setTimeout(() => !nearHeld && reach(false), 400);
};
let over = 0;
document.addEventListener("dragenter", (event) => {
  event.preventDefault();
  if (over++ === 0) reach(true);
});
document.addEventListener("dragover", (event) => {
  event.preventDefault();
  event.dataTransfer.dropEffect = "copy";
});
document.addEventListener("dragleave", () => {
  if (--over <= 0) {
    over = 0;
    reach(false);
  }
});
document.addEventListener("drop", (event) => {
  event.preventDefault();
  over = 0;
  reach(false);
  nearHeld = false;
  petUx.spot("drop", null);
  take(event.dataTransfer);
});

// The url itself where it is no address, unlike the kit's hostOf.
const hostOf = (url) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
};

async function take(data) {
  const { PICTURES, DOCUMENT_KINDS, TEXT_KINDS, extOf, sendable, base64Of } = paKit.files;
  if (pose !== "standing" || hushed) return;
  const files = [...data.files];
  if (files.length) {
    if (files.length > DROP.most) return sayOne(UX_WORDS.tooMany);
    const given = [];
    for (const file of files) {
      const paper = DOCUMENT_KINDS.has(extOf(file.name));
      const kind = PICTURES.has(file.type) ? "picture" : paper || TEXT_KINDS.has(extOf(file.name)) ? "file" : "";
      if (!kind) return sayOne(UX_WORDS.cannot);
      if (file.size > (kind === "picture" ? DROP.picked : paper ? DROP.document : DROP.file)) return sayOne(UX_WORDS.tooBig);
      try {
        const blob = kind === "picture" ? await sendable(file) : file;
        given.push({ kind, name: file.name || "image.png", type: blob.type || "text/plain", data: await base64Of(blob) });
      } catch {
        return sayOne(UX_WORDS.cannot);
      }
    }
    const pictures = given.every((item) => item.kind === "picture");
    const what = pictures ? paI18n.t("petbox.pictures", { count: given.length }) : paI18n.list(given.map((item) => item.name));
    return offer({ files: given }, what, pictures ? "image" : "file", pictures ? ["describe", "ask"] : ["summary", "ask"]);
  }
  const text = data.getData("text/plain").trim();
  const link = data.getData("text/uri-list").split(/\r?\n/).find((line) => line && !line.startsWith("#")) || (/^https?:\/\/\S+$/.test(text) ? text : "");
  if (/^https?:\/\//.test(link)) return offer({ text: link, link }, hostOf(link), "globe", ["summary", "ask", "open"]);
  if (text) {
    const blob = new Blob([text], { type: "text/plain" });
    if (blob.size > DROP.file) return sayOne(UX_WORDS.tooBig);
    const given =
      text.length <= DROP.quote
        ? { text: text.split(/\r?\n/).map((line) => `> ${line}`).join("\n") + "\n" }
        : { files: [{ kind: "file", name: "selection.txt", type: "text/plain", data: await base64Of(blob) }] };
    // Translate is always offered: a script says nothing of the language when two share one [own choice].
    return offer(given, UX_WORDS.selection, "text", ["summary", "translate", "ask"]);
  }
  sayOne(UX_WORDS.cannot);
}
// `kind`: a name in KINDS or the kit's icons, what it is as an icon beside its name.
const KINDS = {
  image: '<rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.6"/><path d="m4 18 5-5 3.5 3.5L16 13l4.5 4.5"/>',
  text: '<path d="M4 6h16M4 12h16M4 18h10"/>',
};
async function offer(given, what, kind, actions) {
  const node = paKit.el("div", "box");
  node.setAttribute("role", "group");
  node.setAttribute("aria-label", UX_WORDS.choose);
  const head = paKit.el("div", "box-head");
  head.append(paKit.svg(KINDS[kind] || paKit.I[kind], ""), paKit.el("p", "box-what", what), uxButton("card-close", UX_WORDS.shut, "x", () => card.close("seen")));
  node.append(head);
  const row = paKit.el("div", "box-actions");
  for (const action of actions)
    row.append(
      uxButton("box-act", UX_WORDS.actions[action], "", () => {
        card.close("seen");
        if (action === "open") return window.pywebview.api.browse(given.link);
        // A quote or a link goes before the question the person writes; with an action, after its words.
        const send = action === "ask" ? "" : UX_WORDS.asks[given.link && action === "summary" ? "page" : action];
        window.pywebview.api.chat("take", { ...given, send });
      }),
    );
  node.append(row);
  if (await card.panel(node, { ms: OFFER_MS })) {
    play("curious");
    row.querySelector(".box-act").focus({ preventScroll: true });
  }
}
