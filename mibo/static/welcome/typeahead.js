"use strict";
// The likely rest of what is being typed in a chat box, faded after the caret, as fish shell's autosuggestions and an
// editor's inline suggestions show it: Tab takes it, as does Right Arrow at the end of the text; Esc puts it away, and
// typing on narrows it. It comes from this computer alone, with no model: the person's own earlier messages, newest
// first, that start with what is typed, else the word at the caret finished from the words of the chat on screen
// (typeahead.py). They are read when the box takes the focus and matched here, so no key waits on the server or sends
// anything. The faded words are drawn in a copy of the box laid over it, with the box's text metrics, so they wrap
// where its own lines do (the mirror of component/textarea-caret-position).
window.paTypeahead = (() => {
  const { el } = window.paKit;
  // What the copy takes from the box so its lines break where the box's do (textarea-caret-position's list).
  const METRICS = ["direction", "boxSizing", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft",
    "borderTopWidth", "borderRightWidth", "borderBottomWidth", "borderLeftWidth", "fontStyle", "fontVariant",
    "fontWeight", "fontStretch", "fontSize", "fontSizeAdjust", "lineHeight", "fontFamily", "fontFeatureSettings",
    "fontKerning", "fontVariationSettings", "textAlign", "textTransform", "textIndent", "letterSpacing", "wordSpacing",
    "tabSize", "whiteSpace", "wordBreak", "overflowWrap", "lineBreak", "hyphens"];
  // [own choice] A suggestion waits for two characters of the message, or of the word it finishes.
  const SHORTEST = 2;
  // The end of the text a word is finished from. Kana and Han are written without spaces: a run of them is no word.
  const FRAGMENT = /[\p{L}\p{M}\p{N}_.-]+$/u;
  const SPACELESS = /[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]/u;
  // Told to a screen reader once a page, as the first suggestion shows; the faded words themselves are not read.
  let region = null;
  let told = false;

  const starts = (whole, part, fold) => whole.length > part.length
    && (fold ? whole.slice(0, part.length).toLocaleLowerCase() === part.toLocaleLowerCase() : whole.startsWith(part));

  // The rest of `text`: from the newest earlier message it begins, up to that message's line end, else the rest of its
  // last word. Matched as typed first, then in any case, as a browser's address bar finishes an address.
  function guess(text, lines, words) {
    if ([...text].length < SHORTEST) return "";
    for (const fold of [false, true])
      for (const line of lines) {
        const rest = starts(line, text, fold) ? line.slice(text.length).split("\n")[0] : "";
        if (rest) return rest;
      }
    const fragment = FRAGMENT.exec(text)?.[0] || "";
    if ([...fragment].length < SHORTEST || SPACELESS.test(fragment)) return "";
    for (const fold of [false, true]) {
      const word = words.find((one) => starts(one, fragment, fold));
      if (word) return word.slice(fragment.length);
    }
    return "";
  }

  // `load()` gives {lines, words} (GET /api/chat/typeahead). `grow()` sizes the box, taking `height()` into account,
  // and calls `sync()` first, as the box's owner does whenever its text changes; the owner calls `sent()` once a
  // message it sent has its reply.
  function attach(input, { load, grow }) {
    const copy = el("div", "typeahead");
    copy.setAttribute("aria-hidden", "true");
    copy.hidden = true;
    const typed = el("span");
    const ghost = el("span", "typeahead-ghost");
    copy.append(typed, ghost, el("span", "typeahead-key", "Tab"));
    if (!region) {
      region = el("div", "typeahead-sr");
      region.setAttribute("role", "status");
      document.body.append(region);
    }
    let lines = [],
      words = [],
      loading = null,
      composing = false,
      // The text as it was when Esc put its suggestion away: none comes back until the text changes.
      dismissed = null,
      rest = "";

    // Read anew each time the box takes the focus; a read that fails leaves what the last one gave.
    function read() {
      loading ??= load()
        .then((value) => {
          lines = value.lines;
          words = value.words;
        }, () => {})
        .finally(() => {
          loading = null;
          changed();
        });
    }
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
    // The suggestion for the text as it stands, shown only while the caret is at its end with nothing selected and no
    // input method is composing; whether one came, went or changed.
    function sync() {
      const text = input.value;
      if (dismissed !== text) dismissed = null;
      const end = text.length;
      const free = document.activeElement === input && !composing && dismissed === null
        && input.selectionStart === end && input.selectionEnd === end;
      const was = rest;
      rest = free ? guess(text, lines, words) : "";
      copy.hidden = !rest;
      input.classList.toggle("suggesting", Boolean(rest));
      if (rest) {
        if (!copy.isConnected) input.after(copy);
        typed.textContent = text;
        ghost.textContent = rest;
        layout();
        if (!told) {
          told = true;
          region.textContent = paI18n.t("chat.typeahead");
        }
      }
      return rest !== was;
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

    // Before the box's own keys (chat.js), so a key that takes or puts away a suggestion does nothing else.
    input.addEventListener("keydown", (event) => {
      // keyCode 229 is a key an input method took: WebKit sends the key that ends a composition after compositionend,
      // with isComposing false (MDN, Element: keydown event).
      if (!rest || event.isComposing || event.keyCode === 229 || composing) return;
      const plain = !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey;
      if (plain && (event.key === "Tab" || event.key === "ArrowRight")) {
        event.preventDefault();
        event.stopImmediatePropagation();
        // As typed, so the box's undo takes it back and its owner hears the change.
        document.execCommand("insertText", false, rest);
      } else if (event.key === "Escape") {
        event.stopImmediatePropagation();
        dismissed = input.value;
        changed();
      }
    });
    input.addEventListener("compositionstart", () => {
      composing = true;
      changed();
    });
    input.addEventListener("compositionend", () => {
      composing = false;
      changed();
    });
    // The caret moved or the focus went.
    for (const type of ["keyup", "click", "select", "blur"]) input.addEventListener(type, changed);
    input.addEventListener("focus", () => {
      read();
      changed();
    });
    input.addEventListener("scroll", () => {
      copy.scrollTop = input.scrollTop;
    });
    const sized = new ResizeObserver(layout);
    sized.observe(input);

    return {
      sync,
      height,
      // A message was sent while the box kept the focus: read again, so it is offered from now on.
      sent() {
        if (document.activeElement === input) read();
      },
      drop() {
        sized.disconnect();
        copy.remove();
      },
    };
  }

  return { attach };
})();
