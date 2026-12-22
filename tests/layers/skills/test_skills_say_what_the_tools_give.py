"""The built-in skills tell the model what the file tools really give it: a photographed receipt is read, not left to the
person to type in; a deck comes with its speaker notes and its design, which a translated one keeps; a workbook's
formulas stand beside their values."""
from __future__ import annotations

from mibo.home import PACKAGE_DIR
from mibo.shell import files, office


def _skill(name: str) -> str:
    return " ".join((PACKAGE_DIR / "skills" / "builtin" / name / "SKILL.md").read_text(encoding="utf-8").split())


def test_a_photo_of_a_receipt_is_read_as_read_file_gives_it():
    said = _skill("invoices-to-sheet")
    assert "A photo (.jpg, .png): read_file shows it to you or gives you its words" in said
    assert "Only where read_file says that you cannot be shown it" in said and "holds no text" not in said


def test_a_translated_deck_keeps_the_notes_and_the_design_read_with_it(tmp_path):
    deck = "---\nprimary: #112233\n---\n\n# Plan\n\n- a point\n\n> Say this aloud.\n"
    lines = files.document_lines("plan.pptx", office.make(".pptx", deck))
    said = _skill("translate-document")
    assert "> Say this aloud." in lines and any(line.startswith("primary:") for line in lines)
    assert "its speaker notes (the lines beginning with >), translated, still beginning with >" in said
    assert "the design lines at the top as they are" in said and "not in what read_file" not in said


def test_a_workbook_is_described_as_it_is_read():
    lines = files.document_lines("sum.xlsx", office.make(".xlsx", "# May\n| a |\n|---|\n| 1 |\n| =SUM(A2:A2) |\n"))
    assert lines[0] == "[sheet 1: May]" and lines[-1].startswith("A3=(=SUM(A2:A2), ")
    assert "each sheet under its name" in _skill("excel-workbook") and "a formula in brackets after its value" in _skill("excel-workbook")
    assert "not the formula" not in _skill("translate-document")
