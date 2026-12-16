"""The privacy page's label for a step (setup_programs.does) is said in the same form as the step's own line
(desk.do), which names no one, so neither agrees with a male or female character."""
from __future__ import annotations

import pytest

from mibo.text import i18n

# Russian labels read as nouns, as desk.do's lines do; French uses its avoir construction.
SHARED = [("ru", key) for key in ("invoke", "type", "focus", "wait", "look", "press")] + [("fr", "focus")]


@pytest.mark.parametrize("lang,key", SHARED)
def test_a_steps_label_leads_its_step_line(lang, key):
    label = i18n.t(f"setup_programs.does.{key}", lang)
    assert i18n.catalog(lang)["desk"]["do"][key].startswith(label)
