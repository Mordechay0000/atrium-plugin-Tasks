"""What a task is, without the house: dates, repeats, who may see a list, and how a line is read.

Nothing here talks to anything, so all of it is tested on its own (`tests/test_model.py`).
A list and a task are plain dicts, the same shape they are kept in (`ctx.store`):

    list: {name, icon, color, sort, owner_id, shared, created_at}
    task: {list_id, title, notes, due_date (ISO or None), due_time ("HH:MM" or ""), done, done_at,
           assignee_id, created_by, priority (0 or 1), sort, repeat, announced_for, created_at}
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
import secrets
from typing import Any

REPEATS = ("", "daily", "weekly", "monthly", "yearly")
REPEAT_WORDS = {"": "לא חוזרת", "daily": "כל יום", "weekly": "כל שבוע", "monthly": "כל חודש", "yearly": "כל שנה"}
WEEKDAYS = ["א׳", "ב׳", "ג׳", "ד׳", "ה׳", "ו׳", "ש׳"]  # Sunday first

_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"


def new_id(prefix: str) -> str:
    """Ids in the shape the house gave them before (`tsk_…`, `tsl_…`), so old and new sit together."""
    return f"{prefix}_" + "".join(secrets.choice(_ALPHABET) for _ in range(10))


def new_list(name: str, owner_id: str, *, shared: bool = True, sort: int = 0, now: str = "") -> dict[str, Any]:
    return {"name": name.strip()[:160] or "מטלות", "icon": "check", "color": "teal", "sort": sort,
            "owner_id": owner_id, "shared": shared, "created_at": now}


def new_task(list_id: str, title: str, by: str, *, due_date: str | None = None, due_time: str = "",
             notes: str = "", assignee_id: str = "", priority: int = 0, repeat: str = "", now: str = "") -> dict[str, Any]:
    return {"list_id": list_id, "title": title.strip()[:300], "notes": notes[:4000], "due_date": due_date,
            "due_time": due_time, "done": False, "done_at": None, "assignee_id": assignee_id, "created_by": by,
            "priority": 1 if priority else 0, "sort": 0, "repeat": repeat if repeat in REPEATS else "",
            "announced_for": "", "created_at": now}


# ---------------------------------------------------------------------------
# who sees what
# ---------------------------------------------------------------------------


def visible(lst: dict[str, Any], person_id: str) -> bool:
    """A shared list is the household's; a private one is its owner's alone."""
    return bool(lst.get("shared", True)) or (bool(person_id) and lst.get("owner_id") == person_id)


def may_delete_list(lst: dict[str, Any], person_id: str) -> bool:
    return bool(person_id) and lst.get("owner_id") == person_id


# ---------------------------------------------------------------------------
# dates
# ---------------------------------------------------------------------------


def date_of(value: Any) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def next_due(current: dt.date, repeat: str) -> dt.date:
    if repeat == "daily":
        return current + dt.timedelta(days=1)
    if repeat == "weekly":
        return current + dt.timedelta(days=7)
    if repeat == "monthly":
        year, month = (current.year + 1, 1) if current.month == 12 else (current.year, current.month + 1)
        return dt.date(year, month, min(current.day, calendar.monthrange(year, month)[1]))
    if repeat == "yearly":
        try:
            return current.replace(year=current.year + 1)
        except ValueError:  # 29 February
            return current.replace(year=current.year + 1, day=28)
    return current


def status(task: dict[str, Any], today: dt.date) -> str:
    """done · overdue · today · upcoming · someday"""
    if task.get("done"):
        return "done"
    due = date_of(task.get("due_date"))
    if due is None:
        return "someday"
    if due < today:
        return "overdue"
    return "today" if due == today else "upcoming"


def due_label(task: dict[str, Any], today: dt.date) -> str:
    """How the date reads beside a task: "היום 18:30", "מחר", "לפני 3 ימים", "ג׳ 12.12"."""
    due = date_of(task.get("due_date"))
    if due is None:
        return ""
    days = (due - today).days
    if days == 0:
        word = "היום"
    elif days == 1:
        word = "מחר"
    elif days == -1:
        word = "אתמול"
    elif days < 0:
        word = f"לפני {-days} ימים"
    elif days < 7:
        word = f"יום {WEEKDAYS[(due.isoweekday()) % 7]}"
    else:
        word = f"{WEEKDAYS[due.isoweekday() % 7]} {due.day}.{due.month}"
    time = task.get("due_time") or ""
    return f"{word} {time}".strip()


def due_now(task: dict[str, Any], now: dt.datetime) -> bool:
    """Whether "it is due" should be announced now — once a day, from its time of day if it has one."""
    if task.get("done"):
        return False
    due = date_of(task.get("due_date"))
    today = now.date()
    if due is None or due > today or task.get("announced_for") == today.isoformat():
        return False
    if due == today and task.get("due_time"):
        try:
            hour, minute = (int(x) for x in str(task["due_time"]).split(":")[:2])
        except ValueError:
            hour, minute = 0, 0
        if (now.hour, now.minute) < (hour, minute):
            return False
    return True


def order(tasks: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, dict[str, Any]]]:
    """Open first; then by date (none last), time, starred first, and the order they came in."""
    def key(item: tuple[str, dict[str, Any]]):
        _id, t = item
        due = date_of(t.get("due_date"))
        return (bool(t.get("done")), due is None, due or dt.date.max, t.get("due_time") or "99:99",
                -int(t.get("priority") or 0), str(t.get("created_at") or ""), _id)

    return sorted(tasks, key=key)


# ---------------------------------------------------------------------------
# a line typed in the box
# ---------------------------------------------------------------------------

_TIME = re.compile(r"(?:^|\s)(?:בשעה\s+|ב-?)?([01]?\d|2[0-3]):([0-5]\d)(?=\s|$)")
_WORDS = (("מחרתיים", 2), ("היום", 0), ("מחר", 1), ("אתמול", -1))
_IN_DAYS = re.compile(r"(?:^|\s)בעוד\s+(\d{1,3})\s+ימים(?=\s|$)")
_NEXT_WEEK = re.compile(r"(?:^|\s)בשבוע הבא(?=\s|$)")


def read_line(text: str, today: dt.date) -> tuple[str, str | None, str]:
    """"לקנות חלב מחר 18:30" → ("לקנות חלב", tomorrow, "18:30"). Only the plain words people type;
    anything else stays in the title, so nothing typed is lost."""
    title = " " + " ".join(str(text or "").split()) + " "
    due: dt.date | None = None
    time = ""
    m = _TIME.search(title)
    if m:
        time = f"{int(m.group(1)):02d}:{m.group(2)}"
        title = title[: m.start()] + " " + title[m.end():]
    m = _IN_DAYS.search(title)
    if m:
        due = today + dt.timedelta(days=int(m.group(1)))
        title = title[: m.start()] + " " + title[m.end():]
    elif _NEXT_WEEK.search(title):
        m = _NEXT_WEEK.search(title)
        due = today + dt.timedelta(days=7)
        title = title[: m.start()] + " " + title[m.end():]
    else:
        for word, days in _WORDS:
            m = re.search(rf"(?:^|\s)(?:ל|עד\s+)?{word}(?=\s|$)", title)
            if m:
                due = today + dt.timedelta(days=days)
                title = title[: m.start()] + " " + title[m.end():]
                break
    title = " ".join(title.split())
    if time and due is None:
        due = today
    if not title:  # only a date was typed: keep the words as the title
        return " ".join(str(text or "").split()), due.isoformat() if due else None, time
    return title, due.isoformat() if due else None, time


def resolve_due(value: Any, today: dt.date) -> str | None:
    """A date an automation names: "today", "tomorrow", "+3" (days) or an ISO date."""
    text = str(value or "").strip().lower()
    if not text:
        return None
    if text in ("today", "היום"):
        return today.isoformat()
    if text in ("tomorrow", "מחר"):
        return (today + dt.timedelta(days=1)).isoformat()
    if re.fullmatch(r"\+\d{1,3}", text):
        return (today + dt.timedelta(days=int(text[1:]))).isoformat()
    found = date_of(text)
    return found.isoformat() if found else None


def fold(text: str) -> str:
    """For matching: lower case, no niqqud or punctuation, final letters as their plain form."""
    text = re.sub(r"[֑-ׇ]", "", str(text or "").lower())
    text = text.translate(str.maketrans("ךםןףץ", "כמנפצ"))
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())
