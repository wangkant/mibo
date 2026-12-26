"""The interface's Chinese is written, not spoken (tools/copy_check.py): no string of the Chinese catalog and no
Chinese label in the modules that hold interface text carries a spoken form, no Chinese string is officialese, and no
English, Chinese or Traditional Chinese interface string carries retired shorthand where an established term exists.
Whether every catalog has every key is guarded in tests/parts/catalogs/test_locales.py."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[3] / "tools" / "copy_check.py"


@pytest.fixture(scope="module")
def copy_check():
    spec = importlib.util.spec_from_file_location("copy_check", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _spoken(check, text: str) -> list[str]:
    return [m.group(0) for rule in check.RULES for m in [rule.search(text)] if m]


def test_no_interface_string_in_the_chinese_catalog_is_spoken(copy_check):
    tree = json.loads(copy_check.CATALOG.read_text(encoding="utf-8"))
    spoken = {key: _spoken(copy_check, text) for key, text in copy_check.catalog(tree)
              if key.split(".")[0] not in copy_check.NOT_PAGES and not key.startswith(copy_check.VOICE_KEYS)}
    assert {key: found for key, found in spoken.items() if found} == {}


def test_no_chinese_label_in_the_interface_modules_is_spoken(copy_check):
    spoken = {f"{rel}:{number}": _spoken(copy_check, literal) for f, rel in copy_check.files()
              for number, literal in copy_check.strings(f.read_text(encoding="utf-8", errors="replace"))}
    assert {where: found for where, found in spoken.items() if found} == {}


@pytest.mark.parametrize("label", ["操作前先问你", "查看做了什么", "请稍等一下"])
def test_the_spoken_forms_the_author_named_are_caught(copy_check, label):
    assert _spoken(copy_check, label)


def test_no_interface_string_reads_like_a_notice_on_a_wall(copy_check):
    assert copy_check.officialese() == []


@pytest.mark.parametrize("label", ["该文件已不存在", "如需保留，请先导出", "是否继续？", "任务将在明天运行", "以便撤销", "均需确认"])
def test_officialese_is_caught(copy_check, label):
    assert any(rule.search(label) for rule in copy_check.OFFICIALESE)


@pytest.mark.parametrize("label", ["每次都需要你确认", "所需连接器", "将“a.txt”移到回收站", "应该"])
def test_what_one_says_is_no_officialese(copy_check, label):
    assert not any(rule.search(label) for rule in copy_check.OFFICIALESE)


@pytest.mark.parametrize("code", ["en", "zh", "zh-TW"])
def test_no_interface_string_uses_internal_shorthand(copy_check, code):
    assert {key: found for key, found, _ in copy_check.retired(code)} == {}


def _shorthand(check, code: str, text: str) -> list[str]:
    return [m.group(0) for rule in check.RETIRED[code] for m in [rule.search(text)] if m]


@pytest.mark.parametrize("code, label", [
    ("en", "Review asks you: {reason}"), ("en", "Guardrails in use: the lean set."), ("en", "Steps that need not ask"),
    ("en", "Added to the never list"), ("en", "Helper at work"), ("en", "Walks a day"), ("en", "Delete for good"),
    ("zh", "审查已拦截：{reason}"), ("zh", "当前护栏：精简护栏。"), ("zh", "免确认规则"), ("zh", "无痕对话"),
    ("zh-TW", "精簡護欄"), ("zh-TW", "自動外出")])
def test_the_shorthand_forms_are_caught(copy_check, code, label):
    assert _shorthand(copy_check, code, label)


@pytest.mark.parametrize("code, label", [
    ("en", "Denied by auto-review: {reason}"), ("en", "The auto-review model, {model}, is not on the list."),
    ("en", "Saved to the Pictures folder"), ("en", "Waiting for you to take over"),
    ("zh", "自动审查已拒绝：{reason}"), ("zh", "不会视为你的指令"), ("zh", "作为你的请求执行"), ("zh", "保存副本"),
    ("zh-TW", "自動審查已拒絕")])
def test_the_professional_terms_pass(copy_check, code, label):
    assert _shorthand(copy_check, code, label) == []
