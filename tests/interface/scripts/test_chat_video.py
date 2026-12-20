"""A video attached in the chat (attach.js, chatthread.js): the page's own player takes a picture of it for each
second, the tray shows its first picture with its length, the pictures go to the model in order, the sent message
says how many went and that the sound did not, a second video is refused, and so is a file that only bears a video's
name."""
from __future__ import annotations

import base64
import io
from pathlib import Path

import pytest
from harness.model import say
from harness.page import measured
from PIL import Image

pytestmark = pytest.mark.browser

# Four seconds of a test pattern, 160 by 90, VP8 in WebM, which the tests' browser plays.
CLIP = Path(__file__).parents[2] / "data" / "media" / "clip.webm"


# What the frame grab saw: each picture the player presented and each one drawn, with its time. A failure on a
# system this cannot be reproduced on then says which of the two went wrong.
WATCH = """() => {
  window.grabbed = [];
  const ask = HTMLVideoElement.prototype.requestVideoFrameCallback;
  if (ask) HTMLVideoElement.prototype.requestVideoFrameCallback = function (fn) {
    return ask.call(this, (now, frame) => {
      window.grabbed.push(["presented", Math.round(performance.now()), frame.mediaTime, frame.presentedFrames]);
      fn(now, frame);
    });
  };
  const draw = CanvasRenderingContext2D.prototype.drawImage;
  CanvasRenderingContext2D.prototype.drawImage = function (source, ...rest) {
    if (source instanceof HTMLVideoElement)
      window.grabbed.push(["drawn", Math.round(performance.now()), source.currentTime, source.readyState]);
    return draw.call(this, source, ...rest);
  };
}"""


def _chat(browser, app):
    app.post("/api/look/toured")
    measured(app, pictures="yes")
    page = browser.open(app)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def _pick(page, name: str, kind: str, data: bytes) -> None:
    page.page.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": name, "mimeType": kind, "buffer": data}])


def test_a_video_goes_as_a_picture_for_each_second_and_the_message_says_what_went(app, model, browser):
    page = _chat(browser, app)
    model.script(say("A test pattern with a counter."))
    page.page.evaluate(WATCH)
    _pick(page, "clip.webm", "video/webm", CLIP.read_bytes())
    chip = page.page.locator(".chat-tray .att-video:not(.pa-shimmer)")
    chip.wait_for()
    assert chip.locator(".att-length").inner_text() == "0:04" and chip.locator("img").count() == 1
    # One video a message.
    _pick(page, "again.webm", "video/webm", CLIP.read_bytes())
    assert page.page.locator(".chat-refused-text").inner_text() == "A message can carry at most 1 video."
    assert page.page.locator(".chat-tray .att").count() == 1
    box = page.page.locator(".chat-input:visible")
    box.fill("What is in this clip?")
    box.press("Enter")
    page.page.get_by_text("A test pattern with a counter.").wait_for()
    (asked,) = model.asked()
    parts = asked["body"]["messages"][-1]["content"]
    assert "[video: clip.webm, 0:04 long; 4 pictures taken from it at even steps follow in order" in parts[0]["text"]
    shown = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
    # Four pictures of four different moments.
    assert len(shown) == len(set(shown)) == 4 and all(url.startswith("data:image/jpeg;base64,") for url in shown), (
        [len(url) for url in shown], page.page.evaluate("() => window.grabbed"))
    sent = page.page.locator(".me-att .att-sent-video")
    assert sent.locator("figcaption").inner_text() == "0:04 · 4 frames sent, without sound"
    sent.locator(".pic img").wait_for()
    # Read again from what was kept, the message shows the same.
    page.page.reload()
    again = page.page.locator(".me-att .att-sent-video")
    again.locator(".pic img").wait_for()
    assert again.locator("figcaption").inner_text() == "0:04 · 4 frames sent, without sound"
    assert page.errors == [] and page.refused == []


def test_a_video_takes_as_many_pictures_and_at_most_as_large_as_the_kits_limits_say(app, model, browser):
    page = _chat(browser, app)
    model.script(say("Two pictures of a test pattern."))
    # Lowered below the clip's four seconds and 160 px, so each limit shows in what is sent.
    page.page.evaluate("() => Object.assign(paKit.files.LIMITS, { frames: 2, frameSide: 80 })")
    _pick(page, "clip.webm", "video/webm", CLIP.read_bytes())
    page.page.locator(".chat-tray .att-video:not(.pa-shimmer)").wait_for()
    box = page.page.locator(".chat-input:visible")
    box.fill("What is in this clip?")
    box.press("Enter")
    page.page.get_by_text("Two pictures of a test pattern.").wait_for()
    (asked,) = model.asked()
    parts = asked["body"]["messages"][-1]["content"]
    assert "[video: clip.webm, 0:04 long; 2 pictures taken from it at even steps follow in order" in parts[0]["text"]
    shown = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
    sizes = []
    for url in shown:
        with Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))) as picture:
            sizes.append(picture.size)
    assert sizes == [(80, 45), (80, 45)]
    assert page.errors == [] and page.refused == []


def test_a_file_that_only_bears_a_videos_name_is_refused_in_a_line(app, browser):
    page = _chat(browser, app)
    _pick(page, "broken.mp4", "video/mp4", b"\x00\x01 not a video")
    line = page.page.locator(".chat-refused-text")
    line.wait_for()
    assert line.inner_text() == "The video “broken.mp4” could not be read. Use an MP4 or WebM video."
    assert page.page.locator(".chat-tray").is_hidden()
