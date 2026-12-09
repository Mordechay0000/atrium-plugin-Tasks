import datetime as dt

import pytest

from tasks import model

TODAY = dt.date(2026, 12, 8)  # a Tuesday


@pytest.mark.parametrize("typed, title, due, time", [
    ("לקנות חלב", "לקנות חלב", None, ""),
    ("לקנות חלב מחר", "לקנות חלב", "2026-12-09", ""),
    ("לקנות חלב מחר 18:30", "לקנות חלב", "2026-12-09", "18:30"),
    ("להתקשר לרב בשעה 9:05", "להתקשר לרב", "2026-12-08", "09:05"),
    ("לשלם חשבון בעוד 3 ימים", "לשלם חשבון", "2026-12-11", ""),
    ("לנקות מזגן בשבוע הבא", "לנקות מזגן", "2026-12-15", ""),
    ("לסדר עד היום", "לסדר", "2026-12-08", ""),
    ("מחרתיים", "מחרתיים", "2026-12-10", ""),
    ("מחברת חדשה", "מחברת חדשה", None, ""),  # "מחר" inside a word is not a date
])
def test_a_typed_line_is_read_for_its_date(typed, title, due, time):
    assert model.read_line(typed, TODAY) == (title, due, time)


def test_repeats_land_on_real_days():
    assert model.next_due(dt.date(2026, 1, 31), "monthly") == dt.date(2026, 2, 28)
    assert model.next_due(dt.date(2028, 2, 29), "yearly") == dt.date(2029, 2, 28)
    assert model.next_due(dt.date(2026, 12, 31), "monthly") == dt.date(2027, 1, 31)
    assert model.next_due(TODAY, "weekly") == dt.date(2026, 12, 15)


def test_due_is_announced_once_from_its_time_of_day():
    task = {"due_date": "2026-12-08", "due_time": "18:00", "done": False, "announced_for": ""}
    assert not model.due_now(task, dt.datetime(2026, 12, 8, 17, 59))
    assert model.due_now(task, dt.datetime(2026, 12, 8, 18, 0))
    assert not model.due_now({**task, "announced_for": "2026-12-08"}, dt.datetime(2026, 12, 8, 19, 0))
    assert model.due_now({**task, "due_date": "2026-12-01"}, dt.datetime(2026, 12, 8, 0, 1)), "late, so due at once"
    assert not model.due_now({**task, "done": True}, dt.datetime(2026, 12, 8, 19, 0))


def test_a_private_list_is_its_owner_alone():
    private = {"shared": False, "owner_id": "usr_a"}
    assert model.visible(private, "usr_a") and not model.visible(private, "usr_b") and not model.visible(private, "")
    assert model.visible({"shared": True, "owner_id": "usr_a"}, "usr_b")


def test_dates_read_as_people_say_them():
    assert model.due_label({"due_date": "2026-12-08", "due_time": "18:30"}, TODAY) == "היום 18:30"
    assert model.due_label({"due_date": "2026-12-09"}, TODAY) == "מחר"
    assert model.due_label({"due_date": "2026-12-05"}, TODAY) == "לפני 3 ימים"
    assert model.due_label({"due_date": "2026-12-11"}, TODAY) == "יום ו׳"
    assert model.due_label({"due_date": "2026-12-25"}, TODAY) == "ו׳ 25.12"
    assert model.resolve_due("tomorrow", TODAY) == "2026-12-09" and model.resolve_due("+3", TODAY) == "2026-12-11"
    assert model.resolve_due("", TODAY) is None and model.resolve_due("nonsense", TODAY) is None


def test_open_first_then_by_date_starred_first():
    items = [("a", {"done": True}), ("b", {"due_date": None}), ("c", {"due_date": "2026-12-09"}),
             ("d", {"due_date": "2026-12-09", "priority": 1}), ("e", {"due_date": "2026-12-01"})]
    assert [i for i, _ in model.order(items)] == ["e", "d", "c", "b", "a"]
