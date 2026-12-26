"""What a step did, as the app read it (shell/words.py summary "ed"), never says its code connected to the network
when the reading found no address: code that may reach the network is still read so before it runs (code.py), and
asked as such, but no connection was seen."""
from __future__ import annotations

from mibo.shell import words
from mibo.shell.acts import Act, Reading
from mibo.text import i18n


def _reading(host: str) -> Reading:
    return Reading("python check.py", "C:\\work", [
        Act("program", "script", "it runs a script", paths=["C:\\work\\check.py"], name="check.py"),
        Act("network", "code", "its code may reach the network: it uses compile", host=host, sends=True)], [])


def test_code_with_no_address_is_said_to_have_run_and_not_to_have_connected():
    for lang in i18n.CODES:
        done = words.summary(_reading("?"), lang, "ed")
        assert done == words.t("done", lang, what=words.phrase(_reading("?").acts[0], lang, "ed")), (lang, done)
        assert words.t("computedAddress", lang) not in done, (lang, done)
    # Before it runs, the reading still says what it may do.
    assert words.t("computedAddress", "en") in words.summary(_reading("?"), "en", "card")


def test_code_with_an_address_is_said_as_read():
    assert "api.example.com" in words.summary(_reading("api.example.com"), "en", "ed")
