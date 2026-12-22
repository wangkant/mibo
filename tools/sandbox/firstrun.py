"""The first-run suite: a new home's start screen walked in the app's real window as a person walks it (a language, a
character, a first task, a model of their own connected), then the chat it becomes and one turn with the stand-in
model. A picture of the screen at each step.

    python tools/sandbox/firstrun.py --out <folder>

The presses are the page's own buttons pressed through the window's bridge, the same on all three systems.
"""
from __future__ import annotations

import json
import sys
import time

from _suite import Suite, Window, api, scratch_home, scrub_env, stand_in_model
from package_smoke import REPLY
from window_smoke import BOX, PRESS, SET, SHOWN, START, connecting

F = "first run"


def walk(w: Window, suite: Suite, model_url: str) -> None:

    def press(selector):
        return w.until(f"{PRESS}({json.dumps(selector)})", 10) is True

    def shown(selector, seconds=20):
        return w.until(f"{SHOWN}({json.dumps(selector)})", seconds) is True

    if sys.platform == "win32":
        # The app starts as the figure alone; opening the window is what its double-click does.
        w.app.show()
    suite.check(F, "a new home opens on the start screen", shown(START, 30), w.views())
    suite.shot("1-start")
    w.js(f"{SET}('.start-language select', 'en')")
    suite.check(F, "picking English turns the screen to English",
                w.until("paI18n.lang === 'en' && document.querySelector('.chat-start h1').innerText === paI18n.t('start_screen.title')",
                        15) is True, w.js("paI18n.lang"))
    press(".start-figures .start-face:nth-child(2)")
    suite.check(F, "a press on a face puts the character on",
                w.until("document.querySelector('.start-face:nth-child(2)').getAttribute('aria-checked') === 'true'"
                        " && document.querySelector('.start-face:nth-child(2)').getAttribute('aria-busy') === 'false'", 30) is True)
    press(".chat-ideas .chat-idea")
    task = w.js("document.querySelector('.chat-ideas .chat-idea').dataset.idea")
    suite.shot("2-chosen")
    for step in connecting(model_url):
        w.until(step, 20)
    suite.shot("3-connecting")
    suite.check(F, "the model connects and the message box takes its place", shown(BOX, 90), w.views())
    suite.check(F, "the box holds the task chosen before", w.js(f"document.querySelector('{BOX}').value") == task, task)
    deadline = time.time() + 20
    while time.time() < deadline and api(w.home, "look").get("toured") is not True:
        time.sleep(0.5)
    suite.check(F, "the home is kept as set up", api(w.home, "look").get("toured") is True)
    suite.shot("4-chat")
    w.js(f"{SET}('{BOX}', 'hello')")
    w.js("document.querySelector('#chat-view .chat-composer').requestSubmit()")
    answered = w.until(f"document.querySelector('#chat-view .chat-messages').innerText.includes({json.dumps(REPLY)})", 90)
    suite.check(F, "the character answers its first message", answered is True)
    suite.shot("5-reply")
    suite.check(F, "nothing was sent to the system browser", not w.sent_to_browser, w.sent_to_browser)


def main() -> int:
    suite = Suite("firstrun", __doc__.split("\n\n")[0])
    scrub_env()
    model_url = stand_in_model()
    home = scratch_home("", lang="")
    window = Window(suite, home)
    code = window.run(lambda w: walk(w, suite, model_url))
    suite.check("window", "mibo start returns 0 once the window closes", code == 0, code)
    return suite.finish()


if __name__ == "__main__":
    sys.exit(main())
