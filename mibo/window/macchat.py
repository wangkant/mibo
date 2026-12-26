"""The small chat and its keys on a Mac (petchat.py and native.py have Windows'). The keys are Carbon's hot keys, which ask
the person for no permission. The window is a panel that takes the keyboard without bringing the app to the front, as
Spotlight's does, so the program before it stays in front and has the keys again once the panel is put away."""
from __future__ import annotations

import concurrent.futures
import ctypes
import functools
import json
import threading
from collections.abc import Callable
from urllib.parse import urlsplit, urlunsplit

from mibo.window import cocoa, petchat

# HIToolbox/CarbonEvents.h and Events.h: a hot key's event, "keys as no other program's", the flags of the keys that may
# be held, in the order they are written, and the keys that are the same on every keyboard. As native.py's for Windows.
_KEYBOARD, _PRESSED, _EXCLUSIVE = 0x6B657962, 5, 1
HELD = {"Ctrl": 0x1000, "Alt": 0x0800, "Shift": 0x0200, "Cmd": 0x0100}
_CODES = {"Space": 49, "F1": 122, "F2": 120, "F3": 99, "F4": 118, "F5": 96, "F6": 97, "F7": 98, "F8": 100, "F9": 101,
          "F10": 109, "F11": 103, "F13": 105, "F14": 107, "F15": 113, "F16": 106, "F17": 64, "F18": 79, "F19": 80,
          "F20": 90}
KEYS = {*_CODES, *(chr(code) for code in (*range(0x30, 0x3A), *range(0x41, 0x5B)))}
INVALID = "summon_invalid_mac"
# NSEventModifierFlagShift and NSEventModifierFlagCommand.
_SHIFT, _COMMAND = 1 << 17, 1 << 20
# What the page may ask of its window, as pywebview's bridge names it (compact.js).
_BRIDGE = """window.pywebview = { api: Object.fromEntries(["away", "full"].map((name) => [name,
  (given) => window.webkit.messageHandlers.mibo.postMessage(JSON.stringify([name, given || {}]))])) };"""
_CORNER = 12
# Command with these does as an Edit menu's items do: while the panel has the keys the menu bar is another program's.
_EDITS = {"x": "cut:", "c": "copy:", "v": "paste:", "a": "selectAll:", "z": "undo:", "Z": "redo:"}


class _Event(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint32), ("which", ctypes.c_uint32)]


class _Ident(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("number", ctypes.c_uint32)]


_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


@functools.cache
def _carbon() -> ctypes.CDLL:
    carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
    at = ctypes.c_void_p
    carbon.GetApplicationEventTarget.restype = at
    carbon.InstallEventHandler.argtypes = [at, _HANDLER, ctypes.c_ulong, ctypes.POINTER(_Event), at, at]
    carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _Ident, at, ctypes.c_uint32, at]
    carbon.UnregisterEventHotKey.argtypes = [at]
    carbon.CopySymbolicHotKeys.argtypes = [at]
    carbon.TISCopyCurrentASCIICapableKeyboardLayoutInputSource.restype = at
    carbon.TISGetInputSourceProperty.argtypes, carbon.TISGetInputSourceProperty.restype = [at, at], at
    carbon.CFDataGetBytePtr.argtypes, carbon.CFDataGetBytePtr.restype = [at], at
    carbon.LMGetKbdType.restype = ctypes.c_uint8
    carbon.UCKeyTranslate.argtypes = [at, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32, ctypes.c_uint32,
                                      ctypes.c_uint32, at, ctypes.c_ulong, at, at]
    return carbon


def _code(key: str) -> int:
    """The number of a key: a letter's or a digit's is where this keyboard has it."""
    if key in _CODES:
        return _CODES[key]
    carbon = _carbon()
    source = carbon.TISCopyCurrentASCIICapableKeyboardLayoutInputSource()
    layout = carbon.CFDataGetBytePtr(carbon.TISGetInputSourceProperty(
        source, ctypes.c_void_p.in_dll(carbon, "kTISPropertyUnicodeKeyLayoutData")))
    dead, count, wrote = ctypes.c_uint32(), ctypes.c_ulong(), (ctypes.c_uint16 * 4)()
    # With Shift for a digit too: a French keyboard writes its digits with it.
    for held in (0, 2):
        for code in range(50):
            carbon.UCKeyTranslate(layout, code, 0, held, carbon.LMGetKbdType(), 1, ctypes.byref(dead), 4,
                                  ctypes.byref(count), wrote)
            if count.value == 1 and chr(wrote[0]).upper() == key:
                return code
    raise ValueError(INVALID)


def systems() -> list:
    """macOS's own shortcuts (System Settings › Keyboard), a dictionary each."""
    import objc  # noqa: PLC0415 platform
    found = ctypes.c_void_p()
    _carbon().CopySymbolicHotKeys(ctypes.byref(found))
    return objc.objc_object(c_void_p=found)


class HotKey:
    """native.HotKey's part on a Mac; on the main thread. `front` is 0: macOS shows no other program's window without the
    permission to record the screen, so none is offered."""

    def __init__(self, window, pressed: Callable[[int], None]) -> None:
        def heard(call, event, data) -> int:
            pressed(0)
            return 0

        self._mine = ctypes.c_void_p()
        # Nothing in Carbon holds on to it.
        self._heard = _HANDLER(heard)
        carbon = _carbon()
        carbon.InstallEventHandler(carbon.GetApplicationEventTarget(), self._heard, 1,
                                   ctypes.byref(_Event(_KEYBOARD, _PRESSED)), None, None)

    def take(self, held: tuple[str, ...], key: str) -> str:
        """As native.HotKey.take."""
        code, flags = _code(key), sum(HELD[name] for name in held)
        # Option writes a character with every key but those of functions.
        if set(held) <= {"Alt", "Shift"} and (len(key) == 1 or key == "Space"):
            return "types"
        carbon = _carbon()
        # With a function's key macOS's own flags name that key's kind too.
        taken = any(row["kHISymbolicHotKeyEnabled"] and row["kHISymbolicHotKeyCode"] == code
                    and row["kHISymbolicHotKeyModifiers"] & sum(HELD.values()) == flags for row in systems())
        if taken or carbon.RegisterEventHotKey(code, flags, _Ident(_KEYBOARD, 1), carbon.GetApplicationEventTarget(),
                                               _EXCLUSIVE, ctypes.byref(self._mine)):
            return "taken"
        return ""

    def drop(self) -> None:
        _carbon().UnregisterEventHotKey(self._mine)


@functools.cache
def _classes() -> tuple:
    import WebKit  # noqa: PLC0415 platform
    from AppKit import (  # noqa: PLC0415 platform
        NSApplication,
        NSModalResponseOK,
        NSOpenPanel,
        NSPanel,
        NSWorkspace,
    )
    from Foundation import NSObject  # noqa: PLC0415 platform

    class MiboSmallChat(NSPanel):
        """A window with no title bar takes no keys unless it says it does."""

        def canBecomeKeyWindow(self) -> bool:
            return True

    class MiboSmallChatPage(WebKit.WKWebView):
        def willOpenMenu_withEvent_(self, menu, event) -> None:
            cocoa.keep_text_items(menu)

        def performKeyEquivalent_(self, event) -> bool:
            # `characters`: a Russian or Greek keyboard writes Latin letters while Command is held.
            held, key = event.modifierFlags(), str(event.characters() or "").lower()
            edit = _EDITS.get(key.upper() if held & _SHIFT else key) if held & _COMMAND else None
            return NSApplication.sharedApplication().sendAction_to_from_(edit, None, self) if edit else False

    class MiboSmallChatEvents(NSObject):
        """What the page and its window tell; `chat` is the Panel."""

        def userContentController_didReceiveScriptMessage_(self, controller, message) -> None:
            # A player framed in the page reaches this too, and is not listened to.
            if message.frameInfo().isMainFrame():
                name, given = json.loads(message.body())
                api = petchat._Api(self.chat)
                act = {"away": api.away, "full": lambda: api.full(given)}[name]
                threading.Thread(target=act, name="mibo-compact", daemon=True).start()

        def webView_decidePolicyForNavigationAction_decisionHandler_(self, view, action, decide) -> None:
            address, frame = str(action.request().URL().absoluteString()), action.targetFrame()
            own = address.startswith(self.chat.origin) or (frame is not None and not frame.isMainFrame())
            decide(WebKit.WKNavigationActionPolicyAllow if own else WebKit.WKNavigationActionPolicyCancel)
            if not own and urlsplit(address).scheme in ("http", "https"):
                self.chat.owner.open_link(address)

        def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, view, configuration, action,
                                                                                       features):
            address = str(action.request().URL().absoluteString())
            if urlsplit(address).scheme in ("http", "https"):
                self.chat.owner.open_link(address)

        def webView_runOpenPanelWithParameters_initiatedByFrame_completionHandler_(self, view, wanted, frame, chosen) -> None:
            panel = NSOpenPanel.openPanel()
            panel.setAllowsMultipleSelection_(wanted.allowsMultipleSelection())
            self.chat.asking = True
            # The picker comes up behind the program in front unless the app is in front itself (away gives it back).
            self.chat.before = self.chat.before or NSWorkspace.sharedWorkspace().frontmostApplication()
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
            try:
                chosen(panel.URLs() if panel.runModal() == NSModalResponseOK else None)
            finally:
                self.chat.asking = False
            self.chat.panel.makeKeyAndOrderFront_(None)

        def windowDidResignKey_(self, notification) -> None:
            # Put away by the app (Compact.lost), it is let go already.
            if self.chat.out and not self.chat.asking:
                threading.Thread(target=self.chat.away, name="mibo-compact", daemon=True).start()

    return MiboSmallChat, MiboSmallChatPage, MiboSmallChatEvents


def wait(action: Callable[[], object]):
    """What `action` gives, run on the main thread, where AppKit's objects live, and waited for."""
    from PyObjCTools import AppHelper  # noqa: PLC0415 platform
    if threading.current_thread() is threading.main_thread():
        return action()
    given = concurrent.futures.Future()

    def run() -> None:
        try:
            given.set_result(action())
        except Exception as error:
            given.set_exception(error)

    AppHelper.callAfter(run)
    return given.result(petchat.LOAD_S)


class _View:
    """The page as the app tells it things (AppWindow._tell): pywebview's words for it."""

    def __init__(self, page, panel) -> None:
        self._page, self._panel = page, panel

    def run_js(self, script: str) -> None:
        wait(lambda: self._page.evaluateJavaScript_completionHandler_(script, None))

    evaluate_js = run_js

    def destroy(self) -> None:
        from PyObjCTools import AppHelper  # noqa: PLC0415 platform
        # Not waited for: the app's loop may have ended.
        AppHelper.callAfter(self._panel.close)


class Panel(petchat.Compact):
    """The small chat on a Mac, brought up by the keys alone: there is no pet there."""

    def __init__(self, owner) -> None:
        super().__init__(owner)
        address = urlsplit(owner.url)
        self.origin = f"{address.scheme}://{address.netloc}/"
        self.address = urlunsplit((address.scheme, address.netloc, "/compact", "",
                                   f"{address.fragment}&press={owner.compact_key}"))
        self.panel = self._events = None
        # A file picker of its own is up; and the program that was in front before the first one.
        self.asking = False
        self.before = None

    def _make(self) -> None:
        self.window = wait(self._build)

    def _rest(self) -> None:
        """Off the screen, WebKit rests the page by itself."""

    def _build(self) -> _View:
        import AppKit  # noqa: PLC0415 platform
        import WebKit  # noqa: PLC0415 platform
        from Foundation import NSURL, NSURLRequest  # noqa: PLC0415 platform
        small, page_of, events_of = _classes()
        size = AppKit.NSMakeRect(0, 0, *petchat.SIZE)
        events = self._events = events_of.alloc().init()
        events.chat = self
        setup = WebKit.WKWebViewConfiguration.alloc().init()
        # Nothing the page stores outlives the window, as in the app's own.
        setup.setWebsiteDataStore_(WebKit.WKWebsiteDataStore.nonPersistentDataStore())
        setup.userContentController().addScriptMessageHandler_name_(events, "mibo")
        setup.userContentController().addUserScript_(
            WebKit.WKUserScript.alloc().initWithSource_injectionTime_forMainFrameOnly_(
                _BRIDGE, WebKit.WKUserScriptInjectionTimeAtDocumentStart, True))
        page = page_of.alloc().initWithFrame_configuration_(size, setup)
        page.setNavigationDelegate_(events)
        page.setUIDelegate_(events)
        page.setWantsLayer_(True)
        page.layer().setCornerRadius_(_CORNER)
        page.layer().setMasksToBounds_(True)
        panel = self.panel = small.alloc().initWithContentRect_styleMask_backing_defer_(
            size, AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel,
            AppKit.NSBackingStoreBuffered, False)
        panel.setReleasedWhenClosed_(False)
        panel.setHidesOnDeactivate_(False)
        panel.setLevel_(AppKit.NSFloatingWindowLevel)
        # Over a program in full screen too, whatever the space.
        panel.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
                                     | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary)
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setHasShadow_(True)
        panel.setContentView_(page)
        panel.setDelegate_(events)
        page.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(self.address)))
        return _View(page, panel)

    def press(self, front: int) -> None:
        if not self.out:
            self.show(front)
        elif not self.asking:
            self.away(back=True)

    def show(self, front: int | None = None) -> None:
        with self._lock:
            if self.window is None:
                self._make()
            if self.out:
                return
            self.out = self.summoned = True
            wait(self._place)
            self._page("window.paCompact && paCompact.shown(true)")

    def _place(self) -> None:
        """At the lower middle of the screen whose window has the keys."""
        from AppKit import NSMakeRect, NSScreen  # noqa: PLC0415 platform
        area = NSScreen.mainScreen().visibleFrame()
        wide, high = (min(side, room) for side, room in zip(petchat.SIZE, (area.size.width, area.size.height), strict=True))
        up = min(petchat.EDGE, area.size.height - high)
        self.panel.setFrame_display_(NSMakeRect(area.origin.x + (area.size.width - wide) // 2, area.origin.y + up, wide, high),
                                     True)
        self.panel.makeKeyAndOrderFront_(None)
        self.panel.makeFirstResponder_(self.panel.contentView())

    def away(self, fade: bool = True, back: bool = False) -> None:
        with self._lock:
            if self.out:
                self.out = False
                wait(lambda: self.panel.orderOut_(None))
                if back and self.before is not None:
                    self.before.activateWithOptions_(0)
                self.before = None
