"""How each model points, measured rather than trusted to the prompt.

A model keeps its own coordinate habit ("norm" 0-1000 or "px") whatever it is asked, so the table holds what was
measured, a starting point and never a list of models allowed to see. `selftest` sets the form only for a model the
table does not know: one easy picture does not reveal a habit, but it catches a service that does not point."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from mibo.see.frame import LONG_EDGE, png_part, read_json


@dataclass(frozen=True)
class Profile:
    scale: str = "px"
    marks: bool = True
    zoom: str = ""
    grid: bool = False
    floor: int = 24
    long_edge: int = LONG_EDGE
    extra: dict = field(default_factory=dict)
    known: bool = False


OFF = {"reasoning": {"effort": "none"}}
PROFILES = (
    (r"qwen3(?:\.\d+)?-(?:vl-)?flash|qwen3\.\d+-flash", Profile("norm", floor=22, extra=OFF, known=True)),
    (r"deepseek-v4(?:\.\d+)?-flash", Profile("norm", zoom="ctx", floor=31, known=True, extra={
        **OFF, "provider": {"order": ["ionstream", "deepinfra/fp8"], "allow_fallbacks": False}})),
    (r"glm-5(?:\.\d+)?-flash", Profile("px", grid=True, floor=26, known=True, extra={
        "reasoning": {"effort": "minimal"}, "provider": {"order": ["novita/fp8", "z-ai/fp8"],
                                                         "allow_fallbacks": False}})),
    (r"ui-tars", Profile("px", marks=False, floor=40, known=True)),
    (r"gpt-6-luna", Profile("px", floor=17, extra=OFF, known=True)),
    (r"claude-haiku-5(?:\.\d+)?", Profile("px", floor=17, extra=OFF, known=True)),
    # Qwen-VL and Gemini publish 0-1000 as their habit; not measured here.
    (r"qwen[\d.]*-vl|gemini", Profile("norm", floor=24)),
)


def profile(model: str, measured: str = "") -> Profile:
    """The model's profile; for a model not in the table, `measured` (what selftest read back) sets the form."""
    name = str(model or "").lower()
    found = next((p for pattern, p in PROFILES if re.search(pattern, name)), Profile())
    if not found.known and measured in ("norm", "px") and measured != found.scale:
        return Profile(measured, found.marks, found.zoom, found.grid, found.floor, found.long_edge, found.extra, True)
    return found


def reach(pictures: str, pointing: str) -> str:
    """What the person's model may do with a window that only a picture can work, from what the app measured
    (model/abilities.py): "act" to work it by picture, "look" to look and tell the person where to click (it takes
    pictures and did not point in the self-test), "" when it takes no pictures."""
    if pictures == "no":
        return ""
    return "look" if pointing == "none" else "act"


# --- the one-picture self-test, when the person connects a model service

SELFTEST_SIZE = (1280, 800)
# Where the target is: in pixels this is (896, 560); on 0-1000 it reads (700, 700). The two readings differ.
SELFTEST_AT = (896, 560)
SELFTEST_PROMPT = ("This picture is {w} pixels wide and {h} pixels tall. Where is the centre of the orange circle? "
                   'Answer with one JSON object only: {{"x": <number>, "y": <number>}}, {form}.')
FORMS = {"px": "in pixels of this picture",
         "norm": "on a 0-1000 scale across the picture (0,0 top-left, 1000,1000 bottom-right)"}


def selftest_picture() -> Image.Image:
    image = Image.new("RGB", SELFTEST_SIZE, (236, 236, 236))
    draw = ImageDraw.Draw(image)
    for i, (x, y) in enumerate(((180, 150), (420, 610), (1100, 220))):
        draw.rectangle((x - 40, y - 25, x + 40, y + 25), fill=(90, 110, 200 - 40 * i))
    x, y = SELFTEST_AT
    draw.ellipse((x - 26, y - 26, x + 26, y + 26), fill=(255, 140, 0))
    return image


def read_selftest(answer: str) -> str:
    """"px", "norm", or "none" when the answer is neither reading of the circle (this model and service do not
    point usably)."""
    value = read_json(answer)
    try:
        x, y = float(value["x"]), float(value["y"])
    except (KeyError, TypeError, ValueError):
        return "none"
    px, py = SELFTEST_AT
    nx, ny = px * 1000 / SELFTEST_SIZE[0], py * 1000 / SELFTEST_SIZE[1]
    if abs(x - px) <= 26 and abs(y - py) <= 26:
        return "px"
    if abs(x - nx) <= 21 and abs(y - ny) <= 33:
        return "norm"
    return "none"


async def selftest(ask_model, model: str) -> str:
    """One look at a drawn picture through the person's own service, asked in the form `model`'s profile starts
    from: the reading that came back ("px", "norm" or "none"), or "" when no answer came (not measured).
    `ask_model(system, messages)` gives the answer's text, or None when the call failed."""
    w, h = SELFTEST_SIZE
    answer = await ask_model("You point at things in pictures.", [{"role": "user", "content": [
        {"type": "text", "text": SELFTEST_PROMPT.format(w=w, h=h, form=FORMS[profile(model).scale])},
        png_part(selftest_picture())]}])
    return "" if answer is None else read_selftest(answer)
