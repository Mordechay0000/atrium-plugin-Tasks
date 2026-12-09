"""Tasks for Atrium: lists of things to do, shared by the household or kept private.

A list of things to do becomes part of a house once a task has a date: then it is a moment the
house can act on. So beside the lists themselves this integration announces three things an
automation can wait for — a task fell due, was added, was ticked off — and offers two things an
automation can do: add a task, tick one off.

It keeps everything in what the house keeps for it (`ctx.store`): backed up with the house, kept
across updates. Its screen, its cards and every button on them are blocks the house draws itself.
Who may see a private list is decided here, from who pressed — the house tells it.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import sys
from typing import Any

from atrium_sdk import Context, Integration, action
from tasks import model, views

LISTS, TASKS = "lists", "tasks"
#: How often the clock looks for tasks that fell due.
TICK_SECONDS = 60


class Data:
    """The lists and tasks, as this person may see them."""

    def __init__(self, lists: dict[str, dict[str, Any]], tasks: dict[str, dict[str, Any]], person_id: str) -> None:
        self.all_lists = lists
        self.lists = {i: l for i, l in lists.items() if model.visible(l, person_id)}
        self.tasks = {i: t for i, t in tasks.items() if t.get("list_id") in self.lists}
        self.person_id = person_id

    def first_list(self) -> str:
        ordered = sorted(self.lists.items(), key=lambda kv: (int(kv[1].get("sort") or 0), str(kv[1].get("name") or "")))
        return ordered[0][0] if ordered else ""


async def load(ctx: Context, person_id: str) -> Data:
    lists = {d["id"]: d["data"] for d in await ctx.store.all(LISTS)}
    tasks = {d["id"]: d["data"] for d in await ctx.store.all(TASKS)}
    return Data(lists, tasks, person_id)


def person(ctx: Context) -> str:
    return str((ctx.actor or {}).get("id") or "")


def stamp(now: dt.datetime) -> str:
    return now.astimezone(dt.timezone.utc).isoformat(timespec="seconds")


def announce(task_id: str, task: dict[str, Any], lists: dict[str, dict[str, Any]], today: dt.date) -> dict[str, Any]:
    """What an automation is handed with a trigger — the same fields the house's own trigger had."""
    due = model.date_of(task.get("due_date"))
    return {
        "task_id": task_id,
        "title": task.get("title") or "",
        "list_id": task.get("list_id") or "",
        "list_name": str((lists.get(task.get("list_id") or "") or {}).get("name") or ""),
        "due_date": task.get("due_date"),
        "due_time": task.get("due_time") or "",
        "assignee_id": task.get("assignee_id") or "",
        "overdue_days": max(0, (today - due).days) if due else 0,
    }


class Tasks(Integration):
    async def setup(self, ctx: Context) -> None:
        self._clock = asyncio.create_task(self._watch(ctx))

    # ------------------------------------------------------------------
    # drawing
    # ------------------------------------------------------------------

    async def _draw(self, ctx: Context, payload: dict[str, Any], data: Data | None = None) -> dict[str, Any]:
        """Whichever of the card, the screen or one task the press came from, drawn again."""
        data = data or await load(ctx, person(ctx))
        today = (await ctx.house()).today
        view = str(payload.get("view") or "board")
        if view == "detail":
            task_id = str(payload.get("task_id") or "")
            back = dict(payload.get("back") or {})
            if task_id in data.tasks:
                return {"blocks": views.detail(task_id, data.tasks[task_id], data.lists, today, back)}
            # Deleted: back where it was opened from.
            return await self._draw(ctx, {**dict(back.get("payload") or {}), "view": _view_of(back.get("action"))}, data)
        if view == "today":
            return {"blocks": views.today_card(data.lists, data.tasks, today, _limit(payload))}
        if view == "card":
            config = dict(payload.get("config") or {})
            if config.get("card") == "today":
                return {"blocks": views.today_card(data.lists, data.tasks, today, _limit(payload))}
            list_id = _pick(data, config.get("list_id") or payload.get("list_id"))
            if not list_id:
                return {"blocks": [views.add_box("", {"view": "card"}, "המטלה הראשונה")]}
            return {"blocks": views.card(data.lists, data.tasks, today, list_id, _limit(payload))}
        list_id = _pick(data, payload.get("list_id"))
        if not list_id:
            return {"blocks": [{"type": "text", "text": "עוד אין רשימות. כתבו מטלה, והיא תיכנס לרשימה ״מטלות״."},
                               views.add_box("", {"view": "board"}, "המטלה הראשונה")]}
        return {"blocks": views.board(data.lists, data.tasks, today, list_id, data.person_id,
                                      show_done=bool(payload.get("show_done")))}

    @action("board")
    async def board(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """The screen."""
        return await self._draw(ctx, {**payload, "view": "board"})

    @action("list")
    async def list_card(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """The card: one list (the one the card was set to, or the first)."""
        return await self._draw(ctx, {**payload, "view": "card"})

    @action("today")
    async def today_card(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """The card: what is due today or late, from every list."""
        return await self._draw(ctx, {**payload, "view": "today"})

    @action("open")
    async def open(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        view = str(payload.get("view") or "board")
        back = {"action": {"card": "list", "today": "today"}.get(view, "board"),
                "payload": {k: payload[k] for k in ("list_id", "show_done") if k in payload}}
        return await self._draw(ctx, {"view": "detail", "task_id": payload.get("task_id"), "back": back})

    # ------------------------------------------------------------------
    # changing
    # ------------------------------------------------------------------

    @action("add")
    async def add(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """The box: a line, read for "מחר 18:00", put on the list it was typed under."""
        text = str(payload.get("text") or "").strip()
        if not text:
            return {"message": "כתבו מה צריך לעשות."}
        house = await ctx.house()
        data = await load(ctx, person(ctx))
        list_id = _pick(data, payload.get("list_id") or (payload.get("config") or {}).get("list_id"))
        if not list_id:
            list_id = await self._first_list(ctx, data, house.now)
        title, due, time = model.read_line(text, house.today)
        task_id = model.new_id("tsk")
        task = model.new_task(list_id, title, data.person_id, due_date=due, due_time=time, now=stamp(house.now))
        await ctx.store.put(TASKS, task_id, task)
        data.tasks[task_id] = task
        await self.own.emit("created", announce(task_id, task, data.lists, house.today))
        return await self._draw(ctx, {**payload, "list_id": list_id}, data)

    @action("toggle")
    async def toggle(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """The tick: done, or not done after all. A recurring task is due again rather than done."""
        house = await ctx.house()
        data = await load(ctx, person(ctx))
        task_id = str(payload.get("task_id") or "")
        task = data.tasks.get(task_id)
        if task is None:
            return {"message": "המטלה לא נמצאה, אולי נמחקה.", **(await self._draw(ctx, payload, data))}
        done = bool(payload["checked"]) if "checked" in payload else not task.get("done")
        if done == bool(task.get("done")):
            return await self._draw(ctx, payload, data)
        await self._set_done(ctx, data, task_id, task, done, house.now)
        return await self._draw(ctx, payload, data)

    async def _set_done(self, ctx: Context, data: Data, task_id: str, task: dict[str, Any], done: bool, now: dt.datetime) -> None:
        task["done"] = done
        task["done_at"] = stamp(now) if done else None
        await ctx.store.put(TASKS, task_id, task)
        today = now.date()
        if done and task.get("repeat") and model.date_of(task.get("due_date")):
            follow = dict(task, done=False, done_at=None, announced_for="", created_at=stamp(now),
                          due_date=model.next_due(model.date_of(task["due_date"]), task["repeat"]).isoformat())
            follow_id = model.new_id("tsk")
            await ctx.store.put(TASKS, follow_id, follow)
            data.tasks[follow_id] = follow
            await self.own.emit("created", announce(follow_id, follow, data.lists, today))
        if done:
            await self.own.emit("completed", announce(task_id, task, data.lists, today))

    @action("edit")
    async def edit(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """One change to one task, from its own view."""
        house = await ctx.house()
        data = await load(ctx, person(ctx))
        task_id = str(payload.get("task_id") or "")
        task = data.tasks.get(task_id)
        if task is None:
            return {"message": "המטלה לא נמצאה, אולי נמחקה.", **(await self._draw(ctx, payload, data))}
        op = str(payload.get("op") or "")
        message = ""
        if op == "delete":
            await ctx.store.delete(TASKS, task_id)
            del data.tasks[task_id]
            message = "המטלה נמחקה."
        else:
            if op == "due":
                task["due_date"] = model.resolve_due(payload.get("due"), house.today)
                task["announced_for"] = ""
                if not task["due_date"]:
                    task["due_time"] = ""
            elif op == "time":
                text = str(payload.get("text") or "").strip()
                if text:
                    _title, _due, time = model.read_line(text, house.today)
                    if not time:
                        return {"message": "לא הבנתי את השעה. כתבו למשל 18:30."}
                    task["due_time"] = time
                    task["due_date"] = task.get("due_date") or house.today.isoformat()
                else:
                    task["due_time"] = ""
                task["announced_for"] = ""
            elif op == "repeat":
                task["repeat"] = str(payload.get("repeat") or "") if payload.get("repeat") in model.REPEATS else ""
                if task["repeat"] and not task.get("due_date"):
                    task["due_date"] = house.today.isoformat()
            elif op == "priority":
                task["priority"] = 1 if payload.get("priority") else 0
            elif op == "notes":
                task["notes"] = str(payload.get("text") or "")[:4000]
            elif op == "rename":
                title = str(payload.get("text") or "").strip()
                if not title:
                    return {"message": "למטלה צריך שם."}
                task["title"] = title[:300]
            elif op == "move":
                target = str(payload.get("to") or "")
                if target not in data.lists:
                    return {"message": "הרשימה לא נמצאה."}
                task["list_id"] = target
            else:
                return {"message": "השינוי הזה לא מוכר."}
            await ctx.store.put(TASKS, task_id, task)
        drawn = await self._draw(ctx, payload, data)
        return {**drawn, "message": message} if message else drawn

    @action("lists")
    async def lists(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """Lists themselves: a new one, sharing, clearing what was done, deleting."""
        house = await ctx.house()
        data = await load(ctx, person(ctx))
        op = str(payload.get("op") or "")
        list_id = str(payload.get("list_id") or "")
        if op == "new":
            return {"blocks": views.new_list_form(list_id)}
        if op == "create":
            name = str(payload.get("text") or "").strip()
            if not name:
                return {"message": "לרשימה צריך שם."}
            new_id = model.new_id("tsl")
            sort = 1 + max([int(l.get("sort") or 0) for l in data.all_lists.values()] or [0])
            created = model.new_list(name, data.person_id, sort=sort, now=stamp(house.now))
            await ctx.store.put(LISTS, new_id, created)
            data.lists[new_id] = data.all_lists[new_id] = created
            return await self._draw(ctx, {"view": "board", "list_id": new_id}, data)

        lst = data.lists.get(list_id)
        if lst is None:
            return {"message": "הרשימה לא נמצאה.", **(await self._draw(ctx, {"view": "board"}, data))}
        if op == "clear_done":
            for task_id, task in list(data.tasks.items()):
                if task.get("list_id") == list_id and task.get("done"):
                    await ctx.store.delete(TASKS, task_id)
                    del data.tasks[task_id]
            return await self._draw(ctx, {"view": "board", "list_id": list_id}, data)
        if not model.may_delete_list(lst, data.person_id):
            return {"message": "רק מי שיצר את הרשימה יכול לשנות אותה."}
        if op == "share":
            lst["shared"] = bool(payload.get("shared"))
            await ctx.store.put(LISTS, list_id, lst)
            return await self._draw(ctx, {"view": "board", "list_id": list_id}, data)
        if op == "ask_delete":
            count = sum(1 for t in data.tasks.values() if t.get("list_id") == list_id)
            return {"blocks": views.confirm_delete(list_id, lst, count)}
        if op == "delete":
            for task_id, task in list(data.tasks.items()):
                if task.get("list_id") == list_id:
                    await ctx.store.delete(TASKS, task_id)
                    del data.tasks[task_id]
            await ctx.store.delete(LISTS, list_id)
            del data.lists[list_id]
            return {"message": f"הרשימה ״{lst.get('name', '')}״ נמחקה.", **(await self._draw(ctx, {"view": "board"}, data))}
        return {"message": "השינוי הזה לא מוכר."}

    async def _first_list(self, ctx: Context, data: Data, now: dt.datetime) -> str:
        """Somewhere to put a task typed before any list existed: a shared list called "מטלות"."""
        list_id = model.new_id("tsl")
        created = model.new_list("מטלות", data.person_id, now=stamp(now))
        await ctx.store.put(LISTS, list_id, created)
        data.lists[list_id] = data.all_lists[list_id] = created
        return list_id

    # ------------------------------------------------------------------
    # the house's search
    # ------------------------------------------------------------------

    @action("search")
    async def search(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        query = model.fold(str(payload.get("query") or ""))
        if len(query) < 2:
            return {"results": []}
        data = await load(ctx, person(ctx))
        today = (await ctx.house()).today
        results: list[dict[str, Any]] = []
        for list_id, lst in data.lists.items():
            if query in model.fold(lst.get("name") or ""):
                results.append({"id": list_id, "title": lst.get("name") or "", "subtitle": "רשימת מטלות",
                                "icon": "list", "screen": "board"})
        for task_id, task in model.order(list(data.tasks.items())):
            if task.get("done"):
                continue
            if query in model.fold(task.get("title") or "") or query in model.fold(task.get("notes") or ""):
                where = str((data.lists.get(task.get("list_id") or "") or {}).get("name") or "")
                results.append({"id": task_id, "title": task.get("title") or "", "text": task.get("notes") or "",
                                "subtitle": " · ".join(b for b in (where, model.due_label(task, today)) if b),
                                "icon": "check", "screen": "board"})
            if len(results) >= 20:
                break
        return {"results": results[:20]}

    # ------------------------------------------------------------------
    # what the house assistant does with it (plain answers, no blocks)
    # ------------------------------------------------------------------

    @action("agenda")
    async def agenda(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """The open tasks this person may see, for the assistant to read out or reason about."""
        house = await ctx.house()
        data = await load(ctx, person(ctx))
        wanted = _list_named(data, payload.get("list"))
        rows = []
        for task_id, task in model.order(list(data.tasks.items())):
            if task.get("done") or (wanted and task.get("list_id") != wanted):
                continue
            rows.append({
                "task_id": task_id,
                "title": task.get("title") or "",
                "list": str((data.lists.get(task.get("list_id") or "") or {}).get("name") or ""),
                "due": model.due_label(task, house.today),
                "late": model.status(task, house.today) == "overdue",
                "starred": bool(task.get("priority")),
                "notes": task.get("notes") or "",
            })
        lists = [{"list": l.get("name") or "", "private": not l.get("shared", True)} for l in data.lists.values()]
        return {"today": house.today.isoformat(), "lists": lists, "tasks": rows[:100], "open": len(rows)}

    @action("quick_add")
    async def quick_add(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """A task said aloud: "לקנות חלב מחר 18:00", read the same way as the box on the screen."""
        text = str(payload.get("text") or "").strip()
        if not text:
            return {"message": "לא נאמר מה להוסיף."}
        house = await ctx.house()
        data = await load(ctx, person(ctx))
        list_id = _list_named(data, payload.get("list")) or data.first_list() or await self._first_list(ctx, data, house.now)
        title, due, time = model.read_line(text, house.today)
        task_id = model.new_id("tsk")
        task = model.new_task(list_id, title, data.person_id, due_date=due, due_time=time, now=stamp(house.now))
        await ctx.store.put(TASKS, task_id, task)
        data.tasks[task_id] = task
        await self.own.emit("created", announce(task_id, task, data.lists, house.today))
        where = str((data.lists.get(list_id) or {}).get("name") or "")
        return {"message": f"נוסף ל״{where}״: {title}", "task_id": task_id, "title": title,
                "due": model.due_label(task, house.today), "list": where}

    @action("mark_done")
    async def mark_done(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """Tick a task off (or back on) by its id, as the person asking may see it."""
        house = await ctx.house()
        data = await load(ctx, person(ctx))
        task_id = str(payload.get("task_id") or "")
        task = data.tasks.get(task_id)
        if task is None:
            return {"message": "אין מטלה כזאת ברשימות שלך."}
        done = payload.get("done")
        done = True if done is None else str(done).lower() not in ("false", "0", "no", "")
        if done != bool(task.get("done")):
            await self._set_done(ctx, data, task_id, task, done, house.now)
        return {"message": ("סומן כבוצע: " if done else "הוחזר לרשימה: ") + str(task.get("title") or ""),
                "task_id": task_id, "done": done}

    # ------------------------------------------------------------------
    # what automations do with it
    # ------------------------------------------------------------------

    @action("add_task")
    async def add_task(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """From an automation: put a task on a list (the first, if it names none)."""
        title = str(payload.get("title") or "").strip()
        if not title:
            return {"error": "חסרה כותרת למטלה"}
        house = await ctx.house()
        data = await load(ctx, "")
        data.lists = dict(data.all_lists)  # a rule is the house's, not a person's
        list_id = str(payload.get("list_id") or "")
        if list_id not in data.lists:
            list_id = data.first_list() or await self._first_list(ctx, data, house.now)
        task_id = model.new_id("tsk")
        task = model.new_task(list_id, title, "", due_date=model.resolve_due(payload.get("due_date"), house.today),
                              due_time=str(payload.get("due_time") or ""), notes=str(payload.get("notes") or ""),
                              assignee_id=str(payload.get("assignee_id") or ""), priority=int(payload.get("priority") or 0),
                              repeat=str(payload.get("repeat") or ""), now=stamp(house.now))
        await ctx.store.put(TASKS, task_id, task)
        await self.own.emit("created", announce(task_id, task, data.lists, house.today))
        return {"task_id": task_id, "title": task["title"], "list_id": list_id}

    @action("complete_task")
    async def complete_task(self, ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
        """From an automation: tick a task off. Nothing more — editing chores is a person's call."""
        house = await ctx.house()
        task_id = str(payload.get("task_id") or "")
        task = await ctx.store.get(TASKS, task_id) if task_id else None
        if task is None:
            return {"error": "המטלה לא נמצאה"}
        if task.get("done"):
            return {"task_id": task_id, "already": True}
        data = await load(ctx, "")
        data.lists = dict(data.all_lists)
        await self._set_done(ctx, data, task_id, task, True, house.now)
        return {"task_id": task_id}

    # ------------------------------------------------------------------
    # the clock
    # ------------------------------------------------------------------

    async def _watch(self, ctx: Context) -> None:
        while True:
            try:
                await self.tick(ctx)
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - one bad minute must not stop the clock
                print(f"tasks: the clock failed: {err!r}", file=sys.stderr, flush=True)
            await asyncio.sleep(TICK_SECONDS)

    async def tick(self, ctx: Context) -> int:
        """Announce, once a day, each open task that has fallen due (by the house's clock)."""
        now = (await ctx.house()).now
        lists = {d["id"]: d["data"] for d in await ctx.store.all(LISTS)}
        told = 0
        for item in await ctx.store.all(TASKS):
            task = item["data"]
            if not model.due_now(task, now):
                continue
            task["announced_for"] = now.date().isoformat()
            await ctx.store.put(TASKS, item["id"], task)
            await ctx.emit("due", announce(item["id"], task, lists, now.date()))
            told += 1
        return told


def _list_named(data: Data, wanted: Any) -> str:
    """A list by its id or by its name as said ("קניות"), among those this person may see; "" if none."""
    wanted = str(wanted or "").strip()
    if not wanted:
        return ""
    if wanted in data.lists:
        return wanted
    said = model.fold(wanted)
    for list_id, lst in data.lists.items():
        if model.fold(lst.get("name") or "") == said:
            return list_id
    for list_id, lst in data.lists.items():
        if said in model.fold(lst.get("name") or ""):
            return list_id
    return ""


def _pick(data: Data, wanted: Any) -> str:
    wanted = str(wanted or "")
    return wanted if wanted in data.lists else data.first_list()


def _limit(payload: dict[str, Any]) -> int:
    try:
        return max(1, min(20, int((payload.get("config") or {}).get("limit") or views.CARD_LIMIT)))
    except (TypeError, ValueError):
        return views.CARD_LIMIT


def _view_of(action_key: Any) -> str:
    return {"list": "card", "today": "today"}.get(str(action_key or ""), "board")


if __name__ == "__main__":
    Tasks().run()
