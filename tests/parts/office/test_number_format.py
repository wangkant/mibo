"""A cell shows in the panel what it shows in Excel: the format's part for its sign, the digits, separators and signs where
the format puts them, thousands and millions scaled, days in the order the format gives. A format with a code not read here
shows the plain value, never a wrong one."""
from __future__ import annotations

import datetime

import pytest

from mibo.shell.office.number_format import formatted

US = '_("$"* #,##0.00_);_("$"* \\(#,##0.00\\);_("$"* "-"??_);_(@_)'
EURO = '_-* #,##0.00\\ "€"_-;\\-* #,##0.00\\ "€"_-;_-* "-"??\\ "€"_-;_-@_-'
YUAN = '_ * #,##0.00_ ;_ * \\-#,##0.00_ ;_ * "-"??_ ;_ @_ '
NOON = datetime.datetime(2026, 11, 5, 14, 5, 9)


@pytest.mark.parametrize(("value", "form", "text"), [
    # Accounting, in the formats Excel, WPS and LibreOffice write it in.
    (1234.5, US, "$ 1,234.50"), (-1234.5, US, "$ (1,234.50)"), (0, US, "$ -"), ("n/a", US, "n/a"),
    (1234.5, EURO, "1,234.50 €"), (-1234.5, EURO, "- 1,234.50 €"), (-1234.5, YUAN, "-1,234.50"), (0, YUAN, "-"),
    (-5, "#,##0_);[Red]\\(#,##0\\)", "(5)"), (-1234.5, "[$¥-804]#,##0.00;[Red]\\-[$¥-804]#,##0.00", "-¥1,234.50"),
    (1234.5, "[$€-407] #,##0.00", "€ 1,234.50"), (-0.05, "0.00%;[Red]-0.00%", "-5.00%"),
    # Thousands, millions, leading zeros, places that need no digit, digits parted by signs.
    (1234567, "#,##0,", "1,235"), (12345678, '0.0,,"M"', "12.3M"), (42, "000000", "000042"), (5, "0,000", "0,005"),
    (0.5, "#.##", ".5"), (0, "#,###", ""), (1234.567, "#,##0.00##", "1,234.567"), (45, '0"° C"', "45° C"),
    (5551234567, "(000) 000-0000", "(555) 123-4567"), (123456789, "000\\-00\\-0000", "123-45-6789"),
    # A half goes away from zero, as in Excel.
    (1.005, "0.00", "1.01"), (2.5, "0", "3"), (0.125, "0.0%", "12.5%"),
    (12345.678, "0.00E+00", "1.23E+04"), (12345678, "##0.0E+0", "12.3E+6"), (999999, "0.00E+00", "1.00E+06"),
    (1.75, "# ?/?", "1 3/4"), (1.26, "# ?/8", "1 2/8"), (0.999, "# ?/?", "1"), (3.14159, "?/?", "22/7"),
    (1 / 3, "General", "0.333333333"), (0.1 + 0.2, "General", "0.3"), (123456789012, "General", "1.23457E+11"),
    (0.00001234, "General", "1.234E-05"), (-2.5, "General", "-2.5"), (5, 'General" pcs"', "5 pcs"), (5, "@", "5"),
    (5, "", "5"),
    # A part of its own by a condition, for a text, and none at all.
    (75, '[>=90]"A";[>=70]"B";"C"', "B"), (10, '[>=90]"A";[>=70]"B";"C"', "C"), (-5, "[<100]0;0.00", "-5"),
    ("x", '"Item "@', "Item x"), (5, ";;;", ""), ("x", ";;;", ""), (True, "0.00", "TRUE"), (None, "0", ""),
    (NOON, "m/d/yyyy", "11/5/2026"), (NOON, "d/m/yy h:mm", "5/11/26 14:05"), (NOON, "[$-409]mmm d, yyyy;@", "Nov 5, 2026"),
    (NOON, "dddd", "Thursday"), (NOON, "h:mm AM/PM", "2:05 PM"), (NOON, "mm:ss.0", "05:09.0"),
    (datetime.time(15, 30, 17, 999_000), "h:mm:ss", "15:30:17"), (datetime.time(15, 30, 59, 600_000), "h:mm", "15:31"),
    (NOON, 'yyyy"年"m"月"d"日";@', "2026年11月5日"), (NOON, "[$-804]aaaa", "星期四"),
    (datetime.time(14, 30), "h:mm", "14:30"), (datetime.timedelta(hours=26, minutes=15), "[h]:mm:ss", "26:15:00"),
    # A day that is still its number, as a formula worked out here gives it.
    (46331, "yyyy-mm-dd", "2026-11-05"), (1.5, "[h]:mm", "36:00"),
    # Codes that are not read, and the computer's own form.
    (NOON, "[$-411]ggge年m月d日", "2026-11-05 14:05:09"), (46331, "[$-411]ggge年m月d日", "2026-11-05"),
    (NOON, "[$-407]MMMM", "2026-11-05 14:05:09"), (datetime.datetime(2026, 11, 5), None, "2026-11-05"),
    (46331, None, "2026-11-05"), (123, "[DBNum2][$-804]General", "123"),
])
def test_a_value_reads_as_excel_shows_it(value, form, text):
    assert formatted(value, form)[0] == text


def test_a_format_that_colours_a_part_gives_its_colour():
    assert formatted(-5, "#,##0;[Red](#,##0)") == ("(5)", "#ff0000") and formatted(5, "#,##0;[Red](#,##0)") == ("5", "")
    assert formatted(-5, "0;[Color 3]-0")[1] == "#ff0000"


def test_days_count_from_the_workbooks_own_first_day():
    assert formatted(44869, "yyyy-mm-dd", datetime.datetime(1904, 1, 1)) == ("2026-11-05", "")
