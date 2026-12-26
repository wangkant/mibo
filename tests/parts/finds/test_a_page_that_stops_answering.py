"""A page read out of sight that stops answering ends its read with what was seen."""
import asyncio

from mibo.web import read
from mibo.web.tabs import Tab


class _List(Tab):
    """A list page whose reader answers once and whose scroll never does."""

    url = "https://videos.example/feed"

    async def evaluate(self, script, arg=None):
        if script is read.reader():
            return {"kind": "list", "url": self.url, "text": "one two three " * 40,
                    "rows": [{"url": "https://videos.example/v/1", "title": "one"}]}
        return 0

    async def scroll(self, screens=1.0):
        raise RuntimeError("Timed out: Input.dispatchMouseEvent")


def test_a_list_whose_scroll_is_never_answered_is_read_as_far_as_it_was_seen():
    page = asyncio.run(read.read(_List(), _List.url, screens=2, here=True))
    assert not page.wall
    assert [row["url"] for row in page.rows] == ["https://videos.example/v/1"]
