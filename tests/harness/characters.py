"""Characters in a test's home: one of the packs Mibo offers, kept as a download leaves it, and one the person wrote in the
app before 0.6.0, which only such a home has."""
from __future__ import annotations

from mibo.panels import look
from mibo.skills import characters
from mibo.store.appfiles import save_app_settings


def pack(home, key: str = "daxiaojie") -> characters.Pack:
    """The pack `key`, kept."""
    return characters.keep(home, key, {name: (characters.carried() / key / name).read_bytes()
                                       for name in characters.listed()[key]["files"]}, characters.OURS)


def own(workspace, name: str = "Mira", about: str = "A sleepy ginger cat.") -> None:
    """The person's own character, in use."""
    save_app_settings(workspace.desktop, custom={"name": name, "about": about})
    look.choose(workspace, look.CUSTOM)
