"""A date, time, month or week field is set to its value in the form HTML gives it (web/pageinput.as_value): what
the model writes in those forms is put straight, full-width digits included, a date by numbers is read in the order
the field shows; words for a day or a time of day are not read, and go to the field as written, which says what it
takes."""
from __future__ import annotations

import pytest

from mibo.web.pageinput import as_value


def field(kind: str, order: str = "ymd") -> dict:
    return {"type": kind, "order": order}


@pytest.mark.parametrize(("kind", "written", "value"), [
    ("date", "2026-12-05", "2026-12-05"),
    ("date", "2026/12/5", "2026-12-05"),
    ("date", "2026.12.05", "2026-12-05"),
    ("date", "２０２６－１２－０５", "2026-12-05"),
    ("time", "14:00", "14:00"),
    ("time", "9:5", "09:05"),
    ("time", "14:00:30", "14:00:30"),
    ("time", "１４：００", "14:00"),
    ("datetime-local", "2026-12-05 14:00", "2026-12-05T14:00"),
    ("datetime-local", "2026-12-05T9:05", "2026-12-05T09:05"),
    ("month", "2026-3", "2026-03"),
    ("week", "2026-W5", "2026-W05"),
    ("week", "2026W05", "2026-W05"),
    ("color", "#ABC", "#aabbcc"),
])
def test_a_value_in_the_fields_own_form_is_set_as_that_form(kind: str, written: str, value: str) -> None:
    assert as_value(field(kind), written) == value


@pytest.mark.parametrize(("order", "value"), [("dmy", "2026-12-05"), ("mdy", "2026-05-12")])
def test_a_date_by_numbers_is_read_in_the_order_the_field_shows(order: str, value: str) -> None:
    assert as_value(field("date", order), "05/12/2026") == value


@pytest.mark.parametrize(("kind", "written"), [
    ("date", "2026年12月5日"),
    ("date", "Dec 5, 2026"),
    ("time", "2:30 PM"),
    ("time", "下午2点"),
    ("datetime-local", "2026-12-05 2pm"),
    ("month", "2026/03"),
    ("week", "2026年第5周"),
])
def test_words_for_a_day_or_a_time_of_day_go_to_the_field_as_written(kind: str, written: str) -> None:
    # Words for a day or a time of day are not read; the field's refusal names its form.
    assert as_value(field(kind), written) == written
