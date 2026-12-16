"""Other programs' behaviours of the full set alone, reached through guards.older("desk"): in the lean set each hook
returns None at the same point."""
from __future__ import annotations

from mibo import guards
from mibo.safety.acting import sensitive_window


class Older:
    """One method a behaviour."""

    def pictures(self, kinds, sort: str, password: bool, switched: bool, view) -> bool:
        """Whether a window's picture asks before it goes (Desk._pictures): a password manager's, a bank's or a mail
        client's, one whose kind could not be read, one holding a password field, any while Settings' switch is off,
        and an everyday one whose title a model reads as mail, money or passwords, or cannot read (kind.Kinds.titled):
        read only where nothing else asks, so a title can add a question and never take one away."""
        from mibo.system import win32  # noqa: PLC0415 platform
        asks = not switched or sensitive_window(sort, password)
        if not asks and view is not None:
            asks = sensitive_window(sort, password, kinds.titled(win32.title_of(view.hwnd)))
        if asks and switched and not password:
            guards.mark("local.desk_pictures", "asked")
        return asks
