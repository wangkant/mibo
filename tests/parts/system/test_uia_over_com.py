"""Another program's window read through UI Automation's COM client (mibo/system/uiacom.py, over comtypes) in the shape
of the managed library the desk was written against: each managed name is the type library's id, each value reads as the
managed one did, and a field read between the two keys of a surrogate pair gives what has arrived, not an error. On
Windows the names the desk uses are all in UIAutomationCore's type library, the desktop is read with no .NET loaded, and
the shell's own objects answer through comtypes' late binding. (Real trials on windows-11-arm, runs 53081186875 and
53082234259: pythonnet's .NET Framework loader could not start under Arm64 Python, so no window could be read; a WPF
field read mid-typing failed with a strict UTF-16 decode, run 53083709651.)"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from mibo.desk import looking, writing
from mibo.system import uia, uiacom

ROOT = Path(__file__).resolve().parents[3]
# The type library's ids the stand-in below knows, as UIAutomationClient.h numbers them.
LIBRARY = SimpleNamespace(
    UIA_NamePropertyId=30005, UIA_ControlTypePropertyId=30003, UIA_BoundingRectanglePropertyId=30001,
    UIA_RuntimeIdPropertyId=30000, UIA_IsValuePatternAvailablePropertyId=30043, UIA_IsTextPatternAvailablePropertyId=30040,
    UIA_ValueValuePropertyId=30045, UIA_ToggleToggleStatePropertyId=30086, UIA_ValuePatternId=10002, UIA_TogglePatternId=10015,
    UIA_EditControlTypeId=50004, UIA_ButtonControlTypeId=50000, ToggleState_Off=0, ToggleState_On=1,
    ToggleState_Indeterminate=2, TreeScope_Subtree=7, IUIAutomationValuePattern="IUIAutomationValuePattern")


class Unknown:
    """A VARIANT of VT_UNKNOWN, as comtypes gives UI Automation's not-supported value."""

    def QueryInterface(self, iface):
        return self


class Com:
    """A stand-in for an IUIAutomationElement: its properties by id, and the patterns it offers."""

    def __init__(self, props: dict, patterns: dict | None = None, kids: list | None = None):
        self.props, self.patterns, self.kids, self.set = props, patterns or {}, kids, []

    def GetCurrentPropertyValue(self, prop):
        return self.props.get(prop)

    def GetCurrentPropertyValueEx(self, prop, ignore_default):
        return self.props.get(prop, Unknown() if ignore_default else None)

    GetCachedPropertyValueEx = GetCurrentPropertyValueEx

    def GetCachedChildren(self):
        return None if self.kids is None else SimpleNamespace(Length=len(self.kids), GetElement=self.kids.__getitem__)

    def GetCurrentPattern(self, pattern):
        found = self.patterns.get(pattern)
        return found and SimpleNamespace(QueryInterface=lambda iface: found)


@pytest.fixture
def library(monkeypatch):
    monkeypatch.setattr(uiacom, "library", lambda: LIBRARY)
    monkeypatch.setattr(uiacom, "_enums", {})
    monkeypatch.setattr(uia, "_A", uiacom.Automation())
    return uia.automation()


def test_each_managed_name_is_the_type_librarys_id(library):
    A = library
    assert A.AutomationElement.NameProperty == uiacom.Prop(30005, "Name")
    assert A.TogglePattern.ToggleStateProperty == uiacom.Prop(30086, "ToggleState")
    assert A.ValuePattern.ValueProperty.id == 30045
    assert A.ValuePattern.Pattern == uiacom.PatternId(10002, "Value")
    assert A.ControlType.Edit == uiacom.ControlType(50004, "ControlType.Edit")
    assert A.TreeScope.Subtree == 7
    with pytest.raises(AttributeError):
        _ = A.AutomationElement.NoSuchProperty


def test_values_read_as_the_managed_library_gave_them(library):
    A = library
    el = uiacom.Element(Com({30005: "Save", 30003: 50000, 30001: (10.0, 20.0, 80.0, 24.0), 30000: (42, 7), 30086: 1},
                            kids=[Com({30005: "child"})]))
    assert uia.role_of(el.Current.ControlType) == "button"
    assert el.Current.Name == "Save"
    r = el.Current.BoundingRectangle
    assert (r.X, r.Y, r.Width, r.Height, r.IsEmpty) == (10.0, 20.0, 80.0, 24.0, False)
    assert uia.cached(el, A.TogglePattern.ToggleStateProperty) == "On"
    assert uia.runtime_id(el) == "42/7"
    # A property the element does not have reads as None, as the look expects of NotSupported.
    assert uia.cached(el, A.ValuePattern.ValueProperty) is None
    assert el.CachedChildren.Count == 1 and el.CachedChildren[0].Current.Name == "child"
    assert uiacom.Element(Com({})).CachedChildren.Count == 0
    assert uia.role_of(uiacom.control_type(99999)) == "custom"


def test_a_field_read_between_the_two_keys_of_a_pair_holds_what_has_arrived(library):
    field = Com({30043: True, 30040: False, 30045: "OK \ud83d"})
    assert writing.held_by(uiacom.Element(field)) == "OK "
    field.props[30045] = "OK \U0001f44d"
    assert writing.held_by(uiacom.Element(field)) == "OK \U0001f44d"
    # A lone half anywhere else reads as the replacement character, so the line can be sent and logged.
    field.props[30045] = "a\udc00b"
    assert writing.held_by(uiacom.Element(field)) == "a\ufffdb"
    assert uiacom.text("a\udc00b\ud83d").encode("utf-8") == "a\ufffdb".encode()


def test_a_pattern_the_element_does_not_offer_fails_as_a_rung_that_did_not_take(library):
    A = library
    set_to = []
    el = uiacom.Element(Com({}, patterns={10002: SimpleNamespace(SetValue=set_to.append)}))
    el.GetCurrentPattern(A.ValuePattern.Pattern).SetValue("hello")
    assert set_to == ["hello"]
    with pytest.raises(uiacom.Unsupported) as e:
        uiacom.Element(Com({})).GetCurrentPattern(A.ValuePattern.Pattern)
    assert uia.reason(e.value) == "it offers no Value pattern"


# --- on Windows, against UIAutomationCore itself

windows = pytest.mark.skipif(sys.platform != "win32", reason="UI Automation is Windows'")
# A managed member as the desk's code names it: a pattern's property or the pattern, an element property, a Current.
NAMED = re.compile(r"\.(\w+)Pattern\.(\w+Property|Pattern)\b|(?:AutomationElement|\bE)\.(\w+Property)\b|\.Current\.([A-Z]\w+)")
PATTERN_SOURCES = ("mibo/desk", "mibo/see", "mibo/system/uia.py", "tools/explorer_look.py", "tools/desk_input_check.py")


def _named() -> set[tuple[str, str]]:
    found = set()
    for where in PATTERN_SOURCES:
        path = ROOT / where
        for file in [path] if path.is_file() else path.rglob("*.py"):
            for m in NAMED.finditer(file.read_text(encoding="utf-8")):
                pattern, member, prop, current = m.groups()
                found.add(("pattern", f"{pattern}.{member}") if pattern else ("element", prop or f"{current}Property"))
    found |= {("element", prop) for _role, prop in looking.PATTERNS}
    return found


@windows
def test_every_name_the_desk_uses_is_in_uiautomationcores_type_library():
    A = uiacom.Automation()
    # The pattern Currents are the pattern's own; the Current a look reads of an element are its properties.
    known = {"GetSelection", "ExpandCollapseStateProperty", "VerticallyScrollableProperty", "VerticalScrollPercentProperty"}
    named = _named()
    assert len(named) > 40
    for kind, name in sorted(named):
        if kind == "pattern":
            pattern, member = name.split(".")
            getattr(getattr(A, f"{pattern}Pattern"), member)
        elif name not in known and name[:-len("Property")] not in known:
            getattr(A.AutomationElement, name)
    assert A.ScrollAmount.LargeIncrement != A.ScrollAmount.LargeDecrement
    assert A.ControlType.Edit.ProgrammaticName == "ControlType.Edit"


@windows
def test_the_desktop_is_read_with_no_dotnet_loaded():
    script = """
import sys, threading
from mibo.system import uia, uiacom
A = uia.automation()
root = uiacom.Element(uiacom.client().GetRootElement())
asked = A.CacheRequest()
asked.TreeScope = A.TreeScope.Children
asked.Add(A.AutomationElement.NameProperty)
asked.Add(A.AutomationElement.ControlTypeProperty)
kids = root.GetUpdatedCache(asked).CachedChildren
roles = {uia.role_of(uia.cached(k, A.AutomationElement.ControlTypeProperty)) for k in kids}
first = A.TreeWalker.ControlViewWalker.GetFirstChild(root)
seen = []
other = threading.Thread(target=lambda: seen.append(first.Current.ProcessId >= 0 and A.Automation.Compare(first, first)))
other.start()
other.join()
print(uia.role_of(root.Current.ControlType), kids.Count > 0, "window" in roles or "pane" in roles, seen == [True],
      "clr" in sys.modules, "pythonnet" in sys.modules)
"""
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=120, cwd=ROOT,
                          env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == ["pane", "True", "True", "True", "False", "False"]


@windows
def test_the_shells_own_objects_answer_through_late_binding(tmp_path):
    from mibo.system import win32
    shell, call, read = win32._com("WScript.Shell")
    link = tmp_path / "notes.lnk"
    made = call(shell, "CreateShortcut", str(link))
    made.TargetPath = os.path.join(os.environ["SYSTEMROOT"], "notepad.exe")
    made.Save()
    assert win32.link_reader()(str(link)).lower() == os.path.join(os.environ["SYSTEMROOT"], "notepad.exe").lower()
    assert read(call(shell, "CreateShortcut", str(link)), "TargetPath").lower().endswith("notepad.exe")
    apps = win32.start_apps()
    assert apps and all(isinstance(part, str) for row in apps for part in row)
