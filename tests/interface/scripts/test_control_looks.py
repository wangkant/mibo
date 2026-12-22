"""The shared controls (controls.css) against the tokens (tokens.css), in light and in dark: each control family drawn
on the app's page takes its colours, edges, corners and shadows from the tokens of the scheme the page is in."""
from __future__ import annotations

import pytest
from harness.page import measured

pytestmark = pytest.mark.browser

# Per control: its markup (tag, classes, attributes) and each computed property with the token it must equal.
CONTROLS = {
    "primary": ("button", "pa-btn pa-btn-primary", {}, {
        "background-color": "--pa-primary", "color": "--pa-on-primary", "box-shadow": "--pa-shadow-raise",
        "border-top-left-radius": "--pa-r-sm"}),
    "settings primary": ("button", "setup-button setup-button-primary", {}, {
        "background-color": "--pa-primary", "color": "--pa-on-primary"}),
    "secondary": ("button", "pa-btn pa-btn-secondary", {}, {
        "background-color": "--pa-surface", "border-top-color": "--pa-line-strong", "color": "--pa-text",
        "box-shadow": "--pa-shadow-raise"}),
    "ghost": ("button", "pa-btn pa-btn-ghost", {}, {"color": "--pa-muted"}),
    "link": ("button", "pa-btn pa-btn-link", {}, {"color": "--pa-accent"}),
    "field": ("input", "pa-input", {}, {
        "background-color": "--pa-surface", "border-top-color": "--pa-line-strong", "color": "--pa-ink",
        "box-shadow": "--pa-shadow-inset", "border-top-left-radius": "--pa-r-sm"}),
    "invalid field": ("input", "setup-input", {"aria-invalid": "true"}, {"border-top-color": "--pa-error"}),
    "select": ("select", "pa-select", {}, {
        "background-color": "--pa-surface", "border-top-color": "--pa-line-strong", "color": "--pa-ink"}),
    "switch": ("input", "pa-switch", {"type": "checkbox"}, {"background-color": "--pa-n300"}),
    "switch on": ("input", "setup-switch", {"type": "checkbox", "checked": ""}, {"background-color": "--pa-accent"}),
    "check on": ("input", "pa-check", {"type": "checkbox", "checked": ""}, {
        "background-color": "--pa-accent", "border-top-color": "--pa-accent"}),
    "menu": ("div", "side-menu", {}, {
        "background-color": "--pa-surface", "border-top-color": "--pa-line", "box-shadow": "--pa-shadow-pop",
        "border-top-left-radius": "--pa-r-md"}),
    "menu item": ("button", "side-menu-item", {}, {"color": "--pa-text"}),
    "dialog": ("dialog", "confirm", {}, {
        "background-color": "--pa-surface", "border-top-color": "--pa-line", "box-shadow": "--pa-shadow-pop",
        "border-top-left-radius": "--pa-r-lg"}),
}
# Each control drawn on the page beside a bare element given the token, so both are read as the engine computes them.
DRAWN = """
(controls) => {
  const seen = {};
  for (const [name, [tag, cls, attrs, props]] of Object.entries(controls)) {
    const node = document.createElement(tag);
    node.className = cls;
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if ("checked" in attrs) node.checked = true;
    document.body.append(node);
    for (const [prop, token] of Object.entries(props)) {
      const bare = document.createElement("div");
      bare.style.setProperty(prop, `var(${token})`);
      document.body.append(bare);
      seen[`${name} ${prop}`] = [getComputedStyle(node).getPropertyValue(prop), getComputedStyle(bare).getPropertyValue(prop)];
      bare.remove();
    }
    node.remove();
  }
  return seen;
}
"""


def test_every_shared_control_takes_the_tokens_of_the_scheme_in_light_and_in_dark(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    schemes = {}
    for scheme in ("light", "dark"):
        page.page.emulate_media(color_scheme=scheme)
        schemes[scheme] = page.page.evaluate(DRAWN, CONTROLS)
        drifted = {key: pair for key, pair in schemes[scheme].items() if pair[0] != pair[1]}
        assert drifted == {}, scheme
    # The dark tokens are the ones read: every colour and shadow changes with the scheme but a field's inner shade,
    # which tokens.css keeps the same in both; the corners stay.
    same = {key for key in schemes["light"] if schemes["light"][key] == schemes["dark"][key]}
    assert same == {key for key in schemes["light"] if "radius" in key} | {"field box-shadow"}
    assert page.errors == []
