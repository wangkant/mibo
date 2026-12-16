"use strict";
// The message the person would likely send next, guessed once a reply has come (feed/suggest.py) and shown faded in the
// empty box in place of its placeholder, with a small Tab mark, as Claude Code's prompt suggestions show one. Tab or
// Right Arrow puts it in the box, where they still send it themselves; Esc puts it away; typing what it begins with
// keeps the rest showing, anything else hides it. It lasts until the next message. The faded words are drawn in a copy
// of the box laid over it, with the box's text metrics, so they wrap where its own lines would (the mirror of
// component/textarea-caret-position).
window.paSuggest = (() => {
  const { el } = window.paKit;
  // What the copy takes from the box so its lines break where the box's do (textarea-caret-position's list).
  const METRICS = ["direction", "boxSizing", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft",
    "borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth", "fontStyle", "fontVariant",
    "fontWeight", "fontStretch", "fontSize", "fontSizeAdjust", "lineHeight", "fontFamily", "fontFeatureSettings",
    "fontKerning", "fontVariationSettings", "textAlign", "textTransform", "textIndent", "letterSpacing", "wordSpacing",
    "tabSize", "whiteSpace", "wordBreak", "overflowWrap", "lineBreak", "hyphens"];
  // Where a new suggestion is told to a screen reader: the faded copy itself is not read.
  let region = null;

  const starts = (whole, part, fold) => whole.length > part.length
    && (fold ? whole.slice(0, part.length).toLocaleLowerCase() === part.toLocaleLowerCase() : whole.startsWith(part));

  // What of `offered` shows after `text`: all of it in an empty box, else its rest when `text` begins it, as typed or
  // in any case.
  function rest(offered, text) {
    if (!text) return offered;
    return [false, true].some((fold) => starts(offered, text, fold)) ? offered.slice(text.length) : "";
  }

  // `grow()` sizes the box, taking `height()` into account, and calls `sync()` first, as the box's owner does whenever
  // its text changes. The owner calls `ask(load)` once a reply has come, `load(signal)` giving {text} and ending the
  // call when `signal` aborts, and `clear()` as a message goes.
  function attach(input, { grow }) {
    const copy = el("div", "suggest");
    copy.setAttribute("aria-hidden", "true");
    copy.hidden = true;
    const typed = el("span");
    const ghost = el("span", "suggest-ghost");
    copy.append(typed, ghost, el("span", "suggest-key", "Tab"));
    if (!region) {
      region = el("div", "suggest-sr");
      region.setAttribute("role", "status");
      document.body.append(region);
    }
    let offered = "",
      // The guess under way: typing, sending or leaving the chat cancels it.
      asking = null,
      composing = false,
      shown = "";

    function layout() {
      if (copy.hidden) return;
      const style = getComputedStyle(input);
      for (const name of METRICS) copy.style[name] = style[name];
      // The box's exact width less a scroll bar, so its text wraps at the same width: clientWidth and offsetLeft are
      // rounded to whole pixels, and half a pixel moves a line's last word to the next.
      const across = parseFloat(style.borderLeftWidth) + parseFloat(style.borderRightWidth);
      copy.style.width = `${parseFloat(style.width) - (input.offsetWidth - input.clientWidth - across)}px`;
      copy.style.height = style.height;
      copy.style.left = `${input.offsetLeft}px`;
      copy.style.top = `${input.offsetTop}px`;
      const [box, laid] = [input.getBoundingClientRect(), copy.getBoundingClientRect()];
      copy.style.left = `${input.offsetLeft + box.left - laid.left}px`;
      copy.style.top = `${input.offsetTop + box.top - laid.top}px`;
      copy.scrollTop = input.scrollTop;
    }
    // Shown while no input method composes and, in a box with the focus, the caret is at the end with nothing
    // selected; whether what shows changed.
    function sync() {
      const text = input.value;
      const end = text.length;
      const free = !composing && (document.activeElement !== input
        || (input.selectionStart === end && input.selectionEnd === end));
      const was = shown;
      shown = free && offered ? rest(offered, text) : "";
      copy.hidden = !shown;
      input.classList.toggle("suggesting", Boolean(shown));
      if (shown) {
        if (!copy.isConnected) input.after(copy);
        typed.textContent = text;
        ghost.textContent = shown;
        layout();
      }
      return shown !== was;
    }
    const changed = () => sync() && grow();
    // The height the box needs to show the suggestion whole; 0 without one.
    function height() {
      if (copy.hidden) return 0;
      const set = copy.style.height;
      copy.style.height = "auto";
      const needed = copy.offsetHeight;
      copy.style.height = set;
      return needed;
    }
    function cancel() {
      asking?.abort();
      asking = null;
    }
    // No suggestion until the next reply's.
    function clear() {
      cancel();
      offered = "";
      changed();
    }

    // Before the box's own keys (chat.js), so a key that takes or puts away a suggestion does nothing else.
    input.addEventListener("keydown", (event) => {
      // keyCode 229 is a key an input method took: WebKit sends the key that ends a composition after compositionend,
      // with isComposing false (MDN, Element: keydown event).
      if (!shown || event.isComposing || event.keyCode === 229 || composing) return;
      const plain = !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey;
      if (plain && (event.key === "Tab" || event.key === "ArrowRight")) {
        event.preventDefault();
        event.stopImmediatePropagation();
        // As typed, so the box's undo takes it back and its owner hears the change.
        document.execCommand("insertText", false, shown);
      } else if (event.key === "Escape") {
        event.stopImmediatePropagation();
        clear();
      }
    });
    // Typed before the guess came: it was for the empty box.
    input.addEventListener("input", cancel);
    input.addEventListener("compositionstart", () => {
      composing = true;
      changed();
    });
    input.addEventListener("compositionend", () => {
      composing = false;
      changed();
    });
    // The caret moved or the focus came or went.
    for (const type of ["keyup", "click", "select", "focus", "blur"]) input.addEventListener(type, changed);
    input.addEventListener("scroll", () => {
      copy.scrollTop = input.scrollTop;
    });
    // A box no longer drawn is a chat left (another chat or Settings opened): its suggestion goes.
    const sized = new ResizeObserver(() => (input.getClientRects().length ? layout() : clear()));
    sized.observe(input);

    return {
      sync,
      height,
      clear,
      // Only for an empty box; a guess that fails leaves none.
      ask(load) {
        clear();
        if (input.value) return;
        const call = (asking = new AbortController());
        load(call.signal).then((value) => {
          if (asking !== call) return;
          asking = null;
          offered = String(value.text || "");
          if (offered) region.textContent = paI18n.t("chat.suggested", { text: offered });
          changed();
        }, () => {
          if (asking === call) asking = null;
        });
      },
      drop() {
        cancel();
        sized.disconnect();
        copy.remove();
      },
    };
  }

  return { attach };
})();
