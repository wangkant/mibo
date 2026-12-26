"""Quitting the app as the person asks: the notification-area icon's Quit, or the window closed where nothing stays
behind it. The computer shutting down is never held up."""
from __future__ import annotations

import threading


class QuittingWindow:
    """The part of AppWindow that ends the app. `quitting`: what is done as the person quits (updates.at_quit)."""

    def quit(self) -> None:
        threading.Thread(target=self._leave, name="mibo-close", daemon=True).start()

    def _leave(self) -> None:
        try:
            self.quitting()
        finally:
            self.close()

    def _let_session_end(self) -> None:
        """On the window's thread: a window that stays when it is closed (_closing) would hold up the computer's shutdown and
        a sign-out (WM_QUERYENDSESSION); heard after it, this one takes its refusal back."""
        from System.Windows.Forms import CloseReason  # noqa: PLC0415 platform

        def ending(sender, args) -> None:
            if args.CloseReason == CloseReason.WindowsShutDown:
                args.Cancel = False
        # .NET holds no reference.
        self._session_end = ending
        self._window.native.FormClosing += ending
