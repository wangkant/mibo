"use strict";
// The avatars in an agent's menu (sideagents.js): five to change to with one press and, behind the arrow, every kind of
// work in the colour chosen above them. What is offered is the app's choice (engine/agentlooks.py), never one that
// another agent has. `placed()`: the menu grew or shrank; `changed()`: the list is read again; `done()`: the menu closes.
window.paAgentPick = ({ api, placed, changed, done }) => {
  const { I, el, button, iconButton, svg, mark } = window.paKit;
  const { colours, swatch } = window.paAgentLooks;
  const say = (key) => paI18n.t(`agents.looks.${key}`);
  const NEAR = 5;
  let agent = null,
    whole = false;

  const picture = (role) => {
    const node = button("agent-pick-one", "", () => wear(node.look, true));
    node.setAttribute("role", role);
    node.append(el("span", "agent-mark"));
    return node;
  };
  const few = el("div", "agent-pick-few");
  const near = Array.from({ length: NEAR }, () => picture("menuitem"));
  const more = iconButton("agent-pick-more", I.right, "", () => show(true));
  more.setAttribute("role", "menuitem");
  few.append(...near, more);

  const all = el("div", "agent-pick-all");
  const back = button("side-menu-item", "", () => show(false));
  back.setAttribute("role", "menuitem");
  back.append(svg(I.left, ""), el("span"));
  const row = el("div", "agent-pick-colours");
  const paints = colours.map((colour) => {
    const node = button("agent-pick-colour", "", () => wear({ colour }, false));
    node.setAttribute("role", "menuitemradio");
    node.style.backgroundColor = swatch(colour);
    node.append(svg(I.seen, ""));
    row.append(node);
    return node;
  });
  const grid = el("div", "agent-pick-kinds");
  let kinds = [];
  all.append(back, row, grid);

  function paint(node, look, chosen = null) {
    node.look = look;
    node.title = [say(`kinds.${look.kind}`), say(`colours.${look.colour}`), say(`finishes.${look.finish}`)].join(" · ");
    node.setAttribute("aria-label", node.title);
    if (chosen !== null) node.setAttribute("aria-checked", String(chosen));
    mark({ look }, node.firstChild);
  }
  async function load() {
    const { id } = agent;
    const offered = await api(`agents/looks?id=${encodeURIComponent(id)}`).catch(() => null);
    if (!offered || agent?.id !== id) return;
    near.forEach((node, index) => paint(node, offered.near[index]));
    if (!kinds.length) grid.append(...(kinds = offered.all.map(() => picture("menuitemradio"))));
    kinds.forEach((node, index) => paint(node, offered.all[index], offered.all[index].kind === offered.own.kind));
    paints.forEach((node, index) => {
      node.title = say(`colours.${colours[index]}`);
      node.setAttribute("aria-label", node.title);
      node.setAttribute("aria-checked", String(colours[index] === offered.own.colour));
    });
    few.classList.add("ready");
  }
  // A picture is the choice made; a colour may be one of several tried.
  async function wear(look, chosen) {
    const { id } = agent;
    if (chosen) done();
    // Refused where the agent was deleted meanwhile: the list read again shows it.
    await api("agents/look", { id, ...look }).catch(() => {});
    await changed();
    if (!chosen && agent?.id === id) await load();
  }
  function show(every) {
    whole = every;
    few.hidden = every;
    all.hidden = !every;
    placed();
    (every ? kinds.find((node) => node.getAttribute("aria-checked") === "true") : more).focus();
  }

  return {
    nodes: [few, all],
    whole: () => whole,
    items: () => (whole ? [back, ...paints, ...kinds] : few.classList.contains("ready") ? [...near, more] : []),
    open(shown) {
      agent = shown;
      whole = few.hidden = false;
      all.hidden = true;
      few.classList.remove("ready");
      few.setAttribute("aria-label", say("title"));
      few.setAttribute("role", "group");
      back.querySelector("span").textContent = say("title");
      more.title = say("all");
      more.setAttribute("aria-label", more.title);
      load();
    },
  };
};
