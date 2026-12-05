"use strict";
// The turn's box for the app's browser. While a reply's turn works in a page of the app's browser, one quiet chip in
// the waiting row says so (「Mibo 正在操作浏览器」 and the site), and the pane stays as the person left it: a press
// brings the page the turn works in to the front, beside the chat (/api/browser/turn, browser.Pane.front). Once the
// reply is in, the chip stays under it as the turn's record and still brings that page up. As Manus says "Manus is
// using Browser" in the conversation and shows its computer when that line is clicked, and ChatGPT agent keeps its
// browser folded in the conversation until it is opened. One chip a turn, drawn from the turn's record
// (loop.ChatLookups.browsed); the site comes as text alone.
window.paBrowseChip = (() => {
  const { I, el, svg, button, fill, pressHeaders } = window.paKit;
  const words = () => paI18n.words("browse").chip;

  // A press: the page comes up. A tab since closed, or a turn of an earlier run of the app, leaves the chip as a
  // record that brings nothing up [own choice: found on the press, no request for each chip drawn]. A failed request
  // leaves it as it was.
  async function bring(chip) {
    if (chip.getAttribute("aria-disabled") === "true") return;
    const response = await fetch("/api/browser/turn", {
      method: "POST",
      credentials: "same-origin",
      headers: pressHeaders(),
      body: JSON.stringify({ turn: chip.dataset.turn }),
    }).catch(() => null);
    const value = response?.ok ? await response.json().catch(() => ({})) : {};
    if (value.ok === false) {
      chip.setAttribute("aria-disabled", "true");
      chip.title = words().gone;
    }
  }

  // The chip of turn `turn`, its words and the site it works in last, drawn again only when they change.
  function paint(holder, turn, host, said) {
    const chip = holder.firstElementChild;
    if (chip.dataset.turn === turn && chip.dataset.host === host && chip.dataset.said === said) return;
    if (chip.dataset.host !== host) chip.removeAttribute("aria-disabled");
    Object.assign(chip.dataset, { turn, host, said });
    chip.title = chip.getAttribute("aria-disabled") === "true" ? words().gone : words().show;
    chip.querySelector(".made-chip-name").textContent = said;
    chip.querySelector(".browse-chip-host").textContent = host.replace(/^www\./, "");
  }
  function make() {
    const holder = el("div", "made-chips browse-chips");
    const chip = button("made-chip browse-chip", "", () => bring(chip));
    chip.append(svg(I.globe, "i made-chip-icon"), el("span", "made-chip-name"), el("span", "browse-chip-host"));
    holder.append(chip);
    return holder;
  }

  // While the turn runs: the chip in the waiting row (chatthread.js typingRow), from the chat's record of the turn
  // under way ({ turn, host }, workspace.history `browsing`); none before the turn works in the browser.
  function live(row, browsing, name) {
    if (!row || !browsing?.turn) return;
    let holder = row.querySelector(":scope > .browse-chips");
    if (!holder) {
      holder = make();
      holder.firstElementChild.classList.add("is-live");
      row.append(holder);
    }
    paint(holder, browsing.turn, browsing.host || "", fill(words().live, { name }));
  }

  // Under the reply: from the turn's record of the browser in its trace ({ tool: "browser", what: the site, turn });
  // null for a turn that did not work in it.
  function done(item, name) {
    const step = (item.trace || []).find((one) => one?.tool === "browser");
    if (!step?.turn) return null;
    const holder = make();
    paint(holder, step.turn, step.what || "", fill(words().done, { name }));
    return holder;
  }

  return { live, done };
})();
