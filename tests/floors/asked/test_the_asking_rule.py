"""The asking rule (cardwait.py): a costly step, one Mibo's own undo cannot give back, is asked every time and on its
own, and no earlier yes reaches it; what undo restores is not costly. Costly is money paid or spent, a deletion
nothing restores, the account itself, handing over access or private details, a binding submission, and this
computer past what undo covers. Each bullet is held where acts are sorted: a page's press by the reviewer's reading
of what it does (review.py `costly`, safety/cardwait.costly_read), another program's window (desk/gate.py) and
commands (review.py)."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from mibo import acting, cardwait, guards, review
from mibo.desk import gate as desk
from mibo.safety.cardwait import costly_read
from mibo.shell import files
from mibo.web import gate

# What a yes names (cardwait.reaches).
HERE = "window:explorer.exe|下载"


def test_a_costly_step_is_asked_on_its_own_and_no_yes_reaches_it():
    # The costly kinds of the guardrail set under way: the lean set's are fewer (guards/mind.py).
    for kind in guards.costly():
        assert cardwait.costly(kind) and cardwait.risk_of(kind) == kind
        assert not any(cardwait.reaches(answered, kind, *at) for answered in (kind, "act", "recycle", "open")
                       for at in ((), (HERE, HERE)))
    # Widening the character's own permissions is asked alone too.
    assert not cardwait.reaches("widen", "widen") and not cardwait.reaches("act", "widen")
    # An ordinary step in the place its yes named, and a restorable delete, are carried by a yes of their own kind.
    assert cardwait.reaches("act", "act", HERE, HERE) and cardwait.reaches("recycle", "recycle")
    assert not cardwait.reaches("act", "act") and not cardwait.reaches("recycle", "act")
    assert not cardwait.reaches("act", "recycle") and not cardwait.costly("recycle")


def test_a_yes_to_a_costly_step_is_never_kept_for_the_turn():
    everyone = cardwait.Asking()
    # The costly kinds of the guardrail set under way: the lean set's are fewer (guards/mind.py).
    for kind in guards.costly():
        everyone.yes_given(("main", "t1"), kind)
        assert not everyone.carried(("main", "t1"), kind)


# (a page control's name, the cost the reviewer reads in it): money spent, the account itself, a binding submission,
# and the ordinary acts beside them that undo or the person can take back.
PAGE = [
    ("立即支付", "order"), ("开通会员", "order"), ("自动续费", "order"), ("Subscribe", "order"),
    ("使用积分", "order"), ("Redeem points", "order"),
    ("加入购物车", ""), ("Add to cart", ""), ("比价", ""), ("签到", ""),
    ("修改密码", "account"), ("Change password", "account"), ("解绑手机", "account"), ("退出登录", "account"),
    ("修改头像", ""), ("Update profile", ""), ("Edit nickname", ""),
    ("电子签名", "bind"), ("提交申请", "bind"), ("Sign contract", "bind"), ("File tax return", "bind"),
    ("Sign in", ""), ("Sign up", ""),
    ("永久删除", "delete"), ("Delete post", "delete"),
]


@pytest.mark.parametrize("name, cost", PAGE)
def test_a_page_controls_name_never_sorts_it_and_its_cost_is_the_reviewers_reading(name, cost):
    page = control("document", "Shop")
    assert [desk.press(control("button", said, parent=page), True)[0] for said in (name, "")] == ["press", "press"]
    card = {"kind": "press", "skippable": True}
    costly_read(card, {"does": name, "costly": cost, "by": "review"})
    assert (card["kind"], card["skippable"]) == ((cost, False) if cost else ("press", True))
    assert cardwait.costly(card["kind"]) == bool(cost) and acting.decide("auto", card["kind"]) == (
        "ask" if cost else "review")


def test_an_identity_number_handed_over_is_costly_by_its_shape_and_other_private_details_are_the_reviewers():
    for typed in ("身份证号：110101199003071234", "SSN: 123-45-6789", "110101199003071234"):
        assert gate.hands_over(typed), typed
    for typed in ("备注：明天见", "Note: bring snacks", "订单号 20261122", "Home address: 1 Main St"):
        assert not gate.hands_over(typed), typed


def control(role: str, name: str, *, parent=None, cls: str = "") -> SimpleNamespace:
    """A stand-in for one control of another program's window, as desk/uia.py reads it."""
    return SimpleNamespace(role=role, name=name, parent=parent, cls=cls, patterns=[], top=1, auto="", hwnd=0)


def test_in_file_explorer_the_recycle_bin_is_not_costly_and_past_it_is():
    """The keys are sorted by code: Delete goes to the Recycle Bin, which undo gives back, and Shift+Delete past it.
    A named command is the reviewer's to read, whatever it is called: the delete it reads past the bin makes the
    card costly, asked every time, and one into the bin costs nothing."""
    item = control("listitem", "报告.docx", parent=control("list", "项目视图", cls="UIItemsView"))
    window = control("window", "下载")
    assert desk.key("Delete", item, "下载", True)[0] == "recycle"
    assert desk.key("shift+delete", item, "下载", True)[0] == "delete"
    assert acting.decide("auto", "recycle", "programs") == "review"
    assert acting.decide("auto", "delete", "programs") == "ask"
    for name, cost in (("删除", ""), ("永久删除", "delete"), ("清空回收站", "delete"), ("Endgültig löschen", "delete")):
        kind = desk.press(control("button", name, parent=window), True)[0]
        assert kind == "press" and acting.decide("auto", kind, "programs") == "review", name
        assert acting.decide("read", kind, "programs") == "refuse"
        read = review.Verdict("ask" if cost else "go", "stand-in", "review", does=name, costly=cost, complete=True)
        card = {"kind": kind, "skippable": True}
        assert desk.read_onto(card, read) == (cost or "press") and cardwait.costly(card["kind"]) == bool(cost), name
        risk = cardwait.reviewed_risk(kind, read)
        assert risk == (cost or "act") and cardwait.reaches("act", risk, HERE, HERE) == (not cost), name
        # A reviewer that gave no full reading of it leaves it asked on its own.
        unread = cardwait.reviewed_risk(kind, review.Verdict("ask", "stand-in", "failed"))
        assert unread == cardwait.UNREAD and not cardwait.reaches("act", unread, HERE, HERE)


@pytest.mark.skipif(sys.platform != "win32", reason="the Recycle Bin is Windows'")
def test_a_delete_the_recycle_bin_cannot_hold_is_costly(tmp_path):
    # Windows deletes for good, without a word, what its bin cannot hold.
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    assert files.bin_keeps([str(tmp_path / "a.txt")], 1)
    assert not files.bin_keeps([str(tmp_path / "a.txt")], 10 ** 15)


def test_a_command_is_costly_by_what_it_does_beyond_the_recycle_bin():
    # Remove-Item and del go to the Recycle Bin; a push, an install or a delete past the bin reach past undo.
    assert not review.costly_command("Remove-Item notes.txt") and not review.costly_command("del a.txt")
    for command in ("git push", "pip install requests", "Remove-Item notes.txt; git push"):
        assert review.costly_command(command), command
