"use strict";
// The pet's life at rest, where it is, whether it is hushed, what the character is doing, and which
// figure it is (pet.js).

// How often it asks what the character is doing, which figure it is, and
// whether there is a line to say: window/pet.py tells it at once of a line to
// say, and of a new figure (petLook, petFigure).
const LOOK_MS = 60000;
// What it does on its own while the person has animations turned off: small things in place (petwalk.js plain).
const CALM = ["breathe", "doubleBlink", "nod", "tiltHead", "lookAround"];
// Coming back into sight (pet.css).
const RISE_MS = 520;
// While it peeks: the room left above its head for the overshoot, and how far
// under its eyes the window's edge cuts it off (CSS px).
const PEEK_ROOM = 10;
const UNDER_EYES = 6;
// Room beside the figure at rest for a wave and a sway, and below it for a
// squash; and from where to where across the dots go.
const ROOM_SIDE = 20;
const ROOM_BOTTOM = 4;
const OVERLAY = [100, 146];
// Its life at rest: a small action this long after the last (ms), and a
// blink this often and this long.
const IDLE_MS = [15000, 45000];
const BLINK_MS = [2600, 6800];
const BLINK_SHUT = 100;

// ---- its life at rest: a blink now and then, and a small action at long
// gaps. Timers only.
let blinkTimer = 0;
let idleTimer = 0;
// Nobody has touched the computer for a while (window/pet.py): it stands at rest until they are back.
let absent = false;
// The microphone or the camera is on (window/pet.py): on a call, whose screen may be shared, it goes nowhere and does
// nothing of its own; touched, it still answers.
let onCall = false;
const lively = () => Boolean(timers) && rig && !absent && !onCall && !["leaving", "returning"].includes(pose);
function blinkLater() {
  clearTimeout(blinkTimer);
  if (!lively()) return;
  blinkTimer = setTimeout(() => {
    if (!scene && face === "open" && !dragging) {
      setFace("shut");
      setTimeout(() => face === "shut" && !scene && setFace(restFace()), BLINK_SHUT);
    }
    blinkLater();
  }, between(...BLINK_MS));
}
function idleLater() {
  clearTimeout(idleTimer);
  if (!lively()) return;
  idleTimer = setTimeout(idle, between(...IDLE_MS));
}
async function idle() {
  if (!scene && !press && !opening && !hushed) {
    if (pose === "peek") await play(pick(calmer(IDLE.peek)));
    else if (!resting() && !("off" in pet.dataset)) {
      const name = idlePick();
      if (name === "walk" || name === "trot") await walk(name === "trot");
      else await play(name);
    }
  }
  idleLater();
}
const calmer = (weights) =>
  plain.matches ? Object.fromEntries(Object.entries(weights).filter(([name]) => CALM.includes(name))) : weights;
// A stretch the first time it is about in the morning, and yawns late at night.
let lastIdle = "";
let stretchedOn = "";
function idlePick() {
  const now = new Date();
  const hour = now.getHours();
  if (rig.kind === "mibo" && !plain.matches && hour >= 6 && hour < 11 && stretchedOn !== now.toDateString()) {
    stretchedOn = now.toDateString();
    return (lastIdle = "stretch");
  }
  const weights = { ...IDLE[rig.kind] };
  if (rig.kind !== "whole" && (hour >= 23 || hour < 5)) Object.assign(weights, { yawn: 16, hop: 1, trot: 1, wave: 1 });
  return (lastIdle = fresh(calmer(weights), lastIdle));
}
function liveOn() {
  blinkLater();
  idleLater();
}
function liveOff() {
  [blinkTimer, idleTimer].forEach(clearTimeout);
  still();
}
function petAway(on = true) {
  if (on === absent) return;
  absent = on;
  rig?.view?.rest(on);
  if (on) liveOff();
  else liveOn();
}
function petCall(on) {
  onCall = on;
  if (on && !activity) liveOff();
  else liveOn();
}

// ---- where it is, as window/pet.py says: it ducks out of sight below its
// window's bottom, which is the taskbar's edge on the ground and the app
// window's top edge while it peeks, and comes back up. Called by window/pet.py,
// which waits for nothing here.
async function rise() {
  pet.classList.remove("rise");
  void pet.offsetWidth;
  pet.classList.add("rise");
  await wait(RISE_MS);
  pet.classList.remove("rise");
}
// How many times the window said where the figure is, whether it is hushed and whether it is off: each kept apart, so a
// petQuiet sent while the page asks (petState) leaves the pose it answers standing.
const heard = { pose: 0, quiet: 0, off: 0 };
function petPose(name) {
  heard.pose += 1;
  const was = pose;
  pose = name;
  if (name !== "standing") {
    card.close("seen");
    stepOff();
  }
  if (name !== "standing" && name !== "peek") still();
  pet.classList.toggle("away", hushed || name === "leaving" || name === "returning");
  pet.classList.toggle("peek", name === "peek" || name === "returning");
  // A painted figure has a pose of its own over the window's edge.
  if (rig?.kind === "painted" && !scene && !carry) rested();
  liveOn();
  if (!hushed && (name === "peek" || (name === "standing" && was !== "standing")))
    rise().then(() => pose === name && !plain.matches && play(name === "peek" ? "peekArrive" : "lookAround"));
}

// ---- out of sight while a game or something full screen is in front:
// window/pet.py ducks it and hides its window (petQuiet), and brings it back up
// after. While hushed, or while its page is hidden, nothing runs: no timers,
// nothing asked of the service, nothing moving.
let hushed = false;
let started = false;
let timers = null;
function settle() {
  const off = hushed || document.hidden;
  if (!started || off === !timers) return;
  if (off) {
    timers.forEach(clearInterval);
    timers = null;
    liveOff();
    dropModel();
    return;
  }
  timers = [setInterval(() => (showFigure(), loadHome().then(lookOut)), LOOK_MS)];
  loadHome();
  showFigure();
  liveOn();
}
function petQuiet(on) {
  heard.quiet += 1;
  if (on === hushed) return;
  hushed = on;
  if (on) {
    card.close("seen");
    stepOff();
    still();
  }
  pet.classList.toggle("away", on || pose === "leaving" || pose === "returning");
  if (!pet.classList.contains("away")) rise();
  settle();
}
document.addEventListener("visibilitychange", settle);
// As the page loads, the first time or again: where the figure is, else it would stand in a strip over the app window
// and show from the eyes down. What the window says meanwhile is newer.
async function petState() {
  const asked = { ...heard };
  const state = await window.pywebview.api.state();
  if (state.off && heard.off === asked.off) petOff(true);
  if (heard.quiet === asked.quiet) petQuiet(state.quiet);
  if (heard.pose === asked.pose) petPose(state.pose);
}

// ---- what the character is doing, as the service tells it.
async function loadHome() {
  let state = "";
  try {
    const response = await api("/api/home");
    if (response.ok) {
      const value = await response.json();
      state = value?.now?.state || "";
      // How many finds were kept for the person since they last looked (petbring.js shows its mark for them).
      keptWaiting = Number(value?.foryou) || 0;
    }
  } catch {
    // The service is not answering: it stands at rest.
  }
  showKept();
  if (state === pet.dataset.state) return;
  pet.dataset.state = state;
  if (!scene) rested(400);
  liveOn();
}

// ---- which figure it is: Mibo's drawing, or a character pack's 3D model, poses or picture
let figure = "";

// What of the pack `key` can be drawn here, the most alive first; null for one with none of it.
async function packFigure(key) {
  const response = await api(`/api/characters/${encodeURIComponent(key)}`);
  if (!response.ok) throw new Error(String(response.status));
  const { files } = await response.json();
  return (files.includes("model.vrm") && (await modelFigure(key))) || (files.includes("pet.json") && (await paintedFigure(key))) ||
    (files.includes("figure.webp") && (await pictureFigure(key))) || null;
}

async function drawing() {
  const response = await fetch("/assets/figures/mibo.svg");
  if (!response.ok) throw new Error(String(response.status));
  const drawn = new DOMParser().parseFromString(await response.text(), "image/svg+xml");
  const node = document.importNode(drawn.documentElement, true);
  node.setAttribute("aria-hidden", "true");
  // Measured in place, in the box's px, with its eyes open: the figure, its
  // shadow under it, its soles, and the bottom of its eyes.
  const shape = () => {
    const scale = BOX[0] / node.viewBox.baseVal.width;
    const body = node.querySelector(".figure").getBBox();
    const eyes = (node.querySelector(".eyes") || node.querySelector(".figure")).getBBox();
    const ground = node.querySelector(".shadow")?.getBBox() || body;
    return {
      top: body.y * scale,
      eyes: (eyes.y + eyes.height) * scale,
      bottom: Math.max(body.y + body.height, ground.y + ground.height) * scale,
      soles: (body.y + body.height) * scale,
      left: body.x * scale,
      right: (body.x + body.width) * scale,
    };
  };
  return { node, shape };
}

// Called by window/pet.py when the figure may have changed, and when it wakes.
function petFigure() {
  figure = "";
  return showFigure();
}
async function showFigure() {
  const key = await window.pywebview.api.figure();
  if (!key || key === figure) return;
  // A pack or a model is drawn only while the pet is to be seen (petmodel.js); asked for again when it is.
  if (key !== "mibo" && !modelShown()) return;
  figure = key;
  try {
    // Mibo is only ever a drawing, in its own colours. One's own is its model where it can be drawn, else Mibo.
    const drawn = (key === OWN_FIGURE ? await modelFigure(key) : key !== "mibo" && (await packFigure(key))) || (await drawing());
    // Hidden, or another figure asked for, while it loaded: a model is not left drawing unseen.
    if (drawn.rig?.view && (!modelShown() || figure !== key)) {
      drawn.rig.view.close();
      if (figure === key) figure = "";
      return;
    }
    still();
    const was = rig;
    figureBox.replaceChildren(drawn.node);
    figureBox.dataset.figure = key;
    figureBox.classList.toggle("painted", Boolean(drawn.rig));
    rig = drawn.rig || rigOf(drawn.node);
    if (absent) rig.view?.rest(true);
    was?.atlas?.close();
    was?.view?.close();
    rested();
    // The strip that peeks over the app window: from just above the head to
    // under the eyes, or for a painted figure's peek, to the arms on the edge.
    const shape = drawn.shape();
    const peek = rig.layout?.peek;
    rig.room = Math.max(0, shape.top - 1) + PAD[1];
    // The top of its head and its soles in the window's 200 by 214 (petdial.js, petbring.js; pet.js needOf).
    rig.head = Math.floor(shape.top) + PAD[1];
    rig.soles = shape.soles + PAD[1];
    const top = Math.max(0, Math.floor(peek ? peek.top : shape.top) - PEEK_ROOM);
    const line = Math.min(BOX[1], Math.ceil(peek ? peek.line : shape.eyes + UNDER_EYES));
    pet.style.setProperty("--peek-top", `${-top - PAD[1]}px`);
    // Its window shows anything, and takes the pointer, only round the figure:
    // the same on both sides, as facing left mirrors it, and from the box's
    // top, where the dots are and where it hops to.
    const side = Math.max(0, Math.floor(Math.min(shape.left, BOX[0] - shape.right)) - ROOM_SIDE);
    window.pywebview.api.measured(line - top, [
      Math.min(side, OVERLAY[0]) + PAD[0],
      PAD[1],
      Math.max(BOX[0] - side, OVERLAY[1]) + PAD[0],
      Math.min(BOX[1], Math.ceil(shape.bottom) + ROOM_BOTTOM) + PAD[1],
    ]);
    liveOn();
  } catch {
    // Asked again on the next look.
    figure = "";
  }
}
