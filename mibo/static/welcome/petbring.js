"use strict";
// What the pet brings (pet.js): a find on a card when its menu asks for one, a line of its own in a bubble, and
// its "do not disturb". It never brings a find by itself: while finds kept for the person wait, a small still
// mark by its head says so, and a press on it brings the first.

// "Do not disturb for an hour", from its menu.
const SNOOZE_MS = 3600000;
// A find that takes longer than this to come is one it is looking for [own choice].
const LOOKING_MS = 700;

// ---- something it found, asked for from its menu: a card opens under its feet, it turns to it, points
// down at it and looks hopeful. Liked, it cheers; put away, it droops.
async function bringNews(path = `/api/feed/next?now=true&lang=${encodeURIComponent(card.lang)}`) {
  if (resting() || press || opening) return false;
  let item = null;
  try {
    const response = await api(path);
    if (response.ok) item = (await response.json()).item;
  } catch {
    // The service is not answering: nothing to bring this time.
  }
  if (!item || told.has(item.id) || resting() || press || opening) return false;
  // One the pet could not show, called away as it came, is still to be brought.
  if (!(await card.show(item))) return false;
  told.add(item.id);
  // One kept for them is on its card: one fewer waits.
  if (item.surface === "kept") keptWaiting = Math.max(0, keptWaiting - 1);
  await flip(!document.body.classList.contains("card-right"));
  play("present");
  return true;
}
// ---- finds kept for the person wait (feed/foryou.py): the mark, shown while the figure stands at rest with nothing
// else beside its head, and not while it is not to disturb. No sound, no motion, no card until it is pressed.
let keptWaiting = 0;
const keptMark = document.getElementById("kept");
let keptTold = "";
function showKept() {
  const yes = keptWaiting > 0 && !resting() && !petSnoozed() && !quick.classList.contains("on") && !("off" in pet.dataset) && !press && !opening;
  if (yes) {
    keptMark.style.top = `${(rig?.head ?? PAD[1]) - 14}px`;
    keptMark.title = keptMark.ariaLabel = paI18n.t("app.keptNote", { count: keptWaiting });
  }
  keptMark.hidden = !yes;
  // Where the window takes the pointer for it, told again only when it changed.
  const box = yes ? JSON.stringify([petUx.boxOf(keptMark, keptMark.offsetHeight / 2)]) : "";
  if (box === keptTold) return;
  keptTold = box;
  petUx.spot("kept", box ? JSON.parse(box) : null);
}
keptMark.addEventListener("pointerdown", (event) => event.stopPropagation());
keptMark.addEventListener("dblclick", (event) => event.stopPropagation());
keptMark.addEventListener("click", async (event) => {
  event.stopPropagation();
  // With nothing to bring after all, nothing waits.
  if (!(await bringNews("/api/foryou/next")) && !card.open) keptWaiting = 0;
  showKept();
});
// What it stands by changes: the card comes or goes, the dial, the figure's own state.
new MutationObserver(showKept).observe(pet, { attributes: true });
new MutationObserver(showKept).observe(document.getElementById("quick"), { attributes: true, attributeFilter: ["class"] });
new MutationObserver(showKept).observe(cardBox, { attributes: true, attributeFilter: ["hidden"] });

// How the card went: by its cross, by a click on it, or by itself. Its heart
// turns on after this listener, in the card's own handler.
let cardWent = "";
let liked = false;
cardBox.addEventListener(
  "click",
  (event) => {
    const heart = event.target.closest(".card-like");
    if (heart) {
      if (!heart.classList.contains("on")) {
        liked = true;
        play("cheer");
      }
      return;
    }
    cardWent = event.target.closest(".card-close, .card-nope") ? "closed" : event.target.closest(".card-play, .card-next, .card-still") ? "" : "opened";
  },
  true,
);
new MutationObserver(() => {
  if (!cardBox.hidden) return;
  const how = cardWent;
  const glad = liked;
  cardWent = "";
  liked = false;
  if (how === "opened" || pose !== "standing" || hushed || cardBox.dataset.went === "panel") return;
  if (!glad) play("droop");
  // Its find liked, Mibo is pleased: now and then it hops off a little way.
  else if (rig?.kind === "mibo" && hopping() && !("off" in pet.dataset)) walk(false, true);
}).observe(cardBox, { attributes: true, attributeFilter: ["hidden"] });

// ---- a line of its own about what the person is doing, or one a scheduled task says: on the surface under it,
// and the line is in the main chat too (the service puts it there). True when
// it is out, or when a video plays in a window in front or a call is on, or
// while it is not to disturb.
async function bringRemark() {
  // Over the app window, or with the figure turned off (petoff.js), the line is to be read in the chat:
  // taken, and not shown.
  const peeking = pose === "peek" || "off" in pet.dataset;
  if (Date.now() < snoozed) return true;
  if (!peeking && (resting() || press || opening)) return false;
  let remark = null;
  try {
    const response = await api("/api/remark/next");
    if (response.ok) {
      const value = await response.json();
      if (value.wait) return true;
      remark = value.remark;
    }
  } catch {
    // The service is not answering: nothing to say this time.
  }
  if (!remark || peeking || resting() || press || opening) return false;
  if (!(await card.say(remark))) return false;
  await flip(!document.body.classList.contains("card-right"));
  play(remark.kind ? "wave" : "talk");
  return true;
}
function lookOut() {
  return bringRemark();
}
// Called by window/pet.py when a line is waiting. What the pet cannot bring now is asked for at its next look.
function petLook() {
  if (timers) lookOut();
}
// From its menu: something found, now, even while not to disturb, in place of whatever is out; with
// nothing to bring it shakes its head and says so. Where no card can show (over the app window, tucked at a side, the chat out, a
// reply on its way), it is brought into the main chat. "Do not disturb for an hour", on or
// off, kept by this page (it ends when the page is loaded again); and whether it is on, for the menu's label.
async function petBring() {
  if (!timers) return;
  if (pose !== "standing" || activity || petUx.busy()) return window.pywebview.api.open_at("find");
  await card.close("seen");
  const news = bringNews();
  // A first find waits for the sources to be read: it looks about meanwhile.
  const looking = setTimeout(() => !resting() && play("busy", "searching", news), LOOKING_MS);
  const brought = await news;
  clearTimeout(looking);
  if (brought || card.open) return;
  if (await sayOne(paI18n.t("plus.noFind"))) play("shakeHead");
}
function petSnooze(on) {
  snoozed = on ? Date.now() + SNOOZE_MS : 0;
  // No line is written for it meanwhile either (panels/remarks.py).
  window.pywebview.api.snooze(on ? SNOOZE_MS : 0);
  if (on) card.close("seen");
  showQuiet(on);
  showKept();
}
function petSnoozed() {
  return Date.now() < snoozed;
}
