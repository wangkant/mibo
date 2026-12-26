"""The chat's scripts as files: chat.js is the view, and the composer, sending, the questions and the looks are a
file each (chatcompose.js, chatsend.js, chatask.js, chatpoll.js, chatdraft.js) that chat.js makes once per view. Read as text: the
page loads each before the chat that makes it, each registers its one global, and what they share of the chat as it
stands is the one object each reads as it uses it, never a value handed over or copied out."""
from __future__ import annotations

import re
from pathlib import Path

import mibo

STATIC = Path(mibo.__file__).parent / "static" / "welcome"
CHAT = "chat.js"
PIECES = {"chatcompose.js": "paChatCompose", "chatsend.js": "paChatSend", "chatask.js": "paChatAsk", "chatdraft.js": "paChatDraft",
          "chatpoll.js": "paChatPoll"}
GLOBAL = re.compile(r"\bwindow\.(pa\w+)\s*=(?!=)")
NAME = r"[A-Za-z_$][\w$]*"


def _code(name: str) -> str:
    """A script's text with its comments taken out."""
    return re.sub(r"(?m)^\s*//.*$", "", (STATIC / name).read_text(encoding="utf-8"))


def _made_with(code: str, made: str) -> str:
    """What chat.js makes a piece with: the text between the brackets of its one `window.<global>.create(`."""
    start = code.index(f"window.{made}.create(") + len(f"window.{made}.create(")
    depth, at = 1, start
    while depth:
        depth += {"(": 1, ")": -1}.get(code[at], 0)
        at += 1
    return code[start:at - 1]


def test_the_page_loads_each_piece_after_the_kit_and_before_the_chat_that_makes_it():
    loaded = re.findall(r'<script src="/assets/([\w./-]+\.js)" defer></script>',
                        (STATIC / "app.html").read_text(encoding="utf-8"))
    for name in PIECES:
        assert loaded.count(name) == 1, name
        # A piece takes the kit as it loads; the chat is made as soon as app.js runs.
        assert loaded.index("kit.js") < loaded.index(name) < loaded.index(CHAT) < loaded.index("app.js"), name


def test_each_piece_registers_its_one_global_and_the_chat_makes_it_once():
    assert GLOBAL.findall(_code(CHAT)) == ["paChat"]
    for name, made in PIECES.items():
        assert GLOBAL.findall(_code(name)) == [made], name
        assert _code(CHAT).count(f"window.{made}.create(") == 1, name


def test_the_chat_hands_a_piece_the_shared_object_and_nothing_it_sets_again():
    code = _code(CHAT)
    # A `let` handed over is a copy of its value then: the piece would never see it change.
    rebound = {name for statement in re.findall(r"(?m)^ {4}let\s+([^;]+);", code)
               for name in re.findall(rf"(?:^|,)\s*({NAME})\s*=", statement)}
    assert rebound
    for name, made in PIECES.items():
        handed = set(re.findall(NAME, _made_with(code, made)))
        assert "view" in handed, name
        assert handed & rebound == set(), name
        # Nor a member of the shared object, or all of them spread out, which is as much a copy.
        assert re.findall(r"(?:\.\.\.)?\bview\b\.?", _made_with(code, made)) == ["view"], name


def test_no_script_copies_a_member_out_of_the_shared_object():
    # `const { sending } = view` holds what it was at that moment for good.
    copied = [name for name in (CHAT, *PIECES) if re.search(r"\}\s*=\s*view\b", _code(name))]
    assert copied == []
    # So does `const tag = view.tag` as a view is made: at that level a member is read only by a function.
    made = [f"{name}: {part}" for name in (CHAT, *PIECES)
            for part in re.split(r"(?m)^(?= {4}\S)", _code(name))[1:] if re.search(r"\bview\.", part)]
    assert made and [part for part in made if not re.search(r"=>|\bfunction\b", re.split(r"\bview\.", part)[0])] == []
