"""What the READMEs show and link to is there: each picture and file of the checkout they name, each heading an address
in the page leads to, the rules Settings' Learn more opens in each language, and no picture under docs/readme that
nothing shows."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from mibo.text import i18n

ROOT = Path(__file__).resolve().parents[3]
PICTURES = ROOT / "docs" / "readme"
READMES = [ROOT / "README.md", ROOT / "README.zh-CN.md", *sorted(PICTURES.glob("README.*.md"))]
RULES = [ROOT / "docs" / "RULES.md", *sorted(PICTURES.glob("RULES.*.md"))]
# The package's page is made from README.md, away from the checkout: its pictures and files come from main by address.
RAW, BLOB = "https://raw.githubusercontent.com/wangkant/mibo/main/", "https://github.com/wangkant/mibo/blob/main/"
# What the package pages of released versions (0.4.2 to 0.5.0) show from main.
RELEASED = {"mibo-en.svg", "features-en.svg", "characters.webp"}
LINK = re.compile(r'(?:src|srcset|href)="([^"]+)"|\]\(([^)\s]+)\)')


def _links(readme: Path) -> list[str]:
    return [a or b for a, b in LINK.findall(readme.read_text(encoding="utf-8"))]


def _file(readme: Path, link: str) -> Path | None:
    """The file of the checkout a link names; None for an address elsewhere or in the page."""
    if link.startswith((RAW, BLOB)):
        return ROOT / link.removeprefix(RAW).removeprefix(BLOB)
    return None if re.match(r"[a-z]+:|#", link) else (readme.parent / link).resolve()


def _headings(readme: Path) -> set[str]:
    """GitHub's address of each heading: small letters, its punctuation left out, its spaces as hyphens."""
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
            for title in re.findall(r"^#+ (.+)$", readme.read_text(encoding="utf-8"), re.MULTILINE)}


@pytest.mark.parametrize("readme", READMES, ids=lambda path: path.name)
def test_every_file_and_heading_a_readme_leads_to_is_there(readme):
    links = _links(readme)
    named = {link: file for link in links if (file := _file(readme, link))}
    assert named and [link for link, file in named.items() if not file.is_file()] == []
    headings = _headings(readme)
    assert [link for link in links if link.startswith("#") and link[1:] not in headings] == []


def test_learn_more_in_settings_opens_the_rules_in_each_language():
    opened = [ROOT / i18n.t("setup_privacy.learnAt", code) for code in i18n.CODES]
    assert sorted(opened) == sorted(RULES)


def test_the_rules_hold_the_same_parts_in_every_language():
    def parts(path: Path) -> list[str]:
        """The marks its lines begin with: headings, rows, points and plain lines."""
        return [re.match(r"(#+ |\||- |)", line).group(0) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [path.name for path in RULES if parts(path) != parts(RULES[0])] == []


def test_the_package_page_takes_its_pictures_and_files_by_address():
    links = _links(READMES[0])
    assert links and [link for link in links if not link.startswith(("https://", "#"))] == []


def test_every_picture_is_shown_by_a_readme_or_a_released_package_page():
    shown = {file.name for readme in READMES for link in _links(readme) if (file := _file(readme, link))}
    kept = {path.name for path in PICTURES.iterdir() if path.suffix != ".md"}
    assert kept - shown - RELEASED == set() and kept >= RELEASED
