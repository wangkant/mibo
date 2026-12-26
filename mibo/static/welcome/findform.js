"use strict";
// What every place a find is drawn (the chat in findcard.js, the pet's card in card.js) does alike.
window.paFindForm = (() => {
  // In seconds, the largest that fits: up to a week a find's age is told, then its day.
  const DAY = 86400;
  const UNITS = [[DAY, "day"], [3600, "hour"], [60, "minute"]];

  return {
    // Which of its two forms a find takes: the picture card while it has a picture to show, else the text card.
    // `bare` is set on a find whose picture was kept but would not arrive.
    of: (find) => (find.picture && !find.bare ? "picture" : "text"),

    // When a find was published, as its source says (`published`: a time, or a day alone where no hour is known); null
    // where the source says none.
    published(find) {
      if (!find.published) return null;
      const locale = paI18n.locale;
      const now = new Date();
      const then = new Date(find.published);
      const alone = find.published.length === 10;
      const ago = Math.max(0, (alone ? Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) - then : now - then) / 1000);
      const zone = alone ? { timeZone: "UTC" } : {};
      const node = document.createElement("time");
      node.dateTime = find.published;
      node.title = alone ? then.toLocaleDateString(locale, zone) : then.toLocaleString(locale);
      if (ago < 7 * DAY) {
        const [size, unit] = UNITS.find(([size]) => alone || ago >= size) || [Infinity, "second"];
        node.textContent = new Intl.RelativeTimeFormat(locale, { numeric: "auto" }).format(-Math.floor(ago / size), unit);
      } else {
        const year = find.published.startsWith(now.getFullYear()) ? {} : { year: "numeric" };
        node.textContent = then.toLocaleDateString(locale, { month: "short", day: "numeric", ...year, ...zone });
      }
      return node;
    },
  };
})();
