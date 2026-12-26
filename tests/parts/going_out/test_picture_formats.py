"""A picture from a site or a connector is read as one of the formats the web uses, whatever it says it is: never as one
Pillow hands to another program to run (an EPS to Ghostscript)."""
from __future__ import annotations

import base64
import io

import pytest
from PIL import EpsImagePlugin, Image

from mibo.connectors import mcp_client
from mibo.panels import links
from mibo.store.media import OUTSIDE_FORMATS
from mibo.web import pagefacts

EPS = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 40 40\n%%EndComments\nshowpage\n%%EOF\n"
READERS = {"a page's picture": pagefacts.small_picture, "a site's icon": links._as_png,
           "a connector's picture": lambda data: mcp_client.picture(base64.b64encode(data).decode())}


@pytest.mark.parametrize("reader", READERS.values(), ids=READERS.keys())
def test_what_is_a_program_and_no_picture_is_not_run(reader, monkeypatch):
    ran = []
    monkeypatch.setattr(EpsImagePlugin, "Ghostscript", lambda *args: ran.append(args) or Image.new("RGB", (40, 40)).im)
    assert not reader(EPS) and ran == []


@pytest.mark.parametrize("reader", READERS.values(), ids=READERS.keys())
@pytest.mark.parametrize("kind", OUTSIDE_FORMATS)
def test_every_format_the_web_uses_is_still_read(reader, kind):
    out = io.BytesIO()
    Image.new("RGB", (64, 64), "teal").save(out, kind)
    assert reader(out.getvalue())
