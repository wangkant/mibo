"""UI Automation's COM client (IUIAutomation in UIAutomationCore.dll, through comtypes) in the shape of the managed
System.Windows.Automation the desk was written against, so system/uia.py's callers read and act unchanged. Every id
comes from the type library by the managed name: NameProperty is UIA_NamePropertyId, TogglePattern.ToggleStateProperty
UIA_ToggleToggleStatePropertyId, ControlType.Edit UIA_EditControlTypeId. The COM client runs wherever comtypes does,
Arm64 Python included, where pythonnet's .NET Framework loader does not start; pywinauto's "uia" backend and the
uiautomation package wrap the same client."""
from __future__ import annotations

import re
import threading
from typing import Any, NamedTuple

from mibo.system import access
from mibo.system.uia import Kids

_joined = threading.local()
_making = threading.Lock()
_one: list = []
_enums: dict[str, dict[int, str]] = {}
# Lone UTF-16 halves a program's text can hold mid-typing (between the two keys of a surrogate pair).
HALF = re.compile("[\ud800-\udfff]")


class Point(NamedTuple):
    """A point on the screen, as AutomationElement.FromPoint takes it."""
    X: float
    Y: float


class Rect(NamedTuple):
    X: float
    Y: float
    Width: float
    Height: float

    @property
    def IsEmpty(self) -> bool:
        return self.Width < 0 or self.Height < 0


class ControlType(NamedTuple):
    id: int
    ProgrammaticName: str


class Prop(NamedTuple):
    """A property id and its name less the pattern's, which says how its value reads (an enum, a control type)."""
    id: int
    bare: str


class PatternId(NamedTuple):
    id: int
    name: str


class Unsupported(Exception):
    """The element does not offer the pattern asked for."""


class _NotSupported:
    """What a property the element does not have reads as (AutomationElement.NotSupported)."""

    def Equals(self, other) -> bool:
        return other is self


NOT_SUPPORTED = _NotSupported()


def library():
    """comtypes' reading of UIAutomationCore, the calling thread joined to COM as access.py joins it."""
    if not getattr(_joined, "U", None):
        _joined.U = access._library()[1]
    return _joined.U


def client():
    """The process's one client. Its pattern calls set the focus as the managed library's did (AutoSetFocus left on);
    a program that does not answer is left after access.py's timeouts."""
    U = library()
    with _making:
        if not _one:
            import comtypes.client  # noqa: PLC0415 platform
            made = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation2)
            made.ConnectionTimeout, made.TransactionTimeout = access.CONNECT_MS, access.ANSWER_MS
            _one.append(made)
    return _one[0]


def text(s: str) -> str:
    """A string a program gave: a high half at its end is the rest of a character still arriving, so left off; any other
    lone half reads as U+FFFD, so the text can be encoded wherever it goes."""
    if s and "\ud800" <= s[-1] <= "\udbff":
        s = s[:-1]
    return HALF.sub("\ufffd", s)


def _enum(name: str) -> dict[int, str]:
    """The members of a type library enum by value ({1: "On"} of ToggleState); {} for a name that is none."""
    if name not in _enums:
        U, start = library(), f"{name}_"
        _enums[name] = {getattr(U, k): k[len(start):] for k in dir(U)
                        if k.startswith(start) and isinstance(getattr(U, k), int)}
    return _enums[name]


def control_type(value: int) -> ControlType:
    U = library()
    if not _enums.get("ControlType"):
        _enums["ControlType"] = {getattr(U, k): k[4:-13] for k in dir(U) if k.startswith("UIA_") and k.endswith("ControlTypeId")}
    return ControlType(value, f"ControlType.{_enums['ControlType'].get(value, 'Custom')}")


def value(bare: str, v: Any) -> Any:
    """A COM property value as the managed library gave it: a ControlType, a Rect, an enum member's name, a text."""
    if hasattr(v, "QueryInterface"):
        return NOT_SUPPORTED
    if isinstance(v, str):
        return text(v)
    if bare == "ControlType" and isinstance(v, int):
        return control_type(v)
    if bare == "BoundingRectangle" and isinstance(v, tuple) and len(v) == 4:
        return Rect(*v)
    if isinstance(v, int) and not isinstance(v, bool) and _enum(bare):
        return _enum(bare).get(v, str(v))
    return v


def _wrap(com) -> Element | None:
    return Element(com) if com else None


def _kids(array) -> Kids:
    return Kids(Element(array.GetElement(i)) for i in range(array.Length)) if array else Kids()


class _Current:
    """An element's properties read now, by their managed names."""
    __slots__ = ("com",)

    def __init__(self, com):
        self.com = com

    def __getattr__(self, name: str):
        return value(name, self.com.GetCurrentPropertyValue(getattr(library(), f"UIA_{name}PropertyId")))


class Element:
    """An AutomationElement."""
    __slots__ = ("com",)

    def __init__(self, com):
        self.com = com

    @property
    def Current(self) -> _Current:
        return _Current(self.com)

    def GetCachedPropertyValue(self, prop: Prop, ignore_default: bool = False):
        return value(prop.bare, self.com.GetCachedPropertyValueEx(prop.id, ignore_default))

    def GetCurrentPropertyValue(self, prop: Prop, ignore_default: bool = False):
        return value(prop.bare, self.com.GetCurrentPropertyValueEx(prop.id, ignore_default))

    @property
    def CachedChildren(self) -> Kids:
        return _kids(self.com.GetCachedChildren())

    def GetUpdatedCache(self, request: CacheRequest) -> Element:
        return Element(self.com.BuildUpdatedCache(request.com))

    def GetCurrentPattern(self, pattern: PatternId) -> Pattern:
        found = self.com.GetCurrentPattern(pattern.id)
        if not found:
            raise Unsupported(f"it offers no {pattern.name} pattern")
        return Pattern(found.QueryInterface(getattr(library(), f"IUIAutomation{pattern.name}Pattern")))

    def GetRuntimeId(self) -> tuple:
        return tuple(self.com.GetRuntimeId() or ())

    def FindAll(self, scope: int, condition) -> Kids:
        return _kids(self.com.FindAll(scope, condition))

    def FindFirst(self, scope: int, condition) -> Element | None:
        return _wrap(self.com.FindFirst(scope, condition))

    def SetFocus(self) -> None:
        self.com.SetFocus()


class _PatternCurrent:
    __slots__ = ("com",)

    def __init__(self, com):
        self.com = com

    def GetSelection(self) -> Kids:
        return _kids(self.com.GetCurrentSelection())

    def __getattr__(self, name: str):
        return value(name, getattr(self.com, f"Current{name}"))


class TextRange:
    __slots__ = ("com",)

    def __init__(self, com):
        self.com = com

    def GetText(self, most: int) -> str:
        return text(self.com.GetText(most))


class Pattern:
    """A control pattern: its methods as COM has them, with the managed names that differ."""
    __slots__ = ("com",)

    def __init__(self, com):
        self.com = com

    @property
    def Current(self) -> _PatternCurrent:
        return _PatternCurrent(self.com)

    @property
    def DocumentRange(self) -> TextRange:
        return TextRange(self.com.DocumentRange)

    def ScrollVertical(self, amount: int) -> None:
        self.com.Scroll(library().ScrollAmount_NoAmount, amount)

    def FindItemByProperty(self, start: Element | None, prop: Prop | None, wanted) -> Element | None:
        return _wrap(self.com.FindItemByProperty(start.com if start else None, prop.id if prop else 0,
                                                 wanted if prop else None))

    def __getattr__(self, name: str):
        return getattr(self.com, name)


class CacheRequest:
    """What one round trip reads: TreeScope and TreeFilter set as the managed one's, properties and patterns added."""

    def __init__(self, com):
        object.__setattr__(self, "com", com)

    def __setattr__(self, name: str, v) -> None:
        setattr(self.com, name, v)

    def Add(self, what: Prop | PatternId) -> None:
        (self.com.AddPattern if isinstance(what, PatternId) else self.com.AddProperty)(what.id)


class _Properties:
    """A managed class's properties by their managed names, pattern properties with the pattern's name before theirs."""

    def __init__(self, prefix: str = ""):
        self._prefix = prefix

    def __getattr__(self, name: str) -> Prop:
        if not name.endswith("Property"):
            raise AttributeError(name)
        bare = name[:-len("Property")]
        return Prop(getattr(library(), f"UIA_{self._prefix}{bare}PropertyId"), bare)


class _PatternClass(_Properties):
    def __init__(self, name: str):
        super().__init__(name)
        self.Pattern = PatternId(getattr(library(), f"UIA_{name}PatternId"), name)


class _ElementClass(_Properties):
    NotSupported = NOT_SUPPORTED

    @property
    def FocusedElement(self) -> Element | None:
        return _wrap(client().GetFocusedElement())

    @staticmethod
    def FromHandle(hwnd: int) -> Element:
        return Element(client().ElementFromHandle(hwnd))

    @staticmethod
    def FromPoint(at) -> Element | None:
        return _wrap(client().ElementFromPoint(library().tagPOINT(int(at[0]), int(at[1]))))


class _Walker:
    def __init__(self, com):
        self.com = com

    def GetFirstChild(self, el) -> Element | None:
        return _wrap(self.com.GetFirstChildElement(el.com))

    def GetNextSibling(self, el) -> Element | None:
        return _wrap(self.com.GetNextSiblingElement(el.com))

    def GetParent(self, el) -> Element | None:
        return _wrap(self.com.GetParentElement(el.com))


class _Walkers:
    @property
    def ControlViewWalker(self) -> _Walker:
        return _Walker(client().ControlViewWalker)

    @property
    def RawViewWalker(self) -> _Walker:
        return _Walker(client().RawViewWalker)


class _Statics:
    """The managed Automation class."""

    @property
    def ControlViewCondition(self):
        return client().ControlViewCondition

    @property
    def RawViewCondition(self):
        return client().RawViewCondition

    @staticmethod
    def Compare(a, b) -> bool:
        return bool(client().CompareElements(a.com, b.com))


class _Conditions:
    """The managed Condition class's two constants."""

    @property
    def TrueCondition(self):
        return client().CreateTrueCondition()

    @property
    def FalseCondition(self):
        return client().CreateFalseCondition()


class _Members:
    """A type library enum's members by name: TreeScope.Subtree is TreeScope_Subtree."""

    def __init__(self, name: str):
        self._name = name

    def __getattr__(self, member: str) -> int:
        return getattr(library(), f"{self._name}_{member}")


class _ControlTypes:
    def __getattr__(self, name: str) -> ControlType:
        return ControlType(getattr(library(), f"UIA_{name}ControlTypeId"), f"ControlType.{name}")


class Automation:
    """System.Windows.Automation as the desk uses it."""

    def __init__(self):
        self.AutomationElement = _ElementClass()
        self.TreeWalker = _Walkers()
        self.Automation = _Statics()
        self.Condition = _Conditions()
        self.TreeScope = _Members("TreeScope")
        self.ScrollAmount = _Members("ScrollAmount")
        self.ControlType = _ControlTypes()

    @staticmethod
    def CacheRequest() -> CacheRequest:
        return CacheRequest(client().CreateCacheRequest())

    @staticmethod
    def PropertyCondition(prop: Prop, wanted):
        return client().CreatePropertyCondition(prop.id, wanted.id if isinstance(wanted, ControlType) else wanted)

    def __getattr__(self, name: str) -> _PatternClass:
        if not name.endswith("Pattern"):
            raise AttributeError(name)
        pattern = _PatternClass(name[:-len("Pattern")])
        setattr(self, name, pattern)
        return pattern
