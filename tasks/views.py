"""What the screens draw: blocks, and nothing but blocks.

The house draws every block itself, in its own style, on the web and on Android alike, so a list
here looks like every other list in the house. The vocabulary (see the house's
`atrium_testkit.CARD_BLOCKS`): heading, text, value, row, buttons, check, input.

Every press names an action of `main.py` and carries `view` — which of the three things to draw
again once it is done: the card on the home screen, the whole screen, or one task.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from . import model

SECTIONS = (("overdue", "באיחור"), ("today", "היום"), ("upcoming", "בהמשך"), ("someday", "בלי תאריך"))
CARD_LIMIT = 6


def _chunks(items: list[dict[str, Any]], size: int = 6) -> list[list[dict[str, Any]]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def _subtitle(task: dict[str, Any], today: dt.date, lists: dict[str, dict[str, Any]] | None = None) -> str:
    bits = [model.due_label(task, today)]
    if task.get("repeat"):
        bits.append(model.REPEAT_WORDS.get(task["repeat"], ""))
    if lists is not None:
        bits.append(str((lists.get(task.get("list_id") or "") or {}).get("name") or ""))
    return " · ".join(b for b in bits if b)


def check(task_id: str, task: dict[str, Any], today: dt.date, view: dict[str, Any], *,
          lists: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    block: dict[str, Any] = {
        "type": "check",
        "title": task.get("title") or "",
        "checked": bool(task.get("done")),
        "action": "toggle",
        "payload": {**view, "task_id": task_id},
        "open_action": "open",
        "open_payload": {**view, "task_id": task_id},
    }
    sub = _subtitle(task, today, lists)
    if sub:
        block["subtitle"] = sub
    if model.status(task, today) == "overdue":
        block["tone"] = "alert"
    if task.get("priority"):
        block["starred"] = True
    return block


def add_box(list_id: str, view: dict[str, Any], placeholder: str = "מטלה חדשה") -> dict[str, Any]:
    return {"type": "input", "placeholder": placeholder, "action": "add", "payload": {**view, "list_id": list_id},
            "button": "הוספה", "hint": "אפשר לכתוב ״מחר 18:00״ או ״בעוד 3 ימים״"}


# ---------------------------------------------------------------------------
# the card on the home screen
# ---------------------------------------------------------------------------


def card(lists: dict[str, dict[str, Any]], tasks: dict[str, dict[str, Any]], today: dt.date,
         list_id: str, limit: int = CARD_LIMIT) -> list[dict[str, Any]]:
    """One list, its open tasks first-due first, and a box to add one."""
    view = {"view": "card"}
    blocks: list[dict[str, Any]] = [add_box(list_id, view)]
    open_ = model.order([(i, t) for i, t in tasks.items() if t.get("list_id") == list_id and not t.get("done")])
    if not open_:
        blocks.append({"type": "text", "text": "אין מטלות פתוחות ברשימה."})
        return blocks
    for task_id, task in open_[: max(1, limit)]:
        blocks.append(check(task_id, task, today, view))
    if len(open_) > limit:
        blocks.append({"type": "text", "text": f"ועוד {len(open_) - limit} ברשימה."})
    return blocks


def today_card(lists: dict[str, dict[str, Any]], tasks: dict[str, dict[str, Any]], today: dt.date,
               limit: int = CARD_LIMIT) -> list[dict[str, Any]]:
    """What is due today or late, from every list this person sees."""
    view = {"view": "today"}
    due = model.order([(i, t) for i, t in tasks.items() if model.status(t, today) in ("overdue", "today")])
    if not due:
        return [{"type": "text", "text": "אין מטלות להיום."}]
    blocks = [check(i, t, today, view, lists=lists) for i, t in due[:limit]]
    if len(due) > limit:
        blocks.append({"type": "text", "text": f"ועוד {len(due) - limit} להיום."})
    return blocks


# ---------------------------------------------------------------------------
# the screen
# ---------------------------------------------------------------------------


def board(lists: dict[str, dict[str, Any]], tasks: dict[str, dict[str, Any]], today: dt.date, list_id: str,
          person_id: str, *, show_done: bool = False) -> list[dict[str, Any]]:
    view = {"view": "board", "list_id": list_id}
    ordered = sorted(lists.items(), key=lambda kv: (int(kv[1].get("sort") or 0), str(kv[1].get("name") or "")))
    blocks: list[dict[str, Any]] = []

    tabs = [{"label": str(l.get("name") or ""), "action": "board", "payload": {"list_id": i},
             **({"selected": True} if i == list_id else {}), **({"icon": "lock"} if not l.get("shared", True) else {})}
            for i, l in ordered]
    tabs.append({"label": "רשימה חדשה", "action": "lists", "payload": {"op": "new", "list_id": list_id}, "icon": "plus"})
    blocks += [{"type": "buttons", "items": row} for row in _chunks(tabs)]

    blocks.append(add_box(list_id, view))

    mine = [(i, t) for i, t in tasks.items() if t.get("list_id") == list_id]
    open_ = model.order([(i, t) for i, t in mine if not t.get("done")])
    if not open_:
        blocks.append({"type": "text", "text": "אין מטלות פתוחות ברשימה הזו."})
    for key, title in SECTIONS:
        part = [(i, t) for i, t in open_ if model.status(t, today) == key]
        if part:
            blocks.append({"type": "heading", "text": title})
            blocks += [check(i, t, today, view) for i, t in part]

    done = model.order([(i, t) for i, t in mine if t.get("done")])
    if done:
        if show_done:
            blocks.append({"type": "heading", "text": "בוצעו"})
            blocks += [check(i, t, today, {**view, "show_done": True}) for i, t in done[:50]]
            blocks.append({"type": "buttons", "items": [
                {"label": "הסתרת מה שבוצע", "action": "board", "payload": {"list_id": list_id}},
                {"label": "ניקוי מה שבוצע", "action": "lists", "payload": {"op": "clear_done", "list_id": list_id}},
            ]})
        else:
            blocks.append({"type": "row", "title": f"{len(done)} בוצעו", "subtitle": "הצגה",
                           "action": "board", "payload": {"list_id": list_id, "show_done": True}})

    lst = lists.get(list_id) or {}
    if model.may_delete_list(lst, person_id):
        blocks.append({"type": "buttons", "items": [
            {"label": "הפיכה לפרטית" if lst.get("shared", True) else "שיתוף עם הבית", "action": "lists",
             "payload": {"op": "share", "list_id": list_id, "shared": not lst.get("shared", True)}},
            {"label": "מחיקת הרשימה", "action": "lists", "payload": {"op": "ask_delete", "list_id": list_id}, "kind": "danger"},
        ]})
    return blocks


def new_list_form(list_id: str) -> list[dict[str, Any]]:
    return [
        {"type": "heading", "text": "רשימה חדשה"},
        {"type": "input", "placeholder": "שם הרשימה, למשל קניות", "action": "lists",
         "payload": {"op": "create", "list_id": list_id}, "button": "יצירה"},
        {"type": "buttons", "items": [
            {"label": "ביטול", "action": "board", "payload": {"list_id": list_id}},
        ]},
    ]


def confirm_delete(list_id: str, lst: dict[str, Any], count: int) -> list[dict[str, Any]]:
    return [
        {"type": "heading", "text": f"למחוק את ״{lst.get('name', '')}״?"},
        {"type": "text", "text": f"הרשימה ו-{count} המטלות שבה יימחקו. אי אפשר לבטל את זה." if count
         else "הרשימה ריקה. אי אפשר לבטל את זה."},
        {"type": "buttons", "items": [
            {"label": "מחיקה", "action": "lists", "payload": {"op": "delete", "list_id": list_id}, "kind": "danger"},
            {"label": "ביטול", "action": "board", "payload": {"list_id": list_id}},
        ]},
    ]


# ---------------------------------------------------------------------------
# one task
# ---------------------------------------------------------------------------


def detail(task_id: str, task: dict[str, Any], lists: dict[str, dict[str, Any]], today: dt.date,
           back: dict[str, Any]) -> list[dict[str, Any]]:
    """Everything about one task, and every way to change it, in four rows of buttons."""
    view = {"view": "detail", "task_id": task_id, "back": back}
    due = model.date_of(task.get("due_date"))
    edit = lambda op, **more: {**view, "op": op, **more}  # noqa: E731
    blocks: list[dict[str, Any]] = [
        {"type": "check", "title": task.get("title") or "", "checked": bool(task.get("done")),
         "action": "toggle", "payload": {**view}},
        {"type": "value", "label": "רשימה", "value": str((lists.get(task.get("list_id") or "") or {}).get("name") or "")},
        {"type": "value", "label": "מועד", "value": model.due_label(task, today) or "בלי תאריך"},
    ]
    if task.get("notes"):
        blocks.append({"type": "text", "text": str(task["notes"])})

    days = {"today": today, "tomorrow": today + dt.timedelta(days=1), "week": today + dt.timedelta(days=7)}
    blocks.append({"type": "buttons", "items": [
        {"label": "היום", "action": "edit", "payload": edit("due", due="today"), **({"selected": True} if due == days["today"] else {})},
        {"label": "מחר", "action": "edit", "payload": edit("due", due="tomorrow"), **({"selected": True} if due == days["tomorrow"] else {})},
        {"label": "בעוד שבוע", "action": "edit", "payload": edit("due", due="+7"), **({"selected": True} if due == days["week"] else {})},
        {"label": "בלי תאריך", "action": "edit", "payload": edit("due", due=""), **({"selected": True} if due is None else {})},
    ]})
    blocks.append({"type": "buttons", "items": [
        {"label": model.REPEAT_WORDS[r] if r else "פעם אחת", "action": "edit", "payload": edit("repeat", repeat=r),
         **({"selected": True} if (task.get("repeat") or "") == r else {})}
        for r in model.REPEATS
    ]})
    blocks.append({"type": "input", "placeholder": "שעה (למשל 18:30) או ריק בלי שעה", "action": "edit",
                   "payload": edit("time"), "button": "שמירה", "value": task.get("due_time") or ""})
    blocks.append({"type": "input", "placeholder": "הערה", "action": "edit", "payload": edit("notes"),
                   "button": "שמירה", "value": task.get("notes") or "", "multiline": True})
    blocks.append({"type": "input", "placeholder": "שם המטלה", "action": "edit", "payload": edit("rename"),
                   "button": "שמירה", "value": task.get("title") or ""})
    blocks.append({"type": "buttons", "items": [
        {"label": "חזרה", "action": back.get("action") or "board", "payload": dict(back.get("payload") or {}), "kind": "primary"},
        {"label": "הסרת כוכב" if task.get("priority") else "סימון בכוכב", "action": "edit",
         "payload": edit("priority", priority=0 if task.get("priority") else 1), "icon": "star"},
        {"label": "מחיקה", "action": "edit", "payload": edit("delete"), "kind": "danger"},
    ]})
    return blocks
