// A 3D model of one's own drawn on a canvas (panels/vrm.py keeps it): three.js and three-vrm, vendored unchanged
// (NOTICE), found through the page's import map (welcome.IMPORT_MAP). Loaded only when a page draws a model, and
// what it opens is closed whole: its WebGL context too.
//
//   const view = await open(data, { slow() {}, lost() {} });   data: the .vrm as an ArrayBuffer
//   view.canvas          the figure's box, 160 by 190 CSS px, its feet at FEET as every figure's
//   view.shape()         where the figure is in that box (top, bottom, soles, left, right, eyes), as petlife.js measures
//   view.face(name)      the pet's face names (pet.js setFace) as the model's expressions, those it has
//   view.ready           settles once its first frames came in time; `slow` is called instead when they did not
//   await view.still()   a PNG of its head in the frame the faces crop (faces.js), 320 by 380
//   view.rest(on)        its picture held as it is while nobody is there, drawn on again after
//   view.close()
// `open` throws when there is no WebGL 2 context or three-vrm finds no VRM in the file; `lost` is called when the
// context is lost later. Either way the caller shows the fixed figure.
import * as THREE from "three";
import { GLTFLoader } from "/assets/vendor/three/loaders/GLTFLoader.js";
import { VRMLoaderPlugin, VRMUtils } from "/assets/vendor/three-vrm/three-vrm.module.min.js";

// The figure's box and where its feet are (pet.js BOX, petpaint.js FEET_Y); its height in it [own choice].
const BOX = [160, 190];
const FEET = 180;
const TALL = 166;
// The frame a face is cropped from, and the head's square in it, as parts of the frame's width (faces.js HEAD).
const FRAME = [320, 380];
const HEAD = { size: 0.62, top: 0.12 };
// How far the head reaches, from its bone to the top of the model, as a share of the square [own choice].
const HEAD_REACH = 1.6;
// Its arms from the T-pose a VRM is made in down by its sides, radians [own choice].
const ARMS_DOWN = 1.2;
// Drawn at most this often, ms [own choice]: a figure standing still needs no more.
const FRAME_MS = 1000 / 30;
// Its first frames, past the first few (shaders compiling), are timed: a median gap above SLOW_MS is a machine
// that cannot draw it [own choice; 20 frames a second].
const WARM = 10;
const TIMED = 30;
const SLOW_MS = 50;
// One breath, ms, and how far the spine bends with it, radians [own choice].
const BREATH_MS = 4200;
const BREATH = 0.02;
// The pet's faces (pet.js setFace) as VRM's preset expressions (VRMC_vrm-1.0, expressions.md); a model without
// one keeps its face as it is.
const FACES = {
  shut: { blink: 1 },
  sleep: { blink: 1 },
  wink: { blinkLeft: 1 },
  happy: { happy: 1 },
  talk: { aa: 0.7 },
  talk2: { oh: 0.6 },
  round: { ou: 0.7 },
  think: { relaxed: 0.4 },
  sleepy: { blink: 0.5 },
};
const EXPRESSIONS = [...new Set(Object.values(FACES).flatMap(Object.keys))];

// The pictures in the file read through an <img>, as GLTFLoader reads them where it cannot use ImageBitmapLoader:
// that loader fetches the picture's blob: address, and the page's connect-src is 'self' alone.
class PicturesAsImages {
  constructor(parser) {
    this.name = "mibo_pictures_as_images";
    this.parser = parser;
    this.loader = new THREE.TextureLoader();
  }
  loadTexture(index) {
    const source = this.parser.json.textures[index].source;
    return source === undefined ? null : this.parser.loadTextureImage(index, source, this.loader);
  }
}

export async function open(data, { slow, lost }) {
  const canvas = document.createElement("canvas");
  canvas.className = "model";
  const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: true, powerPreference: "low-power" });
  if (!gl) throw new Error("no_webgl2");
  const renderer = new THREE.WebGLRenderer({ canvas, context: gl, alpha: true, premultipliedAlpha: true, antialias: true });
  let vrm = null;
  try {
    renderer.setClearColor(0x000000, 0);
    renderer.setPixelRatio(devicePixelRatio);
    renderer.setSize(BOX[0], BOX[1]);
    const loader = new GLTFLoader();
    loader.register((parser) => new VRMLoaderPlugin(parser));
    loader.register((parser) => new PicturesAsImages(parser));
    vrm = (await loader.parseAsync(data, "")).userData.vrm;
    if (!vrm) throw new Error("no_vrm");
  } catch (failure) {
    renderer.dispose();
    renderer.forceContextLoss();
    throw failure;
  }
  // A VRM 0.x faces -Z; turned to face the person as a 1.0 does.
  VRMUtils.rotateVRM0(vrm);
  const bone = (name) => vrm.humanoid?.getNormalizedBoneNode(name);
  bone("leftUpperArm")?.rotation.set(0, 0, -ARMS_DOWN);
  bone("rightUpperArm")?.rotation.set(0, 0, ARMS_DOWN);
  vrm.update(0);
  vrm.scene.updateMatrixWorld(true);
  const scene = new THREE.Scene();
  scene.add(vrm.scene);
  // One light from the front and above, as three-vrm's own examples light a model.
  const light = new THREE.DirectionalLight(0xffffff, Math.PI);
  light.position.set(1, 1, 1).normalize();
  scene.add(light);

  // Framed by the model as it stands: its feet at FEET, TALL px high, in the middle.
  const box = new THREE.Box3().setFromObject(vrm.scene, true);
  if (box.isEmpty()) {
    renderer.dispose();
    renderer.forceContextLoss();
    throw new Error("nothing_to_draw");
  }
  const k = TALL / (box.max.y - box.min.y);
  const middle = (box.min.x + box.max.x) / 2;
  const far = box.max.z + 10;
  const camera = new THREE.OrthographicCamera(
    middle - BOX[0] / 2 / k, middle + BOX[0] / 2 / k, box.min.y + FEET / k, box.min.y - (BOX[1] - FEET) / k, 0.01, far + 10);
  camera.position.set(0, 0, far);
  const head = new THREE.Vector3();
  (bone("head") || vrm.scene).getWorldPosition(head);
  const eyes = new THREE.Vector3();
  const eye = bone("leftEye");
  if (eye) eye.getWorldPosition(eyes);
  else eyes.set(0, head.y + (box.max.y - head.y) * 0.45, 0);
  const px = (y) => FEET - (y - box.min.y) * k;
  const shape = {
    top: px(box.max.y),
    bottom: FEET,
    soles: FEET,
    left: BOX[0] / 2 + (box.min.x - middle) * k,
    right: BOX[0] / 2 + (box.max.x - middle) * k,
    eyes: px(eyes.y),
  };

  let closed = false;
  let raf = 0;
  let last = 0;
  let drawn = 0;
  let face = {};
  const gaps = [];
  let settle;
  const ready = new Promise((resolve) => (settle = resolve));
  const spine = bone("spine");
  function tick(now) {
    raf = requestAnimationFrame(tick);
    if (last && gaps.length < WARM + TIMED) {
      gaps.push(now - last);
      if (gaps.length === WARM + TIMED) {
        const timed = gaps.slice(WARM).sort((a, b) => a - b);
        if (timed[timed.length >> 1] > SLOW_MS) slow();
        else settle();
      }
    }
    last = now;
    if (now - drawn < FRAME_MS) return;
    const dt = drawn ? Math.min(0.1, (now - drawn) / 1000) : 0;
    drawn = now;
    if (spine) spine.rotation.x = Math.sin((now / BREATH_MS) * 2 * Math.PI) * BREATH;
    for (const name of EXPRESSIONS) vrm.expressionManager?.setValue(name, face[name] || 0);
    vrm.update(dt);
    renderer.render(scene, camera);
  }
  raf = requestAnimationFrame(tick);
  canvas.addEventListener("webglcontextlost", () => closed || lost());

  return {
    canvas,
    ready,
    shape: () => shape,
    face(name) {
      face = FACES[name] || {};
    },
    // The head in the faces' frame: its square HEAD.size of the frame's width, HEAD.top down from its top.
    still() {
      const side = (box.max.y - head.y) * HEAD_REACH;
      const s = (FRAME[0] * HEAD.size) / side;
      const top = (head.y + box.max.y) / 2 + (FRAME[0] * (HEAD.top + HEAD.size / 2)) / s;
      const portrait = new THREE.OrthographicCamera(
        head.x - FRAME[0] / 2 / s, head.x + FRAME[0] / 2 / s, top, top - FRAME[1] / s, 0.01, far + 10);
      portrait.position.set(0, 0, far);
      renderer.setPixelRatio(1);
      renderer.setSize(FRAME[0], FRAME[1], false);
      renderer.render(scene, portrait);
      // The canvas's pixels are copied as toBlob is called, before anything draws on it again.
      const made = new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
      renderer.setPixelRatio(devicePixelRatio);
      renderer.setSize(BOX[0], BOX[1], false);
      renderer.render(scene, camera);
      return made;
    },
    rest(on) {
      cancelAnimationFrame(raf);
      // The gap is no slow frame.
      last = 0;
      if (!on && !closed) raf = requestAnimationFrame(tick);
    },
    close() {
      if (closed) return;
      closed = true;
      cancelAnimationFrame(raf);
      VRMUtils.deepDispose(vrm.scene);
      renderer.dispose();
      renderer.forceContextLoss();
      canvas.remove();
    },
  };
}
