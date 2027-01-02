"""Input into real programs through the product's own View (mibo/desk/view.py), on a hosted runner nobody is using:

    python tools/desk_input_check.py --out DIR [--tree DIR] [--only front,dpi,focus,ribbon,ime,qt,wpf,clipboard,held,edge] [--strict]

- front: the person clicks Character Map (from another process), then Ctrl+End goes to Notepad; six tries. Windows gives
  the front only to the process whose input came last.
- dpi: at 125 %, a double click on a list item of a program that does not know the scale, after the person clicked elsewhere.
- focus: 23 Chinese characters typed where the focus is in Notepad; the line must say what the document then holds.
- ribbon: in WordPad, Bold pressed, then typing with no field named; with the focus off the document it must fail naming it.
- ime: Microsoft Pinyin open in Notepad (the workflow adds it), then the key A; the document must get the letter.
- qt: emoji and characters past the first plane typed into a Qt line edit (PySide6); the field must end exactly so.
- wpf: the same typed into a WPF text box, whose value reads half a character between the two keys of a surrogate pair.
- clipboard: a rich clipboard of the person's survives a paste with no history or cloud exclusions added; a WordPad copy
  too, losing only OLE's pointers into WordPad and formats offered with no data.
- held: another program holds the clipboard for 3 s while a paste is asked for.
- edge: a double click on a list item of a window half off the left of the screen lands on the screen.

It opens windows, moves the pointer and presses keys, so it refuses to run outside CI. `--tree` runs another copy of the
package (an earlier one, for a before). Writes result.json in DIR and prints one line a check.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as w
import json
import os
import subprocess
import sys
import time
from pathlib import Path

TRIES = 6
CHINESE = "你好，世界。中文输入要在记事本里完整地到达了。"
WIDE = "OK 👍🏽 👨‍👩‍👧 𠀀𝄞"
WORDPAD = r"C:\Program Files\Windows NT\Accessories\wordpad.exe"
LIST = r"""
using System; using System.Drawing; using System.IO; using System.Windows.Forms;
class P : Form {
  P(string log, int x) {
    Text = "Input check"; StartPosition = FormStartPosition.Manual; Location = new Point(x, 200); ClientSize = new Size(420, 260);
    var list = new ListView { Left = 10, Top = 10, Width = 400, Height = 240, View = View.Details, FullRowSelect = true };
    list.Columns.Add("Name", 380);
    foreach (var n in new[] { "apple", "banana", "cherry" }) list.Items.Add(n);
    list.DoubleClick += (s, e) => File.AppendAllText(log, "DOUBLE " + list.SelectedItems[0].Text + Environment.NewLine);
    Controls.Add(list);
  }
  [STAThread] static void Main(string[] a) { Application.Run(new P(a[0], int.Parse(a[1]))); }
}
"""
QT = """
import sys
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget
app = QApplication(sys.argv)
window = QWidget(); window.setWindowTitle("Qt check"); window.resize(500, 120)
box = QLineEdit(window); box.setAccessibleName("Qt field")
QVBoxLayout(window).addWidget(box)
window.show()
app.exec()
"""
WPF = """
Add-Type -AssemblyName PresentationFramework
$window = New-Object System.Windows.Window
$window.Title = "WPF check"; $window.Width = 500; $window.Height = 140
$box = New-Object System.Windows.Controls.TextBox
[System.Windows.Automation.AutomationProperties]::SetName($box, "Line")
$window.Content = $box
[void]$window.ShowDialog()
"""
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetClipboardData.restype = w.HANDLE
user32.SetClipboardData.argtypes = [ctypes.c_uint, w.HANDLE]
kernel32.GlobalAlloc.restype = w.HGLOBAL
kernel32.GlobalLock.argtypes = [w.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [w.HGLOBAL]
kernel32.GlobalSize.argtypes = [w.HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t
user32.RegisterClipboardFormatW.argtypes = [w.LPCWSTR]
EXCLUDED = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")


# --- the person's side: their own process, their own input

class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("mi", MOUSEINPUT)]


def person_click(x: int, y: int) -> None:
    """A click of the person's at a screen point, sent by this helper process, not by the one under test."""
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    user32.SetCursorPos(x, y)
    for flag in (0x0002, 0x0004):
        one = INPUT(type=0, mi=MOUSEINPUT(dwFlags=flag))
        user32.SendInput(1, ctypes.byref(one), ctypes.sizeof(INPUT))
        time.sleep(0.05)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYINPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 8)]


def person_escape() -> None:
    for flags in (0, 2):
        one = KEYINPUT(type=1, ki=KEYBDINPUT(wVk=0x1B, dwFlags=flags))
        user32.SendInput(1, ctypes.byref(one), ctypes.sizeof(KEYINPUT))


def hold_clipboard(seconds: float) -> None:
    user32.OpenClipboard(None)
    print("held", flush=True)
    time.sleep(seconds)
    user32.CloseClipboard()


def click_on(win32, hwnd: int) -> None:
    left, top, right, _bottom = win32.rect(hwnd)
    subprocess.run([sys.executable, __file__, "--click", str((left + right) // 2), str(top + 12)], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    time.sleep(0.4)


# --- the clipboard, read and set by this script alone

def clip_formats() -> dict[str, bytes]:
    out = {}
    for _ in range(40):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    try:
        fmt = user32.EnumClipboardFormats(0)
        while fmt:
            name = ctypes.create_unicode_buffer(80)
            user32.GetClipboardFormatNameW(fmt, name, 80)
            handle = user32.GetClipboardData(fmt) if fmt not in (2, 3, 9, 14) else None
            data = b""
            if handle:
                ptr = kernel32.GlobalLock(handle)
                if ptr:
                    data = ctypes.string_at(ptr, kernel32.GlobalSize(handle))
                    kernel32.GlobalUnlock(handle)
            out[name.value or str(fmt)] = data
            fmt = user32.EnumClipboardFormats(fmt)
    finally:
        user32.CloseClipboard()
    return out


def set_rich_clipboard() -> None:
    html = b"Version:0.9\r\nStartHTML:0\r\nEndHTML:0\r\nStartFragment:0\r\nEndFragment:0\r\n<b>tide</b>\0"
    items = [(13, "Low tide at 06:12.\0".encode("utf-16-le")), (user32.RegisterClipboardFormatW("HTML Format"), html),
             (user32.RegisterClipboardFormatW("Rich Text Format"), b"{\\rtf1 \\b tide\\b0}\0"),
             (user32.RegisterClipboardFormatW("Input check private"), b"\x01\x02\x03")]
    user32.OpenClipboard(None)
    user32.EmptyClipboard()
    for fmt, data in items:
        memory = kernel32.GlobalAlloc(0x0002, len(data))
        ctypes.memmove(kernel32.GlobalLock(memory), data, len(data))
        kernel32.GlobalUnlock(memory)
        user32.SetClipboardData(fmt, memory)
    user32.CloseClipboard()


# --- programs

class Bench:
    def __init__(self, out: Path):
        from mibo.desk.view import View
        from mibo.system import uia, win32
        self.View, self.uia, self.win32, self.out, self.started, self.cleared = View, uia, win32, out, [], []

    def launch(self, cmd: list[str], match) -> int:
        before = set(self.win32.top_windows())
        self.started.append(subprocess.Popen(cmd))
        end = time.monotonic() + 30
        while time.monotonic() < end:
            for h in self.win32.top_windows():
                if h not in before and self.win32.shown(h) and match(h):
                    time.sleep(1.0)
                    return h
            time.sleep(0.2)
        raise RuntimeError(f"no window for {cmd[0]}")

    def notepad(self) -> int:
        return self.launch(["notepad.exe"], lambda h: self.win32.class_of(h) == "Notepad")

    def charmap(self) -> int:
        return self.launch(["charmap.exe"], lambda h: "Character Map" in self.win32.title_of(h))

    def view(self, hwnd: int):
        return self.View(hwnd, self.win32.pid_of(hwnd))

    def node(self, view, *roles: str, name: str = "") -> int:
        for _ in range(5):
            # Qt builds its accessibility tree once asked for it.
            view.look()
            found = [i for i, n in view.nodes.items() if n.role in roles and (not name or n.name == name)]
            if found:
                break
            time.sleep(1.0)
        if not found:
            raise LookupError(f"no {'/'.join(roles)} {name!r} in: " + "; ".join(f"{n.role} {n.name!r}" for n in view.nodes.values())[:600])
        return found[0]

    def list_program(self, x: int) -> tuple[int, Path]:
        exe, log = self.out / "inputcheck.exe", self.out / "list.log"
        if not exe.exists():
            src = self.out / "inputcheck.cs"
            src.write_text(LIST, encoding="utf-8")
            root = Path(os.environ["SYSTEMROOT"]) / "Microsoft.NET"
            csc = next(p for p in (root / "Framework64" / "v4.0.30319" / "csc.exe", root / "Framework" / "v4.0.30319" / "csc.exe")
                       if p.exists())
            subprocess.run([str(csc), "/nologo", "/target:winexe", f"/out:{exe}", "/r:System.Windows.Forms.dll",
                            "/r:System.Drawing.dll", str(src)], check=True)
        log.write_text("", encoding="utf-8")
        return self.launch([str(exe), str(log), str(x)], lambda h: self.win32.title_of(h) == "Input check"), log

    def close(self) -> None:
        for p in self.started:
            p.kill()
        for h in self.win32.top_windows():
            if self.win32.class_of(h) in ("Notepad", "WordPadClass") or self.win32.title_of(h) in ("Input check", "Qt check", "WPF check"):
                self.win32.close(h)
        time.sleep(1.0)
        # Notepad may ask about unsaved text: nothing is saved.
        subprocess.run(["taskkill", "/f", "/im", "notepad.exe", "/im", "wordpad.exe", "/im", "charmap.exe"], capture_output=True)
        self.started = []


def quiet(fn):
    try:
        return fn()
    except Exception as e:
        # A refusal is the action's own line.
        return str(e) if type(e).__name__ == "Refused" else f"[raised] {type(e).__name__}: {e}"


# --- the checks

def front(b: Bench) -> dict:
    pad, chars = b.notepad(), b.charmap()
    view, lines, steps, interfered = b.view(pad), [], [], []
    real = getattr(b.win32, "bring", None)
    if real:
        # Which of its steps brought the window, for the record.
        b.win32.bring = lambda hwnd, keyed=True: steps.append(real(hwnd, keyed)) or steps[-1]
    try:
        for _ in range(TRIES):
            for _again in range(2):
                b.cleared.extend(clear_the_runner(b.win32)[:-1])
                click_on(b.win32, chars)
                line = quiet(lambda: view.key("Ctrl+End"))
                # The runner's own terminal opening in front during the try is no click of the person's: tried again once.
                if line.startswith("[ok]") or not runner_terminal(b.win32, b.win32.foreground()) or _again:
                    break
                interfered.append(line)
            lines.append(line)
            if not line.startswith("[ok]"):
                lines.append(f"then: {focus_over_time(b.win32)}")
    finally:
        if real:
            b.win32.bring = real
    ok = sum(line.startswith("[ok]") for line in lines)
    return {"ok": ok, "tries": TRIES, "steps": steps, "lines": lines, "runner interfered": interfered,
            "runner windows closed": b.cleared, "pass": ok == TRIES}


def focus_over_time(win32) -> list[str]:
    from mibo.system import uia
    seen = []
    for wait in (0, 1, 2):
        time.sleep(wait)
        f = uia.automation().AutomationElement.FocusedElement
        front = win32.foreground()
        seen.append(f"+{wait}s front {win32.class_of(front)!r} {Path(win32.exe_of(win32.pid_of(front)) or '').name}, focus "
                    + ("none" if f is None else f"{Path(win32.exe_of(f.Current.ProcessId) or '').name} {f.Current.Name!r}"))
    return seen


def dpi(b: Bench) -> dict:
    sys.path.insert(0, str(Path(__file__).parent))
    from pen_check import scaled
    scaled(125)
    try:
        chars = b.charmap()
        hwnd, log = b.list_program(300)
        view = b.view(hwnd)
        item = b.node(view, "listitem", "row", name="banana")
        click_on(b.win32, chars)
        line = quiet(lambda: view.double(item))
        time.sleep(1.0)
        events = log.read_text(encoding="utf-8").split()
    finally:
        scaled(100)
    return {"line": line, "events": events, "scale": 125, "pass": "banana" in events}


def focus(b: Bench) -> dict:
    assert len(CHINESE) == 23
    pad = b.notepad()
    view = b.view(pad)
    doc = b.node(view, "document", "textbox")
    line = quiet(lambda: view.type(None, CHINESE))
    time.sleep(2.0)
    holds = view.plain(doc)
    proved = "read back and it is there" in line
    return {"line": line, "holds after 2 s": holds, "proved": proved,
            "pass": line.startswith("[ok]") and proved and CHINESE in holds}


def ribbon(b: Bench) -> dict:
    if not os.path.exists(WORDPAD):
        return {"skipped": "no WordPad on this system"}
    pad = b.launch([WORDPAD], lambda h: b.win32.class_of(h) == "WordPadClass")
    view = b.view(pad)
    bold = b.node(view, "button", "checkbox", name="Bold")
    pressed = quiet(lambda: view.invoke(bold))
    A = b.uia.automation()
    f = A.AutomationElement.FocusedElement
    focused = f"{b.uia.role_of(f.Current.ControlType)} {f.Current.Name!r}"
    line = quiet(lambda: view.type(None, "Trip plan"))
    doc = b.node(view, "document")
    time.sleep(1.0)
    holds = view.plain(doc)
    in_doc = focused.startswith(("document", "textbox"))
    want = ("read back and it is there" in line) if in_doc else (line.startswith("[failed] the focus is on") and "Trip plan" not in holds)
    return {"pressed": pressed, "focus before typing": focused, "line": line, "document holds": holds, "pass": want}


def ime(b: Bench) -> dict:
    pad = b.notepad()
    view = b.view(pad)
    doc = b.node(view, "document", "textbox")
    view.forward()
    # Microsoft Pinyin, in Chinese mode, in Notepad's thread (WM_INPUTLANGCHANGEREQUEST, then IMC_SETOPENSTATUS and
    # IMC_SETCONVERSIONMODE on its default IME window).
    user32.PostMessageW(pad, 0x0050, 0, 0x08040804)
    time.sleep(1.0)
    win32 = b.win32
    imm = ctypes.WinDLL("imm32")
    imm.ImmGetDefaultIMEWnd.restype = w.HWND
    focus_hwnd = win32.focus_window() if hasattr(win32, "focus_window") else pad
    box = imm.ImmGetDefaultIMEWnd(w.HWND(focus_hwnd))
    user32.SendMessageW(box, 0x283, 0x6, 1)
    user32.SendMessageW(box, 0x283, 0x2, 9)
    layout = user32.GetKeyboardLayout(user32.GetWindowThreadProcessId(pad, None)) & 0xFFFFFFFF
    opened = user32.SendMessageW(box, 0x283, 0x5, 0)
    # Windows 11's Notepad opens with the text of its last session.
    was = view.plain(doc)
    line = quiet(lambda: view.key("A"))
    time.sleep(1.0)
    holds = view.plain(doc)
    composing = [win32.class_of(h) for h in win32.top_windows() if win32.shown(h) and "IME" in win32.class_of(h).upper()]
    still_open = user32.SendMessageW(box, 0x283, 0x5, 0)
    return {"layout": hex(layout), "open before": opened, "line": line, "document holds": holds, "ime windows shown": composing,
            "open after": still_open, "pass": holds.rstrip("\n").lower() == (was.rstrip("\n") + "a").lower() and (not opened or still_open == opened),
            "pinyin": bool(opened)}


def qt(b: Bench) -> dict:
    try:
        import PySide6  # noqa: F401
    except ImportError:
        return {"skipped": "no PySide6"}
    script = b.out / "qtcheck.py"
    script.write_text(QT, encoding="utf-8")
    hwnd = b.launch([sys.executable, str(script)], lambda h: b.win32.title_of(h) == "Qt check")
    view = b.view(hwnd)
    box = b.node(view, "textbox")
    line = quiet(lambda: view.type(box, WIDE))
    time.sleep(1.5)
    holds = view.plain(box)
    return {"line": line, "holds": holds, "pass": line.startswith("[ok]") and holds == WIDE}


def wpf(b: Bench) -> dict:
    hwnd = b.launch(["powershell", "-NoProfile", "-STA", "-Command", WPF], lambda h: b.win32.title_of(h) == "WPF check")
    view = b.view(hwnd)
    box = b.node(view, "textbox", name="Line")
    line = quiet(lambda: view.type(box, WIDE))
    time.sleep(1.5)
    holds = view.plain(box)
    return {"line": line, "holds": holds, "pass": line.startswith("[ok]") and holds == WIDE}


def clipboard(b: Bench) -> dict:
    pad = b.notepad()
    view = b.view(pad)
    doc = b.node(view, "document", "textbox")
    set_rich_clipboard()
    theirs = clip_formats()
    line = quiet(lambda: view.paste(doc, "pasted by the check"))
    after = clip_formats()
    out = {"line": line, "formats before": sorted(theirs), "formats after": sorted(after),
           "exclusions added": [n for n in EXCLUDED if n in after and n not in theirs],
           "lost or changed": [n for n, data in theirs.items() if after.get(n) != data]}
    out["pass"] = line.startswith("[ok]") and not out["exclusions added"] and not out["lost or changed"]
    if os.path.exists(WORDPAD):
        wp = b.launch([WORDPAD], lambda h: b.win32.class_of(h) == "WordPadClass")
        words = b.view(wp)
        words_doc = b.node(words, "document")
        words.set_value(words_doc, "A WordPad copy")
        words.key("Ctrl+A")
        words.key("Ctrl+C")
        time.sleep(0.5)
        copied = clip_formats()
        line = quiet(lambda: view.paste(doc, " and again"))
        kept = clip_formats()
        lost = sorted(set(copied) - set(kept))
        out["wordpad"] = {"line": line, "formats before": {n: len(d) for n, d in sorted(copied.items())}, "lost": lost,
                          "exclusions added": [n for n in EXCLUDED if n in kept and n not in copied]}
        # Only OLE's pointers into WordPad may go, which mean nothing once another program has owned the clipboard, and
        # formats it offers with no data (its EnterpriseDataProtectionId outside an information protection policy).
        out["pass"] = out["pass"] and line.startswith("[ok]") and not out["wordpad"]["exclusions added"] and \
            all(n in b.win32.OLE_OWN or not copied[n] for n in lost)
    return out


def held(b: Bench) -> dict:
    pad = b.notepad()
    view = b.view(pad)
    doc = b.node(view, "document", "textbox")
    holder = subprocess.Popen([sys.executable, __file__, "--hold", "3"], stdout=subprocess.PIPE, text=True)
    holder.stdout.readline()
    start = time.monotonic()
    line = quiet(lambda: view.paste(doc, "pasted while held"))
    took = round(time.monotonic() - start, 2)
    holder.wait()
    time.sleep(0.5)
    holds = view.plain(doc)
    out = {"line": line, "seconds": took, "holds": holds, "pass": line.startswith("[ok]") and "pasted while held" in holds}
    if not out["pass"] and "WindowsApps" in (b.win32.exe_of(b.win32.pid_of(pad)) or ""):
        # The Store Notepad reads the clipboard when clicked and, while another program holds it, takes keys late and
        # wrongly (Ctrl+V as "v"); the product's line must then say the text is not there (run 53160221388).
        out["known"] = "Store Notepad takes keys late while the clipboard is held"
        out["pass"] = "not the text given" in line
    return out


def edge(b: Bench) -> dict:
    hwnd, log = b.list_program(-250)
    view = b.view(hwnd)
    item = b.node(view, "listitem", "row", name="banana")
    line = quiet(lambda: view.double(item))
    time.sleep(1.0)
    events = log.read_text(encoding="utf-8").split()
    at = line.split("double-clicked at ")[-1].rstrip(")").split(",") if "double-clicked at" in line else []
    on_screen = bool(at) and int(at[0].split(")")[0]) >= 0
    return {"line": line, "events": events, "on screen": on_screen, "pass": "banana" in events and on_screen}


def runner_terminal(win32, h: int) -> bool:
    return bool(h) and win32.class_of(h) == "CASCADIA_HOSTING_WINDOW_CLASS" and "wsl" in win32.title_of(h).lower()


def clear_the_runner(win32) -> list[str]:
    """The hosted Windows 11 image starts with a Microsoft account sign-in in front, and Search after it, which nobody
    answers and no program can take the front from: the sign-in's process is ended and Search closed with Esc from the
    person's side, as a person would. A few minutes after it starts, it opens a terminal on wsl.exe in front (run
    53167120537): ended too. What was in front at each turn, for the record."""
    seen = []
    for _ in range(6):
        h = win32.foreground()
        exe = os.path.basename(win32.exe_of(win32.pid_of(h))) if h else ""
        seen.append(f"{win32.class_of(h)!r} {win32.title_of(h)!r} {exe}" if h else "")
        wsl = runner_terminal(win32, h)
        if not h or (win32.class_of(h) != "Windows.UI.Core.CoreWindow" and not wsl):
            break
        if exe.lower() == "wwahost.exe" or wsl:
            subprocess.run(["taskkill", "/f", "/pid", str(win32.pid_of(h))], capture_output=True)
        else:
            subprocess.run([sys.executable, __file__, "--escape"], check=True)
        time.sleep(1.5)
    return seen


CHECKS = {"front": front, "dpi": dpi, "focus": focus, "ribbon": ribbon, "ime": ime, "qt": qt, "wpf": wpf, "clipboard": clipboard,
          "held": held, "edge": edge}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="input-out")
    parser.add_argument("--tree", default="")
    parser.add_argument("--only", default=",".join(CHECKS))
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--click", nargs=2, type=int)
    parser.add_argument("--hold", type=float)
    parser.add_argument("--escape", action="store_true")
    args = parser.parse_args()
    if args.click:
        person_click(*args.click)
        return 0
    if args.escape:
        person_escape()
        return 0
    if args.hold:
        hold_clipboard(args.hold)
        return 0
    if os.environ.get("GITHUB_ACTIONS") != "true" or sys.platform != "win32":
        print("desk_input_check runs on a hosted Windows runner only: it opens windows and presses keys")
        return 2
    sys.path.insert(0, os.path.abspath(args.tree or Path(__file__).parent.parent))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    bench, result = Bench(out), {}
    result["runner"] = {"front at start": clear_the_runner(bench.win32), "mibo": sys.modules["mibo"].__file__, "pass": True}
    print(f"runner     {json.dumps(result['runner'], ensure_ascii=False)}", flush=True)
    for name in args.only.split(","):
        try:
            result[name] = CHECKS[name](bench)
        except Exception as e:
            result[name] = {"raised": f"{type(e).__name__}: {e}", "pass": False}
        finally:
            bench.close()
        row = result[name]
        print(f"{name:10} {'skipped' if 'skipped' in row else 'pass' if row.get('pass') else 'FAIL'}  "
              f"{json.dumps(row, ensure_ascii=False)[:600]}", flush=True)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    failed = [n for n, row in result.items() if "skipped" not in row and not row.get("pass")]
    return 1 if args.strict and failed else 0


if __name__ == "__main__":
    sys.exit(main())
