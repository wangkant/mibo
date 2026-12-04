"""A picture file the character reads (read_file): the reply model sees it when it was measured to take pictures,
after the round's results and at a size the model reads whole; a vision model reads it out for one that does not;
with neither, the result says it cannot be seen. A file that only bears a picture's name is named as a binary file.
A video file goes as pictures ffmpeg takes from it at even steps, as many as the window has room for; without
ffmpeg the result says so and that the chat takes it; a playlist under a video's name is not followed."""
from __future__ import annotations

import base64
import io
import os
import shutil
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.folders import Profile
from harness.model import call, say, text
from harness.page import measured
from harness.turn import run_turn
from PIL import Image

from mibo.shell import files

READING = "A receipt of Harbour Cafe: oat latte 4.50, total 175.50."
# Four seconds of a test pattern, 160 by 90.
CLIP = Path(__file__).parents[2] / "data" / "media" / "clip.webm"
# The pictures of a video file on disk are ffmpeg's: where a computer has none, the app says so (tested below).
with_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="no ffmpeg here")


@pytest.fixture
def desktop(tmp_path, monkeypatch) -> Path:
    """The person's own Desktop, which needs no grant, holding a photo larger than the model is shown."""
    Profile(tmp_path / "profile", monkeypatch)
    folder = tmp_path / "profile" / "Desktop"
    Image.linear_gradient("L").resize((3200, 1800)).convert("RGB").save(folder / "photo.jpg", "JPEG")
    return folder


def _results(done) -> tuple[str, list[dict]]:
    """The read's result, and the parts of the message that follows the round's results."""
    messages = done.asked()[-1]["messages"]
    result = next(m["content"] for m in messages if m["role"] == "tool")
    last = messages[-1]["content"]
    return result, last if isinstance(last, list) else []


def test_a_picture_file_is_shown_to_a_model_that_takes_pictures(app, turn, desktop):
    measured(app, pictures="yes")
    done = turn("What is in photo.jpg on my Desktop?", call("read_file", path="photo.jpg", folder=str(desktop)),
                say("A grey gradient."))
    result, parts = _results(done)
    assert "photo.jpg is a picture: JPEG, 3200 x 1800 pixels" in result
    assert "shown at 1568 x 882. You are shown it after these results." in result
    [shown] = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
    assert shown.startswith("data:image/jpeg;base64,")
    sent = Image.open(io.BytesIO(base64.b64decode(shown.split(",", 1)[1])))
    assert sent.size == (1568, 882) and max(sent.size) == files.PICTURE_EDGE
    assert done.reply == "A grey gradient."


def test_a_clear_or_turned_picture_is_shown_upright_on_white_and_an_animation_by_its_first_frame(tmp_path):
    clear = Image.new("RGBA", (40, 20), (0, 0, 0, 0))
    clear.save(tmp_path / "clear.png")
    what, shown = files.picture(str(tmp_path / "clear.png"))
    assert "PNG, 40 x 20 pixels" in what and "shown at" not in what
    assert Image.open(io.BytesIO(base64.b64decode(shown))).getpixel((5, 5)) == (255, 255, 255)
    # A photo a phone took on its side: orientation 6 turns it upright.
    turned = Image.new("RGB", (40, 20), "white")
    exif = Image.Exif()
    exif[0x0112] = 6
    turned.save(tmp_path / "turned.jpg", exif=exif)
    assert "20 x 40 pixels" in files.picture(str(tmp_path / "turned.jpg"))[0]
    frames = [Image.new("L", (16, 16), shade) for shade in (0, 120, 240)]
    frames[0].save(tmp_path / "moving.gif", save_all=True, append_images=frames[1:])
    assert "an animation of 3 frames (the first is shown)" in files.picture(str(tmp_path / "moving.gif"))[0]


def test_a_model_that_takes_no_pictures_is_told_it_cannot_see_the_file(app, turn, desktop):
    measured(app)
    done = turn("What is in photo.jpg on my Desktop?", call("read_file", path="photo.jpg", folder=str(desktop)),
                say("I cannot see pictures with this model."))
    result, parts = _results(done)
    assert "photo.jpg is a picture" in result and "You cannot be shown it" in result
    assert parts == []


def test_a_vision_model_reads_the_picture_file_out_for_a_model_that_takes_none(model, monkeypatch, desktop):
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", VISION_MODEL="scripted-vision",
                 VISION_API_KEY="sk-vision-key", VISION_BASE_URL=model.url).open()
    try:
        measured(served)
        model.script(text(READING), purpose="vision")
        done = run_turn(served, "What did I spend?", call("read_file", path="photo.jpg", folder=str(desktop)),
                        say("175.50 in all."))
        result, parts = _results(done)
        assert f"the vision model read it out:\n{READING}" in result and parts == []
        [asked] = model.asked("vision")
        assert asked["body"]["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    finally:
        served.close()


def test_a_file_that_only_bears_a_pictures_name_is_named_as_a_binary_file(tmp_path):
    (tmp_path / "broken.png").write_bytes(b"\x00\x01\x02 not a picture")
    assert files.picture(str(tmp_path / "broken.png")) is None
    assert "broken.png is not text" in files.read(str(tmp_path / "broken.png"))


@with_ffmpeg
def test_a_video_file_is_shown_as_pictures_of_it_in_order_and_no_larger_than_it_is(app, turn, desktop):
    app.model.window = 262144
    measured(app, pictures="yes", context=262144)
    shutil.copy(CLIP, desktop / "clip.webm")
    done = turn("What is in clip.webm on my Desktop?", call("read_file", path="clip.webm", folder=str(desktop)),
                say("A test pattern."))
    result, parts = _results(done)
    assert ("clip.webm is a video: video/webm" in result and "0:04 long. 4 pictures were taken from it at even "
            "steps, in order; its sound is not included. You are shown 4 of them after these results." in result)
    shown = [base64.b64decode(p["image_url"]["url"].split(",", 1)[1]) for p in parts if p["type"] == "image_url"]
    assert len(shown) == len(set(shown)) == 4 and {Image.open(io.BytesIO(data)).size for data in shown} == {(160, 90)}


@with_ffmpeg
def test_a_small_window_is_shown_as_many_of_a_videos_pictures_as_it_has_room_for(app, turn, desktop):
    app.model.window = 16384
    measured(app, pictures="yes", context=16384)
    shutil.copy(CLIP, desktop / "clip.webm")
    done = turn("What is in clip.webm on my Desktop?", call("read_file", path="clip.webm", folder=str(desktop)),
                say("A test pattern."))
    result, parts = _results(done)
    shown = sum(p["type"] == "image_url" for p in parts)
    assert 0 < shown < 4 and f"You are shown {shown} of them after these results, taken evenly" in result


@with_ffmpeg
def test_a_playlist_under_a_videos_name_is_not_followed(tmp_path):
    shutil.copy(CLIP, tmp_path / "clip.webm")
    playlist = ["#EXTM3U", "#EXT-X-TARGETDURATION:4", "#EXTINF:4,", "clip.webm", "#EXT-X-ENDLIST", ""]
    (tmp_path / "list.mp4").write_text("\n".join(playlist), encoding="utf-8")
    (tmp_path / "joined.mkv").write_text("\n".join(["ffconcat version 1.0", "file clip.webm", ""]), encoding="utf-8")
    for name in ("list.mp4", "joined.mkv"):
        what, frames = files.video(str(tmp_path / name))
        assert frames == [] and what.endswith("It could not be read as a video.")


def test_without_ffmpeg_a_video_file_is_named_and_the_chat_is_said_to_take_it(tmp_path, monkeypatch):
    shutil.copy(CLIP, tmp_path / "clip.webm")
    monkeypatch.setattr(files.shutil, "which", lambda name: None)
    what, frames = files.video(str(tmp_path / "clip.webm"))
    assert frames == [] and what.endswith("Its pictures cannot be taken here: ffmpeg is not installed on this "
                                          "computer. Attached to a message in the chat, it is looked at there.")
    assert files.video(str(tmp_path / "notes.txt")) is None
