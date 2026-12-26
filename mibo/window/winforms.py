"""The WinForms form and the WebView2 of a pywebview window on Windows: work done on the form's own thread,
the page's right-click menus, the window kept on mibo's own pages, and its page at rest while out of sight.
pywebview loads pythonnet, which these import when called."""
from __future__ import annotations

import contextlib
from collections.abc import Callable
from urllib.parse import urlsplit


def on_thread(form, action: Callable[[], object]) -> None:
    """Run `action` on the form's own thread and wait for it; what it returns is dropped."""
    from System import Func, Type  # noqa: PLC0415 platform

    def run() -> None:
        action()

    form.Invoke(Func[Type](run))


def text_menus(window) -> bool:
    """pywebview turns right-click off on Windows. Put it back where there is
    text to paste into or to copy: an API key is often pasted that way.
    Also lets the page mark part of itself as the bar the window is moved by;
    True when this WebView2 can do that."""
    form = window.native
    found = {"regions": False}

    def on_menu(sender, args) -> None:
        target = args.ContextMenuTarget
        args.Handled = not (target.IsEditable or target.HasSelection)

    def enable() -> None:
        core = form.browser.webview.CoreWebView2
        core.Settings.AreDefaultContextMenusEnabled = True
        core.ContextMenuRequested += on_menu
        # `app-region: drag` in the page; an older runtime has no such setting.
        with contextlib.suppress(Exception):
            core.Settings.IsNonClientRegionSupportEnabled = True
            found["regions"] = bool(core.Settings.IsNonClientRegionSupportEnabled)

    on_thread(form, enable)
    return found["regions"]


def unheard(window) -> None:
    """pywebview hears every request of its page, and every answer, in Python on the window's thread, for events nothing
    here listens to, and each request waits for that before it goes out: no more. Only while the page is still empty: a
    request on its way as the hearing ends is lost. A pywebview that hears otherwise is left as it is, only slower."""
    form = window.native

    def end() -> None:
        from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext  # noqa: PLC0415 platform
        core = form.browser.webview.CoreWebView2
        core.WebResourceRequested -= form.browser.on_web_resource_request
        core.WebResourceResponseReceived -= form.browser.on_web_resource_response
        core.RemoveWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All)

    with contextlib.suppress(Exception):
        on_thread(form, end)


def rest(view) -> None:
    """On the form's thread, before its window goes out of sight: the WebView hidden first (hidden after its
    window, it would never learn it is out of sight, and only a WebView that knows suspends), then kept to little
    memory and its page suspended, which runs no script until it wakes."""
    view.Visible = False
    # An older WebView2 runtime has neither.
    with contextlib.suppress(Exception):
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel  # noqa: PLC0415 platform
        view.CoreWebView2.MemoryUsageTargetLevel = CoreWebView2MemoryUsageTargetLevel.Low
        view.CoreWebView2.TrySuspendAsync()


def wake(view) -> None:
    """On the form's thread: the WebView's memory as before and its page resumed, then shown."""
    with contextlib.suppress(Exception):
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel  # noqa: PLC0415 platform
        core = view.CoreWebView2
        core.MemoryUsageTargetLevel = CoreWebView2MemoryUsageTargetLevel.Normal
        if core.IsSuspended:
            core.Resume()
    view.Visible = True


def own_pages(window, origin: str, open_link: Callable[[str], None]) -> None:
    """Keeps a Windows window on mibo's own pages, since any page it loads gets pywebview's bridge to Python: no other
    site or dropped file loads, and new windows with web addresses go to `open_link`, nothing else being started."""
    form = window.native

    def on_navigation(sender, args) -> None:
        address = urlsplit(str(args.Uri))
        args.Cancel = f"{address.scheme}://{address.netloc}" != origin

    def on_new_window(sender, args) -> None:
        args.Handled = True
        address = str(args.Uri)
        if urlsplit(address).scheme in ("http", "https"):
            open_link(address)

    def hold() -> None:
        # WebView2's own default, said here because a drop is safe only with the navigation rule below: with
        # it off the page never hears of a drop, and no file can be dragged onto a chat.
        form.browser.webview.AllowExternalDrop = True
        core = form.browser.webview.CoreWebView2
        # A link's address shown in the bottom left on hover is a browser's, and on an app's page it covers the
        # page's own corner: off, as CoreWebView2Settings.IsStatusBarEnabled lets a host that is not a browser.
        core.Settings.IsStatusBarEnabled = False
        core.NavigationStarting += on_navigation
        # pywebview's own handler gives any address at all to the system.
        core.NewWindowRequested -= form.browser.on_new_window_request
        core.NewWindowRequested += on_new_window

    on_thread(form, hold)
