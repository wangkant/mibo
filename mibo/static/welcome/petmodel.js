"use strict";
// A 3D model (pet.js): the VRM file of a character pack or of one's own character (panels/vrm.py), drawn by vrmview.js while the pet is
// shown, and closed whole, its WebGL context with it, when it is hushed, turned off or another figure comes.
// A computer that cannot draw it (no WebGL 2, its first frames too slow, the context lost) or a file three-vrm
// cannot read shows the fixed figure instead, and that model is not tried again while the page lives. Its moves
// are the whole figure's, as a drawing's (pet.js rigOf, "whole"); its faces are its own expressions, those it has.
const OWN_FIGURE = "custom";
const modelFile = (key, name) => api(key === OWN_FIGURE ? `/api/vrm/${name}` : `/api/characters/${encodeURIComponent(key)}/${name}`);
const modelsFailed = new Set();

// Whether the pet is to be seen, so a model may be drawn.
const modelShown = () => !hushed && !document.hidden && !("off" in pet.dataset);

async function modelFigure(key) {
  let id = "";
  try {
    const meta = await modelFile(key, "meta.json");
    if (!meta.ok) return null;
    id = (await meta.json()).id;
    if (modelsFailed.has(id)) return null;
    const file = await modelFile(key, "model.vrm");
    if (!file.ok) return null;
    const { open } = await import("/assets/vrmview.js");
    const view = await open(await file.arrayBuffer(), { slow: () => modelFailed(id), lost: () => modelFailed(id) });
    const node = document.createElement("div");
    node.className = "model-figure";
    node.append(view.canvas);
    new MutationObserver(() => view.face(node.dataset.face)).observe(node, { attributeFilter: ["data-face"] });
    if (key === OWN_FIGURE) view.ready.then(() => keepFace(view, id));
    return { node, shape: view.shape, rig: { kind: "whole", k: 1, face: node, parts: { root: node, body: view.canvas }, view } };
  } catch {
    // No WebGL 2 here, or nothing three-vrm can draw in the file: the fixed figure.
    if (id) modelsFailed.add(id);
    return null;
  }
}

function modelFailed(id) {
  modelsFailed.add(id);
  dropModel();
  if (modelShown()) showFigure();
}

// Closed now; drawn again by showFigure when it is next to be seen.
function dropModel() {
  if (!rig?.view) return;
  rig.view.close();
  figure = "";
}

// Its round face is a still of what is drawn here, made once a model has none.
async function keepFace(view, id) {
  if (!(await api("/api/vrm/face.webp")).ok) {
    const still = await view.still();
    await fetch("/api/vrm/face", {
      method: "POST",
      headers: { "X-Mibo-Setup-Token": token, "X-Mibo-Model": id, "Content-Type": "application/octet-stream" },
      body: still,
    });
  }
}
