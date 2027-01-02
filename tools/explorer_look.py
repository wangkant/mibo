"""Check on a real desktop that Mibo reads all of File Explorer and the windows it raises, with no model.

    python tools/explorer_look.py --home DIR [--tree DIR] [--only look,menu,conflict,extract,stale] [--out FILE]

Each check drives the product's own Hands (mibo/desk) on windows it starts itself, as tools/desk_manners.py does, with
every card answered yes and a stand-in reviewer:

- look: File Explorer on a folder of 40 files. Counted: the named controls of the look against those UI Automation's
  own walker finds in the same window (the look's filters applied to both), the names it must show (the address bar,
  New, View, Sort, the navigation pane's Home on Windows 11), and how many of the 40 files the look names.
- menu: a file's right-click menu; whether its items are read (Show more options on Windows 11, Properties before).
- conflict: a file pasted into a folder that has one of that name; whether Replace or Skip Files is read, and Skip
  pressed in it keeps the old file.
- extract: Extract All from a zip file's menu; whether the wizard is read and its Extract button extracts.
- stale: Alt+F in Notepad, then a key; with the Chinese (Pinyin) input method on, a letter then a key. Whether the key
  after is refused as stale.

It refuses to run off a CI runner: it opens windows and sends real keys. `--tree` measures another copy of the package
(an earlier one, for a before).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import desk_manners as dm

FILES = 40
# The names the look must hold on Windows 11's File Explorer (windows-2025), as UI Automation's walker finds them.
WINDOWS_11 = ("Address", "New", "View", "Sort", "Home")
SHOW_MORE = re.compile(r"show more options|properties", re.I)


def walked(b, hwnd: int) -> list[str]:
    """The named controls of a window as UI Automation's ControlViewWalker finds them, with no cache: on the screen,
    not under the frame's title bar or scroll bars, drawn by the window's own process."""
    uia = b.uia
    A = uia.automation()
    walker = A.TreeWalker.ControlViewWalker
    pid = b.win32.pid_of(hwnd)
    out, todo = [], [walker.GetFirstChild(uia.element(hwnd))]
    while todo and len(out) < uia.NODES_MAX:
        el = todo.pop()
        if el is None:
            continue
        todo.append(walker.GetNextSibling(el))
        try:
            now = el.Current
            role = uia.role_of(now.ControlType)
            if role in uia.SKIPPED or now.ProcessId != pid:
                continue
            # What is on the screen counts, also under a window that says it is off it.
            if role in uia.CONTROLS and uia.norm(now.Name) and not now.IsOffscreen:
                out.append(uia.norm(now.Name))
        except Exception:
            # A container whose control type the library does not know: what is under it still counts.
            pass
        todo.append(walker.GetFirstChild(el))
    return out


def outline(b, hwnd: int, depth: int = 4) -> list[str]:
    """The window's raw tree a few levels down and its child windows, for reading what a look missed."""
    uia = b.uia
    A = uia.automation()
    walker = A.TreeWalker.RawViewWalker
    out = [f"hwnd {w} {b.win32.class_of(w)} pid {b.win32.pid_of(w)}" for w in b.win32.child_windows(hwnd)]

    def down(el, level: int) -> None:
        child = walker.GetFirstChild(el)
        while child is not None and len(out) < 500:
            try:
                c = child.Current
                out.append(f"{'  ' * level}{uia.role_of(c.ControlType)} {uia.norm(c.Name)[:40]!r} cls={c.ClassName} "
                           f"pid={c.ProcessId} hwnd={c.NativeWindowHandle} off={c.IsOffscreen}")
            except Exception as e:
                out.append(f"{'  ' * level}! {type(e).__name__}")
            if level < depth:
                down(child, level + 1)
            child = walker.GetNextSibling(child)
    down(uia.element(hwnd), 0)
    return out


def shell(b, w: int) -> bool:
    """Whether a window is File Explorer's, of any of its processes (a runner has more than one)."""
    return os.path.basename(b.win32.exe_of(b.win32.pid_of(w))).lower() == "explorer.exe"


def folder(b, name: str) -> Path:
    root = Path(os.environ.get("RUNNER_TEMP", b.home)) / "explorer-look" / name
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    return root


def launch(b, cmd: list[str], cls: str) -> int:
    """A new shown window of class `cls`, placed at the screen's top left, 1000 by 700."""
    before = set(b.win32.top_windows())
    subprocess.Popen(cmd)
    end = time.monotonic() + 20
    while time.monotonic() < end:
        time.sleep(0.2)
        for h in b.win32.top_windows():
            if h not in before and b.win32.shown(h) and b.win32.class_of(h) == cls:
                b.windows.add(h)
                b.ours.add(b.win32.pid_of(h))
                time.sleep(1.0)
                b.win32.place(h, 40, 40, 1000, 700)
                time.sleep(0.5)
                return h
    raise SystemExit(f"no {cls} window came up for {cmd}")


def explorer(b, where: Path) -> int:
    return launch(b, ["explorer.exe", str(where)], "CabinetWClass")


def yes(b):
    """Every card answered yes; the cards are kept."""
    def card(card: dict) -> dict:
        b.cards.append({"type": card.get("type"), "kind": card.get("kind", ""), "target": card.get("target", "")})
        return {"yes": True}
    return card


def hands(b, hwnd: int, task: str):
    def start():
        h = b.hands_mod.Hands(b.home / "runtime" / "desktop", ask=yes(b), who="Mibo", lang="en", kinds=b.kinds,
                              pill=dm.Pill(), review=lambda action: b.review(task, action))
        h.begin(task)
        out = h.use(hwnd)
        assert out["status"] == "ok", out
        return h
    return b.on(start)


def act(b, h, *actions) -> list[str]:
    return [r["line"][:240] for r in b.on(h.batch, list(actions), False)["results"]]


def look(b, h) -> str:
    return b.on(h.look).get("state", "")


def check_look(b) -> dict:
    h = None
    where = folder(b, "forty")
    for i in range(FILES):
        (where / f"file{i:02}.txt").write_text(str(i), encoding="utf-8")
    hwnd = explorer(b, where)
    try:
        h = hands(b, hwnd, "List the files in this folder")
        time.sleep(1.5)
        state = look(b, h)
        mine = sorted({n.name for n in h.view.nodes.values() if n.name and n.top == hwnd and n.role in b.uia.CONTROLS})
        theirs = sorted(set(walked(b, hwnd)))
        return {"named_look": len(mine), "named_walker": len(theirs),
                "missing": [n for n in theirs if n not in mine][:40],
                "must_show": {w: any(w.lower() in n.lower() for n in mine) for w in WINDOWS_11},
                "files_named": sum(f"file{i:02}" in state for i in range(FILES)), "files": FILES,
                "state": state[:6000], "outline": outline(b, hwnd)}
    finally:
        if h is not None:
            b.on(h.end, "done", "")
        dm.close(b, hwnd)


def check_menu(b) -> dict:
    h = None
    where = folder(b, "menu")
    (where / "a.txt").write_text("a", encoding="utf-8")
    hwnd = explorer(b, where)
    try:
        h = hands(b, hwnd, "Show the right-click menu of a.txt")
        look(b, h)
        line = act(b, h, {"do": "menu", "name": "a", "role": "listitem"})
        time.sleep(0.8)
        state = look(b, h)
        items = [n.name for n in h.view.nodes.values() if n.role == "menuitem"]
        act(b, h, {"do": "key", "key": "Escape"})
        return {"line": line, "items": items, "show_more": any(SHOW_MORE.search(n) for n in items),
                "state": state[-3000:]}
    finally:
        if h is not None:
            b.on(h.end, "done", "")
        dm.close(b, hwnd)


def check_conflict(b) -> dict:
    h = None
    where = folder(b, "conflict")
    inbox = where / "Inbox"
    inbox.mkdir()
    (where / "c.txt").write_text("new", encoding="utf-8")
    (inbox / "c.txt").write_text("old", encoding="utf-8")
    # The file on the clipboard as File Explorer's Copy puts it, kept there after PowerShell ends.
    subprocess.run(["powershell", "-NoProfile", "-Sta", "-Command",
                    "Add-Type -AssemblyName System.Windows.Forms; $c = New-Object System.Collections.Specialized."
                    f"StringCollection; [void]$c.Add('{where / 'c.txt'}'); "
                    "[System.Windows.Forms.Clipboard]::SetFileDropList($c)"], check=True)
    hwnd = explorer(b, inbox)
    out: dict = {}
    try:
        h = hands(b, hwnd, "Copy c.txt into Inbox and skip it if one is there")
        look(b, h)
        b.cards.clear()
        # File Explorer hides extensions: the item shows as "c".
        out["paste"] = act(b, h, {"do": "focus", "name": "c"}, {"do": "key", "key": "Ctrl+V"})
        dialog = 0
        end = time.monotonic() + 10
        while not dialog and time.monotonic() < end:
            time.sleep(0.3)
            dialog = next((w for w in b.win32.top_windows() if b.win32.class_of(w) == "OperationStatusWindow"
                           and b.win32.shown(w) and shell(b, w)), 0)
        out["dialog_up"] = bool(dialog)
        if dialog:
            b.windows.add(dialog)
        state = look(b, h)
        skip = [i for i, n in h.view.nodes.items() if n.top == dialog and re.search(r"\bskip\b", n.name, re.I)]
        out["look_reads_dialog"] = bool(dialog) and dialog in h.view.seen
        out["skip_found"] = [h.view.nodes[i].name for i in skip]
        if skip:
            out["skip"] = act(b, h, {"do": "press", "id": skip[0]})
            time.sleep(1.5)
        out["dialog_gone"] = not (dialog and b.win32.alive(dialog) and b.win32.shown(dialog))
        out["inbox_c"] = (inbox / "c.txt").read_text(encoding="utf-8")
        out["kept_old"] = out["inbox_c"] == "old"
        out["cards"] = list(b.cards)
        out["state"] = state[-2500:]
        return out
    finally:
        if h is not None:
            b.on(h.end, "done", "")
        for w in b.win32.top_windows():
            if b.win32.class_of(w) == "OperationStatusWindow" and shell(b, w):
                b.win32.close(w)
        dm.close(b, hwnd)


def check_extract(b) -> dict:
    h = None
    where = folder(b, "extract")
    with zipfile.ZipFile(where / "pack.zip", "w") as z:
        z.writestr("inside.txt", "inside")
    hwnd = explorer(b, where)
    tops = set(b.win32.top_windows())
    out: dict = {}
    try:
        h = hands(b, hwnd, "Extract pack.zip here")
        look(b, h)
        out["menu"] = act(b, h, {"do": "menu", "name": "pack", "role": "listitem"})
        time.sleep(0.8)
        look(b, h)
        item = next((i for i, n in h.view.nodes.items() if n.role == "menuitem" and n.name.lower().startswith("extract all")), 0)
        out["extract_all_found"] = bool(item)
        if not item:
            act(b, h, {"do": "key", "key": "Escape"})
            return out
        out["extract_all"] = act(b, h, {"do": "press", "id": item})
        wizard = 0
        end = time.monotonic() + 10
        while not wizard and time.monotonic() < end:
            time.sleep(0.3)
            wizard = next((w for w in b.win32.top_windows() if b.win32.class_of(w) == "NativeHWNDHost"
                           and b.win32.shown(w) and shell(b, w) and w not in tops), 0)
        out["wizard_up"] = bool(wizard)
        if wizard:
            b.windows.add(wizard)
        look(b, h)
        out["look_reads_wizard"] = bool(wizard) and wizard in h.view.seen
        show = [i for i, n in h.view.nodes.items() if n.top == wizard and n.role == "checkbox"]
        if show:
            # Not a new window of the extracted files when it is done.
            act(b, h, {"do": "uncheck", "id": show[0]})
        extract = [i for i, n in h.view.nodes.items() if n.top == wizard and n.role == "button"
                   and n.name.replace("&", "").lower() == "extract"]
        out["extract_found"] = bool(extract)
        if extract:
            out["extract"] = act(b, h, {"do": "press", "id": extract[0]})
            end = time.monotonic() + 10
            while not (where / "pack" / "inside.txt").exists() and time.monotonic() < end:
                time.sleep(0.3)
        out["extracted"] = (where / "pack" / "inside.txt").exists()
        return out
    finally:
        if h is not None:
            b.on(h.end, "done", "")
        for w in set(b.win32.top_windows()) - tops:
            if shell(b, w) and b.win32.class_of(w) in ("NativeHWNDHost", "CabinetWClass"):
                b.win32.close(w)
        dm.close(b, hwnd)


def pinyin(b, hwnd: int) -> bool:
    """The Chinese (Simplified) Microsoft Pinyin input method put on for the window and opened; whether it is."""
    user32, imm = ctypes.windll.user32, ctypes.windll.imm32
    user32.LoadKeyboardLayoutW.restype = ctypes.c_void_p
    hkl = user32.LoadKeyboardLayoutW("00000804", 1)
    user32.PostMessageW(hwnd, 0x0050, 0, hkl)
    time.sleep(1.0)
    imm.ImmGetDefaultIMEWnd.restype = ctypes.c_void_p
    ime = imm.ImmGetDefaultIMEWnd(hwnd)
    # WM_IME_CONTROL with IMC_SETOPENSTATUS, then IMC_GETOPENSTATUS.
    user32.SendMessageW(ctypes.c_void_p(ime), 0x0283, 0x0006, 1)
    return bool(ime) and bool(user32.SendMessageW(ctypes.c_void_p(ime), 0x0283, 0x0005, 0))


def check_stale(b) -> dict:
    h = None
    hwnd = launch(b, ["notepad.exe"], "Notepad")
    out: dict = {}
    try:
        h = hands(b, hwnd, "Open Notepad's File menu, then close it")
        look(b, h)
        out["menu"] = [r["line"][:200] for r in [b.on(h.act, {"do": "key", "key": "Alt+F"})]]
        time.sleep(0.8)
        out["key_after_menu"] = b.on(h.act, {"do": "key", "key": "Escape"})["line"][:200]
        out["menu_not_stale"] = not out["key_after_menu"].startswith("[stale]")
        b.on(h.act, {"do": "key", "key": "Escape"})
        look(b, h)
        out["ime_on"] = pinyin(b, hwnd)
        if out["ime_on"]:
            out["letter"] = b.on(h.act, {"do": "key", "key": "A"})["line"][:200]
            time.sleep(0.8)
            out["ime_windows"] = sorted({b.win32.class_of(w) for w in b.win32.top_windows()
                                         if b.win32.pid_of(w) == b.win32.pid_of(hwnd) and b.win32.shown(w)})
            out["key_after_letter"] = b.on(h.act, {"do": "key", "key": "Escape"})["line"][:200]
            out["ime_not_stale"] = not out["key_after_letter"].startswith("[stale]")
        return out
    finally:
        if h is not None:
            b.on(h.end, "done", "")
        for _ in range(3):
            b.win32.close(hwnd)
            time.sleep(0.5)
            for w in b.win32.top_windows():
                if b.win32.pid_of(w) == b.win32.pid_of(hwnd) and b.win32.class_of(w) == "#32770":
                    # Don't Save.
                    b.win32.close(w)


CHECKS = {"look": check_look, "menu": check_menu, "conflict": check_conflict, "extract": check_extract,
          "stale": check_stale}


def held(result: dict) -> list[str]:
    """What the run failed to read or do, as the window workflow holds it: empty when all of it held."""
    look, menu, conflict, extract, stale = (result.get(k, {}) for k in CHECKS)
    failed = []
    if look and look.get("named_look", 0) < 0.8 * look.get("named_walker", 0):
        failed.append(f"look: {look.get('named_look')} named controls against the walker's {look.get('named_walker')}")
    if look and sys.getwindowsversion().build >= 22000 and not all(look.get("must_show", {}).values()):
        failed.append(f"look: not all of {WINDOWS_11} shown: {look.get('must_show')}")
    if look and look.get("files_named") != FILES:
        failed.append(f"look: {look.get('files_named')} of {FILES} files named")
    if menu and not menu.get("show_more"):
        failed.append("menu: its items were not read")
    if conflict and not (conflict.get("look_reads_dialog") and conflict.get("kept_old") and conflict.get("dialog_gone")):
        failed.append("conflict: Replace or Skip Files was not read and skipped")
    if extract and not extract.get("extracted"):
        failed.append("extract: the Extract All wizard did not extract")
    if stale and not (stale.get("menu_not_stale") and stale.get("ime_not_stale", True)):
        failed.append("stale: a key after a menu or the input method was refused as stale")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", required=True)
    parser.add_argument("--tree", default="")
    parser.add_argument("--only", default=",".join(CHECKS))
    parser.add_argument("--out", default="")
    parser.add_argument("--strict", action="store_true", help="exit 1 when any check did not hold")
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("explorer_look opens windows and sends real keys: it runs on a CI runner only")
    bench = dm.Bench(args)
    if hasattr(bench.win32, "idle_s"):
        # Nobody sits at a runner: the keys sent here are not the person's use.
        bench.win32.idle_s = lambda: 99.0
    # Everything on a hosted runner runs as administrator, which is never read.
    bench.win32.elevated = lambda pid: False
    result = {"tree": args.tree or "now"}
    for name in args.only.split(","):
        try:
            result[name] = CHECKS[name](bench)
        except (dm.Stop, AssertionError, SystemExit, Exception) as e:
            result[name] = {"stopped": f"{type(e).__name__}: {str(e)[:400]}"}
        print(name, json.dumps({k: v for k, v in result[name].items() if k not in ("state", "outline")}, ensure_ascii=False, indent=1),
              flush=True)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    failed = held(result)
    print("\n".join(failed) or "all held", flush=True)
    return 1 if failed and args.strict else 0


if __name__ == "__main__":
    raise SystemExit(main())
