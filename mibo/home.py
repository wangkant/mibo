"""Where a deployment lives, decided before any setting is read."""
from __future__ import annotations

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
# Where `-m mibo` is started from too: Python looks for modules in the current folder first, and the one the app was
# started in may hold a file by a module's name.
CHECKOUT = PACKAGE_DIR.parent


def is_checkout(path: Path = CHECKOUT) -> bool:
    """A source checkout carries pyproject.toml and the seed data beside the package."""
    return ((path / "pyproject.toml").is_file() and (path / "data").is_dir()
            and (path / "mibo").is_dir())


def resource(*parts: str) -> Path:
    """A file shipped with mibo: the tracked file in a checkout, else
    its copy under mibo/_bundled."""
    if is_checkout():
        return CHECKOUT.joinpath(*parts)
    return PACKAGE_DIR.joinpath("_bundled", *parts)


def default_home() -> Path:
    return Path.home() / "mibo"


def has_settings(path: Path) -> bool:
    return any((path / name).is_file() for name in ("settings.json", ".env"))


def looks_like_home(path: Path) -> bool:
    # A stray data/ folder is not enough: that would claim most project folders.
    return is_checkout(path) or (has_settings(path) and (path / "persona.txt").is_file())


def find_home() -> Path:
    """AGENT_HOME, else this checkout, else ~/mibo. A home in the cwd is taken only while ~/mibo has no settings: a folder
    that came from elsewhere may hold its maker's, with permissions already given."""
    configured = os.getenv("AGENT_HOME", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    if is_checkout():
        return CHECKOUT
    cwd, usual = Path.cwd().resolve(), default_home()
    return cwd if looks_like_home(cwd) and not has_settings(usual) else usual

