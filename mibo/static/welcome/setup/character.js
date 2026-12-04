"use strict";
// Settings › Character: the picker characters.js draws (window.paCharacters). Mibo is drawn in its own colours;
// a character of one's own may bring a 3D model of its own (characters.js, panels/vrm.py).
(() => {
  window.paSetup.part("character", (kit) => {
    const { el } = kit;
    const node = kit.section("character");
    // The picker is the characters part's own; Settings only gives it room.
    const room = kit.item("characters", el("div", "setup-characters"));
    const picker = window.paCharacters ? window.paCharacters.mount(room, kit.ctx) : null;
    node.append(room);

    // The picker reads its list as it mounts; opened again, it reads it afresh.
    let opened = false;
    function show() {
      if (opened) picker?.reload();
      opened = true;
    }

    return { node, show };
  });
})();
