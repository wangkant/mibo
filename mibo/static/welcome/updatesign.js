"use strict";
// A newer version, one row over Settings in the sidebar (updates.sign): a press updates, and the row says how that goes. A
// right-click, or Shift+F10, has the rest: what is new, and "Later", after which nothing is said for days. What needs more
// than a word (why it failed, what is waited for, a copy that is not updated from here) Settings › About says, where the
// press then leads (setup/about.js). app.js draws it with the rest of the sidebar. `confirm`: a dialog of the window.
window.paUpdateSign = ({ api, reread, install, folded, confirm, about }) => {
  const { el, button, anchor, fill, placeBelow, rove } = window.paKit;
  const row = document.getElementById("side-update");
  const [name, end] = row.querySelectorAll("span");
  const dot = row.querySelector(".pa-dot");
  const BUSY = new Set(["downloading", "verifying", "waiting", "installing"]);
  const OWN = new Set(["installer", "macos"]);
  const POLL_MS = 1000;
  // A version found since the page was opened: looked for soon after it, then every hour, however long it stays open.
  const FIRST_LOOK_MS = 30000;
  const LOOK_MS = 3600000;
  const say = (key, values) => paI18n.t(`app.${key}`, values);

  // Each state once; the figures only drawn.
  const heard = el("p", "setup-heard");
  heard.setAttribute("role", "status");
  row.before(heard);

  let update = null;
  let refused = "";
  let timer = null;
  const busy = () => Boolean(update.job && BUSY.has(update.job.state));

  function draw(found) {
    update = found;
    row.hidden = !(update && (update.show || busy()));
    if (row.hidden) closeMenu();
    else paint();
  }

  function paint() {
    const { job, version } = update;
    const w = paI18n.words("setup_about");
    const error = refused || (job?.state === "failed" && job.error);
    const state = busy() || job?.state === "opened"
      ? fill(w[job.state], { v: job.version, done: megabytes(job.done), total: megabytes(job.total) }) : "";
    const line = state || (error ? fill(w.errors[error] || w.errors.update_failed, { need: Math.ceil(job?.need / 1048576) }) : "");
    name.textContent = busy() ? say("updateNow") : say("newVersion", { v: version });
    end.textContent = error ? paI18n.t("schedulechat.failed") : job?.state === "downloading" && job.total ? `${Math.floor((job.done / job.total) * 100)}%` : "";
    row.dataset.run = error ? "failed" : "";
    dot.hidden = Boolean(error) || busy();
    row.dataset.tip = name.textContent;
    row.dataset.tipNote = line;
    row.title = folded() ? "" : line;
    const said = job?.state === "downloading" ? name.textContent : line;
    if (heard.textContent !== said) heard.textContent = said;
    if (busy()) timer ??= setTimeout(follow, POLL_MS);
  }
  const megabytes = (bytes) => (bytes / 1048576).toFixed(1);

  async function follow() {
    timer = null;
    try {
      update.job = (await api("runtime")).job;
    } catch {
      // Installing: the app has closed for the installer, and its window goes with it.
      return;
    }
    paint();
  }

  // The app takes the version its own check found, nothing from here.
  let asking = false;
  async function press() {
    if (asking) return;
    if (!OWN.has(update.how) || busy() || update.job || refused) {
      refused = "";
      return about();
    }
    asking = true;
    try {
      update.job = (await install()).job;
    } catch (error) {
      refused = error.message;
    }
    asking = false;
    paint();
  }

  // ---- The rest of it.
  const menu = el("div", "side-menu");
  menu.id = "update-menu";
  menu.setAttribute("role", "menu");
  menu.hidden = true;
  const items = [showNews, putOff].map((run) => {
    const item = button("side-menu-item", "", () => {
      closeMenu(true);
      run();
    });
    item.setAttribute("role", "menuitem");
    menu.append(item);
    return item;
  });
  document.body.append(menu);

  function openMenu(event) {
    event.preventDefault();
    if (busy() || !menu.hidden) return;
    items[0].textContent = paI18n.t("setup_about.notes");
    items[1].textContent = say("updateLater");
    menu.hidden = false;
    placeBelow(menu, row);
    items[0].focus();
  }
  function closeMenu(focusBack = false) {
    if (menu.hidden) return;
    menu.hidden = true;
    if (focusBack) row.focus();
  }
  async function showNews() {
    const page = anchor(update.url, "setup-link");
    page.textContent = paI18n.t("setup_about.release");
    if (await confirm({ title: paI18n.t("setup_about.notes"), text: update.news, ok: say("newVersion", { v: update.version }), more: page })) press();
  }
  async function putOff() {
    refused = "";
    await api("runtime/later", {}).catch(() => null);
    await reread();
  }

  row.addEventListener("click", press);
  row.addEventListener("contextmenu", openMenu);
  menu.addEventListener("contextmenu", (event) => event.preventDefault());
  // WebKit makes no such event of these keys.
  row.addEventListener("keydown", (event) => event.shiftKey && event.key === "F10" && openMenu(event));
  menu.addEventListener("keydown", (event) => event.key === "Tab" && closeMenu(true));
  rove(menu, () => items);
  document.addEventListener("pointerdown", (event) => !menu.contains(event.target) && closeMenu());
  window.addEventListener("resize", () => closeMenu());

  const look = () => reread().finally(() => setTimeout(look, LOOK_MS));
  setTimeout(look, FIRST_LOOK_MS);

  return { draw, closeMenu, menuOpen: () => !menu.hidden };
};
