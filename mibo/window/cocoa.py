"""pywebview's window on macOS: the page's right-click menu, and what the app still does when the system ends it.
PyObjC comes with pywebview there."""
from __future__ import annotations

from collections.abc import Callable

# What a page's menu offers that a browser does and this window does not, by WebKit's names for its items
# (WKMenuItemIdentifiers.mm): the page left or loaded again, and links and media opened elsewhere or downloaded.
DROPPED = frozenset(f"WKMenuItemIdentifier{name}" for name in (
    "Reload", "GoBack", "GoForward", "InspectElement", "OpenLink", "OpenLinkInNewWindow", "OpenFrameInNewWindow",
    "OpenImageInNewWindow", "OpenMediaInNewWindow", "DownloadLinkedFile", "DownloadImage", "DownloadMedia"))


def keep_text_items(menu) -> None:
    """The items for text left in `menu`: Cut, Copy, Paste, Look Up, spelling."""
    for item in list(menu.itemArray()):
        if item.identifier() in DROPPED:
            menu.removeItem_(item)
    # A line with nothing above or below it.
    while menu.numberOfItems() and menu.itemAtIndex_(0).isSeparatorItem():
        menu.removeItemAtIndex_(0)
    while menu.numberOfItems() and menu.itemAtIndex_(menu.numberOfItems() - 1).isSeparatorItem():
        menu.removeItemAtIndex_(menu.numberOfItems() - 1)


def text_menus() -> None:
    """Before pywebview starts: the right-click menu it empties keeps its items for text, as an API key is often pasted
    that way."""
    import objc  # noqa: PLC0415 platform
    from webview.platforms.cocoa import BrowserView  # noqa: PLC0415 platform

    def willOpenMenu_withEvent_(self, menu, event) -> None:
        keep_text_items(menu)

    objc.classAddMethods(BrowserView.WebKitHost, [willOpenMenu_withEvent_])


def on_quit(done: Callable[[], None]) -> None:
    """Calls `done` on the main thread when Command-Q, the Dock's Quit or a log-out ends the app: AppKit then leaves the
    process without coming back from the window's loop (NSApplication.terminate)."""
    from AppKit import (  # noqa: PLC0415 platform
        NSApplicationWillTerminateNotification,
        NSNotificationCenter,
    )

    # With no queue the block runs at once where the notification is posted; the center keeps it.
    NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
        NSApplicationWillTerminateNotification, None, None, lambda notification: done())
