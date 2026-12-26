"use strict";
// What the person did not type into a chat's box, as stretches kept true while the words round them change: the app tells
// them from what was typed (safety/crossing.py PASTED). Pasted or dropped: several lines, or one line that is a sentence of
// its own beside what they typed or that holds an address or a link among other words; a word, a name or an address pasted by
// itself into their own sentence is theirs, and so is a line that is all of their message. Another file that puts material in
// the box (a page's selection, the clipboard) says so with follow("quote"), whatever its length; any other change is typing.
window.paPasted = (() => {
  const FROM = new Set(["insertFromPaste", "insertFromDrop"]);
  const BACK = new Set(["historyUndo", "historyRedo"]);
  // The least words of a sentence with its end mark, and of a line that stands by itself with none, which a name, a title or
  // an address seldom has; and how many of the box's earlier states an undo finds again [own choice, each].
  const SENTENCE = 5,
    LINE = 8,
    STATES = 300;
  const LINKS = /[\w+.-]+:\/\/\S+|[\w+.-]+@[\w.-]+|(?:[\w-]+\.)+[a-z]{2,}\/\S*/gi;
  const ENDS = /[.!?\u2026](?=["'\u201d\u2019)\]\s]|$)|[\u3002\uff01\uff1f]/;
  const STARTS = /(?:^|[\n\u3002\uff01\uff1f]|[.!?\u2026:]\s)\s*$/;
  const boxes = new WeakMap();

  // Whether words pasted between `before` and `after` are material of their own.
  function material(words, before, after) {
    if (words.trim().includes("\n")) return true;
    if (!before.trim() && !after.trim()) return false;
    const rest = words.replace(LINKS, " ");
    const count = [...new Intl.Segmenter(undefined, { granularity: "word" }).segment(rest)].filter((one) => one.isWordLike).length;
    return (rest !== words && count > 0) || (count >= SENTENCE && ENDS.test(words.trim())) ||
      (count >= LINE && STARTS.test(before) && /^\s*(?:\n|$)/.test(after));
  }

  // `input`: the textarea. Its listener comes before the chat's own, so what a message takes is true at once.
  function attach(input) {
    // `spans`: [start, end, whether it is material whatever its shape].
    let text = "",
      spans = [];
    const states = new Map();
    // The box changed: its words before and after differ in one stretch.
    function follow(type = "") {
      const now = input.value;
      if (now === text) return;
      const most = Math.min(now.length, text.length);
      let head = 0;
      while (head < most && now[head] === text[head]) head += 1;
      let tail = 0;
      while (tail < most - head && now.at(-1 - tail) === text.at(-1 - tail)) tail += 1;
      const was = text.length - tail,
        end = now.length - tail,
        by = now.length - text.length;
      spans = spans.flatMap(([from, to, sure]) => {
        if (to <= head) return [[from, to, sure]];
        if (from >= was) return [[from + by, to + by, sure]];
        // Cut short by the change, or changed inside, where what is typed stays the stretch's.
        if (from < head) return [[from, to > was ? to + by : head, sure]];
        return to > was ? [[end, to + by, sure]] : [];
      });
      if ((FROM.has(type) || type === "quote") && now.slice(head, end).trim())
        spans = [...spans.filter(([from, to]) => to <= head || from >= end), [head, end, type === "quote"]].sort((a, b) => a[0] - b[0]);
      if (BACK.has(type) && states.has(now)) spans = states.get(now);
      text = now;
      states.delete(now);
      states.set(now, spans);
      if (states.size > STATES) states.delete(states.keys().next().value);
    }
    input.addEventListener("input", (event) => follow(event.inputType));
    // As the app counts characters: code points, one for a pair of UTF-16 units.
    const points = (at) => Array.from(text.slice(0, at)).length;
    const units = (at) => Array.from(text).slice(0, at).join("").length;
    const counts = ([from, to, sure]) => sure || material(text.slice(from, to), text.slice(0, from), text.slice(to));
    const kept = {
      follow,
      spans() {
        follow();
        return spans.filter(counts).map(([from, to]) => [points(from), points(to)]);
      },
      // Which of `kept` do not count in the message as it stands, by their numbers.
      loose() {
        follow();
        return spans.flatMap((span, n) => counts(span) ? [] : [n]);
      },
      // Every stretch, a line that is all of the box too, for another box these words go on in.
      kept() {
        follow();
        return spans.map(([from, to, sure]) => [points(from), points(to), sure]);
      },
      // A message's words back in the box, with its stretches.
      put(those = []) {
        follow();
        spans = those.map(([from, to, sure = true]) => [units(from), units(to), sure]);
      },
    };
    boxes.set(input, kept);
    return kept;
  }

  return { attach, of: (input) => boxes.get(input) };
})();
