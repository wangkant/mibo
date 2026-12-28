"use strict";
// ---- Show the desktop pet off (window/petoff.py): no figure, nothing it does by itself and no card; its window takes no
// pointer, and a scheduled task's line is in the chat only (petbring.js bringRemark).
(() => {
  let edge = false;
  const bareBefore = petUx.setBare;
  petUx.setBare = (on) => {
    edge = on;
    bareBefore(on || "off" in pet.dataset);
  };

  window.petOff = (on) => {
    heard.off += 1;
    // What is out goes both ways: it lies where the figure stood on it, or did not.
    if (on) {
      petUx.untuck();
      hideQuick();
      pet.dataset.off = "";
      card.close("seen");
      still();
      room(false);
      // A model is closed while there is no figure, and drawn again when the figure comes back.
      dropModel();
    } else {
      card.close("seen");
      delete pet.dataset.off;
      showFigure().then(busyAgain);
    }
    bareBefore(edge || on);
  };
})();
