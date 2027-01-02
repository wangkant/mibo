"""How the character writes into a field of another program's window: up the ladder UI automation tools climb
(`uia.climb`), keys posted to the window where it stands before any that need it in front, the field read back after every
rung, and never into a password field. Functions of a `view.View`, through its `act`, `live`, `forward`, `focus_on`,
`focused_ok`, `behind_field` and `plain`.
"""
from __future__ import annotations

import time
from collections.abc import Callable

from mibo.system import uia, win32
from mibo.text.pagewords import clip, quote

# The keys sent to a field have all landed once what it holds stays the same this long; they are waited for this long
# and this long more a character, up to the last: a WPF box on Windows Server 2025 took 320 in 4 s, and Notepad on
# Windows 11 on Arm is slower [own choice].
STILL_S, LANDS_S, LANDS_PER_CHAR_S, LANDS_MAX_S = 0.15, 0.5, 0.05, 15.0
# Keys that have not all landed are waited for until nothing changes this long: Notepad on Windows 11 on Arm paused past
# STILL_S after the first of 23 characters (run 53154846818) [own choice].
MISSED_S = 1.0
# The roles a control that draws itself gives, which take text where they offer a way to write or read it (a terminal,
# a code editor's surface, a page's editable region): WordPad's ribbon is a pane whose value is its name.
OWN_DRAWN = {"custom", "group"}


def held_by(el) -> str | None:
    """What a live element holds now, or None when it offers no way to say."""
    A = uia.automation()
    if el.GetCurrentPropertyValue(A.AutomationElement.IsTextPatternAvailableProperty):
        return str(el.GetCurrentPattern(A.TextPattern.Pattern).DocumentRange.GetText(-1))
    if el.GetCurrentPropertyValue(A.AutomationElement.IsValuePatternAvailableProperty):
        return str(el.GetCurrentPropertyValue(A.ValuePattern.ValueProperty) or "")
    return None


def set_value(view, ident: int, text: str, append: bool = False) -> str:
    """Replace what a field holds with `text` (or, with `append`, add it after what it holds), up the ladder
    `climb` names: its value pattern or the edit control's own messages, then the focus and keys, then a real
    click and keys, then a click and a paste. The field is read back after each rung, and the line says what
    it holds. Never into a password field."""
    ident, n = _field(view, ident)
    A = uia.automation()
    want = text.replace("\r\n", "\n")
    op = "append to" if append else "set"

    def body() -> str:
        if not append and len(view.text_of(ident)) > uia.DOCUMENT_MAX:
            # The look showed only its beginning: writing that back would cut the rest off.
            raise uia.Refused(f"[failed] {view.describe(ident)} holds more text than the look shows; setting it "
                              f"would lose the rest. Use append, or the program's own find and replace")
        was = _unfilled(n, view.plain(ident)) if append else ""
        # Added to a document, text starts on a line of its own.
        apart = append and n.role == "document" and was and not was.endswith("\n") and not want.startswith("\n")
        whole = was + ("\n" if apart else "") + want if append else want
        add = whole[len(was):] if append else whole
        start = [win32.VK["Ctrl"], win32.VK["End"]] if append else [win32.VK["Ctrl"], ord("A")]

        def landed(holds: str) -> bool:
            return uia.same_text(holds, whole)

        def by_value() -> None:
            if "value" in n.patterns and not n.readonly:
                n.el.GetCurrentPattern(A.ValuePattern.Pattern).SetValue(
                    whole.replace("\n", "\r\n") if n.hwnd and win32.multiline(n.hwnd) else whole)
            else:
                win32.edit_replace(n.hwnd, add, whole=not append, end=append)
        rungs = [(uia.BY_KEYS, _rung(view, n, ident, add, landed, start=start)),
                 (uia.BY_CLICK, _rung(view, n, ident, add, landed, click=True, start=start)),
                 (uia.BY_PASTE, _rung(view, n, ident, add, landed, click=True, paste=True, start=start))]
        if _posts(view, add):
            rungs.insert(0, (uia.BY_POSTED, _posted(view, n, ident, add, landed, start=start)))
        # A combo box's edit takes a set value without telling its program (a file dialog then saves under
        # the old name), so that one is typed.
        if not win32.in_combo(n.hwnd) and (("value" in n.patterns and not n.readonly) or (
                n.hwnd and win32.edit_box(n.hwnd))):
            rungs.insert(0, (uia.BY_VALUE, by_value))
        # Appended text typed twice would be there twice; a whole text written again only replaces itself.
        return _climbed(view, op, ident, rungs, _reader(view, n, ident), landed, again=not append,
                        lead=f" = {quote(clip(text, 60))}",
                        proof="read back and it holds exactly that" + (
                            " after what it held" if append and was else ""))
    return view.act("append" if append else "set", ident, body, wait=0)


def type_into(view, ident: int | None, text: str) -> str:
    """Type `text` at the caret of `ident`, up the ladder `climb` names: an edit control's own messages, then
    the focus and real keys, then a real click and keys, then a click and a paste; a line break goes as
    Shift+Enter. The field is read back after each rung. Without `ident`, real keys where the focus is. Never
    into a password field."""
    ident, n = _field(view, ident)
    if n is None:
        return view.act("type", None, lambda: _type_at_focus(view, text))

    def body() -> str:
        read = _reader(view, n, ident)
        chosen = view.chosen if view.chosen is not None and view.chosen[0] == ident and read else None
        landed = _inserted(text, read() if read else "") if chosen is None else _over(text, read(), chosen)
        said: list[str] = []
        # Words selected just before are typed over where they stand: a click would put the caret elsewhere.
        rungs = [(uia.BY_KEYS, _rung(view, n, ident, text, landed, said=said))] + ([
            (uia.BY_CLICK, _rung(view, n, ident, text, landed, click=True, said=said)),
            (uia.BY_PASTE, _rung(view, n, ident, text, landed, click=True, paste=True))] if chosen is None else [
            (uia.BY_FOCUS_PASTE, _rung(view, n, ident, text, landed, paste=True))])
        if _beyond_keys(text):
            # Characters past the first plane go as two keys each, which a Qt program takes out of order; the
            # clipboard carries them whole, as Windows' own text services do.
            rungs.insert(0, (uia.BY_FOCUS_PASTE, _rung(view, n, ident, text, landed, paste=True)))
        elif _posts(view, text):
            rungs.insert(0, (uia.BY_POSTED, _posted(view, n, ident, text, landed)))
        if n.hwnd and win32.edit_box(n.hwnd) and not win32.in_combo(n.hwnd):
            rungs.insert(0, (uia.BY_MESSAGES, lambda: win32.edit_replace(n.hwnd, text, whole=False)))
        line = _climbed(view, "type into", ident, rungs, read, landed, again=False,
                        lead=f" {quote(clip(text, 60))}", proof="read back and it is there")
        return line + "".join(said)
    return view.act("type", ident, body, wait=0)


def _type_at_focus(view, text: str) -> str:
    """Real keys where the focus is, into a field alone, read back once they stopped arriving."""
    view.forward()
    view.focused_ok(True)
    field = _focused_field()
    read = (lambda: held_by(field)) if held_by(field) is not None else None
    was = read() if read else ""
    type_keys(view, text, read, _inserted(text, was))
    if read is None:
        return f" {quote(clip(text, 60))}; {uia.UNREAD}"
    holds = read()
    if not _inserted(text, was)(holds):
        raise uia.Refused(f"[failed] type at the focus: once the keys stopped arriving, {_named(field)} holds "
                          f"{quote(clip(holds, 200))}, which does not have the text given; no more was typed, so "
                          f"nothing goes in twice. Look again")
    return f" {quote(clip(text, 60))}, read back and it is there"


def paste_into(view, ident: int | None, text: str) -> str:
    """Put `text` in at the caret of `ident` as Ctrl+V does, focused by UI Automation, else by a real click: the
    person's clipboard is kept, the text set there, Ctrl+V sent once the focus is checked, and their clipboard
    put back once the field shows the text. Without `ident`, where the focus is. Never into a password field."""
    ident, n = _field(view, ident)
    if n is None:
        return view.act("paste", None, lambda: _paste_at_focus(view, text))

    def body() -> str:
        read = _reader(view, n, ident)
        landed = _inserted(text, read() if read else "")
        rungs = [(uia.BY_FOCUS_PASTE, _rung(view, n, ident, text, landed, paste=True)),
                 (uia.BY_PASTE, _rung(view, n, ident, text, landed, click=True, paste=True)),
                 # Another program may hold the clipboard: the text typed instead.
                 (uia.BY_KEYS, _rung(view, n, ident, text, landed))]
        return _climbed(view, "paste into", ident, rungs, read, landed, again=False,
                        lead=f" {quote(clip(text, 60))}", proof="read back and it is there")
    return view.act("paste", ident, body, wait=0)


def _paste_at_focus(view, text: str) -> str:
    """A paste where the focus is, read back from the focused element when it offers a way."""
    A = uia.automation()
    want = uia.plain_text(text)
    view.forward()
    view.focused_ok(True)
    field = A.AutomationElement.FocusedElement
    got: list[str | None] = [None]

    def landed() -> bool:
        got[0] = held_by(field)
        return got[0] is not None and want in uia.plain_text(got[0])
    try:
        _paste_keys(text, landed)
    except win32.ClipboardHeld as e:
        return _type_at_focus(view, text) + f" (typed, as {e})"
    if got[0] is None:
        return f" {quote(clip(text, 60))} (through the clipboard, theirs put back)"
    if want not in uia.plain_text(got[0]):
        raise uia.Refused(f"[failed] paste into the focused field: after pasting, it holds "
                          f"{quote(clip(got[0], 200))}, which does not have the text given")
    return f" {quote(clip(text, 60))} (through the clipboard, theirs put back), read back and it is there"


# --- the steps of a write

def _field(view, ident: int | None) -> tuple[int | None, uia.Node | None]:
    """The id and node a write goes into, read again (None, None for where the focus is); refused for a
    password field."""
    if ident is None:
        return None, None
    ident = view.live(ident)
    n = view.node(ident)
    if n.secret:
        raise uia.Refused(f"[refused] {view.describe(ident)} is a password field: it is for the person to fill")
    return ident, n


def _rung(view, n: uia.Node, ident: int, text: str, landed: Callable[[str], bool], *, click: bool = False,
          paste: bool = False, start: list[int] | None = None, said: list[str] | None = None) -> Callable[[], None]:
    """One rung of real input: the focus put in `n` (by a click with `click`), the `start` keys, then `text`
    typed or, with `paste`, pasted until the field shows it. Given `said`, typed text a program took out of order is set
    right by the field's value, and the line says so there."""
    def act() -> None:
        # Their Stop during the rung before, which waited for its keys to land, ends the write before another way clicks or pastes.
        why = view.halted()
        if why:
            raise uia.Refused(f"[{why}] stopped while writing, before {'a click and ' if click else ''}{'a paste' if paste else 'keys'}")
        view.focus_on(n, click)
        if start:
            win32.chord(start)
        if paste:
            _paste_keys(text, lambda: landed(view.plain(ident)))
            return
        was = _unfilled(n, view.plain(ident)) if said is not None else ""
        type_keys(view, text, lambda: view.plain(ident), landed)
        if said is None or "value" not in n.patterns or n.readonly:
            return
        holds = view.plain(ident)
        right = None if landed(holds) else _put_right(was, holds, text)
        if right is not None:
            n.el.GetCurrentPattern(uia.automation().ValuePattern.Pattern).SetValue(right)
            said.append(" (the program took the keys out of order; set right by its value)")
    return act


def _posts(view, text: str) -> bool:
    """Whether text may first be posted to the window where it stands: a window that takes posted keys, and text whose every
    character is one key (one past the first plane is two, which some programs take out of order)."""
    return bool(text) and not _beyond_keys(text) and win32.posts(view.hwnd, "keys")


def _posted(view, n: uia.Node, ident: int, text: str, landed: Callable[[str], bool], *,
            start: list[int] | None = None) -> Callable[[], None]:
    """The rung that posts the `start` keys and `text` to the field's window, which stays where it stands (dsh's window-directed
    typeText); missed where its focus could not be put in the field or Windows took none of it."""
    def act() -> None:
        why = view.halted()
        if why:
            raise uia.Refused(f"[{why}] stopped while writing, before the keys")
        to = view.behind_field(n)
        if not to:
            raise uia.Missed("its focus could not be put in the field where the window stands")
        if (start and not win32.post_keys(to, start)) or not win32.post_chars(to, text):
            raise uia.Missed("Windows took no posted key there")
        _landed(view, lambda: view.plain(ident), len(text), landed)
    return act


def _climbed(view, op: str, ident: int, rungs: list, read: Callable[[], str] | None,
             landed: Callable[[str], bool], *, again: bool, lead: str, proof: str) -> str:
    """The ladder climbed for one write: the end of its line (`lead` the text written, `proof` what reading it
    back found), or the write refused with what to do next."""
    rung, holds, tried = uia.climb(rungs, read, landed, again=again)
    if not rung:
        raise _missed(view, op, ident, holds, tried, len(tried) < len(rungs), read is not None)
    if read is None:
        return f"{lead}{uia.HOW[rung]}; {uia.UNREAD}"
    return f"{lead}{uia.HOW[rung]}, {proof}" + uia.tried_before(tried)


def _reader(view, n: uia.Node, ident: int) -> Callable[[], str] | None:
    """How a write reads its field back, or None when the field offers no way to read its text."""
    return (lambda: view.plain(ident)) if {"value", "text"} & set(n.patterns) else None


def _unfilled(n: uia.Node, holds: str) -> str:
    """What an empty field holds, as text written after it: nothing, where the field shows only its own name
    (Chromium reads an empty box as its placeholder, which is also its name)."""
    return "" if n.name and uia.same_text(holds, n.name) else holds


def _over(text: str, was: str, chosen: tuple[int, int, str]) -> Callable[[str], bool]:
    """Whether a field holds `text` in place of the words `select_text` chose in it (`chosen`), all else as it was."""
    _ident, at, words = chosen
    want = was[:at] + text + was[at + len(words):]
    return lambda holds: uia.same_text(holds, want)


def _inserted(text: str, was: str) -> Callable[[str], bool]:
    """Whether a field holds `text` once more than it did before (`was`): text put in at the caret."""
    want = uia.plain_text(text)
    return lambda holds: uia.plain_text(holds).count(want) > uia.plain_text(was).count(want)


def _missed(view, op: str, ident: int, holds: str, tried: list[str], partly: bool, readable: bool) -> uia.Refused:
    """Why a write took on no rung, with what to do next: never the same write again."""
    what = view.describe(ident)
    n = view.node(ident)
    if not readable:
        return uia.Refused(f"[failed] {op} {what}: tried {'; then '.join(tried)}; none got to the field. Nothing "
                           f"was written: look again (another control may have to be pressed first), or "
                           f"ask_person and say what the window shows")
    shown = (f"only its own name {quote(clip(holds, 60))}, as an empty field shows its placeholder"
             if n.name and uia.same_text(holds, n.name) else quote(clip(holds, 200)))
    if partly:
        return uia.Refused(f"[failed] {op} {what}: once {tried[-1]} stopped changing it, it holds {shown}, which is "
                           f"not the text given; no other way was tried, so nothing goes in twice. Set the field to "
                           f"the whole text to correct it")
    held = next((t for t in tried if "clipboard is held" in t), "")
    if held:
        return uia.Refused(f"[failed] {op} {what}: tried {'; then '.join(tried)}; after them it holds {shown}, not the "
                           f"text given, while another program held the clipboard. Look again before trying once more")
    return uia.Refused(f"[failed] {op} {what}: tried {'; then '.join(tried)}; after them it holds {shown}. "
                       f"Nothing was written, and set, type or paste again will not take either: look again "
                       f"(another control may have to be pressed first, such as a new chat or an edit button, or "
                       f"the text goes in another field), or ask_person and say what the window shows")


def _paste_keys(text: str, landed: Callable[[], bool]) -> None:
    """Ctrl+V with `text` on the clipboard, the person's own put back once `landed()` (the program reads the
    clipboard when it handles the keys), 2 * SETTLE_S at most."""
    theirs = win32.clipboard_save()
    win32.clipboard_put(win32.clipboard_text(text))
    try:
        win32.chord([win32.VK["Ctrl"], ord("V")])
        # The program reads the clipboard as it takes the keys: theirs goes back only after that.
        win32.handled(win32.foreground())
        end = time.monotonic() + 2 * uia.SETTLE_S
        while not landed() and time.monotonic() < end:
            time.sleep(uia.POLL_S)
    finally:
        try:
            win32.clipboard_put(theirs)
        except win32.ClipboardHeld as e:
            # Ctrl+V went: a held clipboard now must not make a later rung write the text again.
            raise uia.Refused(f"[failed] Ctrl+V was pressed, then {e}, so the person's own clipboard could not be put "
                              f"back and holds the text given. Look again before writing more, and tell the person "
                              f"their clipboard was replaced") from None


def _focused_field():
    """The element with the keyboard focus, when it takes text: an edit box or a document, or a control of its own
    drawing whose value can be written or whose text can be read (pywinauto types into an element it is given, not
    wherever the focus is). A pane or a button never is, though a ribbon's pane gives its name as a value."""
    A = uia.automation()
    f = A.AutomationElement.FocusedElement
    role = uia.role_of(f.Current.ControlType)
    if role in uia.FIELDS or (role in OWN_DRAWN and (f.GetCurrentPropertyValue(
            A.AutomationElement.IsTextPatternAvailableProperty) or (
            f.GetCurrentPropertyValue(A.AutomationElement.IsValuePatternAvailableProperty)
            and not f.GetCurrentPropertyValue(A.ValuePattern.IsReadOnlyProperty)))):
        return f
    raise uia.Refused(f"[failed] the focus is on {_named(f)}, not a field; nothing was typed. Give the field's ref, so it "
                      f"is clicked into first")


def _named(el) -> str:
    return f"{uia.role_of(el.Current.ControlType)} {quote(clip(uia.norm(el.Current.Name), 40))}"


def _beyond_keys(text: str) -> bool:
    """Whether `text` holds a character past the first plane, which goes as two keys (a surrogate pair)."""
    return any(ord(ch) > 0xFFFF for ch in text)


def _put_right(was: str, holds: str, text: str) -> str | None:
    """What a field should hold when typing `text` into `was` left `holds`: every character of it went in, together at
    one place, but out of order; None when that is not so."""
    was, holds = uia.plain_text(was), uia.plain_text(holds)
    head = 0
    while head < min(len(was), len(holds)) and was[head] == holds[head]:
        head += 1
    tail = 0
    while tail < min(len(was), len(holds)) - head and was[-1 - tail] == holds[-1 - tail]:
        tail += 1
    if head + tail != len(was) or sorted(holds[head:len(holds) - tail]) != sorted(uia.plain_text(text)):
        return None
    return was[:head] + uia.plain_text(text) + was[head:]


def _landed(view, read: Callable[[], str | None], count: int, done: Callable[[str], bool]) -> None:
    """Until the keys sent stopped arriving: the program has handled its input, and what the field holds is `done` and
    stays so STILL_S, or stays the same MISSED_S. Refused when it is still changing MISSED_S past the wait for `count`
    characters."""
    win32.handled(view.hwnd)
    most = min(LANDS_S + LANDS_PER_CHAR_S * count, LANDS_MAX_S)
    end = time.monotonic() + most
    holds, since = read(), time.monotonic()
    while True:
        now, quiet = time.monotonic(), time.monotonic() - since
        if (quiet >= STILL_S and done(holds or "")) or quiet >= MISSED_S:
            return
        if now >= end + MISSED_S:
            raise uia.Refused(f"[failed] the field was still taking the keys after {most + MISSED_S:g}s; it holds "
                              f"{quote(clip(holds or '', 200))} so far. Look again before writing more")
        time.sleep(uia.POLL_S)
        fresh = read()
        if fresh != holds:
            holds, since = fresh, time.monotonic()


def type_keys(view, text: str, read: Callable[[], str | None] | None = None,
              done: Callable[[str], bool] = lambda holds: False) -> None:
    """Real keystrokes in short runs; between runs, a stop or a focus that moved ends the typing. With `read`, it ends
    once they all landed (SendInput returns as they are queued, before the program takes them); `done` says when the field
    holds what they were to write."""
    A = uia.automation()
    start = list(A.AutomationElement.FocusedElement.GetRuntimeId())
    win32.handled(view.hwnd)
    for i in range(0, len(text), 40):
        why = view.halted()
        if why:
            raise uia.Refused(f"[{why}] stopped while typing, after {i} characters")
        view.focused_ok(True)
        if list(A.AutomationElement.FocusedElement.GetRuntimeId()) != start:
            raise uia.Refused(f"[failed] the focus moved while typing, after {i} characters; look again")
        win32.type_text(text[i:i + 40])
    if read is not None:
        _landed(view, read, len(text), done)
