// The card the pet brings when asked for a find: one thing the character found, on the surface the figure
// stands on, in the pet's own window. The whole card opens the thing in the app. Beside its site is why
// it is here, and a press on that asks for more or less of
// it. At its foot: like, not interested (which asks what about it was not
// wanted, and can be taken back for a few seconds), and another one at once.
// Left alone it goes by itself, but not while the pointer is on it; its cross or a click on the pet puts it away.
// However it goes, the feed is told how and after how long ("end"). The same surface,
// with only words on it, is a line the character says of its own or a reminder: a click on
// it opens the main chat, where the line is too.
const CARD_MS = 45000;
const SAID_MS = 15000;
// "Not interested": how long the reasons wait for a choice (then it is this one alone), and how long
// the no can be taken back (ms).
const ASK_MS = 8000;
const UNDO_MS = 5000;
// A find that came before its sentence: the sentence is asked for this often, this many times (ms).
const LINE_EVERY = 1000;
const LINE_TRIES = 15;
// How long the chip says what a press on it did (ms).
const LEANED_MS = 1800;
const YOUTUBE = ["www.youtube-nocookie.com", "www.youtube.com", "youtube.com", "youtube-nocookie.com"];
// A player its site draws as a phone page in a narrow frame (findcard.js LAID): the width it is laid out at.
const LAID = { "open.douyin.com": 768 };
// Lucide-style strokes.
const CARD_ICONS = {
  heart: paKit.I.heart,
  x: paKit.I.x,
  next: '<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 16h5v5"/>',
  nope: '<circle cx="12" cy="12" r="9"/><path d="m5.6 5.6 12.8 12.8"/>',
  down: paKit.I.down,
};

// `api(path, body)` fetches from the page with its token: GET without a body.
function makeCard(api) {
  const box = document.getElementById("card");
  const lang = paI18n.lang;
  const words = paI18n.words("card");
  // What a scheduled task is, by its kind (panels/schedule.py).
  const KINDS_OF = paI18n.words("schedulechat").kinds;
  // The thing on the card, or the line said ({ said: remark }); `asking` while
  // the window is still making room for it.
  let item = null;
  let asking = false;
  let timer = 0;
  let picture = "";
  // The player playing on the card, or null; and how long it has run: from
  // YouTube's own state changes once it sends them, else the time it is shown.
  let playing = null;
  let ran = 0;
  let since = null;
  let heard = false;
  let told = 0;
  // When the card came out, and whether it was opened (played) or liked while out.
  let shownAt = 0;
  let opened = false;
  let likedHere = false;
  // "Not interested" was pressed and its reasons are out: put away now, it is a no to this one.
  let asked = false;

  // How long what is out stays when left alone (ms; 0: not by itself), stopped while the pointer is on it.
  let stays = 0;
  // Going: the figure is stepping down from it.
  let leaving = null;

  const el = paKit.el;
  const icon = (name) => paKit.svg(CARD_ICONS[name], "");
  const button = (cls, text, label, handler) => {
    const node = el("button", cls, text);
    node.type = "button";
    node.title = label;
    node.setAttribute("aria-label", label);
    node.addEventListener("click", (event) => {
      event.stopPropagation();
      handler(node);
    });
    return node;
  };
  // The cross at the top right of whatever is out.
  const cross = (action) => {
    const node = button("card-close", "", words.close, () => close(action));
    node.append(icon("x"));
    return node;
  };
  function arm() {
    clearTimeout(timer);
    timer = stays && !box.matches(":hover") ? setTimeout(() => close("timeout"), stays) : 0;
  }
  // From here on it stays until something puts it away, or `then` comes `ms` later.
  function disarm(ms = 0, then = null) {
    stays = 0;
    clearTimeout(timer);
    timer = then ? setTimeout(then, ms) : 0;
  }
  box.addEventListener("pointerenter", () => stays && clearTimeout(timer));
  box.addEventListener("pointerleave", () => stays && arm());
  // The card is always the first and only thing shown; the ranking's slot goes back with it, and a find kept
  // for the person says so (its showing takes it off the list of what waits).
  const react = (found, action, more = {}) =>
    api("/api/feed/react", { id: found.id, action, surface: found.surface || "card", rank: 0, slot: found.slot || "", ...more }).catch(() => {
      // The service is not answering: the reaction is lost, the card still goes.
    });
  // Seconds the card has been out, to a tenth, as the feed takes them.
  const shownFor = () => Math.min(86400, Math.round((performance.now() - shownAt) / 100) / 10);
  const seconds = () => Math.min(86400, (ran + (since === null ? 0 : performance.now() - since)) / 1000);
  // Each telling carries the whole time so far; the feed keeps the longest.
  function tellPlay(found) {
    const now = seconds();
    if (!playing || now - told < 1) return null;
    told = now;
    return react(found, "play", { play_s: Math.round(now * 10) / 10 });
  }

  // A picture is behind the page's token, so it comes as a blob; a first miss is tried once more.
  async function fetchPicture(path, again = true) {
    if (!path) return "";
    try {
      const response = await api(path);
      if (response.ok) return URL.createObjectURL(await response.blob());
    } catch {
      // Tried again below.
    }
    if (!again) return "";
    await new Promise((done) => setTimeout(done, 2500));
    return fetchPicture(path, false);
  }

  // Beside the site: why this one. A press swaps the row for "more" and "less" of what it names;
  // a press on either sets the lean (again: back to neither), says so for a moment, and the row is back.
  function whyChip(found, head) {
    const why = found.why;
    const chip = button("card-why card-still", why.text, why.text, () => {
      const row = el("div", "card-lean");
      const choice = (to, text) => {
        const node = button("card-chip card-still", text, text, async () => {
          const now = why.lean === to ? null : to;
          why.lean = now;
          api("/api/feed/lean", { key: why.key, to: now }).catch(() => {});
          row.replaceWith(head);
          chip.firstChild.textContent = words.leaned[now ?? 0];
          size();
          await new Promise((resolve) => setTimeout(resolve, LEANED_MS));
          chip.firstChild.textContent = why.text;
          if (item === found && !asked) size();
        });
        node.setAttribute("aria-pressed", String(why.lean === to));
        return node;
      };
      row.append(choice(1, words.more), choice(-1, words.less));
      head.replaceWith(row);
      size();
    });
    // "New find" names nothing to have more or less of.
    if (why.key) chip.append(icon("down"));
    else chip.disabled = true;
    return chip;
  }

  function draw(found) {
    const body = el("div", "card-body");
    const column = el("div", "card-column");
    const about = el("div", "card-about");
    about.append(cross("seen"));
    // The character's own sentence on why this one is for its person leads the card; while it is still
    // being written its room is kept, so the window is sized once.
    if (found.line || found.more) about.append(el("p", `card-line${found.more ? " card-wait" : ""}`, found.line));

    // A find with no picture is the text card (findform.js): its title and summary take the room the picture would.
    const plain = window.paFindForm.of(found) === "text";
    const video = found.kind === "video" && found.player;
    // The player in `media`, the card as wide as it plays first; the picture, if there is one, stays under the
    // play button until it does.
    const start = async (media) => {
      // It stays while it plays; watching it is opening it.
      disarm();
      opened = true;
      react(found, "open");
      box.classList.add("playing");
      fitFoot();
      await size();
      if (item !== found) return;
      const frame = el("iframe");
      const src = new URL(found.player);
      src.searchParams.set("autoplay", "1");
      if (YOUTUBE.includes(src.hostname)) {
        // YouTube's player says, once asked to, when it cannot play here:
        // the video's owner keeps it off other sites.
        src.searchParams.set("enablejsapi", "1");
        // Where its replies go, as YouTube's own API says.
        src.searchParams.set("origin", location.origin);
        // Asked until it answers, as YouTube's own API does: its player is ready a little after its page.
        frame.addEventListener("load", () => {
          let tries = 0;
          const ask = setInterval(() => {
            if (heard || playing !== frame || ++tries > 40) return clearInterval(ask);
            frame.contentWindow.postMessage(JSON.stringify({ event: "listening", id: found.id, channel: "widget" }), src.origin);
          }, 250);
        });
      }
      playing = frame;
      ran = told = 0;
      since = performance.now();
      heard = false;
      frame.src = src.href;
      frame.title = found.title;
      frame.allow = "autoplay; encrypted-media; picture-in-picture";
      frame.referrerPolicy = "strict-origin-when-cross-origin";
      // The player's own clicks open the site in the browser; on the card only the
      // play button plays, a click anywhere else opens the thing in the app.
      media.replaceChildren(frame, el("div", "card-shield"));
      const laid = LAID[src.hostname];
      if (laid) {
        // Drawn at the card's width: its video fills the box and its own bar falls under it.
        const scale = media.clientWidth / laid;
        Object.assign(frame.style, { width: `${laid}px`, height: `${media.clientHeight / scale}px`,
          transformOrigin: "0 0", transform: `scale(${scale})` });
      }
    };
    if (!plain) {
      const media = el("div", "card-media");
      const img = Object.assign(el("img"), { src: picture, alt: "" });
      // A picture that will not decode is no picture: the card is drawn again as the text card.
      img.addEventListener("error", () => {
        if (item !== found) return;
        found.bare = true;
        draw(found);
        size();
      });
      media.append(img);
      if (video) media.append(button("card-play", "", words.play, () => start(media)));
      body.append(media);
    }
    body.append(column);
    // Without a sentence of the character's the title stands alone: the page's own words may be in a
    // language the person does not read.
    about.append(el("div", "card-title", found.title));
    if (plain) {
      if (found.text) about.append(el("p", "card-gist", found.text));
      body.classList.add("card-plain");
    }
    const head = el("div", "card-head");
    head.append(el("span", "card-site", found.site.replace(/^www\./, "")));
    if (found.why) head.append(whyChip(found, head));
    about.append(head);
    // A video with no cover still reads as playable.
    if (plain && video) {
      const pill = button("card-chip card-playpill", "", words.play, () => {
        const media = el("div", "card-media");
        pill.remove();
        body.prepend(media);
        start(media);
      });
      pill.append(el("span", "card-playmark"), el("span", "", words.play));
      about.append(pill);
    }
    column.append(about);

    const foot = el("div", "card-foot");
    const labelled = (cls, name, text, handler) => {
      const node = button(cls, "", text, handler);
      node.append(icon(name), el("span", "", text));
      return node;
    };
    let liked = found.liked;
    const heart = labelled("card-like", "heart", words.like, (node) => {
      liked = likedHere = !liked;
      node.classList.toggle("on", liked);
      node.setAttribute("aria-pressed", String(liked));
      react(found, liked ? "like" : "unlike");
    });
    heart.classList.toggle("on", liked);
    heart.setAttribute("aria-pressed", String(liked));
    foot.append(
      heart,
      labelled("card-nope", "nope", words.nope, () => ask(found)),
      labelled("card-next", "next", words.next, () => another()),
    );
    column.append(foot);
    lay("", words.open, body);
  }

  // `nodes` on the surface, as wide as `kind` is (card.css): a find when "", else "note", "bubble" or "panel".
  // `label`: what a press anywhere on it does, if anything.
  function lay(kind, label, ...nodes) {
    box.replaceChildren(...nodes);
    box.className = `card stand ${kind}`.trim();
    if (label) box.setAttribute("role", "button");
    else box.removeAttribute("role");
    box.title = label;
  }

  // "Not interested": what about it, each a different no. Left unanswered it is a no to this one alone.
  function ask(found) {
    // A video playing on it stops here, and how long it ran is told.
    tellPlay(found);
    playing = null;
    asked = true;
    const reasons = el("div", "card-reasons");
    const reason = (about, text) => reasons.append(button("card-chip card-nope", text, text, () => no(found, about)));
    reason("thing", words.thing);
    if (found.topic) reason("topic", words.topic.replace("{name}", found.topic.name));
    if (found.source) reason("source", words.source);
    reason("seen", words.seen);
    const top = el("div", "card-top");
    top.append(el("p", "card-words", words.ask), cross("seen"));
    lay("note card-asks", "", top, reasons);
    disarm(ASK_MS, () => no(found, "thing"));
    size();
  }

  // The no is told at once, and the frame offers to take it back for UNDO_MS before it goes.
  function no(found, about) {
    asked = false;
    // Seen already says nothing of their taste; any other is the card closed, with what the no was about.
    const sent = Promise.all([
      react(found, "end", { end: opened ? "open" : about === "seen" ? "known" : "close", shown_s: shownFor() }),
      about === "source"
        ? react(found, "hide_source")
        : about !== "seen" && react(found, "skip", { said: about === "topic" ? { about, key: found.topic.key } : { about } }),
    ]);
    item = { panel: true, no: true };
    const undo = button("card-undo card-still", words.undo, words.undo, async () => {
      disarm();
      // The no has reached the feed before it is taken back.
      await sent;
      await api("/api/feed/undo", { id: found.id }).catch(() => {});
      item = null;
      asking = true;
      draw(found);
      if ((await put(found, CARD_MS)) && found.more) sentence(found);
    });
    lay("note card-undone", "", el("p", "card-words", words.said[about].replace("{name}", found.topic?.name)), undo);
    disarm(UNDO_MS, () => close("seen"));
    size();
  }

  // A line said: the words and the cross; one a scheduled task says is told as what it is first.
  function drawSaid(remark) {
    const said = el("p", "card-words", remark.text);
    const top = el("div", "card-top");
    if (!remark.kind) {
      top.append(said, cross("skip"));
      return lay("bubble", words.chat, top);
    }
    top.append(paKit.svg(paKit.I.alarm, "card-alarm"), el("span", "card-kind", KINDS_OF[remark.kind]), cross("skip"));
    lay("bubble card-told", words.chat, top, said);
  }

  // The window makes room for what is on the surface, and the figure steps to its height; the side the surface
  // opens to, "" when the pet is off the ground. With no figure to stand on it (petoff.js) it only appears.
  async function size() {
    const still = "off" in pet.dataset;
    const need = still ? 0 : needOf(box);
    const fresh = box.classList.contains("measure");
    // Its top edge stays at the soles until the window has the room.
    hold(box, need, still ? 0 : raised());
    const [side, ground] = await window.pywebview.api.card(box.offsetWidth, box.offsetHeight, need);
    if (!side || box.hidden) return "";
    document.body.classList.toggle("card-right", side === "right");
    const from = still ? 0 : raised() - fall + ground;
    fall = ground;
    hold(box, need, plain.matches ? need : from);
    box.classList.remove("measure");
    // Out of sight while it changed size, the window shows once the page is drawn for it (window/petmoves.py).
    await window.pywebview.api.drawn();
    if (box.hidden || pose !== "standing" || hushed) return "";
    if (fresh && from === need) appear(box);
    if (!still) stepTo(box, need, need, STEP_UP_MS);
    return side;
  }

  // Where the three names do not fit in a row, the heart goes without its name, then the next one's arrow too.
  function fitFoot() {
    const foot = box.querySelector(".card-foot");
    foot?.classList.remove("tight", "tighter");
    for (const less of ["tight", "tighter"]) if (foot && foot.scrollWidth > foot.clientWidth) foot.classList.add(less);
  }

  // What is drawn in the box comes out, `ms` before it goes by itself (0: not by itself); true when it is out.
  async function put(what, ms) {
    // Measured unseen, so the window grows once to the size it needs.
    box.classList.add("measure");
    box.hidden = false;
    fitFoot();
    const side = await size();
    asking = false;
    if (!side) {
      // The pet left the ground meanwhile.
      clear();
      return false;
    }
    item = what;
    shownAt = performance.now();
    opened = likedHere = false;
    stays = ms;
    arm();
    return true;
  }

  // "Another": this one passed over (a mild no) and the next put in its frame at once: the choice that
  // waits, or the ranking's next with its sentence following; a word that there is none when nothing is left.
  async function another() {
    if (!item || item.said || item.panel) return;
    const done = item;
    disarm();
    const played = tellPlay(done);
    playing = null;
    react(done, "end", { end: "next", shown_s: shownFor() });
    const mine = (item = { panel: true });
    // The card passed over fades until the next is in.
    box.classList.add("picking");
    box.title = "";
    await played;
    let found = null;
    try {
      // After a find kept for them, the next of those that wait and nothing else.
      const response = await api(done.surface === "kept" ? "/api/foryou/next" : `/api/feed/next?now=true&lang=${encodeURIComponent(lang)}`);
      if (response.ok) found = (await response.json()).item;
    } catch {
      // The service is not answering: as if nothing were left.
    }
    if (item !== mine) return;
    box.classList.remove("picking");
    if (!found) {
      lay("panel", "", el("p", "card-one", words.none));
      return put(mine, 4000);
    }
    if (picture) URL.revokeObjectURL(picture);
    picture = await fetchPicture(found.picture);
    found.bare = !picture;
    if (item !== mine) return;
    item = null;
    asking = true;
    await bring(found);
  }

  // A find put in the frame and told as seen; true when it is out. One that came before its sentence
  // ("more") gets it in the room kept for it when it is written; the frame is fitted again only for a
  // sentence longer than that room, or when none comes.
  async function bring(found) {
    draw(found);
    if (!(await put(found, CARD_MS))) return false;
    react(found, "seen");
    if (found.more) sentence(found);
    return true;
  }
  async function sentence(found) {
    for (let tries = 0; tries < LINE_TRIES; tries += 1) {
      await new Promise((resolve) => setTimeout(resolve, LINE_EVERY));
      if (item !== found || asked) return;
      let late = null;
      try {
        const response = await api(`/api/feed/line?id=${encodeURIComponent(found.id)}`);
        if (response.ok) late = await response.json();
      } catch {
        // The service is not answering: asked again.
      }
      if (item !== found || asked) return;
      if (late && !late.wait) {
        found.line = late.line;
        break;
      }
    }
    found.more = false;
    const room = box.querySelector(".card-wait");
    if (found.line) room.textContent = found.line;
    else room.remove();
    if (!box.classList.contains("playing")) await size();
  }

  // Something else on the surface (petbox.js: what to do with something dropped, a line for a moment): `node`,
  // out for `ms`. A find or a line out is put away for it. True when it is out.
  async function panel(node, { ms }) {
    if (asking) return false;
    if (item && !item.panel) await close("seen");
    await leaving;
    disarm();
    asking = true;
    lay("panel", "", node);
    return put({ panel: true }, ms);
  }

  // True when the card is out.
  async function show(found) {
    if (item || asking) return false;
    asking = true;
    await leaving;
    picture = await fetchPicture(found.picture);
    found.bare = !picture;
    return bring(found);
  }

  // The line said on the surface; true when it is out.
  async function say(remark) {
    if (item || asking) return false;
    asking = true;
    await leaving;
    drawSaid(remark);
    return put({ said: remark }, SAID_MS);
  }

  function clear() {
    playing = null;
    asked = false;
    box.hidden = true;
    box.replaceChildren();
    box.className = "card stand";
    if (picture) URL.revokeObjectURL(picture);
    picture = "";
  }

  // `action`: "open", "skip" (a said line's cross), "timeout" (gone by itself), or "seen" (put away with
  // the pet, or for something else in the frame). A find put away while its reasons were out is a no to it.
  async function close(action) {
    if (!item) return leaving;
    const nope = asked && action !== "open";
    const done = item;
    item = null;
    disarm();
    const quiet = done.said || done.panel;
    // A video played on it: how long, before the player goes.
    const played = quiet ? null : tellPlay(done);
    const shown_s = shownFor();
    // The pet droops at a find put away or turned down, not at a frame of its own going (pet.js).
    box.dataset.went = done.panel && !done.no ? "panel" : "";
    leaving = stepDown();
    // Only a find tells the feed what became of it: how the card ended, and what the person did.
    const end =
      action === "open" || opened
        ? "open"
        : likedHere
          ? "like"
          : nope
            ? "close"
            : action === "timeout"
              ? "timeout"
              : "hushed";
    const sent = quiet
      ? null
      : Promise.all([
          react(done, "end", { end, shown_s }),
          action === "open" ? react(done, action) : null,
          // A no that says so counts as more than a plain skip (feed/taste.py SAID_NO).
          nope ? react(done, "skip", { said: { about: "thing" } }) : null,
        ]);
    await Promise.all([leaving, sent, played]);
  }

  // The figure steps down to the ground, or to the line that takes the surface's place (petline.js), and the surface
  // goes with it; then the window is the figure's size again.
  async function stepDown() {
    const next = petUx.next();
    if (pose === "standing" && !hushed && !("off" in pet.dataset)) await stepTo(box, needOf(box), fall + next, STEP_DOWN_MS);
    clear();
    await window.pywebview.api.card(0, 0, 0);
    // Only once the window is the figure's size again, or the figure would jump inside it.
    document.body.classList.remove("card-right");
    hold(null, 0, next);
    fall = 0;
    lift = next;
    await window.pywebview.api.drawn();
    leaving = null;
    box.dispatchEvent(new Event("card-gone"));
  }

  async function openInApp() {
    if (!item || asked || item.panel) return;
    const target = item.said ? "chat" : `feed/${item.id}`;
    await close("open");
    window.pywebview.api.open_at(target);
  }
  box.addEventListener("click", openInApp);
  // A video that cannot play on the card is opened in the app instead. Its
  // player says when it plays, pauses and ends: the time it ran is counted from
  // that, and told when it ends.
  window.addEventListener("message", (event) => {
    if (!playing || event.source !== playing.contentWindow) return;
    let said = null;
    try {
      said = JSON.parse(event.data);
    } catch {
      return;
    }
    if (said?.event === "onError") {
      // It never played: no play time is told.
      playing = null;
      return openInApp();
    }
    const state = said?.event === "onStateChange" ? said.info : said?.info?.playerState;
    if (typeof state !== "number") return;
    const now = performance.now();
    if (!heard) {
      heard = true;
      since = null;
    }
    if (state === 1) since ??= now;
    else if (since !== null) {
      ran += now - since;
      since = null;
    }
    if (state === 0) tellPlay(item);
  });

  return {
    lang,
    get open() {
      return item !== null || asking || leaving !== null;
    },
    // What is out: "find", "said", "panel", or "" for nothing.
    get kind() {
      return !item ? "" : item.panel ? "panel" : item.said ? "said" : "find";
    },
    show,
    say,
    panel,
    close,
  };
}
