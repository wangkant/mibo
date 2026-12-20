"""What the character has seen, kept for the home page and the days."""
from __future__ import annotations

import json
import time
from dataclasses import asdict

from mibo.feed import reactions as feed
from mibo.feed import taste
from mibo.store import library as library_module
from mibo.store.library import BROWSED, DISMISSED, KEPT, Item, Library, item_id

NOW = 1_800_000_000
DAY = 86400


def test_an_item_is_kept_once_and_the_owner_s_choice_outlives_a_second_visit(tmp_path):
    library = Library(tmp_path)
    first = library.add(Item(url="https://example.test/v/1", site="Example", kind="video", title="One",
                             fits=True, seen_at=NOW))
    assert first.id == item_id("https://example.test/v/1")
    library.change(first.id, state=KEPT, told=True)
    library.add(Item(url=first.url, site="Example", kind="video", title="One, renamed", seen_at=NOW + 5))
    again = Library(tmp_path).get(first.id)
    assert (again.title, again.state, again.told) == ("One, renamed", KEPT, True)
    assert len(library.items()) == 1


def test_a_card_holds_public_facts_and_no_path(tmp_path):
    library = Library(tmp_path)
    item = library.add(Item(url="https://example.test/v/1", site="Example", kind="video", title="One",
                            author="Kim", length=95, description="  a   short\n description ",
                            embed="https://player.example.test/1", seen_at=NOW))
    assert library.save_picture(item.id, b"x" * 10) == f"{item.id}.jpg"
    library.change(item.id)
    item.picture = f"{item.id}.jpg"
    library.add(item)
    card = library.get(item.id).card()
    assert card == {"kind": "video", "title": "One", "site": "Example", "author": "Kim", "length": 95,
                    "picture": f"/api/library/picture/{item.id}", "embed": "https://player.example.test/1",
                    "url": "https://example.test/v/1", "excerpt": "a short description", "readable": False}
    assert library.picture_path(item.id).read_bytes() == b"x" * 10
    assert library.picture_path("missing") is None
    assert library.save_picture(item.id, b"x" * 300_000) == "", "a cover is kept small"


def test_an_unknown_kind_is_a_page(tmp_path):
    library = Library(tmp_path)
    library.add(Item(url="https://example.test/x", kind="hologram", seen_at=NOW))
    assert [item.kind for item in Library(tmp_path).items()] == ["page"]


def test_a_row_holding_fields_a_walk_wrote_still_loads(tmp_path):
    library = Library(tmp_path)
    item = Item(url="https://example.test/v/1", site="Example", title="One", seen_at=NOW, state=KEPT)
    ident = item_id(item.url)
    saved = {**asdict(item), "id": ident, "outing": "Example", "wonder": "sailing boats"}
    with library.db.write() as conn:
        conn.execute("INSERT INTO library VALUES (?,?,?,?,?,?)",
                     (ident, NOW, KEPT, "", "", json.dumps(saved)))
    again = Library(tmp_path)
    assert (again.get(ident).title, again.get(ident).state) == ("One", KEPT)
    assert [found.id for found in again.items()] == [ident]
    assert again.drop(lambda found: found.id == ident) == [ident] and again.items() == []


def test_a_find_nobody_kept_or_took_up_retires_with_its_cover_and_the_rest_stay(tmp_path, monkeypatch):
    monkeypatch.setattr(taste, "fit", lambda runtime, soon=False: None)
    library = Library(tmp_path)
    now = int(time.time())

    def find(name: str, days_ago: float, **values) -> Item:
        item = library.add(Item(url=f"https://example.test/{name}", title=name, seen_at=now - int(days_ago * DAY),
                                **values))
        item.picture = library.save_picture(item.id, b"cover")
        return library.change(item.id, picture=item.picture)

    stale, kept, fresh, opened = find("stale", 40), find("kept", 40), find("fresh", 1), find("opened", 40)
    # The person's own reading, which has its own keeping (web/browsed.py).
    find("read", 40, via=BROWSED)
    library.change(kept.id, state=KEPT)
    feed.remember(tmp_path, opened, "open", now - 2 * DAY)
    library.compact()
    assert sorted(item.title for item in Library(tmp_path).items()) == ["fresh", "kept", "opened", "read"]
    assert not (library.pictures / stale.picture).exists() and (library.pictures / fresh.picture).exists()


def test_past_the_limit_the_dismissed_go_first_then_what_was_shown_and_never_taken_up(tmp_path, monkeypatch):
    library = Library(tmp_path)
    now = int(time.time())
    made = {name: library.add(Item(url=f"https://example.test/{name}", title=name, seen_at=now - n * 60))
            for n, name in enumerate(["unshown", "shown", "dismissed", "kept"])}
    library.change(made["dismissed"].id, state=DISMISSED)
    library.change(made["kept"].id, state=KEPT)
    feed.remember(tmp_path, made["shown"], "seen", now)
    monkeypatch.setattr(library_module, "ITEMS_MAX", 3)
    library.compact()
    assert sorted(item.title for item in library.items()) == ["kept", "shown", "unshown"]
    monkeypatch.setattr(library_module, "ITEMS_MAX", 1)
    library.compact()
    assert [item.title for item in library.items()] == ["kept"], "a kept one never goes"
