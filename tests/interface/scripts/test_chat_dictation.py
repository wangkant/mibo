"""The microphone beside Send (voice.js): shown only while a recognizer is there; a press records and shows the level,
the next press stops, and the words heard go into the box at the caret as one edit an undo takes back, with nothing sent;
Esc or the cancel button throws the recording away, or the words on their way with the provider's request, and the first
Esc is the dictation's alone (Claude Code): a reply on its way is stopped by the next, an edit left; an Esc an input
method takes throws nothing away; a refused microphone and a failed transcription are said under the box; a local model
not yet downloaded is prepared at the first press, its step and time shown. The microphone is a tone the page makes (a
MediaStream of an oscillator), the recognizer the scripted model's /audio/transcriptions or faster-whisper as a
stand-in (harness/speech.py). The route is tests/interface/page_chat/test_dictation.py."""
from __future__ import annotations

import threading

import pytest
from harness import speech as whisper
from harness.model import fail, hang, held, say
from harness.page import measured
from harness.wait import until

from mibo.model import speech
from mibo.store import settingsfile

pytestmark = pytest.mark.browser

# The person's microphone: a tone, or the refusal `window.micRefused` names.
MIC = """
navigator.mediaDevices.getUserMedia = async () => {
  if (window.micRefused) throw new DOMException("refused", window.micRefused);
  const context = new AudioContext();
  const tone = context.createOscillator();
  const out = context.createMediaStreamDestination();
  tone.connect(out);
  tone.start();
  window.micTracks = [...(window.micTracks || []), ...out.stream.getTracks()];
  return out.stream;
};
// While `window.held`, a recording sent waits for `window.release()`; `window.fetched` the addresses asked, in order.
const sent = window.fetch;
window.fetched = [];
window.fetch = (url, init) => (window.fetched.push(String(url)), String(url).endsWith("/api/speech") && window.held
  ? new Promise((done) => { window.release = () => done(sent(url, init)); }) : sent(url, init));
"""


@pytest.fixture(autouse=True)
def nothing_installed(monkeypatch):
    monkeypatch.setattr(speech, "installed", lambda: False)


def _chat(app, browser, recognizer: bool = True):
    if recognizer:
        settingsfile.write(app.home, {"TRANSCRIPTION_MODEL": "whisper-x"})
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, before=MIC)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


# The key an input method takes, as WebKit sends it once the composition has ended: isComposing false, keyCode 229.
_TAKEN = """(node, key) => node.dispatchEvent(new KeyboardEvent("keydown",
  { key, keyCode: 229, bubbles: true, cancelable: true }))"""


def _recorded(p) -> None:
    """A press on the microphone, and the tone recorded until its level shows."""
    p.locator(".chat-mic:visible").click()
    p.locator(".chat-voice[data-phase=recording]:visible").wait_for()
    p.wait_for_function(
        "() => [...document.querySelectorAll('.chat-wave i')].some((bar) => bar.style.transform === 'scaleY(1)')")


def test_the_microphone_shows_only_while_a_recognizer_is_there(app, browser):
    page = _chat(app, browser, recognizer=False)
    assert page.page.locator(".chat-mic:visible").count() == 0
    settingsfile.write(app.home, {"TRANSCRIPTION_MODEL": "whisper-x"})
    page.reload()
    mic = page.page.locator(".chat-mic:visible")
    assert mic.get_attribute("aria-label") == page.page.evaluate("() => paI18n.words('voice').start")
    assert page.errors == []


@pytest.mark.parametrize("typed,heard,then", [
    ("Remind me", "to water the plants.", "Remind me to water the plants."),
    ("提醒我", "浇花", "提醒我浇花"),
])
def test_what_is_said_goes_into_the_box_as_one_edit_an_undo_takes_back(app, model, browser, typed, heard, then):
    page = _chat(app, browser)
    p = page.page
    words = p.evaluate("() => paI18n.words('voice')")
    box = p.locator(".chat-input:visible")
    box.fill(typed)
    _recorded(p)
    # While it records: the level, the time, a way to cancel, and the press that stops.
    assert p.locator(".chat-wave:visible").count() == 1 and p.locator(".chat-voice-cancel:visible").count() == 1
    assert p.locator(".chat-mic:visible").get_attribute("aria-label") == words["stop"]
    model.hears(heard)
    p.locator(".chat-mic:visible").click()
    p.wait_for_function("([box, then]) => box.value === then", arg=[box.element_handle(), then])
    p.locator(".chat-voice[data-phase=idle]:visible").wait_for()
    (asked,) = model.asked("transcription")
    assert asked["model"] == "whisper-x" and 0 < speech.seconds(asked["audio"]) < speech.MAX_SECONDS
    # Nothing was sent, and the caret is after the words.
    assert model.asked() == [] and box.evaluate("(node) => node.selectionStart === node.value.length")
    box.press("ControlOrMeta+z")
    assert box.input_value() == typed
    assert page.errors == []


def test_esc_or_the_cancel_button_throws_the_recording_away(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    box.fill("Remind me")
    _recorded(p)
    p.keyboard.press("Escape")
    p.locator(".chat-voice[data-phase=idle]:visible").wait_for()
    _recorded(p)
    p.locator(".chat-voice-cancel:visible").click()
    p.locator(".chat-voice[data-phase=idle]:visible").wait_for()
    assert p.locator(".chat-wave:visible").count() == 0
    page.settle()
    assert box.input_value() == "Remind me" and model.asked("transcription") == []
    assert page.errors == []


def test_another_chat_in_front_ends_the_recording_and_the_words_on_their_way_go_nowhere(app, model, browser):
    app.post("/api/agents", {"name": "Reviewer", "task": "Read what they paste."}, own_page=True)
    page = _chat(app, browser)
    p = page.page
    main = p.locator(".chat-input:visible")
    main.fill("Remind me")
    phase = "() => document.querySelector('.chat-voice').dataset.phase"
    _recorded(p)
    p.locator(".side-agent .side-chat-open").click()
    p.wait_for_function(f"() => ({phase})() === 'idle'")
    assert p.evaluate("() => window.micTracks.every((track) => track.readyState === 'ended')")
    assert model.asked("transcription") == []
    p.locator("#side-main").click()
    _recorded(p)
    p.evaluate("() => { window.held = true; }")
    model.hears("to water the plants.")
    p.locator(".chat-mic:visible").click()
    p.wait_for_function("() => typeof window.release === 'function'")
    p.locator(".side-agent .side-chat-open").click()
    agent = p.locator(".chat-input:visible")
    agent.focus()
    p.evaluate("() => window.release()")
    p.wait_for_function(f"() => ({phase})() === 'idle'")
    page.settle()
    # Neither the chat in front nor the one it was said for takes words said for a box out of sight.
    assert agent.input_value() == "" and len(model.asked("transcription")) == 1
    p.locator("#side-main").click()
    assert p.locator(".chat-input:visible").input_value() == "Remind me"
    assert page.errors == []


def test_a_refused_microphone_or_a_failed_transcription_is_said_under_the_box(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    words = p.evaluate("() => paI18n.words('voice')")
    hint = p.locator(".chat-hint.flash:visible")
    p.evaluate("() => { window.micRefused = 'NotAllowedError'; }")
    p.locator(".chat-mic:visible").click()
    hint.wait_for()
    assert hint.inner_text() == words["denied"] and model.asked("transcription") == []
    p.evaluate("() => { window.micRefused = ''; }")
    model.hears(fail(500))
    box = p.locator(".chat-input:visible")
    box.fill("Remind me")
    _recorded(p)
    p.locator(".chat-mic:visible").click()
    p.wait_for_function("(failed) => document.querySelector('.chat-hint.flash')?.textContent === failed",
                        arg=words["failed"])
    assert box.input_value() == "Remind me" and len(model.asked("transcription")) == 1
    assert page.errors == []


def test_the_first_esc_cancels_the_dictation_and_the_next_stops_the_reply(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    gate = threading.Event()
    model.script(held(gate, say("Low tide at six.")))
    box = p.locator(".chat-input:visible")
    box.fill("When is low tide?")
    box.press("Enter")
    p.locator(".chat-send.stopping").wait_for()
    _recorded(p)
    stopped = "() => window.fetched.some((url) => url.endsWith('/api/chat/stop'))"
    # The stop is asked for within the key's own handling, when at all.
    box.press("Escape")
    assert p.locator(".chat-voice").get_attribute("data-phase") == "idle" and not p.evaluate(stopped)
    assert p.locator(".chat-send.stopping").count() == 1 and model.asked("transcription") == []
    box.press("Escape")
    p.wait_for_function("() => window.fetched.some((url) => url.endsWith('/api/chat/stop'))")
    p.locator(".chat-send.stopping").wait_for(state="detached")
    gate.set()
    assert page.errors == []


def test_the_first_esc_while_a_message_is_edited_cancels_the_dictation_and_the_next_the_edit(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    model.script(say("Low tide at six."))
    box.fill("When is low tide?")
    box.press("Enter")
    p.get_by_text("Low tide at six.").wait_for()
    p.locator(".chat-messages .me > .msg-edit").wait_for(state="attached")
    box.press("ArrowUp")
    p.locator(".chat-composer-edit:visible").wait_for()
    _recorded(p)
    box.press("Escape")
    p.locator(".chat-voice[data-phase=idle]:visible").wait_for()
    assert p.locator(".chat-composer-edit").is_visible() and box.input_value() == "When is low tide?"
    box.press("Escape")
    p.locator(".chat-composer-edit").wait_for(state="hidden")
    assert box.input_value() == "" and model.asked("transcription") == [] and page.errors == []


def test_an_esc_an_input_method_takes_throws_no_recording_away(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    _recorded(p)
    box.evaluate(_TAKEN, "Escape")
    page.settle()
    assert p.locator(".chat-voice").get_attribute("data-phase") == "recording"
    box.press("Escape")
    p.locator(".chat-voice[data-phase=idle]:visible").wait_for()
    assert model.asked("transcription") == [] and page.errors == []


def test_esc_while_the_words_are_on_their_way_cancels_the_providers_request(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    box.fill("Remind me")
    model.hears(hang(), "to water the plants.")
    _recorded(p)
    p.locator(".chat-mic:visible").click()
    until(lambda: model.asked("transcription"))
    box.press("Escape")
    p.locator(".chat-voice[data-phase=idle]:visible").wait_for()
    until(lambda: model.asked("transcription")[0].get("ended"))
    # The next dictation is heard at once.
    _recorded(p)
    p.locator(".chat-mic:visible").click()
    p.wait_for_function("(box) => box.value === 'Remind me to water the plants.'", arg=box.element_handle())
    assert page.errors == []


def test_a_local_model_not_yet_downloaded_is_prepared_at_the_first_press_with_its_step_shown(app, browser, monkeypatch):
    monkeypatch.setattr(speech, "installed", lambda: True)
    stand_in = whisper.installed(monkeypatch)
    stand_in.refuse = True
    page = _chat(app, browser, recognizer=False)
    p = page.page
    words = p.evaluate("() => paI18n.words('voice')")
    mic = p.locator(".chat-mic:visible")
    hint = p.locator(".chat-hint.flash:visible")
    assert mic.get_attribute("aria-label") == words["prepare"]
    mic.click()
    hint.wait_for()
    assert hint.inner_text() == words["prepareFailed"] and mic.get_attribute("aria-label") == words["prepare"]
    stand_in.refuse = False
    stand_in.gate.clear()
    mic.click()
    p.locator(".chat-voice[data-phase=preparing]:visible").wait_for()
    p.wait_for_function("(said) => document.querySelector('.chat-voice-status').textContent === said",
                        arg=words["download"])
    p.wait_for_function("() => /^0:0\\d$/.test(document.querySelector('.chat-voice-time').textContent)")
    assert p.locator(".chat-voice-cancel:visible").count() == 0 and mic.is_disabled()
    stand_in.gate.set()
    p.locator(".chat-voice[data-phase=idle]:visible").wait_for()
    p.wait_for_function("(ready) => document.querySelector('.chat-hint.flash')?.textContent === ready",
                        arg=words["ready"])
    assert mic.get_attribute("aria-label") == words["start"] and len(stand_in.fetched) == 2
    box = p.locator(".chat-input:visible")
    _recorded(p)
    mic.click()
    p.wait_for_function("(box) => box.value === 'Low tide at six.'", arg=box.element_handle())
    assert len(stand_in.made) == 1 and page.errors == []
