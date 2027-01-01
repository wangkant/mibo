"""pywebview's window on macOS as a Mac app's: the page's right-click menu, the menu bar in the app's language, what the
Dock's icon and Quit do, the app's own notifications, and what it still does when the system ends it. PyObjC comes
with pywebview there."""
from __future__ import annotations

import functools
import threading
import uuid
from collections.abc import Callable

from mibo.window import notifier

# The installed app's own identifier (packaging/windows/mibo.spec).
BUNDLE = "com.github.wangkant.mibo"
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


def answers(reopen: Callable[[], object], leave: Callable[[], object]) -> None:
    """Before pywebview starts, what its application delegate answers: a press on the Dock's icon calls `reopen`, and
    Command-Q, the Dock's Quit and a log-out call `leave` and go through. pywebview would ask the window's own closing,
    whose no, when it is only put away, would hold up a log-out."""
    import objc  # noqa: PLC0415 platform
    from webview.platforms.cocoa import BrowserView  # noqa: PLC0415 platform

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible) -> bool:
        reopen()
        return False

    def applicationShouldTerminate_(self, app) -> bool:
        leave()
        return True

    said = objc._C_NSBOOL
    objc.classAddMethods(BrowserView.AppDelegate, [
        objc.selector(applicationShouldHandleReopen_hasVisibleWindows_,
                      selector=b"applicationShouldHandleReopen:hasVisibleWindows:", signature=said + b"@:@" + said),
        applicationShouldTerminate_])


def on_thread(action: Callable[[], object]) -> None:
    """Runs `action` on the main thread, where AppKit's objects live, without waiting for it."""
    from PyObjCTools import AppHelper  # noqa: PLC0415 platform
    AppHelper.callAfter(action)


def size(window, zoom: float) -> None:
    """On the main thread: the page of pywebview's `window` at this size."""
    from webview.platforms.cocoa import BrowserView  # noqa: PLC0415 platform
    BrowserView.instances[window.uid].webview.setPageZoom_(zoom)


def put_away(window) -> None:
    """On the main thread: the window off the screen, the app still in the Dock. One in full screen leaves it first: its
    space would stay behind, black."""
    from AppKit import (  # noqa: PLC0415 platform
        NSNotificationCenter,
        NSWindowDidExitFullScreenNotification,
        NSWindowStyleMaskFullScreen,
    )
    if not window.styleMask() & NSWindowStyleMaskFullScreen:
        window.orderOut_(None)
        return
    center, watch = NSNotificationCenter.defaultCenter(), []

    def out(notification) -> None:
        center.removeObserver_(watch.pop())
        window.orderOut_(None)

    watch.append(center.addObserverForName_object_queue_usingBlock_(
        NSWindowDidExitFullScreenNotification, window, None, out))
    window.toggleFullScreen_(None)


# What nothing in AppKit holds on to, kept for as long as the app runs, by name.
_held: dict[str, object] = {}


def stay_awake() -> None:
    """With its window put away the app still has tasks to run at their time: App Nap, which holds back the timers of an
    app with nothing on screen (Apple's Energy Efficiency Guide for Mac Apps), is told so. The Mac still sleeps."""
    from Foundation import (  # noqa: PLC0415 platform
        NSActivityUserInitiatedAllowingIdleSystemSleep,
        NSProcessInfo,
    )
    _held["awake"] = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
        NSActivityUserInitiatedAllowingIdleSystemSleep, "scheduled tasks")


def active() -> bool:
    """On the main thread: the app is the one in front."""
    from AppKit import NSApplication  # noqa: PLC0415 platform
    return bool(NSApplication.sharedApplication().isActive())


COMMAND, SHIFT, OPTION, CONTROL = 1 << 20, 1 << 17, 1 << 19, 1 << 18
# The menu bar a Mac app has (Apple's Human Interface Guidelines, The menu bar), as (name, items): an item is its name,
# the action AppKit sends to whatever has the keys, or "" for one of the app's own, its key, and the keys held with it;
# None is a line. A second key works and is not shown: = is + without Shift. The names are the catalogs' menubar words.
MENUS = (
    ("app", (("about", "orderFrontStandardAboutPanel:", "", COMMAND), None, ("settings", "", ",", COMMAND), None,
             ("services", "", "", COMMAND), None, ("hide", "hide:", "h", COMMAND),
             ("hideOthers", "hideOtherApplications:", "h", COMMAND | OPTION),
             ("showAll", "unhideAllApplications:", "", COMMAND), None, ("quit", "terminate:", "q", COMMAND))),
    ("file", (("closeWindow", "performClose:", "w", COMMAND),)),
    ("edit", (("undo", "undo:", "z", COMMAND), ("redo", "redo:", "z", COMMAND | SHIFT), None, ("cut", "cut:", "x", COMMAND),
              ("copy", "copy:", "c", COMMAND), ("paste", "paste:", "v", COMMAND),
              ("selectAll", "selectAll:", "a", COMMAND))),
    ("view", (("actualSize", "", "0", COMMAND), ("zoomIn", "", "+=", COMMAND), ("zoomOut", "", "-", COMMAND), None,
              ("fullScreen", "toggleFullScreen:", "f", COMMAND | CONTROL))),
    ("window", (("minimize", "performMiniaturize:", "m", COMMAND), ("zoom", "performZoom:", "", COMMAND), None,
                ("allToFront", "arrangeInFront:", "", COMMAND))),
)


@functools.cache
def _chooser_class():
    from Foundation import NSObject  # noqa: PLC0415 platform

    class MiboMenuChooser(NSObject):
        """What a press on one of the app's own items calls, by the item's name."""

        def choose_(self, item) -> None:
            self.does[item.representedObject()]()

    return MiboMenuChooser


def menu_bar(words: dict, does: dict[str, Callable[[], object]]) -> None:
    """On the main thread: the menu bar in the words of `words`, in place of pywebview's English one; `does` is what each
    of the app's own items does."""
    from AppKit import NSApplication, NSMenu, NSMenuItem  # noqa: PLC0415 platform

    app = NSApplication.sharedApplication()
    chooser = _held["chooser"] = _chooser_class().alloc().init()
    chooser.does = does
    bar = NSMenu.alloc().init()
    for name, items in MENUS:
        menu = NSMenu.alloc().initWithTitle_(words[name])
        head = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(words[name], None, "")
        head.setSubmenu_(menu)
        bar.addItem_(head)
        for entry in items:
            if entry is None:
                menu.addItem_(NSMenuItem.separatorItem())
                continue
            word, action, key, held = entry
            for sign in key or ("",):
                item = menu.addItemWithTitle_action_keyEquivalent_(words[word], action or ("choose:" if word in does else None), sign)
                item.setKeyEquivalentModifierMask_(held)
                item.setHidden_(sign != key[:1])
                item.setAllowsKeyEquivalentWhenHidden_(True)
                if word in does:
                    item.setTarget_(chooser)
                    item.setRepresentedObject_(word)
            if word == "services":
                item.setSubmenu_(NSMenu.alloc().init())
                app.setServicesMenu_(item.submenu())
        if name == "window":
            app.setWindowsMenu_(menu)
    app.setMainMenu_(bar)


@functools.cache
def _answer_class():
    import objc  # noqa: PLC0415 platform
    import UserNotifications as un  # noqa: PLC0415 platform
    from Foundation import NSObject  # noqa: PLC0415 platform

    class MiboNoticeAnswers(NSObject, protocols=[objc.protocolNamed("UNUserNotificationCenterDelegate")]):
        """What macOS asks and tells of the app's notifications."""

        def userNotificationCenter_willPresentNotification_withCompletionHandler_(self, center, notice, answer) -> None:
            # With the app in front macOS would keep it back.
            answer(un.UNNotificationPresentationOptionBanner | un.UNNotificationPresentationOptionList
                   | un.UNNotificationPresentationOptionSound)

        def userNotificationCenter_didReceiveNotificationResponse_withCompletionHandler_(self, center, pressed, done) -> None:
            self.opened(str(pressed.notification().request().content().userInfo()["to"]))
            done()

    return MiboNoticeAnswers


# [own choice] How long, in seconds, an app that ends waits for macOS to take a notification: the person may leave its
# question unanswered.
TAKEN_WITHIN = 3


class Notices:
    """Notifications under the app's own name and icon, a press on which calls `opened` with where it goes. macOS asks the
    person once whether the app may (`ask`)."""

    def __init__(self, opened: Callable[[str], object]) -> None:
        import UserNotifications as un  # noqa: PLC0415 platform
        self._un, self._center = un, un.UNUserNotificationCenter.currentNotificationCenter()
        # The center holds its delegate weakly.
        self._answers = _answer_class().alloc().init()
        self._answers.opened = opened
        self._center.setDelegate_(self._answers)

    def ask(self, then: Callable[[bool], object] = lambda may: None) -> None:
        """`then` with whether the app may; the first time macOS puts the question to the person."""
        self._center.requestAuthorizationWithOptions_completionHandler_(
            self._un.UNAuthorizationOptionAlert | self._un.UNAuthorizationOptionSound, lambda may, error: then(may))

    def tell(self, title: str, text: str, to: str = "") -> None:
        from Foundation import NSDictionary  # noqa: PLC0415 platform
        content = self._un.UNMutableNotificationContent.alloc().init()
        content.setTitle_(title)
        content.setBody_(text)
        content.setUserInfo_(NSDictionary.dictionaryWithObject_forKey_(to, "to"))
        content.setSound_(self._un.UNNotificationSound.defaultSound())
        notice = self._un.UNNotificationRequest.requestWithIdentifier_content_trigger_(uuid.uuid4().hex, content, None)
        taken = threading.Event()

        def answered(may: bool) -> None:
            if may:
                self._center.addNotificationRequest_withCompletionHandler_(notice, lambda error: taken.set())
            else:
                taken.set()

        self.ask(answered)
        # macOS takes it in its own time, and the app may be about to end.
        notifier.hand_over(lambda: taken.wait(TAKEN_WITHIN))


def notices(opened: Callable[[str], object]) -> Notices | None:
    """None in a Python of its own, whose notifications would be Python's."""
    from Foundation import NSBundle  # noqa: PLC0415 platform
    return Notices(opened) if NSBundle.mainBundle().bundleIdentifier() == BUNDLE else None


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
