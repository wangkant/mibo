"""What the feed brings next, card by card: more of what the person takes to and less of what they turn
down, never a topic they said they do not want while anything else is left, nothing from a site whose find
opened to a sign-in until they are signed in there, a hidden source last, nothing shown twice before what is
new, something on a home that knows nothing yet, and the same order for the same seed."""
from __future__ import annotations

from itertools import pairwise

from harness.finds import Shelf

from mibo.feed import profile
from mibo.feed import reactions as feed
from mibo.web import signin

SEEDS = range(12)


def stock(shelf: Shelf, each: int = 6) -> dict[str, list]:
    """Things on three subjects from three sites each, found over the last few hours, labelled as the model's
    labelling files them (feed/labels.py)."""
    made = {"food": [], "sports": [], "tech": []}
    for n in range(each):
        made["food"].append(shelf.add(f"Braised pork recipe {n}", site=f"kitchen{n % 3}.example",
                                      text="Slow cooking at home in a cast iron pot.", hours_ago=1 + n / 3,
                                      subjects=["food"]))
        made["sports"].append(shelf.add(f"Football match recap {n}", site=f"pitch{n % 3}.example",
                                        text="Every goal of the night's football.", hours_ago=1 + n / 3,
                                        subjects=["sports"]))
        made["tech"].append(shelf.add(f"New laptop review {n}", site=f"gadget{n % 3}.example",
                                      text="A laptop and its battery, tested.", hours_ago=1 + n / 3,
                                      subjects=["gadgets"]))
    return made


def share(shelf: Shelf, things: list, first: int = 6) -> float:
    """How much of the first `first` things brought, over many seeds, is among `things`."""
    ids = {item.id for item in things}
    brought = [item.id in ids for seed in SEEDS for item in shelf.ranked(seed=seed)[:first]]
    return sum(brought) / len(brought)


def test_what_they_take_to_comes_first_and_what_they_turn_down_goes_down(noon_shelf):
    made = stock(noon_shelf, each=9)
    before = share(noon_shelf, made["food"]), share(noon_shelf, made["sports"])
    for item in made["food"][:3]:
        noon_shelf.react(item, "seen")
        noon_shelf.react(item, "like")
    for item in made["sports"][:3]:
        noon_shelf.react(item, "seen")
        noon_shelf.react(item, "skip")
    noon_shelf.learn()
    after = share(noon_shelf, made["food"]), share(noon_shelf, made["sports"])
    assert after[0] >= 0.7 and after[0] > before[0] + 0.25, (before, after)
    assert after[1] < before[1] and after[1] <= 0.05, (before, after)


def test_a_simulated_person_is_brought_more_of_what_they_like_card_by_card(noon_shelf):
    """A person with a fixed taste, as tools/recsim simulates one: they read every recipe through, glance at
    a laptop review and close it, and turn down football at once. Card by card, with the model fitted after
    each reaction, the last cards bring more recipes and less football than the first."""
    stock(noon_shelf, each=9)
    brought = []
    for card in range(14):
        item = noon_shelf.ranked(seed=card)[0]
        brought.append(item.title.split()[0])
        noon_shelf.react(item, "seen")
        if item.title.startswith("Braised"):
            noon_shelf.react(item, "open")
            noon_shelf.react(item, "read", surface="browser", play_s=240)
        elif item.title.startswith("New"):
            noon_shelf.react(item, "open")
            noon_shelf.react(item, "read", surface="browser", play_s=2)
        else:
            noon_shelf.react(item, "skip")
            noon_shelf.react(item, "end", end="quick", shown_s=1)
        noon_shelf.learn()
        noon_shelf.clock.move(1800)
    first, last = brought[:5], brought[-5:]
    assert last.count("Braised") > first.count("Braised") and "Football" not in last, brought


def test_a_topic_they_said_they_do_not_want_never_comes_before_anything_else(noon_shelf):
    """Even when it is what their reactions favour most: they took to sport and turn down every laptop
    review, then said they do not want football. While a laptop review is left, football is not brought."""
    games = [noon_shelf.add(f"Basketball finals night {n}", site="pitch0.example", text="The basketball game.")
             for n in range(4)]
    for item in games:
        noon_shelf.react(item, "seen")
        noon_shelf.react(item, "like")
    reviews = [noon_shelf.add(f"New laptop review {n}", site=f"gadget{n}.example", text="A laptop, tested.",
                         hours_ago=30) for n in range(4)]
    for item in reviews[:2]:
        noon_shelf.react(item, "seen")
        noon_shelf.react(item, "skip")
    match = noon_shelf.add("Football final tonight", site="pitch0.example", text="Every goal of the football final.",
                      hours_ago=0.1, love=3)
    noon_shelf.learn()
    assert all(noon_shelf.ranked(seed=seed)[0] == match for seed in SEEDS), "their reactions favour it first"
    profile.dislike(noon_shelf.runtime, "football", "topic", noon_shelf.clock.now, words="I do not want football")
    noon_shelf.learn()
    for seed in SEEDS:
        order = noon_shelf.ranked(seed=seed)
        assert order[-1] == match, [item.title for item in order]


def test_a_find_the_character_said_does_not_fit_is_not_lifted_before_one_it_said_fits(noon_shelf):
    """The character loves both, the one it said does not fit its owner (a page of the lowest quality, say) the
    more; its pick lifts the one that fits, and the other is never brought before it. A dozen fresher finds it
    said fit stand above both, so a pick has somewhere to lift either to."""
    for item in (item for made in stock(noon_shelf, each=4).values() for item in made):
        noon_shelf.library.change(item.id, fits=True)
    loved = noon_shelf.add("Notes from a quiet week", site="far.example", text="A week of small things.", hours_ago=30,
                      love=3)
    fitting = noon_shelf.add("More notes from a quiet week", site="far.example", text="A week of small things.",
                        hours_ago=30, love=2)
    noon_shelf.library.change(fitting.id, fits=True)
    for seed in SEEDS:
        order = [item.id for item in noon_shelf.ranked(seed=seed)]
        assert order.index(fitting.id) < order.index(loved.id), seed


def test_a_site_whose_find_opened_to_a_sign_in_waits_until_they_are_signed_in(noon_shelf):
    made = stock(noon_shelf)
    walled = made["food"][0]
    same_site = [item for item in made["food"] if item.site == walled.site and item is not walled]
    clip = noon_shelf.add("A braised pork recipe, filmed", site=walled.site, kind="video", length=300)
    noon_shelf.react(walled, "seen", surface="chat")
    noon_shelf.react(walled, "open", surface="chat")
    assert feed.walled(noon_shelf.runtime, walled)
    brought = {item.id for item in noon_shelf.ranked()}
    assert walled.id not in brought and not {item.id for item in same_site} & brought
    assert clip.id in brought, "a find of another kind from the site is not held back"
    signin.became(noon_shelf.runtime / "desktop", walled.url, "signin")
    brought = {item.id for item in noon_shelf.ranked()}
    assert {item.id for item in same_site} <= brought and walled.id not in brought


def test_a_source_they_asked_to_see_less_of_comes_last(noon_shelf):
    made = stock(noon_shelf, each=3)
    sent = [noon_shelf.add(f"Braised pork recipe, sent {n}", site=f"wire{n}.example", text="Slow cooking at home.",
                      source="kitchen-wire", hours_ago=0.2) for n in range(3)]
    noon_shelf.react(sent[0], "seen")
    noon_shelf.react(sent[0], "hide_source")
    for seed in SEEDS:
        order = noon_shelf.ranked(seed=seed)
        assert order[-2:] == sent[1:] or order[-2:] == sent[:0:-1], [item.title for item in order]
    assert len(noon_shelf.ranked()) == len(made["food"] + made["sports"] + made["tech"]) + 2


def test_a_thing_shown_once_comes_after_everything_not_shown_yet(noon_shelf):
    stock(noon_shelf, each=3)
    first = noon_shelf.ranked()[0]
    noon_shelf.react(first, "seen")
    rows = feed.ranked(noon_shelf.library, noon_shelf.events(), noon_shelf.clock.now, seed=1)
    assert rows[-1][1] == first and [shaped["seen"] for shaped, _ in rows].count(True) == 1


def test_a_home_that_knows_nothing_yet_still_brings_something(noon_shelf):
    made = stock(noon_shelf, each=3)
    every = {item.id for things in made.values() for item in things}
    assert {item.id for item in noon_shelf.ranked()} == every


def test_the_first_run_offers_samples_from_many_sites_never_two_in_a_row_from_one(noon_shelf):
    for n in range(3):
        for site in ("kitchen", "pitch", "gadget", "harbour", "garden", "studio"):
            noon_shelf.add(f"A story from the {site} number {n}", site=f"{site}.example",
                      text="A summary long enough to say what the story is about, and then some more of it.")
    shown = feed.first_round(noon_shelf.library, [], noon_shelf.clock.now, ["food"])
    sites = [row["site"] for row in shown]
    assert len(shown) == feed.FIRST_MAX and max(sites.count(site) for site in sites) <= feed.FIRST_PER_SOURCE
    assert all(a != b for a, b in pairwise(sites)), sites


def test_the_same_seed_brings_the_same_order_and_another_seed_may_explore(noon_shelf):
    made = stock(noon_shelf)
    for item in made["food"][:2]:
        noon_shelf.react(item, "seen")
        noon_shelf.react(item, "like")
    noon_shelf.learn()
    orders = [[item.id for item in noon_shelf.ranked(seed=seed)] for seed in SEEDS]
    assert orders == [[item.id for item in noon_shelf.ranked(seed=seed)] for seed in SEEDS]
    assert len({tuple(order) for order in orders}) > 1
