"""A video the person attaches goes to the model as the pictures the page took from it (attach.js), in order, under
a line that says what they are and that its sound is not there: all of them to a model that takes pictures, as many
as its window holds when that is fewer, and four read out by the vision model for one that takes none. One video a
message; its pictures are kept and served while the message shows them."""
from __future__ import annotations

import base64
import io
import os
from pathlib import Path

import pytest
from harness.app import App, quiet_start
from harness.model import say, text
from harness.page import measured
from harness.turn import run_turn
from PIL import Image

from mibo.engine import chatmedia


def _frames(count: int) -> list[str]:
    """`count` distinct small JPEGs, as the page draws them."""
    made = []
    for n in range(count):
        out = io.BytesIO()
        Image.new("RGB", (32, 18), (n * 12, 60, 200 - n * 9)).save(out, "JPEG")
        made.append(base64.b64encode(out.getvalue()).decode())
    return made


def _video(count: int, seconds: float = 83.4, name: str = "trip.mp4") -> dict:
    return {"kind": "video", "name": name, "seconds": seconds, "frames": _frames(count)}


def _shown(body: dict) -> tuple[str, list[str]]:
    """The words and the pictures of the request's last message."""
    parts = body["messages"][-1]["content"]
    if isinstance(parts, str):
        return parts, []
    return ("".join(p["text"] for p in parts if p["type"] == "text"),
            [p["image_url"]["url"] for p in parts if p["type"] == "image_url"])


def test_a_videos_pictures_reach_a_model_that_takes_pictures_in_order_under_a_line_that_says_what_they_are(app, turn):
    app.model.window = 262144
    measured(app, context=262144)
    video = _video(20)
    done = turn("What happens in this clip?", say("A walk along the shore."), attachments=[video])
    words, pictures = _shown(done.asked()[0])
    assert ("[video: trip.mp4, 1:23 long; 20 pictures taken from it at even steps follow in order; its sound is not "
            "included]") in words
    assert [url.split(",", 1)[1] for url in pictures] == video["frames"]
    # The message keeps the video by its name, its length and its pictures, each served while it shows.
    (sent,) = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    (kept,) = sent["attachments"]
    assert (kept["kind"], kept["file"], kept["seconds"], len(kept["frames"])) == ("video", "trip.mp4", 83, 20)
    assert kept["name"] == kept["frames"][0]
    assert {app.get(f"/api/chat/picture/{name}").status_code for name in kept["frames"]} == {200}


def test_a_window_too_small_for_every_picture_gets_as_many_as_it_holds_taken_evenly_and_is_told(app, turn):
    app.model.window = 16384
    measured(app, context=16384)
    video = _video(20)
    done = turn("What happens in this clip?", say("Someone walks."), attachments=[video])
    words, pictures = _shown(done.asked()[0])
    sent = [url.split(",", 1)[1] for url in pictures]
    assert 0 < len(sent) < 20 and sent == [video["frames"][20 * n // len(sent)] for n in range(len(sent))]
    assert f"[{len(sent)} of the 20 pictures are shown to you, taken evenly: your window holds no more]" in words


def test_a_vision_model_reads_out_four_of_a_videos_pictures_for_a_model_that_takes_none(model, monkeypatch):
    quiet_start(monkeypatch)
    served = App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0", VISION_MODEL="scripted-vision",
                 VISION_API_KEY="sk-vision-key", VISION_BASE_URL=model.url).open()
    try:
        video = _video(20)
        model.script(*[text(f"A beach, moment {n}.") for n in range(1, 5)], purpose="vision")
        done = run_turn(served, "What happens in this clip?", say("A day at the beach."), attachments=[video])
        words, pictures = _shown(done.asked()[0])
        assert pictures == [] and "4 pictures taken from it at even steps follow in order" in words
        assert [f"[picture {n}: A beach, moment {n}.]" in words for n in range(1, 5)] == [True] * 4
        read = [asked["body"]["messages"][0]["content"][1]["image_url"]["url"].split(",", 1)[1]
                for asked in model.asked("vision")]
        assert read == [video["frames"][n] for n in (0, 5, 10, 15)]
        # A video of two pictures has both read, each once (two the vision model has not read before).
        short = {**_video(2, seconds=2), "frames": _frames(22)[20:]}
        model.script(text("A door."), text("An open door."), purpose="vision")
        done = run_turn(served, "And this one?", say("A door opens."), attachments=[short])
        words = _shown(done.asked()[0])[0]
        assert "[picture 1: A door.]" in words and "[picture 2: An open door.]" in words
        assert [asked["body"]["messages"][0]["content"][1]["image_url"]["url"].split(",", 1)[1]
                for asked in model.asked("vision")[4:]] == short["frames"]
    finally:
        served.close()


@pytest.mark.parametrize("raw, why", [
    ([_video(2), _video(3, name="second.mp4")], "attach_too_many"),
    ([_video(chatmedia.VIDEO_FRAMES + 1)], "generic"),
    ([{**_video(1), "frames": []}], "generic"),
    ([{**_video(1), "seconds": 0}], "generic"),
    ([{**_video(1), "seconds": "83"}], "generic"),
    ([{**_video(1), "frames": [base64.b64encode(b"not a picture").decode()]}], "generic"),
    ([{**_video(1), "frames": ["***"]}], "generic"),
], ids=["two-videos", "too-many-frames", "no-frames", "no-length", "length-in-words", "not-a-picture", "not-base64"])
def test_a_video_that_is_not_what_the_page_sends_is_refused(raw, why):
    with pytest.raises(ValueError, match=why):
        chatmedia.read_attachments(raw)


def test_a_frame_past_its_size_is_refused_and_two_alike_are_stored_once():
    out = io.BytesIO()
    Image.effect_noise((900, 700), 90).convert("RGB").save(out, "PNG")
    assert len(out.getvalue()) > chatmedia.VIDEO_FRAME
    with pytest.raises(ValueError, match="generic"):
        chatmedia.read_attachments([{**_video(1), "frames": [base64.b64encode(out.getvalue()).decode()]}])
    still = _frames(1) * 3
    ((record, stored),) = chatmedia.read_attachments([{**_video(1), "frames": still}])
    assert len(record["frames"]) == 3 and len(set(record["frames"])) == 1 and len(stored) == 1
