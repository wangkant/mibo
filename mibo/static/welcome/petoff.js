"use strict";
// ---- Show the desktop pet off (window/petoff.py): no figure and nothing it does by itself. Its window waits at the screen's
// corner, takes the pointer over a card alone, and a find asked for from the tray still comes as its card
// there; what it would say goes to the chat only (petbring.js bringRemark).
(() => {
  let edge = false;
  const bareBefore = petUx.setBare;
  petUx.setBare = (on) => {
    edge = on;
    bareBefore(on || "off" in pet.dataset);
  };

  window.petOff = (on) => {
    if (on) {
      petUx.untuck();
      hideQuick();
      if (card.kind === "said") card.close("seen");
      pet.dataset.off = "";
      // A model is closed while there is no figure, and drawn again when the figure comes back.
      dropModel();
    } else {
      delete pet.dataset.off;
      showFigure();
    }
    bareBefore(edge || on);
  };
})();
